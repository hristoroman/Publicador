"""Vídeos desde Google Drive para escritorio (la unidad de Drive en la laptop, p. ej. G:).

El Publicador lee los archivos directamente en la laptop, así que desde el celular no hay que
descargar ni subir nada. Solo se puede navegar dentro de la unidad de Drive y solo se listan
carpetas, vídeos e imágenes (miniaturas).
"""
import os
import string
from pathlib import Path

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}
IMAGE_EXT = {".jpg", ".jpeg", ".png"}  # miniaturas de YouTube
MY_DRIVE_NAMES = ("Mi unidad", "My Drive")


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
    """Ruta relativa ('Mi unidad/ASMR/lote') -> ruta real, sin salir de la unidad de Drive."""
    base = root()
    if base is None:
        raise ValueError("No encuentro Google Drive para escritorio en esta laptop.")
    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    if ".." in parts:
        raise ValueError("Ruta no válida.")
    path = base.joinpath(*parts)
    try:
        path.resolve().relative_to(base.resolve())
    except ValueError:
        raise ValueError("Ruta no válida.")
    return path


def listing(rel):
    path = resolve(rel)
    if not path.is_dir():
        raise ValueError("Esa carpeta no existe.")
    folders, videos, images = [], [], []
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
