"""Local SQLite filament and spool inventory. No external inventory service."""
from __future__ import annotations
import json, re, sqlite3, threading
from pathlib import Path
from typing import Any

# Marks imported Bambu rolls whose RFID identity is still unknown.
IMPORT_NOTE = "excel-import"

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
            if "product_name" not in filament_columns:
                db.execute("ALTER TABLE filaments ADD COLUMN product_name TEXT NOT NULL DEFAULT ''")
            if "product_url" not in filament_columns:
                db.execute("ALTER TABLE filaments ADD COLUMN product_url TEXT NOT NULL DEFAULT ''")
            if "finish" not in filament_columns:
                db.execute("ALTER TABLE filaments ADD COLUMN finish TEXT NOT NULL DEFAULT ''")
            if "product_image" not in filament_columns:
                db.execute("ALTER TABLE filaments ADD COLUMN product_image TEXT NOT NULL DEFAULT ''")
            if "seen" not in {row["name"] for row in db.execute("PRAGMA table_info(slot_assignments)")}:
                # Printer data of the slot at the time of the assignment (JSON).
                db.execute("ALTER TABLE slot_assignments ADD COLUMN seen TEXT")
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
              f.product_name, f.product_url, f.finish, f.product_image,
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
    def _product_values(self, data):
        color_name=str(data.get("color_name","")).strip()[:80]
        color_hex=str(data.get("color_hex","")).strip().lstrip("#").upper()
        if color_hex and not re.fullmatch(r"[0-9A-F]{6}", color_hex):
            raise InventoryError("Farbwert muss ein gültiger HEX-Code sein.")
        product_name=str(data.get("product_name","")).strip()[:120]
        product_url=str(data.get("product_url","")).strip()[:500]
        if product_url and not re.match(r"^https?://", product_url, re.I):
            raise InventoryError("Produktlink muss mit http:// oder https:// beginnen.")
        finish=str(data.get("finish","")).strip()[:80]
        image=str(data.get("product_image","")).strip()
        if image and (not image.startswith("data:image/") or len(image)>4_200_000):
            raise InventoryError("Produktbild ist ungültig oder zu groß (max. 3 MB).")
        return color_name,color_hex,product_name,product_url,finish,image

    def create_item(self, data):
        number=str(data.get("number", data.get("inventory_number",""))).strip()
        manufacturer=str(data.get("manufacturer","")).strip()
        material=str(data.get("material","")).strip().upper()
        if not number: raise InventoryError("Nummer fehlt.")
        if len(number)>32: raise InventoryError("Die Nummer darf höchstens 32 Zeichen haben.")
        if not manufacturer: raise InventoryError("Hersteller fehlt.")
        if not material: raise InventoryError("Material fehlt.")
        color_name,color_hex,product_name,product_url,finish,image=self._product_values(data)
        try:
            with self.connect() as db:
                cur=db.execute("""INSERT INTO filaments(inventory_number,manufacturer,name,material,color_name,color_hex,product_name,product_url,finish,product_image,is_bambu)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(number,manufacturer,number,material,color_name,color_hex,product_name,product_url,finish,image,1 if manufacturer.lower()=="bambu lab" else 0))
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
        color_name,color_hex,product_name,product_url,finish,image=self._product_values(data)
        try:
            with self.connect() as db:
                row=db.execute("SELECT filament_id FROM spools WHERE id=? AND active=1",(spool_id,)).fetchone()
                if not row: raise InventoryError("Spule wurde nicht gefunden.")
                if not image:
                    existing=db.execute("SELECT product_image FROM filaments WHERE id=?",(row["filament_id"],)).fetchone()
                    image=existing["product_image"] if existing else ""
                db.execute("""UPDATE filaments SET inventory_number=?, manufacturer=?, name=?, material=?, is_bambu=?,
                              color_name=?,color_hex=?,product_name=?,product_url=?,finish=?,product_image=? WHERE id=?""",
                           (number,manufacturer,number,material,1 if manufacturer.lower()=="bambu lab" else 0,
                            color_name,color_hex,product_name,product_url,finish,image,row["filament_id"]))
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
        """Localize known Bambu colors even when an RFID catalog match is unavailable."""
        from app.bambu_catalog import GERMAN_COLOR_NAMES, german_color_name

        updated = 0
        legacy_names = {key.upper() for key in GERMAN_COLOR_NAMES}
        legacy_names.update(value.upper() for value in GERMAN_COLOR_NAMES.values())
        with self.connect() as db:
            rows = db.execute("""SELECT s.id, s.bambu_profile_code, s.bambu_variant_code,
                                      f.id AS filament_id, f.name, f.material,
                                      f.color_name, f.color_hex
                               FROM spools s JOIN filaments f ON f.id=s.filament_id
                               WHERE s.active=1 AND f.is_bambu=1""").fetchall()
            for row in rows:
                profile = str(row["bambu_profile_code"] or "").strip().upper()
                variant = str(row["bambu_variant_code"] or "").strip().upper()
                stored_name = str(row["name"] or "").strip().upper()
                variant_id = stored_name if stored_name in catalog else ""
                if not variant_id and profile and variant:
                    variant_id = profile + "-" + variant
                item = catalog.get(variant_id) or {}

                name = row["name"] or ""
                color_name = row["color_name"] or ""
                material = row["material"] or ""
                color_hex = row["color_hex"] or ""

                # Translate exact known catalog color names in existing records
                # independently of RFID lookup. Never rewrite custom labels.
                if name.strip().upper() in legacy_names:
                    name = german_color_name(name)
                if color_name.strip().upper() in legacy_names:
                    color_name = german_color_name(color_name)

                catalog_color = german_color_name(item.get("color_name") or "").strip()
                if catalog_color:
                    old_ids = {variant_id.upper(), variant_id.replace("-", " ").upper()}
                    if not name or name.strip().upper() in old_ids:
                        name = catalog_color
                    if not color_name or color_name.strip().upper() in old_ids:
                        color_name = catalog_color

                product = str(item.get("product") or item.get("material") or "").strip()
                if product and (not material or material.strip().upper() == str(item.get("material") or "").strip().upper()):
                    material = product
                catalog_hex = str(item.get("color_hex") or "").strip().lstrip("#").upper()
                if not color_hex and catalog_hex:
                    color_hex = catalog_hex

                old_values = (row["name"], row["color_name"], row["material"], row["color_hex"])
                new_values = (name, color_name, material, color_hex)
                if new_values != old_values:
                    db.execute("""UPDATE filaments SET name=?, color_name=?, material=?, color_hex=?
                                  WHERE id=?""",
                               (*new_values, row["filament_id"]))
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
            if tray_uuid or rfid_uid:
                completed=self._complete_imported(db,material,color_name,color_hex,rfid_uid,tray_uuid,profile,variant,series)
                if completed:
                    return completed
            # Product identity belongs on each physical spool, not a unique filament row.
            cur=db.execute("""INSERT INTO filaments(inventory_number,manufacturer,name,material,color_name,color_hex,series,is_bambu)
                              VALUES(NULL,'Bambu Lab',?,?,?,?,?,1)""",
                           (name,material,color_name,color_hex,series))
            fid=cur.lastrowid
            spool=db.execute("""INSERT INTO spools(filament_id,rfid_uid,bambu_tray_uuid,bambu_profile_code,bambu_variant_code)
                                VALUES(?,?,?,?,?)""",(fid,rfid_uid,tray_uuid,profile,variant))
            return spool.lastrowid

    @staticmethod
    def _bambu_key(material, color_name, color_hex):
        color=(_normalize_color(color_hex) or str(color_name or "").strip().upper())
        return str(material or "").strip().upper(), color

    def import_rows(self, rows, include_bambu=False, commit=False):
        """Add rows that are not stored yet. Existing spools are never changed."""
        with self.connect() as db:
            stored=db.execute("""SELECT f.inventory_number,f.material,f.color_name,f.color_hex,f.is_bambu
                                 FROM filaments f""").fetchall()
            numbers={str(r["inventory_number"]).strip().upper() for r in stored if r["inventory_number"]}
            colors={self._bambu_key(r["material"],r["color_name"],r["color_hex"]) for r in stored if r["is_bambu"]}
            new,existing=[],[]
            for row in rows:
                if row["is_bambu"]:
                    known=self._bambu_key(row["material"],row["color_name"],row["color_hex"]) in colors
                else:
                    known=row["number"].upper() in numbers
                (existing if known else new).append(row)
            if commit:
                for row in new:
                    bambu=row["is_bambu"]
                    if bambu and not include_bambu:
                        continue
                    # Bambu rolls carry no inventory number; RFID completes them later.
                    fid=db.execute("""INSERT INTO filaments(inventory_number,manufacturer,name,material,color_name,color_hex,product_url,finish,is_bambu)
                                      VALUES(?,?,?,?,?,?,?,?,?)""",
                                   (None if bambu else row["number"],row["manufacturer"],
                                    row["color_name"] if bambu else row["number"],row["material"],
                                    row["color_name"],row["color_hex"],row["product_url"],row["finish"],int(bambu))).lastrowid
                    db.execute("INSERT INTO spools(filament_id,notes) VALUES(?,?)",(fid,IMPORT_NOTE if bambu else ""))
            return new,existing

    def _complete_imported(self, db, material, color_name, color_hex, rfid_uid, tray_uuid, profile, variant, series):
        """Attach a scanned Bambu identity to a matching roll from the Excel import."""
        key=self._bambu_key(material,color_name,color_hex)
        rows=db.execute("""SELECT s.id,s.filament_id,f.material,f.color_name,f.color_hex
                           FROM spools s JOIN filaments f ON f.id=s.filament_id
                           WHERE s.active=1 AND f.is_bambu=1 AND s.notes=?
                             AND s.rfid_uid IS NULL AND s.bambu_tray_uuid IS NULL ORDER BY s.id""",(IMPORT_NOTE,))
        for row in rows.fetchall():
            if self._bambu_key(row["material"],row["color_name"],row["color_hex"])==key:
                db.execute("""UPDATE spools SET rfid_uid=?,bambu_tray_uuid=?,bambu_profile_code=?,
                              bambu_variant_code=?,notes='' WHERE id=?""",(rfid_uid,tray_uuid,profile,variant,row["id"]))
                db.execute("UPDATE filaments SET series=? WHERE id=?",(series,row["filament_id"]))
                return row["id"]
        return None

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
    def assign(self, device, ams, slot, spool_id, tray=None):
        """Fix a spool to a slot and remember what the printer reports there now."""
        seen=_fingerprint(tray)
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM spools WHERE id=? AND active=1",(spool_id,)).fetchone(): raise InventoryError("Spule nicht gefunden.")
            db.execute("""INSERT INTO slot_assignments(device_id,ams_id,slot_id,spool_id,seen) VALUES(?,?,?,?,?)
              ON CONFLICT(device_id,ams_id,slot_id) DO UPDATE SET spool_id=excluded.spool_id,seen=excluded.seen""",
                       (device,ams,slot,spool_id,json.dumps(seen) if seen else None))
    def unassign(self, device, ams, slot):
        with self.connect() as db: db.execute("DELETE FROM slot_assignments WHERE device_id=? AND ams_id=? AND slot_id=?",(device,ams,slot))
    def _slot_changes(self, device, aid, sid, assignment, tray):
        """Return what differs from the assigned roll, e.g. ["color"]."""
        now=_fingerprint(tray)
        if not now:
            return []  # Slot is not configured at the printer yet.
        if not assignment["seen"]:
            # Assignments without a snapshot start with the current state.
            with self.connect() as db:
                db.execute("""UPDATE slot_assignments SET seen=? WHERE device_id=? AND ams_id=? AND slot_id=?
                              AND spool_id=? AND seen IS NULL""",(json.dumps(now),device,aid,sid,assignment["spool_id"]))
            return []
        seen=json.loads(assignment["seen"])
        changes=[key for key in ("material","color","profile") if seen.get(key) and now[key] and seen[key]!=now[key]]
        # A chip that was not there before is a new roll. A missing one may just not be read yet.
        if now["chip"] and now["chip"]!=seen.get("chip"):
            changes.append("chip")
        return changes

    @staticmethod
    def _suggest(spools, tray, taken):
        """Up to three foreign spools with the reported material and a similar color."""
        now=_fingerprint(tray)
        if not now or now["chip"] or not now["color"]:
            return []
        hits=[]
        for spool in spools:
            if spool["is_bambu"] or spool["id"] in taken or _base_material(spool["material"])!=now["material"]:
                continue
            distance=_color_distance(_normalize_color(spool["color_hex"]) or _named_color(spool["color_name"]),now["color"])
            if distance is not None and distance<=MAX_COLOR_DISTANCE:
                hits.append((distance,spool["id"],spool))
        return [{k:s.get(k) for k in ("id","inventory_number","manufacturer","material","color_name")}
                for _,_,s in sorted(hits,key=lambda h:h[:2])[:3]]

    def match(self, device, ams_data):
        spools=self.spools()
        result=[]
        units=ams_data.get("ams",[]) if isinstance(ams_data,dict) else []
        with self.connect() as db:
            assignments={(r["ams_id"],r["slot_id"]):dict(r) for r in db.execute(
                "SELECT ams_id,slot_id,spool_id,seen FROM slot_assignments WHERE device_id=?",(device,))}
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
                assignment=assignments.get((aid,sid)); previous=None; changes=[]
                if assignment:
                    match=next((s for s in spools if s.get("id")==assignment["spool_id"]),None)
                    if match:
                        method="manual_assignment"
                        changes=self._slot_changes(device,aid,sid,assignment,tray)
                    if changes:
                        # Another roll seems to be loaded. Only a chip or the
                        # inventory number may identify it without asking.
                        previous,match,method=match,None,None
                # A Bambu tray UUID identifies the physical Bambu spool.
                # If it is present but not in inventory, do not fall back to a
                # generic profile mapping that could incorrectly select a foreign spool.
                if not match and tray_uuid:
                    hits=[s for s in spools if s.get("bambu_tray_uuid")==tray_uuid]
                    if len(hits)==1: match=hits[0]; method="bambu_tray_uuid"
                    elif len(hits)>1: item["status"]="ambiguous"
                # RFID is a physical-spool identifier. Try it even when the
                # printer also reports a tray UUID: firmware/cloud reports can
                # contain an unknown or stale UUID while the registered RFID is
                # still the exact known identity.
                if not match and uid:
                    hits=[s for s in spools if s.get("rfid_uid")==uid]
                    if len(hits)==1: match=hits[0]; method="rfid"
                    elif len(hits)>1: item["status"]="ambiguous"

                # Third-party spools are identified ONLY by the user's unique
                # inventory number in a human-readable AMS field. Bambu profile
                # codes, variant IDs and colors are product metadata, not spool
                # identity, and must never be used to guess a foreign spool.
                # If the printer reports an unknown physical Bambu UUID/RFID,
                # do not fall through to a coincidental number in its metadata.
                if (not match and item["status"]!="ambiguous"
                        and not tray_uuid and not uid):
                    metadata_values=[
                        str(tray.get(key) or "").strip()
                        for key in ("tray_id_name","tray_sub_brands","tray_type","ctype")
                    ]
                    candidates=[
                        s for s in spools
                        if not s.get("is_bambu")
                        and s.get("inventory_number")
                        and any(_contains_inventory_number(value, s["inventory_number"])
                                for value in metadata_values)
                    ]
                    if len(candidates)==1:
                        match=candidates[0]; method="inventory_number"
                    elif len(candidates)>1:
                        item["status"]="ambiguous"
                if match:
                    item["status"]="matched"; item["match_method"]=method
                    item["spool"]={k:match.get(k) for k in ("id","inventory_number","manufacturer","name","material","color_name","color_hex","remaining_weight","initial_weight","is_bambu")}
                elif previous and item["status"]=="unmatched":
                    taken={a["spool_id"] for a in assignments.values()}
                    item.update(status="changed",changes=changes,
                                previous_spool={k:previous.get(k) for k in ("id","inventory_number","manufacturer","material","color_name","is_bambu")},
                                suggestions=self._suggest(spools,tray,taken))
                result.append(item)
        return result

# Typical filament colors for spools that only have a German color name.
COLOR_NAMES={"SCHWARZ":"101010","WEISS":"FFFFFF","GRAU":"808080","SILBER":"B4B8BC","MARMOR":"D8D8D8","ROT":"D01818",
             "GRÜN":"109030","BLAU":"1040C0","GELB":"F8D800","ORANGE":"FF7010","BRAUN":"704020","BEIGE":"E0C8A0",
             "GOLD":"D0A030","LILA":"8030B0","VIOLETT":"8030B0","PINK":"F05090","TÜRKIS":"10B0B0"}
MAX_COLOR_DISTANCE=120


def _base_material(value):
    return (str(value or "").strip().upper().split() or [""])[0]


def _fingerprint(tray):
    """What the printer says about a slot, or None while it is not configured."""
    if not isinstance(tray,dict) or tray.get("state")==9 or not _base_material(tray.get("tray_type")):
        return None
    return {"material":_base_material(tray["tray_type"]),
            "color":_normalize_color(tray.get("tray_color") or ((tray.get("cols") or [""])[0])),
            "profile":str(tray.get("tray_info_idx") or "").strip().upper(),
            "chip":normalize_uid(tray.get("tray_uuid"))}


def _named_color(name):
    words=str(name or "").upper().replace("ẞ","SS").split()
    return next((COLOR_NAMES[w] for w in words if w in COLOR_NAMES),None)


def _color_distance(first, second):
    if not first or not second:
        return None
    return sum((int(first[i:i+2],16)-int(second[i:i+2],16))**2 for i in (0,2,4))**.5


def _contains_inventory_number(value, inventory_number):
    """Match a complete user inventory number in printer-reported text."""
    import re
    label=str(value or "").strip()
    number=str(inventory_number or "").strip()
    if not label or not number:
        return False
    # Alphanumeric boundaries prevent 102 from matching 1102 or ABC102X.
    pattern=r"(?<![A-Z0-9])"+re.escape(number)+r"(?![A-Z0-9])"
    return re.search(pattern,label,re.IGNORECASE) is not None


def _normalize_color(value):
    """Normalize AMS/catalog colors to uppercase RRGGBB; ignore alpha."""
    raw=str(value or "").strip().lstrip("#").upper()
    if len(raw)==8: raw=raw[:6]
    return raw if re.fullmatch(r"[0-9A-F]{6}",raw) else None

def normalize_uid(value: Any):
    if not isinstance(value,str): return None
    uid=re.sub(r"[:\s-]","",value).upper()
    return uid if uid and re.fullmatch(r"[0-9A-F]+",uid) and set(uid)!={"0"} else None
