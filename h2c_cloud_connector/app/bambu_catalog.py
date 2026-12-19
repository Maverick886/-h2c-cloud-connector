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


GERMAN_COLOR_NAMES = {
    "Absolute Black": "Tiefschwarz",
    "Alpine Green Sparkle": "Alpengrün mit Glitzer",
    "Apple Green": "Apfelgrün",
    "Apricot": "Aprikose",
    "Arctic Whisper": "Arktisches Weiß",
    "Ash Gray": "Aschgrau",
    "Aurora Purple": "Auroralila",
    "Avocado Green": "Avocadogrün",
    "Azure": "Azurblau",
    "Baby Blue": "Babyblau",
    "Bambu Green": "Bambu-Grün",
    "Beige": "Beige",
    "Black": "Schwarz",
    "Black Walnut": "Schwarze Walnuss",
    "Blaze": "Flammend",
    "Blue": "Blau",
    "Blue Gray": "Blaugrau",
    "Blue Hawaii": "Hawaii-Blau",
    "Blueberry Bubblegum": "Blaubeerrosa",
    "Bone White": "Knochenweiß",
    "Brick Red": "Ziegelrot",
    "Bright Green": "Leuchtend Grün",
    "Bronze": "Bronze",
    "Brown": "Braun",
    "Burgundy Red": "Bordeauxrot",
    "Candy Green": "Bonbongrün",
    "Candy Red": "Bonbonrot",
    "Caramel": "Karamell",
    "Champagne": "Champagner",
    "Charcoal": "Anthrazit",
    "Cherry Pink": "Kirschrosa",
    "Classic Birch": "Klassische Birke",
    "Classic Gold Sparkle": "Klassisches Gold mit Glitzer",
    "Clay Brown": "Lehmbraun",
    "Clear": "Klar",
    "Clear Black": "Transparent-Schwarz",
    "Cobalt Blue": "Kobaltblau",
    "Cobalt Blue Metallic": "Kobaltblau Metallic",
    "Cocoa Brown": "Kakaobraun",
    "Copper": "Kupfer",
    "Copper Brown Metallic": "Kupferbraun Metallic",
    "Cotton Candy Cloud": "Zuckerwatte",
    "Cream": "Creme",
    "Crimson Red Sparkle": "Karmesinrot mit Glitzer",
    "Crystal Blue": "Kristallblau",
    "Cyan": "Cyan",
    "Dark Beige": "Dunkelbeige",
    "Dark Blue": "Dunkelblau",
    "Dark Brown": "Dunkelbraun",
    "Dark Chocolate": "Zartbitterschokolade",
    "Dark Gray": "Dunkelgrau",
    "Dark Green": "Dunkelgrün",
    "Dark Ivory": "Dunkles Elfenbein",
    "Dark Red": "Dunkelrot",
    "Dawn Radiance": "Morgenglanz",
    "Desert Tan": "Wüstensand",
    "Dusk Glare": "Abendglanz",
    "Forest Green": "Waldgrün",
    "Frozen": "Eisig",
    "Gilded Rose": "Vergoldete Rose",
    "Glow Blue": "Leuchtblau",
    "Glow Green": "Leuchtgrün",
    "Glow Orange": "Leuchtorange",
    "Glow Pink": "Leuchtrosa",
    "Glow Yellow": "Leuchtgelb",
    "Gold": "Gold",
    "Grape Jelly": "Traubengelee",
    "Grass Green": "Grasgrün",
    "Gray": "Grau",
    "Green": "Grün",
    "Hot Pink": "Knallrosa",
    "Ice Blue": "Eisblau",
    "Indigo Blue": "Indigoblau",
    "Indigo Purple": "Indigolila",
    "Iridium Gold Metallic": "Iridiumgold Metallic",
    "Iris Purple": "Irislila",
    "Iron Gray Metallic": "Eisengrau Metallic",
    "Ivory White": "Elfenbeinweiß",
    "Jade White": "Jadeweiß",
    "Jeans Blue": "Jeansblau",
    "Key": "Schlüsselgelb",
    "Lake Blue": "Seeblau",
    "Latte Brown": "Lattebraun",
    "Lava Gray": "Lavagrau",
    "Lavender": "Lavendel",
    "Lavender Blue": "Lavendelblau",
    "Lemon Yellow": "Zitronengelb",
    "Light Blue": "Hellblau",
    "Light Cyan": "Helles Cyan",
    "Light Gray": "Hellgrau",
    "Light Jade": "Helles Jadegrün",
    "Lilac Purple": "Fliederlila",
    "Lime": "Limette",
    "Lime Green": "Limettengrün",
    "Magenta": "Magenta",
    "Malachite Green": "Malachitgrün",
    "Mandarin Orange": "Mandarinenorange",
    "Marine Blue": "Marineblau",
    "Maroon Red": "Kastanienrot",
    "Matcha Green": "Matchagrün",
    "Matte Beige": "Mattes Beige",
    "Mellow Yellow": "Sanftes Gelb",
    "Midnight Blaze": "Mitternachtsflamme",
    "Milky Pink": "Milchrosa",
    "Mint": "Mintgrün",
    "Mint Lime": "Minz-Limette",
    "Mistletoe Green": "Mistelzweig-Grün",
    "Misty Blue": "Nebelblau",
    "Mystic Magenta": "Mystisches Magenta",
    "Nardo Gray": "Nardograu",
    "Nature": "Natur",
    "Navy Blue": "Marineblau",
    "Nebulae": "Nebel",
    "Neon Green": "Neongrün",
    "Neon Orange": "Neonorange",
    "Ocean to Meadow": "Vom Ozean zur Wiese",
    "Ochre Yellow": "Ockergelb",
    "Olive": "Olivgrün",
    "Onyx Black Sparkle": "Onyxschwarz mit Glitzer",
    "Orange": "Orange",
    "Oxide Green Metallic": "Oxidgrün Metallic",
    "Peanut Brown": "Erdnussbraun",
    "Phantom Blue": "Phantomblau",
    "Pine Green": "Tannengrün",
    "Pink": "Rosa",
    "Pink Citrus": "Zitrusrosa",
    "Plum": "Pflaume",
    "Pumpkin Orange": "Kürbisorange",
    "Pure White": "Reinweiß",
    "Purple": "Lila",
    "Quicksilver": "Quecksilber",
    "Red": "Rot",
    "Red Granite": "Roter Granit",
    "Reflex Blue": "Reflexblau",
    "Rose Beige": "Rosé-Beige",
    "Rose Beige/Flesh": "Rosé-Beige / Hautfarbe",
    "Rose Gold": "Roségold",
    "Royal Blue": "Königsblau",
    "Royal Purple Sparkle": "Königslila mit Glitzer",
    "Sakura Pink": "Kirschblütenrosa",
    "Scarlet Red": "Scharlachrot",
    "Silver": "Silber",
    "Sky Blue": "Himmelblau",
    "Slate Gray Sparkle": "Schiefergrau mit Glitzer",
    "Solar Breeze": "Solarbrise",
    "South Beach": "Südstrand",
    "Sunflower Yellow": "Sonnenblumengelb",
    "Tangerine Yellow": "Mandarinengelb",
    "Teal": "Petrol",
    "Terracotta": "Terrakotta",
    "Titan Gray": "Titangrau",
    "Translucent Brown": "Durchscheinendes Braun",
    "Translucent Gray": "Durchscheinendes Grau",
    "Translucent Light Blue": "Durchscheinendes Hellblau",
    "Translucent Olive": "Durchscheinendes Olivgrün",
    "Translucent Orange": "Durchscheinendes Orange",
    "Translucent Pink": "Durchscheinendes Rosa",
    "Translucent Purple": "Durchscheinendes Lila",
    "Translucent Teal": "Durchscheinendes Petrol",
    "Transparent": "Transparent",
    "Turquoise": "Türkis",
    "UV Color Changing - White to Coral": "UV-Farbwechsel – Weiß zu Koralle",
    "Velvet Eclipse (Black-Red)": "Samtfinsternis (Schwarz-Rot)",
    "Vermilion Red": "Zinnoberrot",
    "Violet": "Violett",
    "Violet Purple": "Veilchenlila",
    "White": "Weiß",
    "White Marble": "Weißer Marmor",
    "White Oak": "Weiße Eiche",
    "Yellow": "Gelb"
}


def german_color_name(name):
    """Return a German display name while preserving unknown catalog labels."""
    value = str(name or "").strip()
    return GERMAN_COLOR_NAMES.get(value, value)


def resolve_bambu_color(raw_name, profile_code, variant_code, tray_hex,
                        rfid_catalog, profile_catalog):
    """Prefer exact RFID variant ID; preserve profile/color fallback."""
    variant_id = str(raw_name or "").strip().upper()
    item = rfid_catalog.get(variant_id)
    if item:
        return {
            "color_name": german_color_name(item.get("color_name") or variant_id),
            "color_name_original": item.get("color_name") or variant_id,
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
    if item and item.get("color_name"):
        item = dict(item)
        item["color_name_original"] = item["color_name"]
        item["color_name"] = german_color_name(item["color_name"])
    return item
