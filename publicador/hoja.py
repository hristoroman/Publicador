"""Lee la hoja de la subida masiva (Excel .xlsx o .csv, p. ej. exportada de Google Sheets).

Columnas reconocidas (el orden da igual, mayúsculas y tildes también):
  archivo | titulo | descripcion | hashtags | fecha | hora | miniatura
Solo «titulo» es obligatoria. Si no hay «archivo», las filas se emparejan con los
vídeos por orden alfabético de nombre.
"""
import csv
import io
import re
import unicodedata
from datetime import date, datetime, time, timedelta

COLUMNS = {
    "archivo": ["archivo", "video", "nombre", "nombre del archivo", "archivo de video", "file", "filename"],
    "titulo": ["titulo", "title"],
    "descripcion": ["descripcion", "copy", "description", "texto", "caption"],
    "hashtags": ["hashtags", "hashtag", "etiquetas", "tags"],
    "fecha": ["fecha", "date", "dia", "fecha de publicacion"],
    "hora": ["hora", "time", "hora de publicacion"],
    "miniatura": ["miniatura", "thumbnail", "portada", "imagen"],
}
HEADERS = ["archivo", "titulo", "descripcion", "hashtags", "fecha", "hora", "miniatura"]


def _norm(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text).strip().lower()


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return v if isinstance(v, (datetime, date, time)) else str(v).strip()


def _parse_date(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = str(v).strip()
    if not s:
        return ""
    s = s.split(" ")[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"fecha «{v}» no reconocida (usa 25/11/2026 o 2026-11-25)")


def _parse_time(v):
    if isinstance(v, (datetime, time)):
        return v.strftime("%H:%M")
    if isinstance(v, (int, float)) and 0 <= v < 1:  # Excel guarda las horas como fracción del día
        mins = round(v * 24 * 60)
        return f"{mins // 60:02d}:{mins % 60:02d}"
    s = _norm(v).replace(".", "").replace(" ", "")
    if not s:
        return ""
    s = s.replace("hrs", "").replace("hr", "").replace("h", ":") if re.fullmatch(r"\d{1,2}h(\d{2})?(rs?)?", s) else s
    s = s.rstrip(":")
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M%p", "%I%p", "%H"):
        try:
            return datetime.strptime(s, fmt).strftime("%H:%M")
        except ValueError:
            pass
    raise ValueError(f"hora «{v}» no reconocida (usa 08:00 o 8:00 pm)")


def _rows_from_xlsx(data):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    return [[_cell(c) for c in row] for row in ws.iter_rows(values_only=True)]


def _rows_from_csv(data):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = text.split("\n", 1)[0]
    delim = max([",", ";", "\t"], key=first.count)
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=delim)]


def read(filename, data):
    """Devuelve (filas, avisos). Cada fila: dict con las 7 columnas como texto
    (fecha 'AAAA-MM-DD' y hora 'HH:MM' normalizadas, o '' si faltan)."""
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        raw = _rows_from_xlsx(data)
    elif name.endswith((".csv", ".txt", ".tsv")):
        raw = _rows_from_csv(data)
    else:
        raise ValueError("Formato no soportado. Usa .xlsx (Excel) o .csv. En Google Sheets: Archivo → Descargar.")

    raw = [r for r in raw if any(str(c).strip() for c in r)]
    if not raw:
        raise ValueError("La hoja está vacía.")

    header = [_norm(c) for c in raw[0]]
    index = {}
    for key, aliases in COLUMNS.items():
        for i, h in enumerate(header):
            if h in aliases:
                index[key] = i
                break
    if "titulo" not in index:
        raise ValueError("No encuentro la columna «titulo» en la primera fila. Descarga la plantilla para ver el formato.")

    rows, warnings = [], []
    for n, r in enumerate(raw[1:], start=2):
        get = lambda k: r[index[k]] if k in index and index[k] < len(r) else ""
        row = {k: ("" if isinstance(get(k), (datetime, date, time)) else str(get(k)).strip())
               for k in ("archivo", "titulo", "descripcion", "hashtags", "miniatura")}
        row["fila"] = n
        try:
            row["fecha"] = _parse_date(get("fecha"))
        except ValueError as e:
            row["fecha"] = ""
            warnings.append(f"Fila {n}: {e}; se le asignará fecha automática.")
        try:
            row["hora"] = _parse_time(get("hora"))
        except ValueError as e:
            row["hora"] = ""
            warnings.append(f"Fila {n}: {e}; se le asignará hora automática.")
        # Una celda de fecha con hora incluida (p. ej. 25/11/2026 08:00) también vale.
        if not row["hora"] and isinstance(get("fecha"), datetime) and get("fecha").time() != time(0, 0):
            row["hora"] = get("fecha").strftime("%H:%M")
        if not row["titulo"] and not row["archivo"]:
            continue
        rows.append(row)
    return rows, warnings


