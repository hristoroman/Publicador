"""TikTok (Login Kit + Content Posting API v2).

Conexión: OAuth de TikTok para escritorio (con PKCE). TikTok redirige de vuelta a esta
app en tu laptop (http://127.0.0.1:<puerto>/oauth/tiktok) y se guarda un permiso de
larga duración (refresh token, válido 1 año y renovado en cada uso).

Dos modos por publicación:
  - "directo"  (video.publish): se publica en tu perfil con la privacidad elegida.
  - "borrador" (video.upload):  llega a tu bandeja de TikTok y lo publicas desde la app.

Mientras TikTok no audite la app (Sandbox o app sin aprobar), lo publicado directamente
solo se puede ver en privado y tu cuenta debe estar en modo privado al publicar.
TikTok no permite programar por API: lo publica la laptop a la hora indicada.
"""
import hashlib
import json
import math
import os
import secrets
import time
from urllib.parse import urlencode

import requests

import conexiones
from .base import Publisher, caption

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
TOKEN_URL = f"{API}/oauth/token/"
REVOKE_URL = f"{API}/oauth/revoke/"
SCOPES = "user.info.basic,video.publish,video.upload"

PRIVACY_LABELS = {
    "PUBLIC_TO_EVERYONE": "Todo el mundo",
    "MUTUAL_FOLLOW_FRIENDS": "Amigos (seguidores que sigues)",
    "FOLLOWER_OF_CREATOR": "Seguidores",
    "SELF_ONLY": "Solo yo",
}

MB = 1024 * 1024
CHUNK = 10 * MB          # TikTok: trozos de 5 a 64 MB (el último puede llegar a 128 MB)
SINGLE_MAX = 64 * MB     # hasta este tamaño se sube de una vez

FRIENDLY = {
    "unaudited_client_can_only_post_to_private_accounts":
        "Mientras TikTok no apruebe la app, solo se puede publicar si tu cuenta de TikTok está en modo PRIVADO "
        "(TikTok → Perfil → ☰ → Ajustes y privacidad → Privacidad → Cuenta privada) y con «Solo yo».",
    "spam_risk_too_many_posts": "TikTok ha limitado las publicaciones de hoy en esta cuenta. Reintenta mañana.",
    "spam_risk_user_banned_from_posting": "TikTok no permite publicar a esta cuenta ahora mismo.",
    "privacy_level_option_mismatch": "La privacidad elegida ya no está disponible para tu cuenta. Elige otra.",
    "access_token_invalid": "El permiso de TikTok caducó. Ve a Conexiones y vuelve a conectar TikTok.",
    "scope_not_authorized": "Falta un permiso de TikTok. Ve a Conexiones y vuelve a conectar TikTok aceptando todo.",
    "rate_limit_exceeded": "Demasiadas peticiones a TikTok. Espera un minuto y pulsa Reintentar.",
    "reached_active_user_cap": "La app llegó al límite diario de usuarios de TikTok. Reintenta mañana.",
}


class TikTokError(RuntimeError):
    pass


def _check(r):
    try:
        data = r.json()
    except ValueError:
        data = {}
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict) and err.get("code") not in (None, "", "ok"):
        code = err["code"]
        raise TikTokError(FRIENDLY.get(code) or f"TikTok respondió: {err.get('message') or code} ({code})")
    if isinstance(err, str):  # errores del endpoint de tokens: {"error": "...", "error_description": "..."}
        raise TikTokError(f"TikTok respondió: {data.get('error_description') or err}")
    if r.status_code >= 400:
        raise TikTokError(f"TikTok respondió HTTP {r.status_code}: {r.text[:300]}")
    return data


# ---------- Conexión (OAuth) ----------
# conexiones.json -> "tiktok": {client_key, client_secret, open_id, username, display_name, avatar,
#                               refresh_token, access_token, expires}

def load():
    return conexiones.get("tiktok")


