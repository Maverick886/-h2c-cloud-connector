"""Read-only Spoolman API client and AMS slot matching."""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import requests

LOGGER = logging.getLogger("h2c_cloud_connector.spoolman")


class SpoolmanError(Exception):
    pass


class SpoolmanClient:
    def __init__(self, base_url: str, timeout: int = 6):
        self.base_url = base_url.strip().rstrip("/")
        self.timeout = timeout
        if not self.base_url.startswith(("http://", "https://")):
            raise SpoolmanError("Spoolman-Adresse muss mit http:// oder https:// beginnen.")

    def _get(self, path: str):
        try:
            response = requests.get(f"{self.base_url}{path}", timeout=self.timeout)
        except requests.RequestException as exc:
            LOGGER.warning("Spoolman request failed (%s).", type(exc).__name__)
            raise SpoolmanError("Spoolman ist nicht erreichbar. Adresse und Netzwerk prüfen.") from exc
        if not response.ok:
            raise SpoolmanError(f"Spoolman antwortet mit HTTP {response.status_code}.")
        try:
            return response.json()
        except ValueError as exc:
            raise SpoolmanError("Spoolman hat ungültige JSON-Daten geliefert.") from exc

    def info(self) -> dict[str, Any]:
        value = self._get("/api/v1/info")
        return value if isinstance(value, dict) else {}

    def spools(self) -> list[dict[str, Any]]:
        value = self._get("/api/v1/spool?limit=1000&allow_archived=true")
        if not isinstance(value, list):
            raise SpoolmanError("Spoolman-Spulenliste hat ein unerwartetes Format.")
        return [item for item in value if isinstance(item, dict)]

    def find_tag(self, uid: str) -> list[dict[str, Any]]:
        # Native tag lookup requires Spoolman >= 0.27. Older versions ignore it;
        # caller still verifies returned tags client-side before accepting.
        value = self._get(f"/api/v1/spool?tag={quote(uid)}&limit=1000&allow_archived=true")
        return value if isinstance(value, list) else []


