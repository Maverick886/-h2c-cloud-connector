"""Local SQLite filament and spool inventory. No external inventory service."""
from __future__ import annotations
import json, re, sqlite3, threading
from pathlib import Path
from typing import Any

class InventoryError(ValueError):
    pass

class InventoryStore:
    def __init__(self, path: str = "/data/filament_inventory.db"):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connect() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS filaments (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              inventory_number TEXT UNIQUE,
              manufacturer TEXT NOT NULL DEFAULT '',
              name TEXT NOT NULL,
              material TEXT NOT NULL DEFAULT '',
              color_name TEXT NOT NULL DEFAULT '',
              color_hex TEXT NOT NULL DEFAULT '',
              series TEXT NOT NULL DEFAULT '',
              bambu_profile_code TEXT UNIQUE,
              is_bambu INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS spools (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              filament_id INTEGER NOT NULL REFERENCES filaments(id) ON DELETE CASCADE,
              initial_weight REAL NOT NULL DEFAULT 1000,
              remaining_weight REAL NOT NULL DEFAULT 1000,
              rfid_uid TEXT UNIQUE,
              bambu_tray_uuid TEXT UNIQUE,
              bambu_profile_code TEXT,
              bambu_variant_code TEXT NOT NULL DEFAULT '',
              notes TEXT NOT NULL DEFAULT '',
              active INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS slot_assignments (
              device_id TEXT NOT NULL,
              ams_id TEXT NOT NULL,
              slot_id TEXT NOT NULL,
              spool_id INTEGER NOT NULL REFERENCES spools(id) ON DELETE CASCADE,
              PRIMARY KEY(device_id, ams_id, slot_id)
            );
            """)
            filament_columns={row["name"] for row in db.execute("PRAGMA table_info(filaments)")}
            if "series" not in filament_columns:
                db.execute("ALTER TABLE filaments ADD COLUMN series TEXT NOT NULL DEFAULT ''")
            columns={row["name"] for row in db.execute("PRAGMA table_info(spools)")}
            if "bambu_tray_uuid" not in columns:
                db.execute("ALTER TABLE spools ADD COLUMN bambu_tray_uuid TEXT")
            if "bambu_profile_code" not in columns:
                db.execute("ALTER TABLE spools ADD COLUMN bambu_profile_code TEXT")
            if "bambu_variant_code" not in columns:
                db.execute("ALTER TABLE spools ADD COLUMN bambu_variant_code TEXT NOT NULL DEFAULT ''")
            db.execute("""UPDATE spools SET bambu_profile_code=(
                SELECT bambu_profile_code FROM filaments WHERE filaments.id=spools.filament_id
                ) WHERE bambu_profile_code IS NULL""")
    def connect(self):
        db=sqlite3.connect(self.path, timeout=10)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db
    def filaments(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM filaments ORDER BY is_bambu DESC, inventory_number, name")]
    def spools(self):
        with self.connect() as db:
            rows=db.execute("""SELECT s.*, f.inventory_number, f.manufacturer,
              f.name, f.material, f.color_name, f.color_hex, f.series, f.is_bambu,
              f.bambu_profile_code AS filament_bambu_profile_code
              FROM spools s JOIN filaments f ON f.id=s.filament_id
              WHERE s.active=1 ORDER BY f.is_bambu DESC, f.inventory_number, s.id""")
            items=[]
            for row in rows:
                item=dict(row)
                # Prefer spool-level identity for Bambu rolls; retain legacy
                # profile mappings stored on the shared filament record.
                item["bambu_profile_code"] = item.get("bambu_profile_code") or item.pop("filament_bambu_profile_code")
                items.append(item)
            return items
    def create_item(self, data):
        number=str(data.get("number", data.get("inventory_number",""))).strip()
        manufacturer=str(data.get("manufacturer","")).strip()
        material=str(data.get("material","")).strip().upper()
        if not number: raise InventoryError("Nummer fehlt.")
        if len(number)>32: raise InventoryError("Die Nummer darf höchstens 32 Zeichen haben.")
        if not manufacturer: raise InventoryError("Hersteller fehlt.")
        if not material: raise InventoryError("Material fehlt.")
        try:
            with self.connect() as db:
                cur=db.execute("""INSERT INTO filaments(inventory_number,manufacturer,name,material,is_bambu)
                  VALUES(?,?,?,?,?)""",(number,manufacturer,number,material,1 if manufacturer.lower()=="bambu lab" else 0))
                fid=cur.lastrowid
                spool=db.execute("INSERT INTO spools(filament_id) VALUES(?)",(fid,))
                return spool.lastrowid
        except sqlite3.IntegrityError as exc:
            raise InventoryError("Diese Nummer ist bereits im Filamentlager vorhanden.") from exc
    def update_item(self, spool_id, data):
        number=str(data.get("number", data.get("inventory_number",""))).strip()
        manufacturer=str(data.get("manufacturer","")).strip()
        material=str(data.get("material","")).strip().upper()
        if not number: raise InventoryError("Nummer fehlt.")
        if len(number)>32: raise InventoryError("Die Nummer darf höchstens 32 Zeichen haben.")
        if not manufacturer: raise InventoryError("Hersteller fehlt.")
        if not material: raise InventoryError("Material fehlt.")
        try:
            with self.connect() as db:
                row=db.execute("SELECT filament_id FROM spools WHERE id=? AND active=1",(spool_id,)).fetchone()
                if not row: raise InventoryError("Spule wurde nicht gefunden.")
                db.execute("""UPDATE filaments SET inventory_number=?, manufacturer=?, name=?, material=?, is_bambu=?
                              WHERE id=?""",(number,manufacturer,number,material,1 if manufacturer.lower()=="bambu lab" else 0,row["filament_id"]))
        except sqlite3.IntegrityError as exc:
            raise InventoryError("Diese Nummer wird bereits von einer anderen Spule verwendet.") from exc

    def update_bambu_color(self, spool_id, color_name):
        """Update the human-readable color/name of an existing Bambu spool."""
        color=str(color_name or "").strip()
        if not color or len(color)>80:
            raise InventoryError("Bitte einen gültigen Farbnamen (1–80 Zeichen) eingeben.")
        with self.connect() as db:
            row=db.execute(
                "SELECT f.id, f.is_bambu FROM spools s JOIN filaments f ON f.id=s.filament_id WHERE s.id=? AND s.active=1",
                (spool_id,)
            ).fetchone()
            if not row:
                raise InventoryError("Spule wurde nicht gefunden.")
            if not row["is_bambu"]:
                raise InventoryError("Diese Funktion ist nur für Bambu-Spulen verfügbar.")
            db.execute("UPDATE filaments SET name=?, color_name=? WHERE id=?", (color,color,row["id"]))

    def delete_item(self, spool_id):
        with self.connect() as db:
            row=db.execute("SELECT filament_id FROM spools WHERE id=? AND active=1",(spool_id,)).fetchone()
            if not row: raise InventoryError("Spule wurde nicht gefunden.")
            db.execute("DELETE FROM spools WHERE id=?",(spool_id,))
            # Remove the associated filament record only when no other spool uses it.
            db.execute("DELETE FROM filaments WHERE id=? AND NOT EXISTS (SELECT 1 FROM spools WHERE filament_id=?)",
                       (row["filament_id"],row["filament_id"]))

    def map_profile_code(self, spool_id, profile_code):
        """Store an AMS profile mapping on the physical spool, not shared filament."""
        code=str(profile_code or '').strip().upper()
        if not code or len(code)>64:
            raise InventoryError('Profilkennung fehlt oder ist ungültig.')
        with self.connect() as db:
            row=db.execute('SELECT id FROM spools WHERE id=? AND active=1',(spool_id,)).fetchone()
            if not row:
                raise InventoryError('Spule wurde nicht gefunden.')
            # A manually mapped foreign spool must be unique for automatic
            # profile matching. Native Bambu spools may legitimately share
            # the same product profile because they are separate physical rolls.
            duplicate=db.execute("""
                SELECT 1
                FROM spools other
                JOIN filaments f ON f.id=other.filament_id
                WHERE other.active=1
                  AND other.id<>?
                  AND UPPER(COALESCE(other.bambu_profile_code,''))=?
                  AND COALESCE(f.is_bambu,0)=0
                LIMIT 1
            """,(spool_id,code)).fetchone()
            if duplicate:
                raise InventoryError('Diese Profilkennung ist bereits einer anderen Fremdspule zugeordnet.')
            db.execute('UPDATE spools SET bambu_profile_code=? WHERE id=?',(code,spool_id))

    def clear_profile_code(self, spool_id):
        """Remove the persistent AMS profile-code mapping for a spool."""
        with self.connect() as db:
            row=db.execute(
                "SELECT f.id, f.bambu_profile_code, s.bambu_profile_code AS spool_profile_code FROM spools s JOIN filaments f ON f.id=s.filament_id WHERE s.id=? AND s.active=1",
                (spool_id,)
            ).fetchone()
            if not row:
                raise InventoryError("Spule wurde nicht gefunden.")
            if not row["bambu_profile_code"] and not row["spool_profile_code"]:
                raise InventoryError("Für diese Spule ist keine Profilkennung gespeichert.")
            db.execute("UPDATE spools SET bambu_profile_code=NULL WHERE id=?", (spool_id,))
            # Also clear legacy filament-level mappings from older releases.
            db.execute("UPDATE filaments SET bambu_profile_code=NULL WHERE id=?", (row["id"],))

    def backfill_bambu_catalog(self, catalog):
        """Correct legacy raw RFID IDs on Bambu spools without overwriting user edits."""
        updated = 0
        with self.connect() as db:
            rows = db.execute("""SELECT s.id, s.bambu_profile_code, s.bambu_variant_code,
                                      f.id AS filament_id, f.name, f.material,
                                      f.color_name, f.color_hex
                               FROM spools s JOIN filaments f ON f.id=s.filament_id
                               WHERE s.active=1 AND f.is_bambu=1""").fetchall()
            for row in rows:
                profile = str(row["bambu_profile_code"] or "").strip().upper()
                variant = str(row["bambu_variant_code"] or "").strip().upper()
                # Legacy Bambu imports stored tray_id_name (the complete RFID
                # variant ID, e.g. A00-G2) as the filament name. The profile
                # code is a different AMS field and must not be used to rebuild
                # that RFID ID.
                stored_name = str(row["name"] or "").strip().upper()
                variant_id = stored_name if stored_name in catalog else ""
                if not variant_id and profile and variant:
                    variant_id = profile + "-" + variant
                item = catalog.get(variant_id)
                if not item:
                    continue
                from app.bambu_catalog import german_color_name
                color = german_color_name(item.get("color_name") or "").strip()
                product = str(item.get("product") or item.get("material") or "").strip()
                color_hex = str(item.get("color_hex") or "").strip().lstrip("#").upper()
                if not color:
                    continue
                old_ids = {variant_id, variant_id.replace("-", " ")}
                name = row["name"]
                color_name = row["color_name"]
                material = row["material"]
                from app.bambu_catalog import GERMAN_COLOR_NAMES
                legacy_color_names = {key.upper() for key in GERMAN_COLOR_NAMES}
                legacy_color_names.update(value.upper() for value in GERMAN_COLOR_NAMES.values())
                replace_name = not name or name.strip().upper() in {x.upper() for x in old_ids} or name.strip().upper() in legacy_color_names
                replace_color = not color_name or color_name.strip().upper() in {x.upper() for x in old_ids} or color_name.strip().upper() in legacy_color_names
                new_name = color if replace_name else name
                new_color = color if replace_color else color_name
                new_material = product if (not material or material.strip().upper() == str(item.get("material") or "").strip().upper()) else material
                new_hex = color_hex if not row["color_hex"] and color_hex else row["color_hex"]
                if (new_name, new_color, new_material, new_hex) != (name, color_name, material, row["color_hex"]):
                    db.execute("""UPDATE filaments SET name=?, color_name=?, material=?, color_hex=?
                                  WHERE id=?""",
                               (new_name, new_color, new_material, new_hex, row["filament_id"]))
                    updated += 1
        return updated

    def add_bambu_spool(self, data):
        """Create a Bambu spool from live AMS metadata without an inventory number."""
        name=str(data.get("name","")).strip()
        material=str(data.get("material","")).strip().upper()
        color_name=str(data.get("color_name","")).strip()
        color_hex=str(data.get("color_hex","")).strip().lstrip("#").upper()
        tray_uuid=normalize_uid(data.get("bambu_tray_uuid"))
        rfid_uid=normalize_uid(data.get("rfid_uid"))
        series=str(data.get("series","")).strip()
        profile=str(data.get("bambu_profile_code","")).strip().upper() or None
        variant=str(data.get("bambu_variant_code","")).strip().upper()
        if not name or not material:
            raise InventoryError("Bambu-Filamentname oder Material fehlt.")
        if tray_uuid:
            # The physical Bambu UUID is authoritative. A colliding RFID tag
            # must never block a different physical spool.
            with self.connect() as db:
                existing=db.execute("SELECT id FROM spools WHERE bambu_tray_uuid=?",(tray_uuid,)).fetchone()
                if existing:
                    raise InventoryError("Diese Bambu-Spule ist bereits im Filamentlager.")
        elif rfid_uid:
            with self.connect() as db:
                existing=db.execute("SELECT id FROM spools WHERE rfid_uid=?",(rfid_uid,)).fetchone()
                if existing:
                    raise InventoryError("Diese RFID-Spule ist bereits im Filamentlager.")
        with self.connect() as db:
            # Product identity belongs on each physical spool, not a unique filament row.
            cur=db.execute("""INSERT INTO filaments(inventory_number,manufacturer,name,material,color_name,color_hex,series,is_bambu)
                              VALUES(NULL,'Bambu Lab',?,?,?,?,?,1)""",
                           (name,material,color_name,color_hex,series))
            fid=cur.lastrowid
            spool=db.execute("""INSERT INTO spools(filament_id,rfid_uid,bambu_tray_uuid,bambu_profile_code,bambu_variant_code)
                                VALUES(?,?,?,?,?)""",(fid,rfid_uid,tray_uuid,profile,variant))
            return spool.lastrowid

    def add_filament(self, data):
        name=str(data.get("name","")).strip()
        if not name: raise InventoryError("Filamentname fehlt.")
        number=str(data.get("inventory_number","")).strip() or None
        if number and not re.fullmatch(r"(?:F)?\d{3,5}", number): raise InventoryError("Inventarnummer muss 3 bis 5 Ziffern haben.")
        code=str(data.get("bambu_profile_code","")).strip() or None
        with self.connect() as db:
            cur=db.execute("""INSERT INTO filaments(inventory_number,manufacturer,name,material,color_name,color_hex,bambu_profile_code,is_bambu)
              VALUES(?,?,?,?,?,?,?,?)""",(number,str(data.get("manufacturer","")).strip(),name,
              str(data.get("material","")).strip(),str(data.get("color_name","")).strip(),
              str(data.get("color_hex","")).strip().lstrip("#").upper(),code,1 if data.get("is_bambu") else 0))
            return cur.lastrowid
    def add_spool(self, data):
        fid=int(data.get("filament_id",0))
        initial=float(data.get("initial_weight",1000))
        remaining=float(data.get("remaining_weight",initial))
        if initial<=0 or remaining<0 or remaining>initial: raise InventoryError("Spulengewicht ist ungültig.")
        uid=normalize_uid(data.get("rfid_uid"))
        tray_uuid=normalize_uid(data.get("bambu_tray_uuid"))
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM filaments WHERE id=?",(fid,)).fetchone(): raise InventoryError("Filament nicht gefunden.")
            cur=db.execute("INSERT INTO spools(filament_id,initial_weight,remaining_weight,rfid_uid,bambu_tray_uuid,notes) VALUES(?,?,?,?,?,?)",
                           (fid,initial,remaining,uid,tray_uuid,str(data.get("notes","")).strip()))
            return cur.lastrowid
    def assign(self, device, ams, slot, spool_id):
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM spools WHERE id=? AND active=1",(spool_id,)).fetchone(): raise InventoryError("Spule nicht gefunden.")
            db.execute("""INSERT INTO slot_assignments(device_id,ams_id,slot_id,spool_id) VALUES(?,?,?,?)
              ON CONFLICT(device_id,ams_id,slot_id) DO UPDATE SET spool_id=excluded.spool_id""",(device,ams,slot,spool_id))
    def unassign(self, device, ams, slot):
        with self.connect() as db: db.execute("DELETE FROM slot_assignments WHERE device_id=? AND ams_id=? AND slot_id=?",(device,ams,slot))
    def match(self, device, ams_data):
        spools=self.spools()
        result=[]
        units=ams_data.get("ams",[]) if isinstance(ams_data,dict) else []
        with self.connect() as db:
            assignments={(r["ams_id"],r["slot_id"]):r["spool_id"] for r in db.execute(
                "SELECT ams_id,slot_id,spool_id FROM slot_assignments WHERE device_id=?",(device,))}
        for ui,unit in enumerate(units if isinstance(units,list) else []):
            if not isinstance(unit,dict): continue
            for si,tray in enumerate(unit.get("tray") or []):
                if not isinstance(tray,dict): continue
                aid=str(unit.get("id",ui)); sid=str(tray.get("id",si))
                uid=normalize_uid(tray.get("tag_uid"))
                tray_uuid=normalize_uid(tray.get("tray_uuid"))
                code=str(tray.get("tray_info_idx") or "").strip().upper()
                raw_name=str(tray.get("tray_id_name") or "").strip()
                variant=raw_name.rsplit("-",1)[-1].upper() if "-" in raw_name else ""
                color_hex=_normalize_color(tray.get("tray_color") or ((tray.get("cols") or [""])[0]))
                item={"ams_id":aid,"slot_id":sid,"tag_uid":uid,"tray_uuid":tray_uuid,
                      "profile_code":code or None,"variant_code":variant or None,
                      "status":"unmatched","spool":None}
                if tray.get("state")==9:
                    item["status"]="empty"; result.append(item); continue
                match=None; method=None
                # Explicit user assignment wins over inferred matches.
                assigned_id=assignments.get((aid,sid))
                if assigned_id:
                    match=next((s for s in spools if s.get("id")==assigned_id),None)
                    if match: method="manual_assignment"
                # A Bambu tray UUID identifies the physical Bambu spool.
                # If it is present but not in inventory, do not fall back to a
                # generic profile mapping that could incorrectly select a foreign spool.
                if not match and tray_uuid:
                    hits=[s for s in spools if s.get("bambu_tray_uuid")==tray_uuid]
                    if len(hits)==1: match=hits[0]; method="bambu_tray_uuid"
                    elif len(hits)>1: item["status"]="ambiguous"
                # RFID identifies a physical roll when no Bambu tray UUID is available.
                if not match and not tray_uuid and uid:
                    hits=[s for s in spools if s.get("rfid_uid")==uid]
                    if len(hits)==1: match=hits[0]; method="rfid"
                    elif len(hits)>1: item["status"]="ambiguous"
                # An explicit profile mapping on a foreign spool is a user decision.
                # It must win over inferred variant/color filters, which can differ
                # between Bambu's AMS metadata and third-party spool records.
                # map_profile_code() enforces uniqueness for foreign spools.
                if not match and not tray_uuid and item["status"]!="ambiguous" and code:
                    manual_candidates=[s for s in spools
                                       if not s.get("is_bambu")
                                       and str(s.get("bambu_profile_code") or "").upper()==code]
                    if len(manual_candidates)==1:
                        match=manual_candidates[0]; method="manual_profile_code"
                    elif len(manual_candidates)>1:
                        item["status"]="ambiguous"
                    # Keep the stricter inferred match for all non-manual cases.
                    if not match and item["status"]!="ambiguous":
                        candidates=[s for s in spools
                                    if str(s.get("bambu_profile_code") or "").upper()==code]
                        if variant:
                            candidates=[s for s in candidates
                                        if str(s.get("bambu_variant_code") or "").upper()==variant]
                        if color_hex:
                            candidates=[s for s in candidates
                                        if _normalize_color(s.get("color_hex"))==color_hex]
                        if len(candidates)==1: match=candidates[0]; method="bambu_profile_variant_color"
                        elif len(candidates)>1: item["status"]="ambiguous"
                if match:
                    item["status"]="matched"; item["match_method"]=method
                    item["spool"]={k:match.get(k) for k in ("id","inventory_number","manufacturer","name","material","color_name","color_hex","remaining_weight","initial_weight","is_bambu")}
                result.append(item)
        return result

def _normalize_color(value):
    """Normalize AMS/catalog colors to uppercase RRGGBB; ignore alpha."""
    raw=str(value or "").strip().lstrip("#").upper()
    if len(raw)==8: raw=raw[:6]
    return raw if re.fullmatch(r"[0-9A-F]{6}",raw) else None

def normalize_uid(value: Any):
    if not isinstance(value,str): return None
    uid=re.sub(r"[:\s-]","",value).upper()
    return uid if uid and re.fullmatch(r"[0-9A-F]+",uid) and set(uid)!={"0"} else None
