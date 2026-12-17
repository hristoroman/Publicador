"""Pasa a «publicados» los vídeos de Bite Labs que ya están en YouTube, con los scripts seguros de siempre.

Un vídeo cuenta como subido cuando TODOS sus destinos en el Publicador están en «programado» (programado
en la red ✓) o «publicado». Si alguno está pendiente, publicando o con error, ese vídeo no se toca.

  Shorts:  Drive «2 Con copies BL»  ->  «3 Ya publicados BL»
           con Edicion-ASMR-con-Claude/herramientas/mover_seguro.py (arrastra el .txt).
  Largos:  «2 Editados/Videos Largos/Con copies»  ->  «Videos Largos/Publicados»
           con Copies-ASMR-con-Claude/.../largos.py publicado (arrastra .txt y miniaturas).

Primero simulacro de cada script; solo si sale limpio se ejecuta. Sin --ejecutar no mueve nada.

  python mover_publicados.py            (informa)
  python mover_publicados.py --ejecutar (mueve)
  python mover_publicados.py --ejecutar --esperar  (repite cada minuto hasta que no quede nada subiendo)
"""
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

DB = Path(__file__).parent / "data" / "publicador.db"
SHORTS = Path(r"G:\Mi unidad\2 Áreas\Paola & Hristo\Bite labs\2 Con copies BL")
LARGOS = Path(r"C:\Users\hrist\Videos\Bite Labs\2 Editados\Videos Largos\Con copies")
MOVER_SEGURO = Path(r"C:\Users\hrist\Edicion-ASMR-con-Claude\herramientas\mover_seguro.py")
LARGOS_PY = Path(r"C:\Users\hrist\Copies-ASMR-con-Claude\.claude\skills\copies-bitelab-largos\scripts\largos.py")
VIDEO = (".mp4", ".mov", ".mkv")
LISTO = {"programado", "publicado"}


def estados():
    """{nombre de archivo en minúsculas: set de estados de sus destinos} (todas sus publicaciones)."""
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    out = {}
    for name, status in c.execute("select p.original_name, t.status from posts p join targets t on t.post_id = p.id"):
        out.setdefault(Path(name.replace("\\", "/")).name.lower(), set()).add(status)
    c.close()
    return out


def clasificar(carpeta, est):
    listos, esperando = [], []
    if not carpeta.is_dir():
        return listos, esperando
    for f in sorted(os.listdir(carpeta)):
        if not f.lower().endswith(VIDEO):
            continue
        s = est.get(f.lower())
        if not s:
            continue  # todavía no se ha mandado al Publicador
        (listos if s <= LISTO else esperando).append((f, s))
    return listos, esperando


def correr(cmd, cwd):
    r = subprocess.run([sys.executable, "-I", *map(str, cmd)], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return r.returncode, (r.stdout + r.stderr).strip()


def pasada(ejecutar):
    """Una revisión. Devuelve (todo ok, cuántos vídeos siguen esperando)."""
    est = estados()
    ok, quedan = True, 0
    for tipo, carpeta in (("Shorts", SHORTS), ("Largos", LARGOS)):
        listos, esperando = clasificar(carpeta, est)
        quedan += sum(1 for _, s in esperando if s & {"pendiente", "publicando"})
        for f, s in esperando:
            print(f"{tipo}: espera «{f}» ({', '.join(sorted(s))})")
        if not listos:
            print(f"{tipo}: nada que mover.")
            continue
        nombres = [f for f, _ in listos]
        if tipo == "Shorts":
            base = [MOVER_SEGURO, "copies", "publicados", *nombres]
            cwd = MOVER_SEGURO.parent.parent
        else:
            base = [LARGOS_PY, "publicado", "--archivos", *nombres]
            cwd = LARGOS_PY.parent
        code, out = correr(base, cwd)  # simulacro
        if code != 0 or "BLOQUEADO" in out:
            ok = False
            print(f"{tipo}: BLOQUEADO en el simulacro, no se mueve nada:\n{out}")
            continue
        if not ejecutar:
            print(f"{tipo}: {len(nombres)} listos para mover (simulacro limpio): " + ", ".join(nombres))
            continue
        code, out = correr(base + ["--ejecutar"], cwd)
        ok &= code == 0
        print(f"{tipo}: " + ("movidos " if code == 0 else "ERROR al mover ") + f"{len(nombres)}\n{out[-1500:]}")
    return ok, quedan


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ejecutar = "--ejecutar" in sys.argv
    while True:
        ok, quedan = pasada(ejecutar)
        if "--esperar" not in sys.argv or not quedan or not ok:
            return 0 if ok else 1
        print(f"--- quedan {quedan} subiendo; reviso en 1 minuto ---", flush=True)
        time.sleep(60)


if __name__ == "__main__":
    sys.exit(main())
