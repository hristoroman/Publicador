"""Base de datos local (SQLite): publicaciones y su estado en cada red."""
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import os

# PUBLICADOR_DATA permite usar otra carpeta de datos (p. ej. para pruebas sin tocar tus cuentas).
DATA_DIR = Path(os.environ.get("PUBLICADOR_DATA") or Path(__file__).parent / "data")
DB_PATH = DATA_DIR / "publicador.db"
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    id            INTEGER PRIMARY KEY,
    title         TEXT NOT NULL,
    description   TEXT NOT NULL DEFAULT '',
    hashtags      TEXT NOT NULL DEFAULT '',
    video_file    TEXT NOT NULL,
    original_name TEXT NOT NULL,
    scheduled_at  TEXT,              -- 'YYYY-MM-DDTHH:MM' hora local, NULL = ahora
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS targets (
    id         INTEGER PRIMARY KEY,
    post_id    INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    platform   TEXT NOT NULL,
    status     TEXT NOT NULL,        -- pendiente | publicando | programado (en la red) | en_nube | publicado | error
    url        TEXT,
    error      TEXT,
    simulated  INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
"""


def _now():
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def tx():
    with _lock:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with tx() as c:
        c.executescript(SCHEMA)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(targets)")}
        if "notes" not in cols:  # bases de datos creadas antes de existir las notas
            c.execute("ALTER TABLE targets ADD COLUMN notes TEXT")
        if "account" not in cols:  # canal/cuenta concreta (p. ej. varios canales de YouTube)
            c.execute("ALTER TABLE targets ADD COLUMN account TEXT")
        pcols = {r["name"] for r in c.execute("PRAGMA table_info(posts)")}
        if "opciones" not in pcols:  # ajustes por red (p. ej. privacidad de TikTok), en JSON
            c.execute("ALTER TABLE posts ADD COLUMN opciones TEXT")
        if "thumb_file" not in pcols:  # miniatura para YouTube (imagen guardada junto a los vídeos)
            c.execute("ALTER TABLE posts ADD COLUMN thumb_file TEXT")
        # Si la app se cerró a mitad de una subida, se vuelve a intentar.
        c.execute("UPDATE targets SET status='pendiente' WHERE status='publicando'")


def create_post(title, description, hashtags, video_file, original_name, scheduled_at, destinations, opciones=None,
                thumb_file=None):
    """destinations: lista de (red, cuenta) — cuenta puede ser None. opciones: texto JSON o None."""
    with tx() as c:
        cur = c.execute(
            "INSERT INTO posts (title, description, hashtags, video_file, original_name, scheduled_at, created_at, opciones,"
            " thumb_file) VALUES (?,?,?,?,?,?,?,?,?)",
            (title, description, hashtags, video_file, original_name, scheduled_at, _now(), opciones, thumb_file),
        )
        post_id = cur.lastrowid
        c.executemany(
            "INSERT INTO targets (post_id, platform, account, status, updated_at) VALUES (?,?,?, 'pendiente', ?)",
            [(post_id, p, acc, _now()) for p, acc in destinations],
        )
        return post_id


def scheduled_times(platform, account=None):
    """Horas ya ocupadas en un destino (publicaciones programadas que aún no fallaron)."""
    sql = ("SELECT DISTINCT p.scheduled_at FROM targets t JOIN posts p ON p.id = t.post_id"
           " WHERE p.scheduled_at IS NOT NULL AND t.status != 'error' AND t.platform = ?")
    params = [platform]
    if account:
        sql += " AND (t.account = ? OR t.account IS NULL)"
        params.append(account)
    with tx() as c:
        return sorted(r[0] for r in c.execute(sql, params))


def list_posts():
    with tx() as c:
        posts = [dict(r) for r in c.execute("SELECT * FROM posts ORDER BY id DESC")]
        targets = c.execute("SELECT * FROM targets ORDER BY id").fetchall()
    by_post = {}
    for t in targets:
        by_post.setdefault(t["post_id"], []).append(dict(t))
    for p in posts:
        p["targets"] = by_post.get(p["id"], [])
    return posts


def claim_next(now, native=(), native_from=None, native_to=None):
    """Toma la siguiente publicación pendiente y la marca como 'publicando'.

    Normalmente solo las que ya llegaron a su hora. Las redes de `native` (que programan
    por su cuenta) se toman antes si su hora cae entre `native_from` y `native_to`.
    """
    native = list(native)
    native_sql = ""
    params = [now]
    if native:
        native_sql = (f" OR (t.platform IN ({','.join('?' * len(native))})"
                      " AND p.scheduled_at BETWEEN ? AND ?)")
        params += native + [native_from, native_to]
    with tx() as c:
        row = c.execute(
            "SELECT t.id AS target_id, t.platform, t.account, p.* FROM targets t JOIN posts p ON p.id = t.post_id"
            " WHERE t.status = 'pendiente' AND (p.scheduled_at IS NULL OR p.scheduled_at <= ?"
            + native_sql + ") ORDER BY t.id LIMIT 1",
            params,
        ).fetchone()
        if not row:
            return None
        c.execute("UPDATE targets SET status='publicando', updated_at=? WHERE id=?", (_now(), row["target_id"]))
        return dict(row)


def targets_with_status(status, platform=None):
    sql, params = "SELECT * FROM targets WHERE status = ?", [status]
    if platform:
        sql += " AND platform = ?"
        params.append(platform)
    with tx() as c:
        return [dict(r) for r in c.execute(sql, params)]


def targets_of_post(post_id):
    with tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM targets WHERE post_id = ?", (post_id,))]


def finish(target_id, status, url=None, error=None, simulated=False, notes=None):
    with tx() as c:
        c.execute(
            "UPDATE targets SET status=?, url=?, error=?, simulated=?, notes=?, updated_at=? WHERE id=?",
            (status, url, error, int(simulated), notes, _now(), target_id),
        )


def retry(target_id):
    with tx() as c:
        cur = c.execute(
            "UPDATE targets SET status='pendiente', error=NULL, updated_at=? WHERE id=? AND status='error'",
            (_now(), target_id),
        )
        return cur.rowcount > 0


def delete_post(post_id):
    """Borra la publicación. Devuelve sus archivos [vídeo, miniatura?], None si no existe, o False si está subiendo."""
    with tx() as c:
        row = c.execute("SELECT video_file, thumb_file FROM posts WHERE id=?", (post_id,)).fetchone()
        if not row:
            return None
        busy = c.execute(
            "SELECT 1 FROM targets WHERE post_id=? AND status='publicando'", (post_id,)
        ).fetchone()
        if busy:
            return False
        c.execute("DELETE FROM posts WHERE id=?", (post_id,))
        return [f for f in (row["video_file"], row["thumb_file"]) if f]
