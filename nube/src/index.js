// Publicador · nube (Cloudflare Worker)
//
// Publica en Instagram y TikTok a la hora programada aunque la laptop esté apagada.
// La laptop sube aquí el vídeo (R2, privado) y los datos de la publicación (D1);
// cada minuto el cron mira qué toca y lo publica.
//
// Secretos (wrangler secret put, nunca en el código):
//   CLAVE  clave que comparte la laptop; sin ella la API responde 401
//   FIRMA    clave para firmar los enlaces caducables con los que las redes descargan el vídeo
//   CIFRADO  clave con la que se cifran los tokens de las redes guardados en D1
//
// SIMULACION=1 → el cron marca como publicado sin llamar a ninguna red.

const enc = new TextEncoder();
const dec = new TextDecoder();
const MIN = 60_000;
const DIA = 24 * 60 * MIN;
const REDES = ["instagram", "tiktok"];
const CLAVE_VIDEO = /^[a-f0-9]{32}\.mp4$/;
const MAX_INTENTOS = 3;
const GRAPH = "https://graph.facebook.com/v23.0";
const PREPARAR_ANTES = 10 * MIN;   // Instagram: se le pasa el vídeo 10 min antes para que lo procese
const ESPERA_MAXIMA = 45 * MIN;    // si a los 45 min de su hora sigue procesando, se da por fallido

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
const fallo = (mensaje, status = 400) => json({ error: mensaje }, status);

function iguales(a, b) {
  const x = enc.encode(a || ""), y = enc.encode(b || "");
  return x.length === y.length && crypto.subtle.timingSafeEqual(x, y);
}

