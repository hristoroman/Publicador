"""Publicador local: sube un vídeo una vez y publícalo en todas tus redes.

Ejecuta:  python app.py   (o doble clic en iniciar.bat)
Abre:     http://127.0.0.1:5050
"""
import json
import os
import re
import shutil
import threading
import time
import traceback
import uuid
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, Response, jsonify, redirect, render_template, request, send_file, send_from_directory, session
from werkzeug.utils import secure_filename

import acceso
import conexiones
import db
import drive
import hoja
import nube
from publishers import PUBLISHERS
from publishers import tiktok as tt
from publishers import youtube as yt
from publishers.base import caption
from publishers.meta import MetaError, fb_list_pages, to_instagram_format

PORT = int(os.environ.get("PUBLICADOR_PORT", "5050"))
VIDEOS_DIR = db.DATA_DIR / "videos"
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
THUMB_EXT = (".jpg", ".jpeg", ".png")
THUMB_MAX = 2 * 1024**2  # límite de YouTube para miniaturas

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024**3  # 4 GB
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=90)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


# ---------- Acceso desde otros dispositivos (PIN) ----------
def is_local():
    return request.remote_addr in acceso.LOCAL_ADDRS


# Solo desde la laptop: conectar/desconectar cuentas y cambiar el PIN.
LOCAL_ONLY_PREFIXES = ("/api/conexiones/", "/oauth/", "/api/acceso/")


app.secret_key = acceso.secret_key()  # firma la sesión; se renueva al cambiar el PIN


@app.before_request
def proteger():
    if is_local():
        return None
    if request.path.startswith(LOCAL_ONLY_PREFIXES):
        return jsonify(error="Esto solo se puede hacer desde la laptop."), 403
    if request.path in ("/login", "/static/style.css") or session.get("ok"):
        return None
    if request.path.startswith("/api/"):
        return jsonify(error="Necesitas el PIN."), 401
    return redirect("/login")


