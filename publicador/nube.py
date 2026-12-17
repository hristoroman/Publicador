"""Conexión con la nube: el Worker de Cloudflare de la carpeta nube/ del repositorio.

Instagram (y TikTok, cuando TikTok apruebe la app) no permiten programar por API. Con la nube
configurada, al programar se le entrega el vídeo y los datos, y la nube publica a su hora
aunque la laptop esté apagada. YouTube y Facebook no la necesitan: programan en sus servidores.

Configuración en data/nube.json (nunca se sube a GitHub):
  {"url": "https://publicador.tudominio.com", "clave": "...", "redes": ["instagram"], "instancia": "a1b2c3"}
"""
import json
import secrets
import threading

import requests

from db import DATA_DIR

PATH = DATA_DIR / "nube.json"
REDES_POSIBLES = ("instagram",)  # TikTok se añadirá cuando TikTok apruebe la app
PARTE = 50 * 1024 * 1024         # tamaño de cada trozo al subir (Cloudflare limita cada petición)
_lock = threading.Lock()


class NubeError(RuntimeError):
    def __init__(self, mensaje, status=None):
        super().__init__(mensaje)
        self.status = status


def config():
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def guardar(cambios):
    with _lock:
        c = config()
        c.update(cambios)
        c.setdefault("instancia", secrets.token_hex(3))  # distingue esta laptop en la nube
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(PATH)
        return c


def configurada():
    c = config()
    return bool(c.get("url") and c.get("clave"))


def activa(red):
    return configurada() and red in (config().get("redes") or [])


def _pedir(metodo, ruta, timeout=60, headers=None, **kw):
    c = config()
    if not (c.get("url") and c.get("clave")):
        raise NubeError("La nube no está configurada (Conexiones → Nube).")
    try:
        r = requests.request(metodo, c["url"].rstrip("/") + ruta, timeout=timeout,
                             headers={"Authorization": f"Bearer {c['clave']}", **(headers or {})}, **kw)
    except requests.RequestException as e:
        raise NubeError(f"No se pudo hablar con la nube (¿hay internet?): {e}")
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400:
        detalle = data.get("error") if isinstance(data, dict) else None
        if r.status_code == 401:
            detalle = "La clave de la nube no es correcta."
        raise NubeError(detalle or f"La nube respondió HTTP {r.status_code}", r.status_code)
    return data


def salud():
    return _pedir("GET", "/api/salud", timeout=20)


def subir_video(path):
    """Sube el vídeo por trozos y devuelve su clave en la nube."""
    ini = _pedir("POST", "/api/subida")
    clave, upload_id = ini["clave"], ini["uploadId"]
    partes = []
    try:
        with open(path, "rb") as f:
            n = 0
            while True:
                trozo = f.read(PARTE)
                if not trozo and n:
                    break
                n += 1
                partes.append(_pedir("PUT", "/api/subida/parte", timeout=900, data=trozo,
                                     params={"clave": clave, "uploadId": upload_id, "n": n},
                                     headers={"Content-Type": "application/octet-stream"}))
                if len(trozo) < PARTE:
                    break
        _pedir("POST", "/api/subida/completar", json={"clave": clave, "uploadId": upload_id, "partes": partes})
    except Exception:
        try:
            _pedir("POST", "/api/subida/abortar", json={"clave": clave, "uploadId": upload_id})
        except NubeError:
            pass
        raise
    return clave


def id_trabajo(target_id):
    instancia = config().get("instancia") or guardar({})["instancia"]
    return f"{instancia}-{target_id}"


def programar(target_id, red, texto, hora_local, video_path, opciones=None):
    """hora_local: datetime sin zona (hora de la laptop)."""
    clave = subir_video(video_path)
    return _pedir("POST", "/api/trabajos", json={
        "id": id_trabajo(target_id), "red": red, "texto": texto, "opciones": opciones or {},
        "hora": int(hora_local.timestamp() * 1000), "video": clave,
    })


def estados(target_ids):
    """{target_id: trabajo de la nube} de los que la nube conoce."""
    por_id = {id_trabajo(t): t for t in target_ids}
    ids = list(por_id)
    out = {}
    for i in range(0, len(ids), 100):
        for t in _pedir("GET", "/api/trabajos", params={"ids": ",".join(ids[i:i + 100])}):
            out[por_id[t["id"]]] = t
    return out


def cancelar(target_id):
    try:
        return _pedir("DELETE", f"/api/trabajos/{id_trabajo(target_id)}")
    except NubeError as e:
        if e.status == 404:  # la nube ya no la tiene: nada que cancelar
            return None
        raise


def enviar_token(red, datos):
    _pedir("PUT", f"/api/tokens/{red}", json=datos)


def borrar_token(red):
    _pedir("DELETE", f"/api/tokens/{red}")