async function hmac(secreto, texto) {
  const k = await crypto.subtle.importKey("raw", enc.encode(secreto), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const firma = await crypto.subtle.sign("HMAC", k, enc.encode(texto));
  return [...new Uint8Array(firma)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function aleatorio(bytes = 16) {
  return [...crypto.getRandomValues(new Uint8Array(bytes))].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// Enlace de descarga del vídeo para Instagram/TikTok: caduca y va firmado.
export async function enlaceFirmado(env, clave, segundos = 3 * 3600) {
  const caduca = Math.floor(Date.now() / 1000) + segundos;
  const firma = await hmac(env.FIRMA, `${clave}.${caduca}`);
  return `${env.ORIGEN}/v/${clave}?caduca=${caduca}&firma=${firma}`;
}

// ---------------------------------------------------------------- tokens cifrados (AES-GCM)

async function llaveCifrado(env) {
  if (!env.CIFRADO) throw new Error("Falta el secreto CIFRADO en la nube");
  const bruta = await crypto.subtle.digest("SHA-256", enc.encode(env.CIFRADO));
  return crypto.subtle.importKey("raw", bruta, "AES-GCM", false, ["encrypt", "decrypt"]);
}
const aB64 = (u8) => btoa(String.fromCharCode(...u8));
const deB64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

async function guardarToken(env, red, datos) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const cifrado = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await llaveCifrado(env), enc.encode(JSON.stringify(datos))));
  await env.DB.prepare("INSERT OR REPLACE INTO tokens (red, datos, actualizado) VALUES (?, ?, ?)")
    .bind(red, `${aB64(iv)}.${aB64(cifrado)}`, Date.now()).run();
}

async function leerToken(env, red) {
  const fila = await env.DB.prepare("SELECT datos FROM tokens WHERE red = ?").bind(red).first();
  if (!fila) return null;
  const [iv, cifrado] = fila.datos.split(".");
  const claro = await crypto.subtle.decrypt({ name: "AES-GCM", iv: deB64(iv) }, await llaveCifrado(env), deB64(cifrado));
  return JSON.parse(dec.decode(claro));
}

async function espacioUsado(env) {
  let total = 0, cursor;
  do {
    const r = await env.VIDEOS.list({ cursor, limit: 1000 });
    for (const o of r.objects) total += o.size;
    cursor = r.truncated ? r.cursor : undefined;
  } while (cursor);
  return total;
}

// ---------------------------------------------------------------- descarga del vídeo

async function servirVideo(request, env, url) {
  const clave = url.pathname.slice(3);
  const caduca = Number(url.searchParams.get("caduca"));
  const firma = url.searchParams.get("firma") || "";
  if (!CLAVE_VIDEO.test(clave) || !caduca) return new Response("No encontrado", { status: 404 });
  if (caduca < Date.now() / 1000) return new Response("Enlace caducado", { status: 403 });
  if (!iguales(firma, await hmac(env.FIRMA, `${clave}.${caduca}`))) return new Response("Firma no válida", { status: 403 });

  const conRango = request.headers.has("range");
  const obj = await env.VIDEOS.get(clave, conRango ? { range: request.headers } : undefined);
  if (!obj) return new Response("No encontrado", { status: 404 });

  const headers = new Headers();
  obj.writeHttpMetadata(headers);
  headers.set("etag", obj.httpEtag);
  headers.set("accept-ranges", "bytes");
  headers.set("cache-control", "private, no-store");
  let status = 200;
  if (conRango && obj.range) {
    const inicio = obj.range.offset ?? obj.size - obj.range.suffix;
    const largo = obj.range.length ?? obj.size - inicio;
    headers.set("content-range", `bytes ${inicio}-${inicio + largo - 1}/${obj.size}`);
    headers.set("content-length", String(largo));
    status = 206;
  } else {
    headers.set("content-length", String(obj.size));
  }
  return new Response(request.method === "HEAD" ? null : obj.body, { status, headers });
}

// ---------------------------------------------------------------- API para la laptop

async function api(request, env, url) {
  const auth = request.headers.get("authorization") || "";
  if (!env.CLAVE || !iguales(auth, `Bearer ${env.CLAVE}`)) return fallo("No autorizado", 401);

  const ruta = url.pathname.replace(/\/+$/, "");
  const m = request.method;
  const tope = Number(env.TOPE_BYTES);

  if (ruta === "/api/salud" && m === "GET") {
    const cuentas = (await env.DB.prepare("SELECT red FROM tokens").all()).results.map((r) => r.red);
    return json({ ok: true, simulacion: env.SIMULACION === "1", usado: await espacioUsado(env), tope, cuentas });
  }

  // Tokens de las redes: se guardan cifrados y nunca se devuelven.
  const token = ruta.match(/^\/api\/tokens\/([a-z]+)$/);
  if (token && !REDES.includes(token[1])) return fallo("Red no admitida", 404);
  if (token && m === "PUT") {
    const datos = await request.json();
    if (token[1] === "instagram" && !(datos?.ig_id && datos?.token)) return fallo("Faltan ig_id y token de Instagram");
    await guardarToken(env, token[1], datos);
    return json({ ok: true });
  }
  if (token && m === "DELETE") {
    await env.DB.prepare("DELETE FROM tokens WHERE red = ?").bind(token[1]).run();
    return json({ ok: true });
  }

  // Subida por partes: así no importa el límite de tamaño por petición de Cloudflare.
  if (ruta === "/api/subida" && m === "POST") {
    const usado = await espacioUsado(env);
    if (usado >= tope) {
      return fallo(`El almacén de la nube está casi lleno (${(usado / 1e9).toFixed(1)} GB). ` +
        "Espera a que se publiquen los vídeos pendientes o borra alguno.", 507);
    }
    const clave = `${aleatorio()}.mp4`;
    const subida = await env.VIDEOS.createMultipartUpload(clave, { httpMetadata: { contentType: "video/mp4" } });
    return json({ clave, uploadId: subida.uploadId });
  }
  if (ruta === "/api/subida/parte" && m === "PUT") {
    const clave = url.searchParams.get("clave") || "", uploadId = url.searchParams.get("uploadId") || "";
    const n = Number(url.searchParams.get("n"));
    if (!CLAVE_VIDEO.test(clave) || !uploadId || !(n >= 1 && n <= 10000)) return fallo("Parte no válida");
    const parte = await env.VIDEOS.resumeMultipartUpload(clave, uploadId).uploadPart(n, request.body);
    return json({ partNumber: parte.partNumber, etag: parte.etag });
  }
  if (ruta === "/api/subida/completar" && m === "POST") {
    const { clave, uploadId, partes } = await request.json();
    if (!CLAVE_VIDEO.test(clave || "") || !uploadId || !Array.isArray(partes)) return fallo("Datos no válidos");
    const obj = await env.VIDEOS.resumeMultipartUpload(clave, uploadId).complete(partes);
    return json({ clave, tamano: obj.size });
  }
  if (ruta === "/api/subida/abortar" && m === "POST") {
    const { clave, uploadId } = await request.json();
    if (CLAVE_VIDEO.test(clave || "") && uploadId) await env.VIDEOS.resumeMultipartUpload(clave, uploadId).abort();
    return json({ ok: true });
  }

  if (ruta === "/api/trabajos" && m === "POST") {
    const t = await request.json();
    if (!t.id || typeof t.id !== "string" || t.id.length > 100) return fallo("Falta el id");
    if (!REDES.includes(t.red)) return fallo(`Red no admitida en la nube: ${t.red}`);
    if (!Number.isFinite(t.hora)) return fallo("Falta la hora (milisegundos UTC)");
    if (!CLAVE_VIDEO.test(t.video || "") || !(await env.VIDEOS.head(t.video))) return fallo("El vídeo no está en la nube");
    const previo = await env.DB.prepare("SELECT estado, video FROM trabajos WHERE id = ?").bind(t.id).first();
    if (previo && !["pendiente", "error", "cancelado"].includes(previo.estado)) {
      return fallo(`Esta publicación ya está ${previo.estado} y no se puede cambiar`, 409);
    }
    const ahora = Date.now();
    await env.DB.prepare(
      `INSERT OR REPLACE INTO trabajos (id, red, texto, opciones, hora, video, estado, intentos, creado, actualizado)
       VALUES (?, ?, ?, ?, ?, ?, 'pendiente', 0, ?, ?)`
    ).bind(t.id, t.red, t.texto || "", JSON.stringify(t.opciones || {}), t.hora, t.video, ahora, ahora).run();
    if (previo?.video && previo.video !== t.video) await soltarVideo(env, previo.video, t.id);
    return json(await leer(env, t.id), 201);
  }
  if (ruta === "/api/trabajos" && m === "GET") {
    const ids = (url.searchParams.get("ids") || "").split(",").filter(Boolean).slice(0, 100);
    const r = ids.length
      ? await env.DB.prepare(`SELECT * FROM trabajos WHERE id IN (${ids.map(() => "?").join(",")})`).bind(...ids).all()
      : await env.DB.prepare("SELECT * FROM trabajos ORDER BY hora DESC LIMIT 200").all();
    return json(r.results);
  }
  const unico = ruta.match(/^\/api\/trabajos\/([^/]+)$/);
  if (unico && m === "DELETE") {
    const id = decodeURIComponent(unico[1]);
    const t = await leer(env, id);
    if (!t) return fallo("No existe", 404);
    if (t.estado === "publicando") return fallo("Se está publicando ahora mismo; espera un minuto", 409);
    if (t.estado === "pendiente" || t.estado === "error") {
      await env.DB.prepare("UPDATE trabajos SET estado='cancelado', video=NULL, actualizado=? WHERE id=?").bind(Date.now(), id).run();
    } else {
      await env.DB.prepare("UPDATE trabajos SET video=NULL, actualizado=? WHERE id=?").bind(Date.now(), id).run();
    }
    await soltarVideo(env, t.video, id);
    return json(await leer(env, id));
  }
  return fallo("Ruta desconocida", 404);
}

const leer = (env, id) => env.DB.prepare("SELECT * FROM trabajos WHERE id = ?").bind(id).first();

// Borra el vídeo solo si ninguna otra publicación pendiente lo sigue usando.
async function soltarVideo(env, clave, id) {
  if (!clave) return;
  const otro = await env.DB.prepare("SELECT 1 FROM trabajos WHERE video = ? AND id <> ? LIMIT 1").bind(clave, id).first();
  if (!otro) await env.VIDEOS.delete(clave);
}

// ---------------------------------------------------------------- publicación (cron)

// Devuelve { enlace, notas, simulado } al publicar, o { esperar: true } si la red aún está procesando.
async function publicar(env, t) {
  if (!(await env.VIDEOS.head(t.video || ""))) throw new Error("El vídeo ya no está en la nube");
  if (env.SIMULACION === "1") {
    return { enlace: null, notas: "Simulado: no se publicó nada en la red", simulado: 1 };
  }
  if (t.red === "instagram") return publicarInstagram(env, t);
  throw new Error(`La publicación en ${t.red} desde la nube aún no está activada`);
}

// ---------- Instagram (Graph API: contenedor con video_url → procesar → media_publish)

async function graph(metodo, ruta, params) {
  const url = new URL(`${GRAPH}/${ruta}`);
  const init = { method: metodo };
  if (metodo === "GET") for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v);
  else init.body = new URLSearchParams(params);
  const r = await fetch(url, init);
  const data = await r.json().catch(() => ({}));
  if (!r.ok || data.error) {
    const e = data.error || {};
    throw new Error(e.error_user_msg || e.message || `Instagram respondió HTTP ${r.status}`);
  }
  return data;
}

