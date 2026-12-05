"""Clase base de cada red social.

Cada red implementa `is_connected()` y `publish(post)`. Mientras una red no esté
conectada, la app usa el modo simulación: no toca tu cuenta, solo finge la subida.
"""
import random
import time


class Publisher:
    key = ""             # identificador interno: 'youtube', 'instagram'...
    name = ""            # nombre visible
    caption_limit = None  # máximo de caracteres del texto (None = sin límite práctico)
    native_schedule = False  # True si la red puede guardar la publicación programada en sus servidores

    def is_connected(self) -> bool:
        return False

    def accounts(self) -> list:
        """Redes con varias cuentas conectadas (p. ej. varios canales de YouTube):
        lista de {'id', 'title'}. Las demás devuelven []."""
        return []

    def publish(self, post: dict) -> str:
        """Publica de verdad y devuelve la URL del vídeo publicado.

        Si post['schedule_at'] (datetime) viene relleno, la red debe dejarlo programado
        para esa hora en lugar de publicarlo ya (solo redes con native_schedule).
        """
        raise NotImplementedError

    def simulate(self, post: dict) -> str:
        time.sleep(random.uniform(1.5, 3.5))
        return f"https://example.com/simulado/{self.key}/{post['id']}"

    def run(self, post: dict):
        """Devuelve (url, simulado)."""
        if self.is_connected():
            return self.publish(post), False
        return self.simulate(post), True


def caption(post: dict) -> str:
    """Texto que acompaña al vídeo: descripción + hashtags."""
    parts = [post.get("description", "").strip(), post.get("hashtags", "").strip()]
    return "\n\n".join(p for p in parts if p)