LOGIN_HTML = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Publicador</title>
<link rel="stylesheet" href="/static/style.css"></head><body>
<main style="max-width:360px;margin:18vh auto;padding:0 16px"><section class="card">
<h2>Publicador</h2>{body}</section></main></body></html>"""


@app.route("/login", methods=["GET", "POST"])
def login():
    if is_local() or session.get("ok"):
        return redirect("/")
    if not acceso.pin_set():
        return LOGIN_HTML.format(body="<p>El acceso desde otros dispositivos está desactivado. "
                                      "Crea un PIN en la laptop: <strong>Conexiones → Acceso desde el celular</strong>.</p>")
    error = ""
    if request.method == "POST":
        ok, error = acceso.check_pin(request.remote_addr, request.form.get("pin", ""))
        if ok:
            session.permanent = True
            session["ok"] = True
            return redirect("/")
    from html import escape
    return LOGIN_HTML.format(body=f"""<form method="post" style="display:grid;gap:12px">
      <label class="field"><span>PIN</span>
      <input name="pin" type="password" inputmode="numeric" autocomplete="current-password" autofocus required></label>
      <button>Entrar</button><p class="msg err">{escape(error)}</p></form>""")


@app.get("/api/acceso")
def ver_acceso():
    return jsonify(local=is_local(), pin_set=acceso.pin_set(),
                   urls=[f"http://{ip}:{PORT}" for ip in acceso.lan_addresses()])


@app.post("/api/acceso/pin")
def guardar_pin():
    pin = str((request.get_json(silent=True) or {}).get("pin", "")).strip()
    if not (4 <= len(pin) <= 32):
        return jsonify(error="El PIN debe tener entre 4 y 32 caracteres."), 400
    acceso.set_pin(pin)
    app.secret_key = acceso.secret_key()  # los dispositivos con el PIN anterior tendrán que entrar de nuevo
    return jsonify(ok=True)


@app.delete("/api/acceso/pin")
def borrar_pin():
    acceso.remove_pin()
    app.secret_key = acceso.secret_key()
    return jsonify(ok=True)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/plataformas")
def plataformas():
    """Destinos posibles. Una red con varias cuentas (YouTube) aparece una vez por canal."""
    out = []
    for p in PUBLISHERS.values():
        base = {"key": p.key, "limit": p.caption_limit, "connected": p.is_connected()}
        accounts = p.accounts()
        if accounts:
            for a in accounts:
                out.append({**base, "account": a["id"], "value": f"{p.key}|{a['id']}",
                            "name": f"{p.name} · {a['title']}"})
        else:
            out.append({**base, "account": None, "value": p.key, "name": p.name})
    return jsonify(out)


def _parse_destinations(values):
    """'youtube|UCxxx' -> ('youtube', 'UCxxx'). Devuelve (lista, error)."""
    out = []
    for v in values:
        key, _, account = v.partition("|")
        pub = PUBLISHERS.get(key)
        if not pub:
            continue
        ids = [a["id"] for a in pub.accounts()]
        if ids:
            account = account or ids[0]
            if account not in ids:
                return None, f"El canal elegido de {pub.name} ya no está conectado."
        else:
            account = None
        if (key, account) not in out:
            out.append((key, account))
    return out, None


def _parse_opciones(raw, platforms):
    """Ajustes por red que vienen del formulario (JSON). Devuelve (texto JSON o None, error)."""
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return None, "Ajustes no válidos."
    if not isinstance(data, dict):
        return None, "Ajustes no válidos."
    out = {}
    if any(k == "tiktok" for k, _ in platforms) and PUBLISHERS["tiktok"].is_connected():
        t = data.get("tiktok") or {}
        modo = t.get("modo") if t.get("modo") in ("directo", "borrador") else None
        if not modo:
            return None, "TikTok: elige si se publica directamente o se envía como borrador."
        clean = {"modo": modo}
        if isinstance(t.get("duracion"), (int, float)):
            clean["duracion"] = float(t["duracion"])
        if modo == "directo":
            privacidad = t.get("privacidad")
            if privacidad not in tt.PRIVACY_LABELS:
                return None, "TikTok: elige quién puede ver el vídeo."
            comercial = bool(t.get("comercial"))
            tu_marca, de_marca = comercial and bool(t.get("tu_marca")), comercial and bool(t.get("contenido_marca"))
            if comercial and not (tu_marca or de_marca):
                return None, "TikTok: indica si el contenido comercial promociona tu marca, la de un tercero o ambas."
            if de_marca and privacidad == "SELF_ONLY":
                return None, "TikTok: el contenido de marca no puede publicarse con «Solo yo»."
            clean.update(privacidad=privacidad, comentarios=bool(t.get("comentarios")), duo=bool(t.get("duo")),
                         pegar=bool(t.get("pegar")), tu_marca=tu_marca, contenido_marca=de_marca)
        out["tiktok"] = clean
    return (json.dumps(out, ensure_ascii=False) if out else None), None


@app.get("/api/publicaciones")
def listar():
    return jsonify(db.list_posts())


@app.post("/api/publicaciones")
def crear():
    video = request.files.get("video")
    drive_path = request.form.get("drive_path", "").strip()  # vídeo tomado del Drive de la laptop
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    hashtags = request.form.get("hashtags", "").strip()
    platforms, dest_error = _parse_destinations(request.form.getlist("platforms"))
    scheduled_at = request.form.get("scheduled_at", "").strip() or None
    opciones, opt_error = _parse_opciones(request.form.get("opciones", ""), platforms or [])

    source = None
    if drive_path:
        try:
            source = drive.video_file(drive_path)
        except ValueError as e:
            return jsonify(error=str(e)), 400
    elif not video or not video.filename:
        return jsonify(error="Falta el vídeo."), 400
    if not title:
        return jsonify(error="Falta el título."), 400
    if dest_error:
        return jsonify(error=dest_error), 400
    if not platforms:
        return jsonify(error="Elige al menos una red."), 400
    if scheduled_at and not DATETIME_RE.match(scheduled_at):
        return jsonify(error="Fecha de programación no válida."), 400
    if opt_error:
        return jsonify(error=opt_error), 400

    # Miniatura (solo la usa YouTube): archivo subido o imagen del Drive de la laptop.
    thumb = request.files.get("thumbnail")
    drive_thumb = request.form.get("drive_thumb", "").strip()
    thumb_source = None
    wants_thumb = any(k == "youtube" for k, _ in platforms)
    if wants_thumb and drive_thumb:
        try:
            thumb_source = drive.image_file(drive_thumb)
        except ValueError as e:
            return jsonify(error=str(e)), 400
        thumb_name, thumb_size = thumb_source.name, thumb_source.stat().st_size
    elif wants_thumb and thumb and thumb.filename:
        thumb_name = thumb.filename
        thumb.stream.seek(0, os.SEEK_END)
        thumb_size = thumb.stream.tell()
        thumb.stream.seek(0)
    else:
        thumb_name = None
    if thumb_name:
        if not thumb_name.lower().endswith(THUMB_EXT):
            return jsonify(error=f"La miniatura «{thumb_name}» debe ser JPG o PNG."), 400
        if thumb_size > THUMB_MAX:
            return jsonify(error=f"La miniatura «{thumb_name}» pesa {thumb_size / 1048576:.2f} MB; "
                                 "YouTube admite como máximo 2 MB."), 400

    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    original = source.name if source else video.filename
    safe = secure_filename(original) or "video.mp4"
    stored = f"{uuid.uuid4().hex[:8]}_{safe}"
    if source:
        # Se copia desde Drive (si el archivo solo está en la nube, Drive lo descarga en este momento).
        try:
            shutil.copyfile(source, VIDEOS_DIR / stored)
        except OSError as e:
            (VIDEOS_DIR / stored).unlink(missing_ok=True)
            return jsonify(error=f"No se pudo leer «{original}» desde Drive: {e}"), 400
    else:
        video.save(VIDEOS_DIR / stored)

    thumb_stored = None
    if thumb_name:
        thumb_stored = f"{stored.rsplit('.', 1)[0]}_miniatura.{thumb_name.rsplit('.', 1)[-1].lower()}"
        try:
            if thumb_source:
                shutil.copyfile(thumb_source, VIDEOS_DIR / thumb_stored)
            else:
                thumb.save(VIDEOS_DIR / thumb_stored)
        except OSError as e:
            for f in (stored, thumb_stored):
                (VIDEOS_DIR / f).unlink(missing_ok=True)
            return jsonify(error=f"No se pudo guardar la miniatura «{thumb_name}»: {e}"), 400

    post_id = db.create_post(title, description, hashtags, stored, original, scheduled_at, platforms, opciones,
                             thumb_stored)
    return jsonify(id=post_id), 201


@app.post("/api/destinos/<int:target_id>/reintentar")
def reintentar(target_id):
    if not db.retry(target_id):
        return jsonify(error="Solo se puede reintentar una publicación con error."), 400
    return jsonify(ok=True)


@app.delete("/api/publicaciones/<int:post_id>")
def borrar(post_id):
    # Lo que está esperando en la nube se cancela antes; si no se puede, no se borra (se publicaría igual).
    for t in db.targets_of_post(post_id):
        if t["status"] == "en_nube":
            try:
                nube.cancelar(t["id"])
            except nube.NubeError as e:
                return jsonify(error=f"No se pudo cancelar en la nube, así que no se borró: {e}"), 502
            db.finish(t["id"], "error", error="Cancelado en la nube")
    result = db.delete_post(post_id)
    if result is None:
        return jsonify(error="No existe."), 404
    if result is False:
        return jsonify(error="Se está publicando ahora mismo; espera a que termine."), 409
    for name in result:
        try:
            (VIDEOS_DIR / name).unlink(missing_ok=True)
        except OSError:
            pass
    return jsonify(ok=True)


# ---------- Conexiones ----------
_pending_fb = {}  # páginas encontradas, a la espera de que elijas una


@app.get("/api/conexiones")
def ver_conexiones():
    fb = conexiones.get("facebook")
    ig = conexiones.get("instagram")
    ytc = yt.load()
    ttc = tt.load()
    return jsonify(
        tiktok={"connected": bool(ttc.get("refresh_token")), "has_client": bool(ttc.get("client_key")),
                "display_name": ttc.get("display_name"), "username": ttc.get("username"),
                "avatar": ttc.get("avatar"), "redirect_uri": TT_REDIRECT},
        facebook={"connected": bool(fb.get("page_token")), "page_name": fb.get("page_name")},
        instagram={"connected": bool(ig.get("ig_id")), "username": ig.get("username")},
        youtube={"connected": bool(ytc["accounts"]), "has_client": bool(ytc.get("client_id")),
                 "accounts": [{"id": a["channel_id"], "title": a["channel_title"]} for a in ytc["accounts"]]},
        nube={"configurada": nube.configurada(), "url": nube.config().get("url"),
              "redes": nube.config().get("redes") or [], "posibles": list(nube.REDES_POSIBLES)},
    )


# ---------- Nube (Cloudflare): publicar Instagram con la laptop apagada ----------
def _instagram_para_nube():
    ig = conexiones.get("instagram")
    return {"ig_id": ig["ig_id"], "token": ig["token"], "username": ig.get("username")}


@app.post("/api/conexiones/nube")
def configurar_nube():
    body = request.get_json(silent=True) or {}
    url = str(body.get("url", "")).strip().rstrip("/")
    clave = str(body.get("clave", "")).strip()
    if not url.startswith("https://"):
        return jsonify(error="La dirección debe empezar por https://"), 400
    if not clave and not nube.config().get("clave"):
        return jsonify(error="Falta la clave."), 400
    previo = nube.config()
    nube.guardar({"url": url, **({"clave": clave} if clave else {})})
    try:
        return jsonify(nube.salud())
    except nube.NubeError as e:
        nube.guardar({"url": previo.get("url"), "clave": previo.get("clave")})
        return jsonify(error=str(e)), 400


@app.get("/api/conexiones/nube/salud")
def salud_nube():
    try:
        return jsonify(nube.salud())
    except nube.NubeError as e:
        return jsonify(error=str(e)), 502


@app.post("/api/conexiones/nube/<red>")
def activar_red_nube(red):
    if red not in nube.REDES_POSIBLES:
        return jsonify(error="Esa red todavía no se puede publicar desde la nube."), 400
    activar = bool((request.get_json(silent=True) or {}).get("activar"))
    redes = [r for r in (nube.config().get("redes") or []) if r != red]
    try:
        if activar:
            if not PUBLISHERS[red].is_connected():
                return jsonify(error="Primero conecta Instagram en el Publicador."), 400
            nube.enviar_token(red, _instagram_para_nube())
            redes.append(red)
        else:
            if db.targets_with_status("en_nube", red):
                return jsonify(error="Hay publicaciones de esta red esperando en la nube. "
                                     "Espera a que se publiquen o bórralas antes de desactivarla."), 409
            nube.borrar_token(red)
    except nube.NubeError as e:
        return jsonify(error=str(e)), 502
    nube.guardar({"redes": redes})
    return jsonify(ok=True, redes=redes)


# ---------- YouTube (OAuth de Google) ----------
YT_REDIRECT = f"http://127.0.0.1:{PORT}/oauth/youtube"
_pending_yt = {}


@app.post("/api/conexiones/youtube/iniciar")
def iniciar_youtube():
    body = request.get_json(silent=True) or {}
    client_id = str(body.get("client_id", "")).strip()
    client_secret = str(body.get("client_secret", "")).strip()
    if not (client_id and client_secret):  # «Conectar otro canal»: se reutiliza el cliente guardado
        saved = yt.load()
        client_id, client_secret = saved.get("client_id", ""), saved.get("client_secret", "")
    if not (client_id and client_secret):
        return jsonify(error="Rellena el ID de cliente y el secreto."), 400
    url, state, verifier = yt.auth_start(client_id, YT_REDIRECT)
    _pending_yt.clear()
    _pending_yt[state] = {"client_id": client_id, "client_secret": client_secret, "verifier": verifier}
    return jsonify(auth_url=url)


def _page(title, text, ok):
    color = "#1f8a4c" if ok else "#c0322b"
    return (f"<!doctype html><meta charset='utf-8'><title>{title}</title>"
            f"<body style='font-family:system-ui;max-width:520px;margin:15vh auto;padding:0 16px'>"
            f"<h2 style='color:{color}'>{title}</h2><p>{text}</p></body>")


@app.get("/oauth/youtube")
def oauth_youtube():
    from html import escape
    if request.args.get("error"):
        return _page("No se conectó YouTube", escape(f"Google respondió: {request.args['error']}"), False)
    pending = _pending_yt.pop(request.args.get("state", ""), None)
    if not pending:
        return _page("No se conectó YouTube", "Esta conexión caducó. Vuelve a pulsar «Conectar con Google» en el Publicador.", False)
    try:
        conn = yt.auth_finish(pending["client_id"], pending["client_secret"], YT_REDIRECT,
                              request.args.get("code", ""), pending["verifier"])
    except Exception as e:
        return _page("No se conectó YouTube", escape(str(e)), False)
    yt.add_account(pending["client_id"], pending["client_secret"], conn)
    return _page("YouTube conectado ✓",
                 f"Canal: <strong>{escape(conn['channel_title'])}</strong>.<br>Ya puedes cerrar esta pestaña y volver al Publicador.", True)


# ---------- TikTok (OAuth de TikTok) ----------
TT_REDIRECT = f"http://127.0.0.1:{PORT}/oauth/tiktok"
_pending_tt = {}


@app.post("/api/conexiones/tiktok/iniciar")
def iniciar_tiktok():
    body = request.get_json(silent=True) or {}
    client_key = str(body.get("client_key", "")).strip()
    client_secret = str(body.get("client_secret", "")).strip()
    if not (client_key and client_secret):  # reconectar: se reutilizan las claves guardadas
        saved = tt.load()
        client_key, client_secret = saved.get("client_key", ""), saved.get("client_secret", "")
    if not (client_key and client_secret):
        return jsonify(error="Rellena el Client Key y el Client Secret."), 400
    url, state, verifier = tt.auth_start(client_key, TT_REDIRECT)
    _pending_tt.clear()
    _pending_tt[state] = {"client_key": client_key, "client_secret": client_secret, "verifier": verifier}
    return jsonify(auth_url=url)


@app.get("/oauth/tiktok")
def oauth_tiktok():
    from html import escape
    if request.args.get("error"):
        detail = request.args.get("error_description") or request.args["error"]
        return _page("No se conectó TikTok", escape(f"TikTok respondió: {detail}"), False)
    pending = _pending_tt.pop(request.args.get("state", ""), None)
    if not pending:
        return _page("No se conectó TikTok", "Esta conexión caducó. Vuelve a pulsar «Conectar con TikTok» en el Publicador.", False)
    try:
        conn = tt.auth_finish(pending["client_key"], pending["client_secret"], TT_REDIRECT,
                              request.args.get("code", ""), pending["verifier"])
    except Exception as e:
        return _page("No se conectó TikTok", escape(str(e)), False)
    who = conn.get("display_name") or conn.get("username") or "tu cuenta"
    extra = ""
    if conn.get("missing"):
        extra = ("<br><br>⚠ No aceptaste estos permisos: " + escape(", ".join(conn["missing"]))
                 + ". Vuelve a conectar y acéptalos todos.")
    return _page("TikTok conectado ✓",
                 f"Cuenta: <strong>{escape(who)}</strong>.<br>Ya puedes cerrar esta pestaña y volver al Publicador.{extra}",
                 not conn.get("missing"))


@app.get("/api/tiktok/creador")
def tiktok_creador():
    """Qué permite TikTok ahora a tu cuenta (se consulta cada vez que vas a publicar)."""
    try:
        info = tt.creator_info()
    except Exception as e:
        return jsonify(error=str(e)), 400
    return jsonify(
        nickname=info.get("creator_nickname"), username=info.get("creator_username"),
        avatar=info.get("creator_avatar_url"),
        privacy=[{"value": v, "label": tt.PRIVACY_LABELS.get(v, v)} for v in info.get("privacy_level_options") or []],
        comment_disabled=bool(info.get("comment_disabled")), duet_disabled=bool(info.get("duet_disabled")),
        stitch_disabled=bool(info.get("stitch_disabled")),
        max_duration=info.get("max_video_post_duration_sec"),
    )


@app.post("/api/conexiones/facebook/paginas")
def buscar_paginas_facebook():
    body = request.get_json(silent=True) or {}
    app_id = str(body.get("app_id", "")).strip()
    app_secret = str(body.get("app_secret", "")).strip()
    user_token = str(body.get("user_token", "")).strip()
    if not (app_id and app_secret and user_token):
        return jsonify(error="Rellena los tres campos."), 400
    try:
        pages = fb_list_pages(app_id, app_secret, user_token)
    except MetaError as e:
        return jsonify(error=f"Meta respondió: {e}"), 400
    except Exception as e:
        return jsonify(error=f"No se pudo conectar con Meta: {e}"), 502
    if not pages:
        return jsonify(error="Meta no devolvió ninguna Página. Revisa que el token tenga el permiso pages_show_list y que elegiste tu Página al darlo."), 400
    _pending_fb.clear()
    _pending_fb.update({p["id"]: {"app_id": app_id, **p} for p in pages})
    return jsonify([
        {"id": p["id"], "name": p["name"],
         "instagram": (p.get("instagram_business_account") or {}).get("username")}
        for p in pages
    ])


@app.post("/api/conexiones/facebook")
def conectar_facebook():
    page_id = str((request.get_json(silent=True) or {}).get("page_id", ""))
    page = _pending_fb.get(page_id)
    if not page:
        return jsonify(error="Primero busca tus Páginas."), 400
    conexiones.put("facebook", {
        "app_id": page["app_id"], "page_id": page["id"],
        "page_name": page["name"], "page_token": page["access_token"],
    })
    ig = page.get("instagram_business_account") or {}
    if ig.get("id"):
        # El Instagram vinculado a la Página se publica con el mismo token de Página.
        conexiones.put("instagram", {"ig_id": ig["id"], "username": ig.get("username"),
                                     "page_id": page["id"], "token": page["access_token"]})
    _pending_fb.clear()
    aviso = None
    if ig.get("id") and nube.activa("instagram"):  # la nube también necesita el permiso nuevo
        try:
            nube.enviar_token("instagram", _instagram_para_nube())
        except nube.NubeError as e:
            aviso = f"Instagram quedó conectado, pero no se pudo actualizar en la nube: {e}"
    return jsonify(ok=True, instagram=ig.get("username"), aviso=aviso)


@app.delete("/api/conexiones/<key>")
def desconectar(key):
    if key not in PUBLISHERS:
        return jsonify(error="Red desconocida."), 404
    account = request.args.get("account")
    if key == "youtube" and account:
        yt.remove_account(account)  # solo ese canal; los demás siguen conectados
    elif key == "tiktok":
        tt.disconnect()
    else:
        conexiones.remove(key)
    if key in nube.REDES_POSIBLES and nube.activa(key):  # la nube deja de poder publicar en esa red
        try:
            nube.borrar_token(key)
        except nube.NubeError:
            pass
        nube.guardar({"redes": [r for r in nube.config().get("redes", []) if r != key]})
    return jsonify(ok=True)


# ---------- Subida masiva ----------
@app.post("/api/hoja")
def leer_hoja():
    f = request.files.get("hoja")
    if not f or not f.filename:
        return jsonify(error="Falta la hoja."), 400
    try:
        rows, warnings = hoja.read(f.filename, f.read())
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        return jsonify(error=f"No se pudo leer la hoja: {e}"), 400
    return jsonify(rows=rows, warnings=warnings)


@app.get("/api/drive")
def ver_drive():
    if not drive.available():
        return jsonify(error="No encuentro Google Drive para escritorio ni carpetas locales en esta laptop."), 404
    try:
        return jsonify(drive.listing(request.args.get("path", "")))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except OSError as e:
        return jsonify(error=f"No se pudo abrir la carpeta: {e}"), 400


@app.get("/api/drive/imagen")
def ver_imagen_drive():
    """Vista previa de una miniatura guardada en Google Drive."""
    try:
        return send_file(drive.image_file(request.args.get("path", "")))
    except ValueError as e:
        return jsonify(error=str(e)), 404


@app.post("/api/hoja-enlace")
def leer_hoja_enlace():
    url = str((request.get_json(silent=True) or {}).get("url", "")).strip()
    try:
        rows, warnings = hoja.read_google_sheet(url)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        return jsonify(error=f"No se pudo leer la hoja: {e}"), 400
    return jsonify(rows=rows, warnings=warnings)


@app.get("/api/programados")
def programados():
    """Horas ya ocupadas en los destinos elegidos, para no pisarlas al repartir."""
    taken = set()
    for key, account in _parse_destinations(request.args.getlist("destino"))[0] or []:
        taken.update(db.scheduled_times(key, account))
    return jsonify(sorted(taken))


@app.get("/plantilla.xlsx")
def plantilla():
    return Response(hoja.template_xlsx(),
                    mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=plantilla-subida-masiva.xlsx"})


@app.get("/videos/<path:name>")
def video_file(name):
    return send_from_directory(VIDEOS_DIR, name)


# Programación en la propia red: solo si faltan entre 20 minutos y 70 días
# (Facebook exige al menos 10 minutos y como máximo unos 75 días).
NATIVE_MIN = timedelta(minutes=20)
NATIVE_MAX = timedelta(days=70)


def _fmt(dt):
    return dt.strftime("%Y-%m-%dT%H:%M")


def _a_la_nube(job):
    """Entrega a la nube una publicación programada: allí se publica a su hora."""
    path, convertido = job["video_path"], None
    if job["platform"] == "instagram":
        # La nube no puede convertir el vídeo si Instagram lo rechaza: se convierte antes, aquí.
        convertido = to_instagram_format(path)
        if convertido:
            path = convertido
            job["notes"].append("Convertido a formato Instagram")
    try:
        nube.programar(job["target_id"], job["platform"], caption(job)[:2200], job["schedule_at"], path)
    finally:
        if convertido:
            Path(convertido).unlink(missing_ok=True)
    job["notes"].append("☁ En la nube: se publica a su hora aunque la laptop esté apagada")


def worker():
    """Publica en segundo plano, una red cada vez."""
    while True:
        try:
            now = datetime.now()
            native = [k for k, p in PUBLISHERS.items() if p.native_schedule and p.is_connected()]
            cloud = [k for k in nube.REDES_POSIBLES if nube.activa(k) and PUBLISHERS[k].is_connected()]
            job = db.claim_next(_fmt(now), native + cloud, _fmt(now + NATIVE_MIN), _fmt(now + NATIVE_MAX))
            if not job:
                time.sleep(3)
                continue
            job["video_path"] = str(VIDEOS_DIR / job["video_file"])
            if job.get("thumb_file") and (VIDEOS_DIR / job["thumb_file"]).is_file():
                job["thumb_path"] = str(VIDEOS_DIR / job["thumb_file"])
            publisher = PUBLISHERS.get(job["platform"])
            job["schedule_at"] = None
            job["notes"] = []  # cada red puede anotar aquí lo que tuvo que hacer
            if (publisher and job["scheduled_at"] and job["scheduled_at"] > _fmt(now)
                    and job["platform"] in native + cloud):
                job["schedule_at"] = datetime.strptime(job["scheduled_at"], "%Y-%m-%dT%H:%M")
            try:
                if publisher is None:
                    raise RuntimeError(f"Red desconocida: {job['platform']}")
                if job["platform"] in cloud and job["schedule_at"]:
                    try:
                        _a_la_nube(job)
                    except nube.NubeError as e:
                        raise RuntimeError(f"No se pudo enviar a la nube: {e}. Pulsa Reintentar.")
                    db.finish(job["target_id"], "en_nube", notes=" · ".join(job["notes"]))
                    continue
                url, simulated = publisher.run(job)
                status = "programado" if job["schedule_at"] else "publicado"
                db.finish(job["target_id"], status, url=url, simulated=simulated,
                          notes=" · ".join(job["notes"]) or None)
            except Exception as e:  # el error se muestra en la app
                traceback.print_exc()
                db.finish(job["target_id"], "error", error=str(e) or e.__class__.__name__,
                          notes=" · ".join(job["notes"]) or None)
        except Exception:
            traceback.print_exc()
            time.sleep(5)


def sincronizar_nube():
    """Trae de la nube el resultado de lo que publicó mientras la laptop estaba apagada."""
    while True:
        try:
            esperando = db.targets_with_status("en_nube")
            if esperando and nube.configurada():
                remotos = nube.estados([t["id"] for t in esperando])
                for t in esperando:
                    r = remotos.get(t["id"])
                    if r is None:
                        db.finish(t["id"], "error", error="La nube ya no tiene esta publicación. Pulsa Reintentar.",
                                  notes=t["notes"])
                    elif r["estado"] == "publicado":
                        db.finish(t["id"], "publicado", url=r["enlace"], simulated=bool(r["simulado"]),
                                  notes=" · ".join(n for n in (t["notes"], r["notas"]) if n))
                    elif r["estado"] in ("error", "cancelado"):
                        db.finish(t["id"], "error", error=f"Nube: {r['error'] or r['estado']}", notes=t["notes"])
        except nube.NubeError:
            pass  # sin internet: se vuelve a mirar más tarde
        except Exception:
            traceback.print_exc()
        time.sleep(60)


if __name__ == "__main__":
    db.init()
    if not os.environ.get("PUBLICADOR_NO_WORKER"):  # para pruebas: no publica nada
        threading.Thread(target=worker, daemon=True).start()
        threading.Thread(target=sincronizar_nube, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}"
    print(f"\n  Publicador abierto en {url}")
    lan = [f"http://{ip}:{PORT}" for ip in acceso.lan_addresses()]
    if lan and acceso.pin_set():
        print("  Desde el celular (mismo Wi-Fi): " + "  o  ".join(lan))
    elif lan:
        print("  Acceso desde el celular desactivado: crea un PIN en Conexiones → Acceso desde el celular.")
    print("  Cierra esta ventana para apagarlo.\n")
    if not os.environ.get("PUBLICADOR_NO_BROWSER"):
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    # 0.0.0.0 = acepta conexiones de tu red; los demás dispositivos necesitan el PIN.
    app.run(host=os.environ.get("PUBLICADOR_HOST", "0.0.0.0"), port=PORT, debug=False, threaded=True)