async function cuentaInstagram(env) {
  const ig = await leerToken(env, "instagram");
  if (!ig) throw new Error("La nube no tiene la conexión de Instagram. En el Publicador: Conexiones → Nube → Enviar conexión");
  return ig;
}

// Le pasa a Instagram el enlace del vídeo; Instagram lo descarga y lo procesa por su cuenta.
async function crearContenedor(env, t) {
  const ig = await cuentaInstagram(env);
  const r = await graph("POST", `${ig.ig_id}/media`, {
    media_type: "REELS", video_url: await enlaceFirmado(env, t.video), caption: t.texto || "",
    share_to_feed: "true", access_token: ig.token,
  });
  await env.DB.prepare("UPDATE trabajos SET contenedor=?, error=NULL, actualizado=? WHERE id=?").bind(r.id, Date.now(), t.id).run();
  return r.id;
}

async function olvidarContenedor(env, t) {
  await env.DB.prepare("UPDATE trabajos SET contenedor=NULL WHERE id=?").bind(t.id).run();
}

async function publicarInstagram(env, t) {
  if (!t.contenedor) {
    await crearContenedor(env, t);
    return { esperar: true };
  }
  const ig = await cuentaInstagram(env);
  const info = await graph("GET", t.contenedor, { fields: "status_code,status", access_token: ig.token });
  if (info.status_code === "FINISHED") {
    const { id } = await graph("POST", `${ig.ig_id}/media_publish`, { creation_id: t.contenedor, access_token: ig.token });
    let enlace = `https://www.instagram.com/${ig.username || ""}/`;
    try {
      enlace = (await graph("GET", id, { fields: "permalink", access_token: ig.token })).permalink || enlace;
    } catch { /* el enlace al perfil sirve */ }
    return { enlace, notas: "Publicado desde la nube" };
  }
  if (info.status_code === "ERROR" || info.status_code === "EXPIRED") {
    await olvidarContenedor(env, t);
    throw new Error(`Instagram no pudo procesar el vídeo: ${info.status || info.status_code}`);
  }
  if (Date.now() - t.hora > ESPERA_MAXIMA) {
    await olvidarContenedor(env, t);
    throw new Error("Instagram tardó demasiado en procesar el vídeo");
  }
  return { esperar: true };  // IN_PROGRESS: se mira otra vez el minuto siguiente
}

