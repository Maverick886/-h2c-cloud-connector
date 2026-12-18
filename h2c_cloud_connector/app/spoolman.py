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


def match_ams_to_spools(ams_data: dict[str, Any], spools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    units = ams_data.get("ams") if isinstance(ams_data, dict) else []
    for unit_index, unit in enumerate(units if isinstance(units, list) else []):
        if not isinstance(unit, dict):
            continue
        for tray_index, tray in enumerate(unit.get("tray") or []):
            if not isinstance(tray, dict):
                continue
            slot = {
                "ams_id": str(unit.get("id", unit_index)),
                "slot_id": str(tray.get("id", tray_index)),
                "material": tray.get("tray_type"),
                "filament_name": tray.get("tray_sub_brands") or tray.get("tray_id_name") or tray.get("tray_type"),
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

            uids = _slot_uids(tray)
            tag_matches = []
            for spool in spools:
                if _tags(spool).intersection(uids):
                    tag_matches.append(spool)
            if len(tag_matches) == 1:
                slot["status"] = "matched"
                slot["match_method"] = "rfid"
                slot["spool"] = _spool_summary(tag_matches[0])
                results.append(slot)
                continue
            if len(tag_matches) > 1:
                slot["status"] = "ambiguous"
                slot["match_method"] = "rfid_conflict"
                slot["candidates"] = [_spool_summary(s) for s in tag_matches]
                results.append(slot)
                continue

            # Strict matching: when Bambu supplies a color, never list every spool
            # of the same material. Color is a hard filter, material is also required.
            scored = []
            for spool in spools:
                if spool.get("archived"):
                    continue
                filament = _filament(spool)
                spool_material = _norm(filament.get("material"))
                slot_material = _norm(slot["material"])
                if not spool_material or not slot_material or spool_material != slot_material:
                    continue
                spool_color = _color(filament.get("color_hex"))
                if slot["color"]:
                    if not spool_color or spool_color != slot["color"]:
                        continue
                    score = 10
                else:
                    # Without a Bambu color, use exact filament-name match only.
                    spool_name = _norm(filament.get("name"))
                    slot_name = _norm(slot["filament_name"])
                    if not spool_name or not slot_name or spool_name != slot_name:
                        continue
                    score = 5
                scored.append((score, spool))

            scored.sort(key=lambda item: item[0], reverse=True)
            if len(scored) == 1:
                slot["status"] = "suggestion"
                slot["match_method"] = "exact_material_color" if slot["color"] else "exact_material_name"
                slot["spool"] = _spool_summary(scored[0][1])
                slot["candidates"] = [slot["spool"]]
            elif len(scored) > 1:
                slot["status"] = "ambiguous"
                slot["match_method"] = "exact_material_color" if slot["color"] else "exact_material_name"
                slot["candidates"] = [_spool_summary(item[1]) for item in scored[:5]]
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
