"""Resolve Bambu RFID variant IDs to readable filament metadata.

Catalog source: https://github.com/piitaya/bambu-filaments
Bambu MQTT exposes the RFID variant ID as tray_id_name.
"""
import json
from pathlib import Path


def load_rfid_catalog(path=None):
    catalog_path = Path(path) if path else Path(__file__).with_name("bambu_rfid_catalog.json")
    try:
        data = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(item.get("id") or "").strip().upper(): item
            for item in data if isinstance(item, dict) and item.get("id")}


def resolve_bambu_color(raw_name, profile_code, variant_code, tray_hex,
                        rfid_catalog, profile_catalog):
    """Prefer exact RFID variant ID; preserve profile/color fallback."""
    variant_id = str(raw_name or "").strip().upper()
    item = rfid_catalog.get(variant_id)
    if item:
        return {
            "color_name": item.get("color_name") or variant_id,
            "material": item.get("product") or item.get("material") or "",
            "color_hex": item.get("color_hex") or "",
            "sku": item.get("sku"),
            "variant_id": variant_id,
        }
    item = profile_catalog.get((str(profile_code or "").upper(),
                                str(variant_code or "").upper()))
    if not item and tray_hex:
        normalized_hex = str(tray_hex).lstrip("#").upper()
        item = next((entry for entry in profile_catalog.values()
                     if str(entry.get("profile", "")).upper() == str(profile_code or "").upper()
                     and str(entry.get("color_hex", "")).lstrip("#").upper() in
                         (normalized_hex, normalized_hex[:6], normalized_hex[:8])), None)
    return item
