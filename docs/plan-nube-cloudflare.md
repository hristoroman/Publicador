# Plan: publicar Instagram y TikTok desde Cloudflare (laptop apagada)

**Objetivo:** programar la semana desde el Publicador en un solo día y que Instagram y TikTok se publiquen a su
hora aunque la laptop esté apagada. YouTube y Facebook no cambian: ya guardan la programación en sus servidores.

**Coste:** 0 € con el plan gratuito de Cloudflare (Workers, Cron Triggers, R2, D1) y el dominio que ya tienes.

---

## 1. Cómo queda el sistema

```
 Laptop (Publicador, como hoy)                      Cloudflare (tu cuenta, plan gratis)
 ─────────────────────────────                      ──────────────────────────────────
 Programas la semana  ──── HTTPS + clave secreta ──► Worker "publicador-nube"
   · YouTube / Facebook: igual que hoy                  · guarda la cola en D1
   · Instagram / TikTok: sube vídeo + datos  ───────►   · guarda el vídeo en R2 (privado)
                                                        · cada minuto mira qué toca
 Al abrir la app: pide estados  ◄────────────────────   · Instagram / TikTok descargan el vídeo
                                                          con un enlace firmado y caducable
                                                        · publica, apunta el enlace y borra el vídeo
```

- La laptop solo tiene que estar encendida **el día que programas** (para subir los vídeos).
- El historial de la app sigue siendo el mismo: los envíos a la nube aparecen como **«en la nube»** y,
  cuando abras la app, se actualizan a *publicado* (con su enlace) o *error*.

## 2. Datos técnicos que condicionan el diseño

| Hecho | Consecuencia |
|---|---|
| Ni Instagram ni TikTok aceptan una hora futura por API. | Alguien tiene que llamar a la API a la hora: el Worker con un Cron Trigger cada minuto. |
| Instagram acepta `video_url` (descarga el vídeo él mismo). | El Worker no mueve vídeos: solo da el enlace. Cabe en el plan gratuito. |
| TikTok acepta `PULL_FROM_URL`, pero solo desde un dominio **verificado** en TikTok for Developers. | Usaremos un subdominio tuyo solo para esto (p. ej. `media.<tu-dominio>`), sin tocar tus webs. |
| El permiso de TikTok (*refresh token*) **cambia cada vez que se usa**. | Solo uno puede tenerlo: pasa a la nube. La laptop pedirá a la nube los datos de TikTok (opciones de privacidad, etc.). |
| El token de Página de Meta es de larga duración. | Se copia a la nube; la laptop lo sigue usando para Facebook. |
| Un contenedor de Instagram caduca a las 24 h. | Se crea poco antes de la hora (≈10 min), no el día que programas. |
| Plan gratuito: 10 GB en R2, 100.000 peticiones/día, cron cada minuto. | Sobra: una semana de vídeos cortos ocupa poco y se borran al publicarse. |

## 3. Credenciales: dónde están y quién las ve

| Qué | Dónde | Quién puede verlo |
|---|---|---|
| Clave que une la laptop con la nube | *Secret* del Worker + `data/conexiones.json` de la laptop | Nadie desde internet. En Cloudflare, un *secret* no se puede volver a leer, ni siquiera desde el panel. |
| Clave de cifrado de los tokens | *Secret* del Worker | Solo el propio Worker al ejecutarse. |
| Tokens de Instagram y TikTok | Base de datos D1, **cifrados** con la clave anterior | Nadie desde internet. Quien entrara en tu cuenta de Cloudflare vería texto cifrado. |
| Vídeos pendientes | R2, cubo **privado** (sin acceso público) | Solo quien tenga un enlace firmado, que caduca en minutos. Se borran al publicar. |
| Código del Worker | Repositorio de GitHub (código abierto) | Todo el mundo, pero **sin ningún secreto dentro**, igual que el resto del Publicador. |