async function cadaMinuto(env, cuando) {
  const ahora = Date.now();

  // Si algo quedó colgado «publicando» (p. ej. se cortó la ejecución), se vuelve a intentar.
  await env.DB.prepare("UPDATE trabajos SET estado='pendiente', actualizado=? WHERE estado='publicando' AND actualizado < ?")
    .bind(ahora, ahora - 30 * MIN).run();

  // Instagram: se le entrega el vídeo unos minutos antes para que esté procesado a la hora.
  if (env.SIMULACION !== "1") {
    const { results: preparar } = await env.DB.prepare(
      `SELECT * FROM trabajos WHERE estado='pendiente' AND red='instagram' AND contenedor IS NULL
         AND hora > ? AND hora <= ? ORDER BY hora LIMIT 5`
    ).bind(ahora, ahora + PREPARAR_ANTES).all();
    for (const t of preparar) {
      try {
        await crearContenedor(env, t);
      } catch (e) {  // se reintenta a la hora, ya contando intentos
        await env.DB.prepare("UPDATE trabajos SET error=? WHERE id=?").bind(String(e?.message || e), t.id).run();
      }
    }
  }

  const { results } = await env.DB.prepare(
    "SELECT * FROM trabajos WHERE estado='pendiente' AND hora <= ? ORDER BY hora LIMIT 5"
  ).bind(ahora).all();

  for (const t of results) {
    const toma = await env.DB.prepare(
      "UPDATE trabajos SET estado='publicando', intentos=intentos+1, actualizado=? WHERE id=? AND estado='pendiente'"
    ).bind(Date.now(), t.id).run();
    if (!toma.meta.changes) continue;
    try {
      const r = await publicar(env, t);
      if (r.esperar) {  // no cuenta como intento
        await env.DB.prepare("UPDATE trabajos SET estado='pendiente', intentos=intentos-1, actualizado=? WHERE id=?")
          .bind(Date.now(), t.id).run();
        continue;
      }
      await env.DB.prepare(
        "UPDATE trabajos SET estado='publicado', enlace=?, notas=?, simulado=?, error=NULL, video=NULL, actualizado=? WHERE id=?"
      ).bind(r.enlace, r.notas || null, r.simulado || 0, Date.now(), t.id).run();
      await soltarVideo(env, t.video, t.id);
    } catch (e) {
      const final = t.intentos + 1 >= MAX_INTENTOS;
      await env.DB.prepare("UPDATE trabajos SET estado=?, error=?, actualizado=? WHERE id=?")
        .bind(final ? "error" : "pendiente", String(e?.message || e), Date.now(), t.id).run();
    }
  }

  // Limpieza una vez por hora: vídeos que ya no hacen falta y subidas a medias.
  if (new Date(cuando).getUTCMinutes() === 0) await limpiar(env, ahora);
}

