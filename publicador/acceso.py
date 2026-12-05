"""Acceso desde otros dispositivos de tu red (p. ej. el celular).

- Desde la propia laptop se entra siempre sin PIN.
- Desde otro dispositivo se pide un PIN, que solo se puede crear o cambiar desde la laptop.
- Si no hay PIN configurado, el acceso desde otros dispositivos está bloqueado.
Los ajustes se guardan en data/ajustes.json (el PIN, cifrado).
"""
import json
import secrets
import socket
import threading
import time

from werkzeug.security import check_password_hash, generate_password_hash

from db import DATA_DIR

PATH = DATA_DIR / "ajustes.json"
LOCAL_ADDRS = {"127.0.0.1", "::1"}
_lock = threading.Lock()
_failures = {}  # ip -> [intentos fallidos, bloqueado hasta]


def _load():
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(PATH)


def secret_key():
    """Clave para firmar la sesión del navegador. Cambiarla cierra la sesión en todos los dispositivos."""
    with _lock:
        data = _load()
        if not data.get("secret_key"):
            data["secret_key"] = secrets.token_hex(32)
            _save(data)
        return data["secret_key"]


def pin_set():
    return bool(_load().get("pin_hash"))


def set_pin(pin):
    with _lock:
        data = _load()
        data["pin_hash"] = generate_password_hash(pin)
        data["secret_key"] = secrets.token_hex(32)  # cierra las sesiones abiertas con el PIN anterior
        _save(data)


def remove_pin():
    with _lock:
        data = _load()
        data.pop("pin_hash", None)
        data["secret_key"] = secrets.token_hex(32)
        _save(data)


def check_pin(ip, pin):
    """Devuelve (ok, mensaje). Tras 5 fallos seguidos, esa IP espera 5 minutos."""
    now = time.time()
    fails, until = _failures.get(ip, [0, 0])
    if until > now:
        return False, f"Demasiados intentos. Espera {int((until - now) // 60) + 1} min."
    h = _load().get("pin_hash")
    if h and check_password_hash(h, pin or ""):
        _failures.pop(ip, None)
        return True, ""
    fails += 1
    _failures[ip] = [0, now + 300] if fails >= 5 else [fails, 0]
    return False, "PIN incorrecto." if fails < 5 else "Demasiados intentos. Espera 5 min."


def lan_addresses():
    """Direcciones de esta laptop en la red local (para abrir desde el celular)."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:  # la interfaz con la que se sale a la red (no envía nada)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    private = [ip for ip in ips if ip.startswith(("192.168.", "10.")) or
               (ip.startswith("172.") and 16 <= int(ip.split(".")[1]) <= 31)]
    return sorted(private)