def auth_start(client_key, redirect_uri):
    """Devuelve (url de TikTok, state, code_verifier)."""
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)[:96]
    # TikTok (escritorio) pide el SHA-256 del verificador en hexadecimal.
    challenge = hashlib.sha256(verifier.encode()).hexdigest()
    url = AUTH_URL + "?" + urlencode({
        "client_key": client_key, "scope": SCOPES, "response_type": "code",
        "redirect_uri": redirect_uri, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    return url, state, verifier


def _save_tokens(conn, tokens):
    conn["access_token"] = tokens["access_token"]
    conn["expires"] = time.time() + int(tokens.get("expires_in", 86400))
    if tokens.get("refresh_token"):
        conn["refresh_token"] = tokens["refresh_token"]
    if tokens.get("open_id"):
        conn["open_id"] = tokens["open_id"]
    conexiones.put("tiktok", conn)


def auth_finish(client_key, client_secret, redirect_uri, code, verifier):
    """Cambia el código por los permisos, lee el perfil y lo guarda. Devuelve la conexión."""
    tokens = _check(requests.post(TOKEN_URL, data={
        "client_key": client_key, "client_secret": client_secret, "code": code,
        "grant_type": "authorization_code", "redirect_uri": redirect_uri, "code_verifier": verifier,
    }, headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30))
    if not tokens.get("access_token"):
        raise TikTokError("TikTok no devolvió el permiso. Vuelve a conectar.")
    granted = set((tokens.get("scope") or "").replace(" ", "").split(","))
    missing = {"user.info.basic", "video.publish", "video.upload"} - granted
    conn = {"client_key": client_key, "client_secret": client_secret, "scopes": sorted(granted)}
    _save_tokens(conn, tokens)
    user = _check(requests.get(f"{API}/user/info/", params={"fields": "open_id,display_name,avatar_url"},
                               headers={"Authorization": f"Bearer {tokens['access_token']}"}, timeout=30))
    u = (user.get("data") or {}).get("user") or {}
    conn.update(display_name=u.get("display_name") or "", avatar=u.get("avatar_url") or "")
    conexiones.put("tiktok", conn)
    try:
        creator_info(conn)  # aporta el @usuario (para los enlaces al perfil)
    except TikTokError:
        pass
    if missing:
        conn["missing"] = sorted(missing)
    return conn


def disconnect():
    conn = load()
    if conn.get("access_token"):
        try:  # quita también el permiso en TikTok; si falla no importa, se borra aquí igual
            requests.post(REVOKE_URL, data={"client_key": conn["client_key"], "client_secret": conn["client_secret"],
                                            "token": conn["access_token"]}, timeout=15)
        except requests.RequestException:
            pass
    conexiones.remove("tiktok")


def _token(conn):
    if conn.get("access_token") and time.time() < conn.get("expires", 0) - 120:
        return conn["access_token"]
    try:
        tokens = _check(requests.post(TOKEN_URL, data={
            "client_key": conn["client_key"], "client_secret": conn["client_secret"],
            "grant_type": "refresh_token", "refresh_token": conn["refresh_token"],
        }, headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30))
    except TikTokError as e:
        raise TikTokError(f"El permiso de TikTok caducó o se revocó. Ve a Conexiones y vuelve a conectar TikTok. ({e})")
    _save_tokens(conn, tokens)
    return conn["access_token"]


def _post(conn, path, body):
    r = requests.post(f"{API}{path}", json=body, timeout=60, headers={
        "Authorization": f"Bearer {_token(conn)}", "Content-Type": "application/json; charset=UTF-8"})
    return _check(r).get("data") or {}


def creator_info(conn=None):
    """Lo que TikTok permite ahora a esta cuenta: nombre, privacidades, interacciones, duración máxima."""
    conn = conn or load()
    if not conn.get("refresh_token"):
        raise TikTokError("TikTok no está conectado.")
    data = _post(conn, "/post/publish/creator_info/query/", {})
    if data.get("creator_username") and data["creator_username"] != conn.get("username"):
        conn["username"] = data["creator_username"]
        conexiones.put("tiktok", conn)
    return data


# ---------- Publicar ----------

def _source(size):
    if size <= SINGLE_MAX:
        return {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}
    count = size // CHUNK  # el resto va en el último trozo
    return {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": CHUNK, "total_chunk_count": count}


def _upload(upload_url, path, src):
    size, chunk, count = src["video_size"], src["chunk_size"], src["total_chunk_count"]
    ctype = "video/quicktime" if path.lower().endswith(".mov") else "video/mp4"
    with open(path, "rb") as f:
        for i in range(count):
            start = i * chunk
            end = size - 1 if i == count - 1 else start + chunk - 1
            f.seek(start)
            data = f.read(end - start + 1)
            for attempt in range(3):
                try:
                    r = requests.put(upload_url, data=data, timeout=600, headers={
                        "Content-Type": ctype, "Content-Length": str(len(data)),
                        "Content-Range": f"bytes {start}-{end}/{size}"})
                    if r.status_code in (200, 201, 206):
                        break
                    raise TikTokError(f"TikTok rechazó la subida del vídeo (HTTP {r.status_code}): {r.text[:200]}")
                except requests.RequestException:
                    if attempt == 2:
                        raise
                    time.sleep(3)


def _wait(conn, publish_id, draft):
    """Espera a que TikTok termine. Devuelve (estado, id_del_post o None)."""
    deadline = time.time() + 15 * 60
    status = "PROCESSING_UPLOAD"
    while time.time() < deadline:
        time.sleep(5)
        data = _post(conn, "/post/publish/status/fetch/", {"publish_id": publish_id})
        status = data.get("status") or status
        if status == "FAILED":
            reason = data.get("fail_reason") or "desconocido"
            raise TikTokError(FRIENDLY.get(reason) or f"TikTok no pudo procesar el vídeo ({reason}).")
        if draft and status == "SEND_TO_USER_INBOX":
            return status, None
        if status == "PUBLISH_COMPLETE":
            ids = data.get("publicaly_available_post_id") or data.get("publicly_available_post_id") or []
            return status, (str(ids[0]) if ids else None)
    return status, None


def options_of(post):
    raw = post.get("opciones") or "{}"
    try:
        return (json.loads(raw) if isinstance(raw, str) else raw).get("tiktok") or {}
    except ValueError:
        return {}


class TikTok(Publisher):
    key, name, caption_limit = "tiktok", "TikTok", 2200

    def is_connected(self):
        return bool(load().get("refresh_token"))

    def publish(self, post):
        conn = load()
        if not conn.get("refresh_token"):
            raise TikTokError("TikTok ya no está conectado. Conéctalo de nuevo en Conexiones.")
        opts = options_of(post)
        mode = opts.get("modo") or "directo"
        notes = post.setdefault("notes", [])
        path = post["video_path"]
        src = _source(os.path.getsize(path))
        profile = f"https://www.tiktok.com/@{conn['username']}" if conn.get("username") else "https://www.tiktok.com/"

        if mode == "borrador":
            data = _post(conn, "/post/publish/inbox/video/init/", {"source_info": src})
            _upload(data["upload_url"], path, src)
            _wait(conn, data["publish_id"], draft=True)
            notes.append("Enviado como borrador: abre la app de TikTok (notificaciones/bandeja) para publicarlo")
            return profile

        # Publicación directa: se vuelve a consultar qué permite TikTok justo antes de publicar.
        info = creator_info(conn)
        privacy = opts.get("privacidad")
        if not privacy:
            raise TikTokError("Falta elegir quién puede ver el vídeo en TikTok. Bórralo y vuelve a crearlo eligiendo la privacidad.")
        if privacy not in (info.get("privacy_level_options") or []):
            raise TikTokError(f"Tu cuenta de TikTok ya no permite «{PRIVACY_LABELS.get(privacy, privacy)}». "
                              "Bórralo y vuelve a crearlo con otra privacidad.")
        max_sec = info.get("max_video_post_duration_sec")
        dur = opts.get("duracion")
        if max_sec and dur and float(dur) > float(max_sec) + 0.5:
            raise TikTokError(f"El vídeo dura {round(float(dur))} s y tu cuenta de TikTok admite como máximo {max_sec} s.")

        post_info = {
            "title": caption(post)[:2200],
            "privacy_level": privacy,
            "disable_comment": bool(info.get("comment_disabled")) or not opts.get("comentarios"),
            "disable_duet": bool(info.get("duet_disabled")) or not opts.get("duo"),
            "disable_stitch": bool(info.get("stitch_disabled")) or not opts.get("pegar"),
            "brand_organic_toggle": bool(opts.get("tu_marca")),
            "brand_content_toggle": bool(opts.get("contenido_marca")),
        }
        data = _post(conn, "/post/publish/video/init/", {"post_info": post_info, "source_info": src})
        _upload(data["upload_url"], path, src)
        status, post_id = _wait(conn, data["publish_id"], draft=False)
        if status != "PUBLISH_COMPLETE":
            notes.append("TikTok sigue procesando el vídeo; aparecerá en tu perfil en unos minutos")
        if privacy == "SELF_ONLY":
            notes.append("Publicado con privacidad «Solo yo»")
        if post_id and conn.get("username"):
            return f"https://www.tiktok.com/@{conn['username']}/video/{post_id}"
        return profile
