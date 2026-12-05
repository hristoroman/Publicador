"""Redes de Meta. Por ahora: Reels en tu Página de Facebook.

Flujo oficial de la Graph API para Reels de Página:
  1. start  -> Meta reserva un video_id
  2. subida -> el archivo se envía directo desde tu laptop (rupload.facebook.com)
  3. finish -> se publica con la descripción
  4. se espera a que Meta termine de procesarlo
"""
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import requests

import conexiones
from .base import Publisher, caption

GRAPH_VERSION = "v23.0"
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
RUPLOAD = f"https://rupload.facebook.com/video-upload/{GRAPH_VERSION}"


class MetaError(RuntimeError):
    pass


def _check(r):
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or (isinstance(data, dict) and "error" in data):
        err = data.get("error", {}) if isinstance(data, dict) else {}
        raise MetaError(err.get("error_user_msg") or err.get("message") or f"HTTP {r.status_code}: {r.text[:300]}")
    return data


def to_instagram_format(path):
    """Convierte el vídeo al perfil que recomienda Instagram para Reels
    (H.264 + AAC, 30 fps, máx. 1080 px de ancho, inicio rápido). Devuelve la ruta
    del archivo temporal, o None si ffmpeg no está instalado o la conversión falla."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    fd, out = tempfile.mkstemp(suffix=".mp4", prefix="ig_")
    os.close(fd)
    cmd = [
        ffmpeg, "-y", "-v", "error", "-i", path,
        "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-vf", "scale='min(1080,iw)':-2", "-r", "30",
        "-crf", "20", "-maxrate", "20M", "-bufsize", "40M", "-preset", "medium",
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", out,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=1800)
        return out
    except (subprocess.SubprocessError, OSError):
        Path(out).unlink(missing_ok=True)
        return None


def graph(method, path, **params):
    if method == "GET":
        r = requests.get(f"{GRAPH}/{path}", params=params, timeout=60)
    else:
        r = requests.post(f"{GRAPH}/{path}", data=params, timeout=60)
    return _check(r)


def fb_list_pages(app_id, app_secret, user_token):
    """Cambia el token corto (1 h) por uno largo y devuelve tus Páginas con su token.

    Un token de Página obtenido desde un token de usuario largo no caduca.
    """
    long_lived = graph(
        "GET", "oauth/access_token",
        grant_type="fb_exchange_token", client_id=app_id,
        client_secret=app_secret, fb_exchange_token=user_token,
    )["access_token"]
    pages = graph(
        "GET", "me/accounts", limit=100, access_token=long_lived,
        fields="id,name,access_token,instagram_business_account{id,username}",
    )
    return pages.get("data", [])


class Facebook(Publisher):
    key, name, caption_limit = "facebook", "Facebook", None
    native_schedule = True

    def is_connected(self):
        return bool(conexiones.get("facebook").get("page_token"))

    def publish(self, post):
        conn = conexiones.get("facebook")
        page_id, token = conn["page_id"], conn["page_token"]
        path = post["video_path"]

        start = graph("POST", f"{page_id}/video_reels", upload_phase="start", access_token=token)
        video_id = start["video_id"]

        with open(path, "rb") as f:
            r = requests.post(
                f"{RUPLOAD}/{video_id}",
                headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(os.path.getsize(path))},
                data=f, timeout=1800,
            )
        if not _check(r).get("success"):
            raise MetaError(f"Meta no aceptó el archivo: {r.text[:300]}")

        finish = {"upload_phase": "finish", "video_id": video_id,
                  "description": caption(post) or post["title"], "access_token": token}
        schedule_at = post.get("schedule_at")
        if schedule_at:
            # Facebook lo guarda y lo publica a esa hora aunque tu laptop esté apagada.
            finish.update(video_state="SCHEDULED", scheduled_publish_time=int(schedule_at.timestamp()))
        else:
            finish.update(video_state="PUBLISHED")
        graph("POST", f"{page_id}/video_reels", **finish)

        self._wait(video_id, token, until="processing_phase" if schedule_at else "publishing_phase")
        return f"https://www.facebook.com/reel/{video_id}"

    def _wait(self, video_id, token, until, timeout=900):
        """Espera a que Meta complete la fase `until` (procesado o publicado)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            status = graph("GET", video_id, fields="status", access_token=token).get("status", {})
            for phase in ("uploading_phase", "processing_phase", "publishing_phase"):
                info = status.get(phase) or {}
                if info.get("status") == "error":
                    errors = info.get("errors") or []
                    detail = "; ".join(e.get("message", "") for e in errors) or "sin detalle"
                    raise MetaError(f"Meta rechazó el vídeo ({phase}): {detail}")
            if (status.get(until) or {}).get("status") == "complete":
                return
            time.sleep(10)
        # Sigue procesándose en Meta; normalmente aparece publicado al poco rato.