SHEET_URL_RE = re.compile(r"docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]{20,})")


def read_google_sheet(url):
    """Lee una hoja de Google Sheets compartida como «Cualquier persona con el enlace».

    Se descarga la pestaña del enlace (gid) en formato CSV, sin necesidad de permisos.
    """
    import requests
    m = SHEET_URL_RE.search(url or "")
    if not m:
        raise ValueError("Ese enlace no parece de Google Sheets. Debe empezar por https://docs.google.com/spreadsheets/d/…")
    gid = re.search(r"[#&?]gid=(\d+)", url)
    export = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv"
    if gid:
        export += f"&gid={gid.group(1)}"
    try:
        r = requests.get(export, timeout=30, allow_redirects=True)
    except requests.RequestException as e:
        raise ValueError(f"No se pudo descargar la hoja (¿hay internet?): {e}")
    ctype = r.headers.get("Content-Type", "")
    if r.status_code in (401, 403, 404) or "text/html" in ctype or "accounts.google.com" in r.url:
        raise ValueError("Google no deja leer esa hoja. En el Sheet pulsa Compartir → Acceso general → "
                         "«Cualquier persona con el enlace» (Lector) y vuelve a intentarlo.")
    if r.status_code >= 400:
        raise ValueError(f"Google respondió con un error ({r.status_code}) al descargar la hoja.")
    return read("hoja.csv", r.content)


def template_xlsx():
    """Plantilla de ejemplo para descargar."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Videos"
    ws.append(HEADERS)
    tomorrow = date.today() + timedelta(days=1)
    examples = [
        ["short01.mp4", "¿Duele la cirugía laparoscópica?", "Te explico en 30 segundos qué sentirás después de la operación.",
         "#cirugia #laparoscopia #salud", tomorrow.strftime("%d/%m/%Y"), "08:00", ""],
        ["short02.mp4", "3 señales de que tu vesícula está fallando", "Si notas esto después de comer, consulta a tu médico.",
         "#vesicula #salud #medicina", "", "", "portada-vesicula.jpg"],
    ]
    for e in examples:
        ws.append(e)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2F5BEA")
    for col, width in zip("ABCDEFG", (18, 45, 70, 35, 13, 9, 22)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    notes = wb.create_sheet("Instrucciones")
    for line in [
        "Una fila por vídeo. Solo «titulo» es obligatoria.",
        "archivo: nombre exacto del vídeo (con o sin .mp4). Si lo dejas vacío, las filas se emparejan con los vídeos por orden alfabético.",
        "titulo: máximo 100 caracteres (límite de YouTube).",
        "descripcion y hashtags: se juntan en la descripción del vídeo.",
        "fecha (25/11/2026) y hora (08:00): opcionales. Si las dejas vacías, el Publicador reparte los vídeos en tus horarios automáticos.",
        "miniatura (solo YouTube, opcional): nombre de la imagen JPG o PNG (máx. 2 MB) que añadas junto a los vídeos. "
        "Si la dejas vacía, se usa la imagen que se llame igual que el vídeo (short01.jpg para short01.mp4).",
        "En Google Sheets: Archivo → Descargar → Microsoft Excel (.xlsx).",
    ]:
        notes.append([line])
    notes.column_dimensions["A"].width = 120
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
