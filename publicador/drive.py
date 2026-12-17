"""Vídeos desde Google Drive para escritorio (la unidad de Drive en la laptop, p. ej. G:)
y desde carpetas locales de la laptop que tú elijas.

El Publicador lee los archivos directamente en la laptop, así que desde el celular no hay que
descargar ni subir nada. Solo se puede navegar dentro de la unidad de Drive y de esas carpetas
locales, y solo se listan carpetas, vídeos e imágenes (miniaturas).

Carpetas locales: data/carpetas.json, p. ej. {"Videos PC": "C:\\\\Users\\\\yo\\\\Videos"}.
Aparecen en la raíz del explorador junto a las carpetas de Drive.
"""
import json
import os
import string
from pathlib import Path

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}
IMAGE_EXT = {".jpg", ".jpeg", ".png"}  # miniaturas de YouTube
MY_DRIVE_NAMES = ("Mi unidad", "My Drive")
DATA_DIR = Path(os.environ.get("PUBLICADOR_DATA") or Path(__file__).parent / "data")


def local_folders():
    """{nombre visible: Path} de data/carpetas.json (solo las que existen)."""
    try:
        conf = json.loads((DATA_DIR / "carpetas.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if not isinstance(conf, dict):
        return {}
    return {str(k): Path(v) for k, v in conf.items() if isinstance(v, str) and Path(v).is_dir()}


def available():
    return root() is not None or bool(local_folders())


def root():
    """Raíz de Google Drive en la laptop, o None si no está instalado."""
    env = os.environ.get("PUBLICADOR_DRIVE")
    if env:
        return Path(env) if Path(env).is_dir() else None
    for letter in string.ascii_uppercase[2:]:
        base = Path(f"{letter}:\\")
        try:
            if any((base / n).is_dir() for n in MY_DRIVE_NAMES):
                return base
        except OSError:
            continue
    return None


def resolve(rel):
    """Ruta relativa ('Mi unidad/ASMR/lote' o '<carpeta local>/lote') -> ruta real, sin salir de su raíz."""
    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    if ".." in parts:
        raise ValueError("Ruta no válida.")
    locales = local_folders()
    if parts and parts[0] in locales:
        base, parts = locales[parts[0]], parts[1:]
    else:
        base = root()
        if base is None:
            raise ValueError("No encuentro Google Drive para escritorio en esta laptop.")
    path = base.joinpath(*parts)
    try:
        path.resolve().relative_to(base.resolve())
    except ValueError:
        raise ValueError("Ruta no válida.")
    return path


def listing(rel):
    at_root = not [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    folders, videos, images = [], [], []
    if at_root:
        folders.extend(local_folders())  # carpetas locales primero, luego las de Drive
        if root() is None:
            return {"path": "", "folders": folders, "videos": [], "images": []}
    path = resolve(rel)
    if not path.is_dir():
        raise ValueError("Esa carpeta no existe.")
    for entry in sorted(path.iterdir(), key=lambda p: p.name.lower()):
        if entry.name.startswith((".", "$")) or entry.name == "desktop.ini":
            continue
        try:
            if entry.is_dir():
                folders.append(entry.name)
            elif entry.suffix.lower() in VIDEO_EXT:
                videos.append({"name": entry.name, "size": entry.stat().st_size})
            elif entry.suffix.lower() in IMAGE_EXT:
                images.append({"name": entry.name, "size": entry.stat().st_size})
        except OSError:
            continue
    rel_clean = "/".join(p for p in str(rel or "").replace("\\", "/").split("/") if p)
    return {"path": rel_clean, "folders": folders, "videos": videos, "images": images}


def video_file(rel):
    path = resolve(rel)
    if not path.is_file() or path.suffix.lower() not in VIDEO_EXT:
        raise ValueError(f"No encuentro el vídeo «{Path(rel).name}» en Drive.")
    return path


def image_file(rel):
    path = resolve(rel)
    if not path.is_file() or path.suffix.lower() not in IMAGE_EXT:
        raise ValueError(f"No encuentro la miniatura «{Path(rel).name}» en Drive.")
    return path
