"""Registro de redes sociales disponibles.

Fase 1: todas funcionan en modo simulación.
Fase 2: Facebook, Instagram y Threads (app de Meta).
Fase 3: YouTube.  Fase 4: TikTok.
"""
from .base import Publisher
from .meta import Facebook, Instagram
from .tiktok import TikTok
from .youtube import YouTube


class Threads(Publisher):
    key, name, caption_limit = "threads", "Threads", 500


PUBLISHERS = {p.key: p for p in (YouTube(), Facebook(), Instagram(), Threads(), TikTok())}
