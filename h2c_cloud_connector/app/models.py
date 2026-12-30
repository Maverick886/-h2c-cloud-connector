"""Read weight and print time of a model page (MakerWorld, Printables).

Only the model number is taken from the entered link. Requests go to fixed
addresses, so a link can never point Roger at another server.
"""
import re
from urllib.parse import urlparse

import requests

MAKERWORLD_API = "https://api.bambulab.com/v1/design-service/design/"
PRINTABLES_API = "https://api.printables.com/graphql/"
HEADERS = {"User-Agent": "Roger-Filament-Manager/1.18", "Accept": "application/json"}
PRINTER = "H2C"
MAX_GROUPS, MAX_PARTS, MAX_STL = 30, 60, 60 * 1024 * 1024
PRINTABLES_QUERY = """query ($id: ID!) { print(id: $id) { id name stls { id name fileSize }
  gcodes { id name printDuration weight material { name } printer { name } } } }"""
PRINTABLES_LINK = """mutation ($printId: ID!, $source: DownloadSourceEnum!, $files: [DownloadFileInput!]) {
  getDownloadLink(printId: $printId, source: $source, files: $files) { ok output { link files { id link } } } }"""


class ModelError(ValueError):
    """A message for the user."""


def parse_link(text):
    """Return (site, model id, profile id or None). The text may surround the link."""
    found = re.search(r"(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}/\S*", str(text or "")[:2000], re.I)
    if not found:
        raise ModelError("Bitte einen Link zu einem Modell einfügen.")
    raw = found.group(0)
    link = urlparse(raw if "://" in raw else "https://" + raw)
    host = (link.hostname or "").lower().removeprefix("www.")
    if host in ("makerworld.com", "makerworld.com.cn"):
        number = re.search(r"/models/(\d{1,12})(?!\d)", link.path)
        profile = re.search(r"profileId-(\d{1,15})", link.fragment)
        if number:
            return "makerworld", number.group(1), profile.group(1) if profile else None
    elif host == "printables.com":
        number = re.search(r"/model/(\d{1,12})(?!\d)", link.path)
        if number:
            return "printables", number.group(1), None
    else:
        raise ModelError("Diese Seite lässt Roger nicht direkt an die Daten. Lade dort die Dateien herunter und wähle die STL oder ZIP unten aus.")
    raise ModelError("In dem Link steckt kein Modell. Bitte den Link der Modellseite kopieren.")


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if 0 < number < 1e7 else 0.0


def _text(value, fallback=""):
    return str(value or "").strip()[:120] or fallback


def _request(method, url, **options):
    try:
        reply = requests.request(method, url, timeout=25, allow_redirects=False, headers=HEADERS, **options)
    except requests.RequestException as exc:
        raise ModelError("Die Modellseite antwortet gerade nicht. Bitte später noch mal versuchen.") from exc
    if reply.status_code == 404:
        raise ModelError("Dieses Modell gibt es nicht oder es ist nicht öffentlich.")
    if reply.status_code != 200:
        raise ModelError(f"Die Modellseite gibt die Daten gerade nicht heraus (HTTP {reply.status_code}).")
    try:
        data = reply.json()
    except ValueError as exc:
        raise ModelError("Die Modellseite hat unerwartet geantwortet.") from exc
    if not isinstance(data, dict):
        raise ModelError("Die Modellseite hat unerwartet geantwortet.")
    return data