async function limpiar(env, ahora) {
  const { results } = await env.DB.prepare(
    `SELECT id, video FROM trabajos WHERE video IS NOT NULL
       AND (estado IN ('publicado','cancelado') OR hora < ?)`
  ).bind(ahora - 3 * DIA).all();
  for (const t of results) {
    await env.DB.prepare("UPDATE trabajos SET video=NULL, actualizado=? WHERE id=?").bind(ahora, t.id).run();
    await soltarVideo(env, t.video, t.id);
  }
  // Vídeos subidos que ningún trabajo usa (p. ej. la laptop se cortó a mitad): fuera al día.
  const usados = new Set((await env.DB.prepare("SELECT video FROM trabajos WHERE video IS NOT NULL").all()).results.map((r) => r.video));
  let cursor;
  do {
    const r = await env.VIDEOS.list({ cursor, limit: 1000 });
    for (const o of r.objects) {
      if (!usados.has(o.key) && o.uploaded.getTime() < ahora - DIA) await env.VIDEOS.delete(o.key);
    }
    cursor = r.truncated ? r.cursor : undefined;
  } while (cursor);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    try {
      if (url.pathname.startsWith("/v/") && (request.method === "GET" || request.method === "HEAD")) {
        return await servirVideo(request, env, url);
      }
      if (url.pathname.startsWith("/api/")) return await api(request, env, url);
      return new Response("Publicador", { status: 200, headers: { "content-type": "text/plain; charset=utf-8" } });
    } catch (e) {
      return fallo(`Error en la nube: ${e?.message || e}`, 500);
    }
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(cadaMinuto(env, event.scheduledTime));
  },
};
