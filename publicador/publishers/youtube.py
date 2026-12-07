"""YouTube (YouTube Data API v3).

Conexión: OAuth de Google con un cliente de tipo "App de escritorio". Google redirige
de vuelta a esta app en tu laptop (http://127.0.0.1:<puerto>/oauth/youtube) y se guarda
un permiso de larga duración (refresh token).

Importante: mientras Google no audite tu proyecto, YouTube deja los vídeos subidos por
API como PRIVADOS. La app lo detecta y te lo avisa en el historial.
"""
import base64
import hashlib
import os
import secrets
import time
from datetime import timezone
from urllib.parse import urlencode

import requests

import conexiones
from .base import Publisher, caption

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMBS = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"


class YouTubeError(RuntimeError):
    pass


def _check(r):
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400:
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            msg = err.get("message") or str(err)
            reasons = [e.get("reason") for e in err.get("errors", []) if e.get("reason")]
            if "quotaExceeded" in reasons or "uploadLimitExceeded" in reasons:
                msg = ("Se alcanzó el límite diario de subidas de YouTube (cupo de la API o límite del canal). "
                       "Pulsa Reintentar mañana; el cupo de la API se renueva a medianoche, hora del Pacífico.")
        else:
            msg = data.get("error_description") or err or r.text[:300]
        raise YouTubeError(f"YouTube respondió: {msg}")
    return data


# ---------- Conexión (OAuth) ----------

def auth_start(client_id, redirect_uri):
    """Devuelve (url de Google, state, code_verifier)."""
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    url = AUTH_URL + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
        # select_account: Google deja elegir (o añadir) otra cuenta de Gmail cada vez.
        "scope": SCOPES, "access_type": "offline", "prompt": "consent select_account", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    return url, state, verifier


def auth_finish(client_id, client_secret, redirect_uri, code, verifier):
    """Cambia el código por los permisos y devuelve el canal: {channel_id, channel_title, refresh_token}."""
    tokens = _check(requests.post(TOKEN_URL, data={
        "code": code, "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect_uri, "grant_type": "authorization_code", "code_verifier": verifier,
    }, timeout=30))
    if not tokens.get("refresh_token"):
        raise YouTubeError("Google no devolvió un permiso de larga duración. Vuelve a conectar.")
    channels = _check(requests.get(f"{API}/channels", params={"part": "snippet", "mine": "true"},
                                   headers={"Authorization": f"Bearer {tokens['access_token']}"}, timeout=30))
    items = channels.get("items") or []
    if not items:
        raise YouTubeError("Esa cuenta de Google no tiene canal de YouTube.")
    return {
        "refresh_token": tokens["refresh_token"],
        "channel_id": items[0]["id"], "channel_title": items[0]["snippet"]["title"],
    }


# ---------- Varios canales ----------
# conexiones.json -> "youtube": {client_id, client_secret, accounts: [{channel_id, channel_title, refresh_token}]}

def load():
    conn = conexiones.get("youtube")
    if conn.get("refresh_token"):  # formato antiguo (un solo canal): se convierte
        conn = {"client_id": conn["client_id"], "client_secret": conn["client_secret"],
                "accounts": [{k: conn[k] for k in ("channel_id", "channel_title", "refresh_token")}]}
        conexiones.put("youtube", conn)
    conn.setdefault("accounts", [])
    return conn


def add_account(client_id, client_secret, account):
    conn = load()
    conn.update(client_id=client_id, client_secret=client_secret)
    conn["accounts"] = [a for a in conn["accounts"] if a["channel_id"] != account["channel_id"]] + [account]
    conexiones.put("youtube", conn)


def remove_account(channel_id):
    conn = load()
    conn["accounts"] = [a for a in conn["accounts"] if a["channel_id"] != channel_id]
    conexiones.put("youtube", conn)
    _access.pop(channel_id, None)


_access = {}  # channel_id -> {"token", "expires"}


