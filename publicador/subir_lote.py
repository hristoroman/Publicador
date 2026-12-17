"""Subida masiva desde la línea de comandos (la misma que «Subidas masivas» en la web).

Lee la hoja (enlace de Google Sheets o .xlsx/.csv), empareja cada fila con el vídeo de la carpeta
por nombre, usa como miniatura la imagen que se llama igual que el vídeo, y manda cada publicación
al Publicador que está corriendo (http://127.0.0.1:5050).

Ejemplo:
  python subir_lote.py --hoja "https://docs.google.com/spreadsheets/d/.../edit" \
      --carpeta "Bite Labs (PC)/2 Editados/Videos Largos/Con copies" \
      --destino "youtube|UC8oQJcpug1CYEpkbU6nqmEQ" --probar

--carpeta es la ruta tal como la ve el explorador de Drive del Publicador (carpeta local o Drive).
--probar enseña lo que haría sin publicar nada.
"""
import argparse
import json
import sys
import urllib.request
import uuid
from pathlib import Path

import drive
import hoja

API = "http://127.0.0.1:5050"
IMAGES = (".png", ".jpg", ".jpeg")


def _post_form(path, fields):
    boundary = uuid.uuid4().hex
    body = b""
    for k, v in fields:
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n").encode("utf-8")
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(API + path, data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoja", required=True, help="Enlace de Google Sheets o ruta a .xlsx/.csv")
    ap.add_argument("--carpeta", required=True, help="Carpeta de los vídeos, como en el explorador del Publicador")
    ap.add_argument("--destino", action="append", required=True, help="p. ej. youtube|UCxxx, facebook, instagram")
    ap.add_argument("--opciones", default="", help="JSON de ajustes por red (TikTok)")
    ap.add_argument("--probar", action="store_true", help="No publica: solo muestra el plan")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    if a.hoja.startswith("http"):
        rows, warnings = hoja.read_google_sheet(a.hoja)
    else:
        p = Path(a.hoja)
        rows, warnings = hoja.read(p.name, p.read_bytes())
    for w in warnings:
        print("Aviso:", w)

    folder = drive.resolve(a.carpeta)
    plan, problems = [], []
    for r in rows:
        if not r["archivo"]:
            problems.append(f"Fila {r['fila']}: sin nombre de archivo.")
            continue
        video = folder / r["archivo"]
        if not video.is_file():
            problems.append(f"Fila {r['fila']}: no encuentro «{r['archivo']}» en la carpeta.")
            continue
        if not (r["fecha"] and r["hora"]):
            problems.append(f"Fila {r['fila']}: falta fecha u hora.")
            continue
        thumb_name = r["miniatura"] or next((video.stem + e for e in IMAGES if (folder / (video.stem + e)).is_file()), "")
        plan.append((r, f"{a.carpeta}/{r['archivo']}", f"{a.carpeta}/{thumb_name}" if thumb_name else ""))

    for r, v, t in plan:
        print(f"{r['fecha']} {r['hora']}  {r['archivo']}  | {r['titulo'][:60]}  | miniatura: {Path(t).name if t else '—'}")
    for p in problems:
        print("PROBLEMA:", p)
    if problems or a.probar:
        print("\nNo se ha publicado nada." if problems else "\nModo prueba: no se ha publicado nada.")
        return 1 if problems else 0

    for r, v, t in plan:
        fields = [("drive_path", v), ("title", r["titulo"]), ("description", r["descripcion"]),
                  ("hashtags", r["hashtags"]), ("scheduled_at", f"{r['fecha']}T{r['hora']}"), ("opciones", a.opciones)]
        fields += [("platforms", d) for d in a.destino]
        if t:
            fields.append(("drive_thumb", t))
        status, data = _post_form("/api/publicaciones", fields)
        print(("OK  " if status == 201 else f"ERROR {status} ") + r["archivo"] + ("" if status == 201 else f": {data.get('error')}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