Medidas obligatorias:
- **Verificación en dos pasos en tu cuenta de Cloudflare** (pasará a dar acceso a publicar en tus redes).
- Toda petición de la laptop al Worker lleva la clave secreta; sin ella, el Worker responde 401.
- Botón **«Desconectar nube»** en la app: borra tokens y vídeos de Cloudflare.

## 4. Fases de trabajo

### Fase 0 — Preparación ✅ (2026-12-16)
- [x] Activar verificación en dos pasos en Cloudflare.
- [x] Node.js ya estaba instalado; `wrangler` ya tenía sesión iniciada (de la web).
- [x] `wrangler login` (abre el navegador; inicias sesión tú).
- [x] Subdominio: `publicador.drhristoroman.com`. R2 activado (plan gratuito).

### Fase 1 — Worker en modo simulación ✅ (2026-12-16, desplegado en `publicador.drhristoroman.com`)
- [x] Carpeta `nube/` en el repositorio con el Worker (JavaScript, sin dependencias) y `wrangler.toml`.
- [x] D1: tabla `trabajos` (id, red, texto, opciones, hora, estado, enlace, error, intentos).
- [x] R2: cubo privado `publicador-videos`; ruta `/v/<id>?firma=…&caduca=…` servida por el Worker.
- [x] API para la laptop: subir trabajo + vídeo, listar estados, cancelar, guardar tokens, desconectar.
- [x] Cron cada minuto que, por ahora, solo **simula** la publicación.
- [x] Tope propio de gasto: el Worker rechaza subidas si R2 pasa de 8 GB, y una limpieza diaria borra
      vídeos que sigan allí más de 3 días después de su hora (publicados, cancelados o con error).
- [x] Desplegar y probar de punta a punta sin tocar tus redes.

### Fase 2 — Cambios en el Publicador de la laptop ✅ (2026-12-16, Instagram; probado en simulación)
- [x] Conexiones: tarjeta «Nube (Cloudflare)» con dirección del Worker, clave y botón *Probar conexión*.
- [x] Al activar Instagram en la tarjeta: su conexión se copia cifrada a la nube. (TikTok: pendiente de la aprobación de la app.)
- [x] Al programar Instagram/TikTok con la nube activa: convertir con ffmpeg (Instagram) y subir a R2.
- [x] Nuevo estado **«en la nube»** en el historial; sincronizar estados al abrir la app y cada pocos minutos.
- [x] Borrar/editar una publicación también la cancela en la nube.
- [x] Si la nube no está configurada, todo funciona como hoy.

### Fase 3 — Publicación real (yo + tú para las pruebas)
- [x] Instagram: contenedor con `video_url` ≈10 min antes → esperar `FINISHED` → `media_publish` a la hora — probado de verdad el 2026-12-16: Reel publicado a las 20:50 con el Publicador cerrado.
- [ ] TikTok: verificar el subdominio en TikTok for Developers (tú, guiado) → `PULL_FROM_URL` a la hora,
      comprobando antes `creator_info` (privacidad permitida, duración).
- [ ] Renovación automática del token de TikTok desde la nube.
- [x] Reintentos (3) ante errores pasajeros; si falla, estado *error* con el mensaje claro de siempre.
- [x] Prueba real de Instagram (2026-12-16, 20:50). TikTok: pendiente de la aprobación de la app en Production.

### Fase 4 — Cierre
- [ ] Documentación en el README (sección «Publicar con la laptop apagada»).
- [ ] Actualizar `privacidad.html`: los tokens y vídeos pueden guardarse en la cuenta de Cloudflare del propio usuario.
- [ ] Idea para después: aviso por correo o Telegram si una publicación falla.

## 5. Riesgos y límites

- **Revisiones de las apps:** mientras TikTok no apruebe tu app, seguirá publicando en privado; esto no cambia.
- **Cambios de Meta/TikTok en sus APIs:** igual que hoy; el código queda en un solo sitio (`nube/`).
- **Errores sin laptop:** te enterarás al abrir la app (o con el aviso de la fase 4).
- **Cuenta de Cloudflare:** pasa a ser sensible; por eso la verificación en dos pasos es obligatoria.