def _access_token(conn, account):
    cached = _access.get(account["channel_id"])
    if cached and time.time() < cached["expires"] - 60:
        return cached["token"]
    try:
        data = _check(requests.post(TOKEN_URL, data={
            "client_id": conn["client_id"], "client_secret": conn["client_secret"],
            "refresh_token": account["refresh_token"], "grant_type": "refresh_token",
        }, timeout=30))
    except YouTubeError as e:
        if "invalid_grant" in str(e) or "expired" in str(e).lower() or "revoked" in str(e).lower():
            raise YouTubeError(f"El permiso de Google del canal «{account['channel_title']}» caducó o se revocó. "
                               "Ve a Conexiones y vuelve a conectarlo. "
                               "(Si tu proyecto de Google está en modo «Prueba», caduca cada 7 días: pásalo a «En producción».)")
        raise
    _access[account["channel_id"]] = {"token": data["access_token"],
                                      "expires": time.time() + data.get("expires_in", 3600)}
    return data["access_token"]


# ---------- Publicar ----------

def _clean(text, limit):
    # YouTube rechaza los signos < y > en título y descripción.
    return text.replace("<", "‹").replace(">", "›")[:limit]


class YouTube(Publisher):
    key, name, caption_limit = "youtube", "YouTube", 5000
    native_schedule = True  # YouTube publica solo a la hora indicada (publishAt)

    def is_connected(self):
        return bool(load()["accounts"])

    def accounts(self):
        return [{"id": a["channel_id"], "title": a["channel_title"]} for a in load()["accounts"]]

    def publish(self, post):
        conn = load()
        wanted = post.get("account")
        account = next((a for a in conn["accounts"] if a["channel_id"] == wanted), None) if wanted \
            else (conn["accounts"] or [None])[0]
        if not account:
            raise YouTubeError("Ese canal ya no está conectado. Conéctalo de nuevo en Conexiones.")
        token = _access_token(conn, account)
        path = post["video_path"]
        notes = post.setdefault("notes", [])

        schedule_at = post.get("schedule_at")
        status = {"selfDeclaredMadeForKids": False}
        if schedule_at:
            status["privacyStatus"] = "private"  # YouTube exige privado + publishAt para programar
            status["publishAt"] = schedule_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        else:
            status["privacyStatus"] = "public"

        body = {
            "snippet": {
                "title": _clean(post["title"], 100),
                "description": _clean(caption(post), 5000),
                "categoryId": "22",
            },
            "status": status,
        }

        # Subida "resumable": 1) se abre la sesión  2) se envía el archivo
        r = requests.post(
            UPLOAD, params={"uploadType": "resumable", "part": "snippet,status"}, json=body,
            headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Type": "video/*",
                     "X-Upload-Content-Length": str(os.path.getsize(path))},
            timeout=60,
        )
        _check(r)
        session = r.headers.get("Location")
        if not session:
            raise YouTubeError("YouTube no abrió la sesión de subida.")
        with open(path, "rb") as f:
            r = requests.put(session, data=f, headers={"Content-Type": "video/*"}, timeout=3600)
        video = _check(r)

        video_id = video["id"]
        got = (video.get("status") or {}).get("privacyStatus")
        if got == "private" and not schedule_at:
            notes.append("YouTube lo dejó PRIVADO (proyecto de Google sin auditar): hazlo público en YouTube Studio")
        elif schedule_at and not (video.get("status") or {}).get("publishAt"):
            notes.append("YouTube no aceptó la programación: quedó privado, prográmalo en YouTube Studio")
        if post.get("thumb_path"):
            # Si falla la miniatura, el vídeo ya está subido: se avisa en vez de dar error
            # (un error haría que «Reintentar» subiera el vídeo dos veces).
            try:
                _set_thumbnail(token, video_id, post["thumb_path"])
                notes.append("Miniatura puesta ✓")
            except Exception as e:
                notes.append(f"El vídeo se subió, pero la miniatura no: {e} Ponla a mano en YouTube Studio")
        return f"https://youtu.be/{video_id}"


def _set_thumbnail(token, video_id, path):
    mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    with open(path, "rb") as f:
        r = requests.post(THUMBS, params={"videoId": video_id, "uploadType": "media"}, data=f,
                          headers={"Authorization": f"Bearer {token}", "Content-Type": mime}, timeout=120)
    if r.status_code == 403:
        raise YouTubeError("YouTube no permite miniaturas personalizadas en este canal todavía "
                           "(verifica el canal con tu teléfono en youtube.com/verify).")
    _check(r)
