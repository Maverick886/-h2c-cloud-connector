import tempfile
import unittest
from pathlib import Path
from app.inventory import InventoryStore, normalize_uid, InventoryError

class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=InventoryStore(str(Path(self.tmp.name)/"inventory.db"))
    def tearDown(self):
        self.tmp.cleanup()
    def test_inventory_number_and_spool(self):
        fid=self.store.add_filament({"inventory_number":"101","manufacturer":"Test","name":"PLA Black","material":"PLA"})
        sid=self.store.add_spool({"filament_id":fid,"initial_weight":1000,"remaining_weight":750})
        self.assertEqual(self.store.spools()[0]["id"],sid)
        self.assertEqual(self.store.spools()[0]["remaining_weight"],750)
    def test_create_item_one_step(self):
        sid=self.store.create_item({"number":"101","manufacturer":"Bambu Lab","material":"PLA"})
        spool=self.store.spools()[0]
        self.assertEqual(spool["id"],sid)
        self.assertEqual(spool["inventory_number"],"101")
        self.assertEqual(spool["manufacturer"],"Bambu Lab")
        self.assertEqual(spool["material"],"PLA")
        self.assertEqual(spool["remaining_weight"],1000)
    def test_create_item_requires_three_fields(self):
        with self.assertRaises(InventoryError):
            self.store.create_item({"number":"102","manufacturer":"Bambu Lab"})
    def test_update_item(self):
        sid=self.store.create_item({"number":"101","manufacturer":"Bambu Lab","material":"PLA"})
        self.store.update_item(sid,{"number":"F0007","manufacturer":"Overture","material":"PETG"})
        item=self.store.spools()[0]
        self.assertEqual((item["inventory_number"],item["manufacturer"],item["material"]),("F0007","Overture","PETG"))
    def test_delete_item_removes_spool_filament_and_assignments(self):
        sid=self.store.create_item({"number":"101","manufacturer":"Bambu Lab","material":"PLA"})
        self.store.assign("printer-1","0","0",sid)
        self.store.delete_item(sid)
        self.assertEqual(self.store.spools(),[])
        self.assertEqual(self.store.filaments(),[])
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM slot_assignments").fetchone()[0],0)
    def test_update_rejects_duplicate_number(self):
        first=self.store.create_item({"number":"101","manufacturer":"Bambu Lab","material":"PLA"})
        self.store.create_item({"number":"102","manufacturer":"Bambu Lab","material":"PETG"})
        with self.assertRaises(InventoryError):
            self.store.update_item(first,{"number":"102","manufacturer":"Bambu Lab","material":"PLA"})
    def test_rfid_exact_match(self):
        fid=self.store.add_filament({"name":"Bambu PLA Basic","manufacturer":"Bambu Lab","is_bambu":True})
        self.store.add_spool({"filament_id":fid,"rfid_uid":"A1:B2:C3"})
        self.assertEqual(normalize_uid("A1 B2-C3"),"A1B2C3")
        matches=self.store.match("printer-1",{"ams":[{"id":"0","tray":[{"id":"0","tag_uid":"A1B2C3"}]}]})
        self.assertEqual(matches[0]["match_method"],"rfid")



    def test_backfill_translates_existing_english_bambu_color_names(self):
        sid=self.store.add_bambu_spool({"name":"Mistletoe Green","color_name":"Mistletoe Green",
            "material":"PLA Basic","bambu_profile_code":"A00","bambu_variant_code":"G2"})
        changed=self.store.backfill_bambu_catalog({"A00-G2":{
            "color_name":"Mistletoe Green","product":"PLA Basic","material":"PLA",
            "color_hex":"3F8E43FF"}})
        spool=next(x for x in self.store.spools() if x["id"]==sid)
        self.assertEqual(changed,1)
        self.assertEqual(spool["name"],"Mistelzweig-Grün")
        self.assertEqual(spool["color_name"],"Mistelzweig-Grün")

    def test_backfill_translates_existing_color_without_rfid_catalog_match(self):
        sid=self.store.add_bambu_spool({"name":"Mistletoe Green","color_name":"Mistletoe Green",
            "material":"PLA Basic","bambu_profile_code":"UNKNOWN","bambu_variant_code":"X1"})
        changed=self.store.backfill_bambu_catalog({})
        spool=next(x for x in self.store.spools() if x["id"]==sid)
        self.assertEqual(changed,1)
        self.assertEqual(spool["name"],"Mistelzweig-Grün")
        self.assertEqual(spool["color_name"],"Mistelzweig-Grün")
        self.assertEqual(spool["material"],"PLA BASIC")

    def test_backfill_uses_stored_full_rfid_id_not_ams_profile_code(self):
        sid=self.store.add_bambu_spool({"name":"A00-G2","color_name":"A00-G2","material":"PLA",
            "bambu_profile_code":"GFA00","bambu_variant_code":"G2"})
        changed=self.store.backfill_bambu_catalog({"A00-G2":{
            "color_name":"Mistelzweig-Grün","product":"PLA Basic","material":"PLA",
            "color_hex":"3F8E43FF"}})
        spool=next(x for x in self.store.spools() if x["id"]==sid)
        self.assertEqual(changed,1)
        self.assertEqual(spool["name"],"Mistelzweig-Grün")
        self.assertEqual(spool["color_name"],"Mistelzweig-Grün")
        self.assertEqual(spool["material"],"PLA Basic")

    def test_backfill_bambu_catalog_repairs_raw_variant_name_only(self):
        sid=self.store.add_bambu_spool({"name":"A00-G2","color_name":"A00-G2","material":"PLA",
            "bambu_profile_code":"A00","bambu_variant_code":"G2"})
        changed=self.store.backfill_bambu_catalog({"A00-G2":{
            "color_name":"Mistelzweig-Grün","product":"PLA Basic","material":"PLA",
            "color_hex":"3F8E43FF"}})
        self.assertEqual(changed,1)
        spool=next(x for x in self.store.spools() if x["id"]==sid)
        self.assertEqual(spool["name"],"Mistelzweig-Grün")
        self.assertEqual(spool["color_name"],"Mistelzweig-Grün")
        self.assertEqual(spool["material"],"PLA Basic")
        self.assertEqual(spool["color_hex"],"3F8E43FF")

    def test_backfill_does_not_overwrite_custom_bambu_names(self):
        sid=self.store.add_bambu_spool({"name":"My custom spool label","color_name":"My green",
            "material":"PLA","bambu_profile_code":"A00","bambu_variant_code":"G2"})
        changed=self.store.backfill_bambu_catalog({"A00-G2":{
            "color_name":"Mistelzweig-Grün","product":"PLA Basic","material":"PLA",
            "color_hex":"3F8E43FF"}})
        spool=next(x for x in self.store.spools() if x["id"]==sid)
        self.assertEqual(spool["name"],"My custom spool label")
        self.assertEqual(spool["color_name"],"My green")
        self.assertEqual(spool["material"],"PLA Basic")
        self.assertEqual(changed,1)

    def test_bambu_profile_variant_color_does_not_identify_physical_spool(self):
        self.store.add_bambu_spool({"name":"PLA Matte Elfenbeinweiß","color_name":"Elfenbeinweiß","material":"PLA Matte",
            "color_hex":"FFFFFFFF","bambu_profile_code":"GFA01","bambu_variant_code":"W2"})
        matches=self.store.match("printer-1",{"ams":[{"id":"0","tray":[{"id":"1","tray_info_idx":"GFA01",
            "tray_id_name":"GFA01-W2","tray_color":"FFFFFFFF"}]}]})
        self.assertEqual(matches[0]["status"],"unmatched")
        self.assertIsNone(matches[0]["spool"])

    def test_duplicate_bambu_profiles_do_not_create_physical_identity(self):
        data={"name":"PLA Matte Elfenbeinweiß","color_name":"Elfenbeinweiß","material":"PLA Matte",
              "color_hex":"FFFFFFFF","bambu_profile_code":"GFA01","bambu_variant_code":"W2"}
        self.store.add_bambu_spool(data)
        self.store.add_bambu_spool(data)
        matches=self.store.match("printer-1",{"ams":[{"id":"0","tray":[{"id":"1","tray_info_idx":"GFA01",
            "tray_id_name":"GFA01-W2","tray_color":"FFFFFFFF"}]}]})
        self.assertEqual(matches[0]["status"],"unmatched")
        self.assertIsNone(matches[0]["spool"])

    def test_manual_slot_assignment_precedes_inference(self):
        data={"name":"PLA Matte Elfenbeinweiß","color_name":"Elfenbeinweiß","material":"PLA Matte",
              "color_hex":"FFFFFFFF","bambu_profile_code":"GFA01","bambu_variant_code":"W2"}
        self.store.add_bambu_spool(data)
        second=self.store.add_bambu_spool(data)
        self.store.assign("printer-1","0","1",second)
        matches=self.store.match("printer-1",{"ams":[{"id":"0","tray":[{"id":"1","tray_info_idx":"GFA01",
            "tray_id_name":"GFA01-W2","tray_color":"FFFFFFFF"}]}]})
        self.assertEqual(matches[0]["spool"]["id"],second)
        self.assertEqual(matches[0]["match_method"],"manual_assignment")
    def test_bambu_tray_uuid_exact_match(self):
        fid=self.store.add_filament({"name":"Bambu PLA Matte","manufacturer":"Bambu Lab","is_bambu":True})
        self.store.add_spool({"filament_id":fid,"bambu_tray_uuid":"AABBCCDDEEFF00112233445566778899"})
        matches=self.store.match("printer-1",{"ams":[{"id":"0","tray":[{"id":"2","tray_uuid":"AABBCCDDEEFF00112233445566778899"}]}]})
        self.assertEqual(matches[0]["status"],"matched")
        self.assertEqual(matches[0]["match_method"],"bambu_tray_uuid")
        self.assertEqual(matches[0]["spool"]["manufacturer"],"Bambu Lab")
    def test_unknown_bambu_uuid_never_falls_back_to_foreign_profile(self):
        sid=self.store.create_item({"number":"110","manufacturer":"Elegoo","material":"PLA"})
        self.store.map_profile_code(sid,"GFA01")
        matches=self.store.match("printer-1",{"ams":[{"id":"1","tray":[{"id":"2",
            "tray_uuid":"11223344556677889900AABBCCDDEEFF","tray_info_idx":"GFA01"}]}]})
        self.assertEqual(matches[0]["status"],"unmatched")
        self.assertIsNone(matches[0]["spool"])
    def test_foreign_filament_profile_code_is_not_an_automatic_identity(self):
        sid=self.store.create_item({"number":"102","manufacturer":"Overture","material":"PLA"})
        self.store.map_profile_code(sid,"Pa304e06")
        matches=self.store.match("printer-1",{"ams":[{"id":"0","tray":[{"id":"0","tray_info_idx":"Pa304e06"}]}]})
        self.assertEqual(matches[0]["status"],"unmatched")
        self.assertIsNone(matches[0]["spool"])

    def test_foreign_profile_mapping_does_not_override_inventory_number_matching(self):
        sid=self.store.create_item({"number":"103","manufacturer":"Overture","material":"PLA"})
        self.store.map_profile_code(sid,"Pa304e06")
        matches=self.store.match("printer-1",{"ams":[{"id":"0","tray":[{"id":"0",
            "tray_info_idx":"Pa304e06","tray_id_name":"DIFFERENT-VARIANT","tray_color":"FF0000"}]}]})
        self.assertEqual(matches[0]["status"],"unmatched")
        self.assertIsNone(matches[0]["spool"])


    def test_foreign_filament_matches_exact_inventory_number_in_printer_label(self):
        sid=self.store.create_item({"number":"102","manufacturer":"Overture","material":"PLA"})
        matches=self.store.match("printer-1",{"ams":[{"id":"0","tray":[{"id":"0",
            "tray_id_name":"Overture PLA 102","tray_type":"PLA"}]}]})
        self.assertEqual(matches[0]["status"],"matched")
        self.assertEqual(matches[0]["spool"]["id"],sid)
        self.assertEqual(matches[0]["match_method"],"inventory_number")

    def test_foreign_inventory_number_match_requires_complete_token(self):
        self.store.create_item({"number":"102","manufacturer":"Overture","material":"PLA"})
        for label in ("Overture PLA 1102","ABC102X","Overture PLA 1020"):
            with self.subTest(label=label):
                matches=self.store.match("printer-1",{"ams":[{"id":"0","tray":[{"id":"0",
                    "tray_id_name":label}]}]})
                self.assertEqual(matches[0]["status"],"unmatched")

    def test_profile_code_cannot_be_assigned_twice_to_foreign_spools(self):
        first=self.store.create_item({"number":"102","manufacturer":"Overture","material":"PLA"})
        second=self.store.create_item({"number":"103","manufacturer":"Overture","material":"PLA"})
        self.store.map_profile_code(first,"Pa304e06")
        with self.assertRaises(InventoryError):
            self.store.map_profile_code(second,"Pa304e06")

    def test_same_profile_code_is_allowed_on_multiple_native_bambu_spools(self):
        data={"name":"PLA Basic Rot","material":"PLA","series":"Basic","bambu_profile_code":"GFA00"}
        first=self.store.add_bambu_spool(data)
        second=self.store.add_bambu_spool(data)
        self.store.map_profile_code(first,"GFA00")
        self.store.map_profile_code(second,"GFA00")
        self.assertEqual(sum(x["bambu_profile_code"]=="GFA00" for x in self.store.spools()),2)
    def test_invalid_weight_rejected(self):
        fid=self.store.add_filament({"name":"PLA"})
        with self.assertRaises(InventoryError):
            self.store.add_spool({"filament_id":fid,"initial_weight":500,"remaining_weight":600})

    def test_bambu_spool_import_has_no_inventory_number_and_keeps_metadata(self):
        sid=self.store.add_bambu_spool({"name":"Mistelzweig-Grün","material":"PLA","series":"Basic",
            "color_hex":"82916D","bambu_profile_code":"GFA00",
            "bambu_tray_uuid":"AABBCCDDEEFF00112233445566778899"})
        item=self.store.spools()[0]
        self.assertEqual(item["id"],sid)
        self.assertIsNone(item["inventory_number"])
        self.assertEqual(item["name"],"Mistelzweig-Grün")
        self.assertEqual(item["material"],"PLA")
        self.assertEqual(item["series"],"Basic")
        self.assertEqual(item["bambu_profile_code"],"GFA00")
        self.assertEqual(item["is_bambu"],1)
    def test_bambu_spool_import_rejects_duplicate_tray_uuid(self):
        data={"name":"Mistelzweig-Grün","material":"PLA","series":"Basic",
              "bambu_tray_uuid":"AABBCCDDEEFF00112233445566778899"}
        self.store.add_bambu_spool(data)
        with self.assertRaises(InventoryError):
            self.store.add_bambu_spool(data)
    def test_bambu_spools_with_same_profile_can_be_imported(self):
        data={"name":"PLA Basic Rot","material":"PLA","series":"Basic","bambu_profile_code":"GFA00"}
        self.store.add_bambu_spool(data)
        self.store.add_bambu_spool(data)
        self.assertEqual(len(self.store.spools()),2)
        self.assertEqual(sum(bool(x["bambu_profile_code"]) for x in self.store.spools()),2)

if __name__=="__main__":
    unittest.main()
