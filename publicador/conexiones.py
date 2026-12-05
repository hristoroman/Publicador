"""Permisos de acceso a tus redes, guardados solo en tu laptop (data/conexiones.json).

No compartas ese archivo: quien lo tenga puede publicar en tus cuentas.
"""
import json
import threading

from db import DATA_DIR

PATH = DATA_DIR / "conexiones.json"
_lock = threading.Lock()


def _load():
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PATH)


def get(key):
    with _lock:
        return dict(_load().get(key, {}))


def put(key, value):
    with _lock:
        data = _load()
        data[key] = value
        _save(data)


def remove(key):
    with _lock:
        data = _load()
        data.pop(key, None)
        _save(data)
