"""Read a filament list from an Excel workbook (.xlsx).

Each row holds: number, manufacturer, material, finish, colour and optionally
a shop link. Leading empty columns and header rows are ignored.
"""
import base64
import binascii
import io
import re
import zipfile

from openpyxl import load_workbook

from app.bambu_catalog import german_color_name
from app.inventory import InventoryError

MAX_FILE = 2_000_000
MAX_UNPACKED = 30_000_000
MAX_ROWS = 2000
NUMBER = re.compile(r"F?\d{3,5}", re.I)


def _text(cell):
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _link(cells):
    for cell in cells:
        target = cell.hyperlink.target if cell.hyperlink else None
        for value in (target, _text(cell)):
            if value and re.match(r"^https?://\S+$", value, re.I):
                return value[:500]
    return ""


def decode_workbook(encoded):
    try:
        payload = base64.b64decode(str(encoded or "").split(",", 1)[-1], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InventoryError("Die Datei konnte nicht gelesen werden.") from exc
    if not payload or len(payload) > MAX_FILE:
        raise InventoryError("Die Datei ist leer oder größer als 2 MB.")
    return payload


def parse_workbook(payload, rfid_catalog):
    """Return import rows. Bambu article numbers get the official catalog data."""
    try:
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > MAX_UNPACKED:
                raise InventoryError("Die Excel-Datei ist zu groß.")
        workbook = load_workbook(io.BytesIO(payload), data_only=True)
    except InventoryError:
        raise
    except Exception as exc:
        raise InventoryError("Bitte eine Excel-Datei im Format .xlsx auswählen.") from exc
    by_sku = {}
    for item in rfid_catalog.values():
        if item.get("sku"):
            by_sku.setdefault(str(item["sku"]), item)

    rows, seen = [], set()
    for sheet in workbook.worksheets:
        for cells in sheet.iter_rows(max_row=min(sheet.max_row, MAX_ROWS)):
            start = next((i for i, cell in enumerate(cells) if _text(cell)), None)
            if start is None or not NUMBER.fullmatch(_text(cells[start])):
                continue
            values = [_text(cell) for cell in cells[start:start + 5]]
            values += [""] * (5 - len(values))
            number, manufacturer, material, finish, color = values
            if not manufacturer or not material or number.upper() in seen:
                continue
            seen.add(number.upper())
            row = {"number": number, "manufacturer": manufacturer[:80],
                   "material": material.upper()[:80], "finish": finish[:80],
                   "color_name": color[:80], "color_hex": "",
                   "product_url": _link(cells[start + 5:]), "is_bambu": False}
            article = by_sku.get(number)
            if article and manufacturer.replace(" ", "").lower() == "bambulab":
                row.update(is_bambu=True, manufacturer="Bambu Lab",
                           material=str(article.get("product") or material).upper(),
                           color_name=german_color_name(article.get("color_name")) or color,
                           color_hex=str(article.get("color_hex") or "").lstrip("#")[:6].upper())
            rows.append(row)
    if not rows:
        raise InventoryError("In der Datei wurden keine Filamente gefunden. Erwartet: "
                             "Nummer, Hersteller, Material, Oberfläche, Farbe.")
    return rows