def _hex_uid(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    uid = value.strip().replace(":", "").replace(" ", "").upper()
    if not uid or not all(ch in "0123456789ABCDEF" for ch in uid):
        return None
    if set(uid) == {"0"}:
        return None
    return uid


def _filament(spool: dict[str, Any]) -> dict[str, Any]:
    value = spool.get("filament")
    return value if isinstance(value, dict) else {}


def _tags(spool: dict[str, Any]) -> set[str]:
    result = set()
    for tag in spool.get("tags") or []:
        if isinstance(tag, dict):
            uid = _hex_uid(tag.get("uid"))
            if uid:
                result.add(uid)
    extra = spool.get("extra") or {}
    if isinstance(extra, dict):
        for key in ("rfid", "rfid_uid", "tag_uid", "nfc_id"):
            uid = _hex_uid(extra.get(key))
            if uid:
                result.add(uid)
    return result


def _slot_uids(tray: dict[str, Any]) -> list[str]:
    result = []
    # Only tag_uid is treated as the physical RFID UID. tray_uuid is Bambu's
    # per-roll identifier and must not be confused with a Spoolman NFC tag.
    uid = _hex_uid(tray.get("tag_uid"))
    if uid:
        result.append(uid)
    return result


def _norm(value: Any) -> str:
    return str(value or "").strip().casefold().replace(" ", "").replace("-", "")


def _color(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip().lstrip("#").upper()
    if len(value) == 8:
        value = value[:6]
    return value if len(value) == 6 and all(c in "0123456789ABCDEF" for c in value) else None


def _color_distance(left: str | None, right: str | None) -> float | None:
    """Return weighted RGB distance; _color() has already removed alpha."""
    if not left or not right:
        return None
    try:
        a = tuple(int(left[index:index + 2], 16) for index in (0, 2, 4))
        b = tuple(int(right[index:index + 2], 16) for index in (0, 2, 4))
    except (TypeError, ValueError):
        return None
    return ((0.30 * (a[0] - b[0]) ** 2) +
            (0.59 * (a[1] - b[1]) ** 2) +
            (0.11 * (a[2] - b[2]) ** 2)) ** 0.5


def _inventory_number(value: Any) -> str | None:
    """Extract the user's unique inventory number from a filament label/name."""
    import re
    if not isinstance(value, str):
        return None
    # Match explicit inventory-style IDs, e.g. PLA-OV-BLK-F0102 or
    # human-readable names such as 'Overture PLA 102'. Do not infer IDs
    # from arbitrary RFID values or Bambu's internal tray_info_idx.
    patterns = (
        r"\bF0*(\d{3,5})\b",
        r"\b(?:PLA|PETG|ASA|ABS|TPU|PA12|PE)[-_ ]+[A-Z0-9]+[-_ ]+[A-Z0-9]+[-_ ]+F0*(\d{3,5})\b",
        r"\b(?:PLA|PETG|ASA|ABS|TPU|PA12|PE)\s+0*(\d{3})\b",
    )
    for pattern in patterns:
        match = re.search(pattern, value, re.IGNORECASE)
        if match:
            return str(int(match.group(1)))
    return None


def match_ams_to_spools(ams_data: dict[str, Any], spools: list[dict[str, Any]], manual_mappings: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    results = []
    manual_mappings = manual_mappings or {}
    units = ams_data.get("ams") if isinstance(ams_data, dict) else []
    for unit_index, unit in enumerate(units if isinstance(units, list) else []):
        if not isinstance(unit, dict):
            continue
        for tray_index, tray in enumerate(unit.get("tray") or []):
            if not isinstance(tray, dict):
                continue
            # Search every human-readable AMS metadata field. Bambu may
            # place the product name, series, or material label in different
            # fields depending on spool/vendor. Never parse tray_info_idx:
            # it is an internal Bambu code, not the user's inventory number.
            metadata_fields = (
                "tray_id_name",
                "tray_sub_brands",
                "tray_type",
                "ctype",
            )
            metadata_values = [
                str(tray.get(key)).strip()
                for key in metadata_fields
                if tray.get(key) is not None and str(tray.get(key)).strip()
            ]
            slot_name = " · ".join(dict.fromkeys(metadata_values))
            inventory_numbers = {
                number for value in metadata_values
                if (number := _inventory_number(value)) is not None
            }
            slot_number = next(iter(inventory_numbers)) if len(inventory_numbers) == 1 else None
            slot = {
                "ams_id": str(unit.get("id", unit_index)),
                "slot_id": str(tray.get("id", tray_index)),
                "material": tray.get("tray_type"),
                "filament_name": slot_name,
                "inventory_number": slot_number,
                "color": _color(tray.get("tray_color") or ((tray.get("cols") or [None])[0])),
                "tray_weight": tray.get("tray_weight"),
                "remain_percent": tray.get("remain"),
                "tag_uid": _hex_uid(tray.get("tag_uid")),
                "tray_uuid": _hex_uid(tray.get("tray_uuid")),
                "status": "unmatched",
                "match_method": None,
                "spool": None,
                "candidates": [],
            }
            if tray.get("state") == 9:
                slot["status"] = "empty"
                results.append(slot)
                continue

            # 1) Exact physical RFID tag match takes precedence.
            uids = _slot_uids(tray)
            tag_matches = [spool for spool in spools if _tags(spool).intersection(uids)]
            if len(tag_matches) == 1:
                slot["status"] = "matched"
                slot["match_method"] = "rfid"
                slot["spool"] = _spool_summary(tag_matches[0])
                results.append(slot)
                continue
            if len(tag_matches) > 1:
                slot["status"] = "ambiguous"
                slot["match_method"] = "rfid_conflict"
                slot["candidates"] = [_spool_summary(spool) for spool in tag_matches]
                results.append(slot)
                continue

            # 2) Persistent mapping for this exact printer/AMS/slot.
            mapped_id = manual_mappings.get(f"{slot['ams_id']}:{slot['slot_id']}")
            if mapped_id is not None:
                mapped = next((item for item in spools if str(item.get("id")) == str(mapped_id)
                               and not item.get("archived")), None)
                if mapped:
                    slot["status"] = "matched"
                    slot["match_method"] = "manual"
                    slot["spool"] = _spool_summary(mapped)
                    results.append(slot)
                    continue
                slot["mapping_stale"] = True

            # 2) Match the user's unique inventory number only when Bambu
            # actually provides that number in its filament metadata.
            if slot_number:
                number_matches = []
                for spool in spools:
                    if spool.get("archived"):
                        continue
                    filament = _filament(spool)
                    spool_number = _inventory_number(str(filament.get("name") or ""))
                    if spool_number == slot_number:
                        number_matches.append(spool)
                if len(number_matches) == 1:
                    slot["status"] = "matched"
                    slot["match_method"] = "inventory_number"
                    slot["spool"] = _spool_summary(number_matches[0])
                elif len(number_matches) > 1:
                    slot["status"] = "ambiguous"
                    slot["match_method"] = "inventory_number_conflict"
                    slot["candidates"] = [_spool_summary(spool) for spool in number_matches]
                results.append(slot)
                continue

            # 3) If there is no unique RFID or inventory number, offer a
            # non-binding suggestion only when material AND exact color match.
            # Never mark this as an automatic match.
            slot_material = _norm(tray.get("tray_type"))
            slot_color = slot["color"]
            suggestions = []
            if slot_material and slot_color:
                for spool in spools:
                    if spool.get("archived"):
                        continue
                    filament = _filament(spool)
                    spool_material = _norm(filament.get("material"))
                    spool_color = _color(filament.get("color_hex"))
                    if spool_material == slot_material and spool_color == slot_color:
                        suggestions.append(spool)
            if len(suggestions) == 1:
                slot["status"] = "suggestion"
                slot["match_method"] = "material_color_suggestion"
                slot["spool"] = _spool_summary(suggestions[0])
            elif len(suggestions) > 1:
                slot["status"] = "ambiguous"
                slot["match_method"] = "material_color_conflict"
                slot["candidates"] = [_spool_summary(spool) for spool in suggestions]
            else:
                slot["status"] = "unmatched"
                slot["match_method"] = "number_not_available_from_ams"
            results.append(slot)
    return results


def _spool_summary(spool: dict[str, Any]) -> dict[str, Any]:
    filament = _filament(spool)
    vendor = filament.get("vendor") or {}
    return {
        "id": spool.get("id"),
        "filament_id": filament.get("id"),
        "name": filament.get("name"),
        "material": filament.get("material"),
        "vendor": vendor.get("name") if isinstance(vendor, dict) else vendor,
        "color_hex": filament.get("color_hex"),
        "remaining_weight": spool.get("remaining_weight"),
        "initial_weight": spool.get("initial_weight"),
        "location": spool.get("location"),
        "archived": bool(spool.get("archived")),
    }