def makerworld(data, profile=None):
    if not data.get("id"):
        raise ModelError("Dieses Modell gibt es nicht oder es ist nicht öffentlich.")
    groups, chosen = [], 0
    for instance in (data.get("instances") or [])[:MAX_GROUPS]:
        extra = instance.get("extention") or {}
        info = extra.get("modelInfo") or {}
        printer = (info.get("compatibility") or {}).get("devProductName")
        for other in extra.get("otherCompatibilityModelInfo") or []:
            if other.get("devProductName") == PRINTER:
                info, printer = other.get("modelInfo") or info, PRINTER
        parts = []
        for plate in (info.get("plates") or [])[:MAX_PARTS]:
            filaments = [{"material": _text(f.get("type"), "PLA").upper(), "grams": _number(f.get("usedG"))}
                         for f in plate.get("filaments") or []]
            filaments = [f for f in filaments if f["grams"]]
            if not filaments and _number(plate.get("weight")):
                filaments = [{"material": "PLA", "grams": _number(plate["weight"])}]
            if filaments:
                parts.append({"label": _text(plate.get("name"), f"Platte {plate.get('index') or len(parts) + 1}"),
                              "filaments": filaments, "hours": round(_number(plate.get("prediction")) / 3600, 3)})
        if not parts:
            continue
        if profile and str(instance.get("profileId")) == profile or (not profile and instance.get("isDefault")):
            chosen = len(groups)
        groups.append({"label": _text(instance.get("title"), "Druckprofil"), "printer": _text(printer),
                       "select": "all", "parts": parts})
    return {"title": _text(data.get("title"), "Modell"), "site": "MakerWorld", "chosen": chosen, "groups": groups}


def printables(data):
    model = (data.get("data") or {}).get("print")
    if not model:
        raise ModelError("Dieses Modell gibt es nicht oder es ist nicht öffentlich.")
    ready = [{"label": _text(g.get("name"), "Druckdatei"), "printer": _text((g.get("printer") or {}).get("name")),
              "filaments": [{"material": _text((g.get("material") or {}).get("name"), "PLA").upper(),
                             "grams": _number(g.get("weight"))}],
              "hours": _number(g.get("printDuration"))}
             for g in (model.get("gcodes") or [])[:MAX_PARTS] if _number(g.get("weight"))]
    files = [{"label": _text(s.get("name"), "STL"), "file": f"{model['id']}/{s['id']}"}
             for s in (model.get("stls") or [])[:MAX_PARTS] if str(s.get("name") or "").lower().endswith(".stl")
             and _number(s.get("fileSize")) <= MAX_STL]
    groups = []
    if files:
        groups.append({"label": "Einzelteile (geschätzt)", "printer": "", "select": "one", "parts": files})
    if ready:
        groups.append({"label": "Fertige Druckdateien", "printer": "", "select": "one", "parts": ready})
    return {"title": _text(model.get("name"), "Modell"), "site": "Printables",
            "chosen": len(groups) - 1 if ready else 0, "groups": groups}


def load(text):
    site, number, profile = parse_link(text)
    if site == "makerworld":
        result = makerworld(_request("GET", MAKERWORLD_API + number), profile)
    else:
        result = printables(_request("POST", PRINTABLES_API, json={"query": PRINTABLES_QUERY, "variables": {"id": number}}))
    if not result["groups"]:
        raise ModelError("Zu diesem Modell gibt es keine Gewichtsangaben. Lade die STL herunter und wähle sie unten aus.")
    return result


def printables_file(reference):
    """Fetch one STL of a Printables model."""
    match = re.fullmatch(r"(\d{1,12})/(\d{1,12})", str(reference or ""))
    if not match:
        raise ModelError("Unbekannte Datei.")
    manual = "Printables gibt die Datei nicht direkt heraus. Lade die STL dort herunter und wähle sie unten aus."
    data = _request("POST", PRINTABLES_API, json={"query": PRINTABLES_LINK, "variables": {
        "printId": match[1], "source": "model_detail", "files": [{"fileType": "stl", "ids": [match[2]]}]}})
    output = ((data.get("data") or {}).get("getDownloadLink") or {}).get("output") or {}
    link = output.get("link") or next((f.get("link") for f in output.get("files") or [] if f.get("link")), "")
    target = urlparse(str(link))
    if target.scheme != "https" or not (target.hostname or "").endswith(".printables.com"):
        raise ModelError(manual)
    try:
        with requests.get(link, timeout=60, stream=True, allow_redirects=False, headers=HEADERS) as reply:
            if reply.status_code != 200:
                raise ModelError(manual)
            content = bytearray()
            for block in reply.iter_content(262144):
                content += block
                if len(content) > MAX_STL:
                    raise ModelError("Die STL ist zu groß (über 60 MB).")
    except requests.RequestException as exc:
        raise ModelError(manual) from exc
    return bytes(content)
