import unittest
from unittest import mock

import requests

from app import models
from app.models import ModelError, load, makerworld, parse_link, printables, printables_file


def plate(index, seconds, *filaments, name=""):
    return {"index": index, "name": name, "prediction": seconds, "weight": sum(g for _, g in filaments),
            "filaments": [{"type": t, "usedG": str(g)} for t, g in filaments]}


def instance(profile, plates, other=None, **extra):
    return {"profileId": profile, "title": f"Profil {profile}", "extention": {
        "modelInfo": {"compatibility": {"devProductName": "P1S"}, "plates": plates},
        "otherCompatibilityModelInfo": other or []}, **extra}


def answer(data, status=200):
    return mock.Mock(status_code=status, json=lambda: data)


class LinkTests(unittest.TestCase):
    def test_known_links(self):
        for text, wanted in {
            "https://makerworld.com/de/models/1717122-statue?from=search#profileId-385625563": ("makerworld", "1717122", "385625563"),
            "Schau mal: https://makerworld.com/models/12 toll": ("makerworld", "12", None),
            "www.printables.com/de/model/3161-3d-benchy/files": ("printables", "3161", None)}.items():
            self.assertEqual(parse_link(text), wanted)

    def test_other_links_are_refused(self):
        for text in ("", "abc", "https://www.thingiverse.com/thing:763622", "https://makerworld.com/de/search",
                     "https://makerworld.com.evil.de/models/12", "http://192.168.2.1/models/12",
                     "https://evil.de/?x=https://makerworld.com/models/12"):
            with self.assertRaises(ModelError, msg=text):
                parse_link(text)


class ParseTests(unittest.TestCase):
    def test_makerworld_prefers_h2c_and_linked_profile(self):
        h2c = {"devProductName": "H2C", "modelInfo": {"plates": [plate(1, 7200, ("PLA", 28))]}}
        data = {"id": 1, "title": "T", "instances": [
            instance(5, [plate(1, 3600, ("PLA", 9), ("PETG", 2)), plate(2, 1800, ("PLA", 3), name="Deckel")]),
            instance(6, [plate(1, 9999, ("PLA", 30))], [h2c]), instance(7, [])]}
        result = makerworld(data, "6")
        self.assertEqual((result["chosen"], len(result["groups"])), (1, 2))
        self.assertEqual((result["groups"][1]["printer"], result["groups"][1]["parts"][0]["hours"]), ("H2C", 2))
        first = result["groups"][0]["parts"]
        self.assertEqual([p["label"] for p in first], ["Platte 1", "Deckel"])
        self.assertEqual(first[0]["filaments"], [{"material": "PLA", "grams": 9}, {"material": "PETG", "grams": 2}])

    def test_unknown_or_empty_models(self):
        with self.assertRaises(ModelError):
            makerworld({"id": 0})
        with self.assertRaises(ModelError):
            printables({"data": {"print": None}})
        with mock.patch("app.models.requests.request", return_value=answer({"id": 3, "instances": None})), self.assertRaises(ModelError):
            load("https://makerworld.com/models/3")

    def test_printables_files_and_ready_prints(self):
        result = printables({"data": {"print": {"id": "3161", "name": "3D BENCHY", "stls": [
            {"id": "49068", "name": "3dbenchy.stl", "fileSize": 11285384}, {"id": "2", "name": "x.step", "fileSize": 5}],
            "gcodes": [{"id": "1", "name": "a.gcode", "printDuration": "2.08", "weight": 11,
                        "material": {"name": "PLA"}, "printer": None}, {"id": "2", "name": "b", "weight": None}]}}})
        self.assertEqual([len(g["parts"]) for g in result["groups"]], [1, 1])
        self.assertEqual(result["groups"][0]["parts"][0]["file"], "3161/49068")
        self.assertEqual((result["chosen"], result["groups"][1]["parts"][0]["hours"]), (1, 2.08))


class RequestTests(unittest.TestCase):
    def test_errors_become_messages(self):
        for reply in (answer({}, 403), answer({}, 404), answer([])):
            with mock.patch("app.models.requests.request", return_value=reply), self.assertRaises(ModelError):
                load("https://makerworld.com/models/3")
        with mock.patch("app.models.requests.request", side_effect=requests.ConnectionError), self.assertRaises(ModelError):
            load("https://makerworld.com/models/3")

    def download(self, link):
        page = mock.MagicMock(status_code=200)
        page.__enter__.return_value = page
        page.iter_content.return_value = [b"ab", b"c"]
        reply = answer({"data": {"getDownloadLink": {"output": {"link": None, "files": [{"link": link}]}}}})
        with mock.patch("app.models.requests.request", return_value=reply), mock.patch("app.models.requests.get", return_value=page):
            return printables_file("3161/49068")

    def test_file_only_from_printables(self):
        self.assertEqual(self.download("https://files.printables.com/a.stl"), b"abc")
        for link in ("https://evil.de/a.stl", "http://files.printables.com/a.stl", "https://xprintables.com/a", None):
            with self.assertRaises(ModelError):
                self.download(link)
        with self.assertRaises(ModelError):
            printables_file("1/2/3")
        with mock.patch.object(models, "MAX_STL", 2), self.assertRaises(ModelError):
            self.download("https://files.printables.com/a.stl")


if __name__ == "__main__":
    unittest.main()