class Instagram(Publisher):
    """Reels en tu Instagram profesional, vinculado a tu Página de Facebook.

    Subida "resumable": el archivo va directo desde tu laptop, sin URL pública.
      1. crear contenedor  2. subir archivo  3. esperar a que Instagram lo procese  4. publicar
    Instagram no permite programar por API: lo publica la laptop a la hora indicada.
    """
    key, name, caption_limit = "instagram", "Instagram", 2200

    def is_connected(self):
        return bool(conexiones.get("instagram").get("ig_id"))

    def _new_container(self, ig_id, token, post):
        return graph(
            "POST", f"{ig_id}/media",
            media_type="REELS", upload_type="resumable", share_to_feed="true",
            caption=caption(post), access_token=token,
        )["id"]

    def _upload(self, container, path, token, attempts=3):
        """Sube el archivo al contenedor. Meta a veces responde ProcessingFailedError
        al primer intento y acepta el mismo envío al repetirlo, así que se reintenta."""
        last = None
        for i in range(attempts):
            with open(path, "rb") as f:
                r = requests.post(
                    f"https://rupload.facebook.com/ig-api-upload/{GRAPH_VERSION}/{container}",
                    headers={"Authorization": f"OAuth {token}", "offset": "0",
                             "file_size": str(os.path.getsize(path)),
                             "Content-Type": "application/octet-stream"},
                    data=f, timeout=1800,
                )
            try:
                _check(r)
                return i + 1  # número de intentos que hicieron falta
            except MetaError as e:
                last = e
                time.sleep(3 * (i + 1))
        raise last

    def publish(self, post):
        conn = conexiones.get("instagram")
        ig_id, token = conn["ig_id"], conn["token"]
        path = post["video_path"]

        notes = post.setdefault("notes", [])
        container = self._new_container(ig_id, token, post)
        try:
            tries = self._upload(container, path, token)
            if tries > 1:
                notes.append(f"Subido al {tries}.º intento")
        except MetaError as first_error:
            # Plan B: convertir el vídeo al formato que recomienda Instagram y empezar de cero.
            notes.append("El original falló 3 veces")
            converted = to_instagram_format(path)
            if not converted:
                raise MetaError(f"Instagram rechazó la subida y no se pudo convertir el vídeo: {first_error}")
            notes.append("Convertido a formato Instagram")
            try:
                container = self._new_container(ig_id, token, post)
                tries = self._upload(container, converted, token)
                notes.append(f"Subido al {tries}.º intento" if tries > 1 else "Subido a la primera")
            except MetaError as e:
                raise MetaError(f"Instagram rechazó el vídeo incluso convertido: {e}")
            finally:
                Path(converted).unlink(missing_ok=True)

        deadline = time.time() + 900
        while True:
            info = graph("GET", container, fields="status_code,status", access_token=token)
            code = info.get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise MetaError(f"Instagram no pudo procesar el vídeo: {info.get('status') or code}")
            if time.time() > deadline:
                raise MetaError("Instagram tardó demasiado en procesar el vídeo. Pulsa Reintentar.")
            time.sleep(10)

        media_id = graph("POST", f"{ig_id}/media_publish", creation_id=container, access_token=token)["id"]
        try:
            return graph("GET", media_id, fields="permalink", access_token=token)["permalink"]
        except Exception:
            return f"https://www.instagram.com/{conn.get('username', '')}/"
