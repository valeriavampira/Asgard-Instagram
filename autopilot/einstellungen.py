"""Liest einstellungen.yml und prüft sie mit verständlichen Fehlermeldungen."""
import os
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from .sprache import DATEINAME, EN, ordner
from .sprache import t as _t

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
EINSTELLUNGEN = os.path.join(ROOT, DATEINAME)
INHALTE = os.path.join(ROOT, ordner("inhalte", "content"))
POSTS_CSV = os.path.join(INHALTE, "posts.csv")
HINTERGRUENDE = os.path.join(ROOT, ordner("hintergruende", "backgrounds"))
MUSIK = os.path.join(ROOT, ordner("musik", "music"))
SCHRIFTEN = os.path.join(ROOT, ordner("schriften", "fonts"))
AUSGABE = os.path.join(ROOT, "ausgabe")
DATEN = os.path.join(ROOT, ordner("daten", "data"))
VERLAUF = os.path.join(DATEN, "verlauf.json")
MEDIEN = os.path.join(ROOT, ordner("medien", "media"))
STIMMEN = os.path.join(ROOT, ".stimmen")  # Download-Ordner für die Sprecher-Stimme (nicht im Repo)

WOCHENTAGE = ["mo", "di", "mi", "do", "fr", "sa", "so"]
TYPEN = ("bild", "reel", "story")
INHALTSARTEN = ("zitate", "geschichten", "eigene_medien")
QUELLEN = ("wissen", "wikipedia", "nacherzaehlung", "fiktion", "eigene_texte", "eigene_quellen", "edda")
BILDSTILE = ("ki_mit_text", "ki_ohne_text", "text", "eigene_fotos")
EIGENE_TEXTE = os.path.join(INHALTE, _t("geschichten.txt", "stories.txt"))
if not os.path.exists(EIGENE_TEXTE):
    EIGENE_TEXTE = os.path.join(INHALTE, "geschichten.txt")

# Englische einstellungen.yml: englische Schlüssel und Werte werden auf die internen (deutschen) übersetzt.
SCHLUESSEL_EN = {
    "language": "sprache", "name_in_image": "name_im_bild", "instagram_account_id": "instagram_konto_id",
    "description": "beschreibung", "image_style": "bildstil", "content_type": "inhaltsart", "texts": "texte",
    "source": "quelle", "topic": "thema", "style": "stil", "text_ai": "text_ki", "image_post": "bildpost",
    "motif": "motiv", "schedule": "zeitplan", "timezone": "zeitzone", "image": "bild", "active": "aktiv",
    "days": "tage", "time": "uhrzeit", "with": "bei", "order": "reihenfolge", "font": "schrift",
    "text_color": "textfarbe", "darken": "abdunkeln", "gradients": "farbverlaeufe", "template": "vorlage",
    "hashtag_count": "anzahl_hashtags", "general": "allgemein", "by_category": "nach_kategorie",
    "music_volume": "musik_lautstaerke", "min_duration": "mindestdauer", "stories": "geschichten",
    "images": "bilder", "search_terms": "suchbegriffe", "start_articles": "startartikel",
    "accent_color": "akzentfarbe", "mood": "stimmung", "scenes": "szenen", "voice": "sprecher",
    "speech_rate": "sprechtempo", "own_media": "eigene_medien", "per_reel": "pro_reel",
    "seconds_per_clip": "sekunden_pro_clip", "show_text": "text_einblenden", "ai_provider": "ki_anbieter",
    "ai_text_model": "ki_textmodell",
}
WERTE_EN = {
    "quotes": "zitate", "stories": "geschichten", "own_media": "eigene_medien", "file": "datei", "ai": "ki",
    "facts": "fakten", "own_sources": "eigene_quellen", "knowledge": "wissen", "retelling": "nacherzaehlung",
    "fiction": "fiktion", "own_texts": "eigene_texte", "own": "eigene", "mixed": "gemischt",
    "ai_with_text": "ki_mit_text", "ai_without_text": "ki_ohne_text", "own_photos": "eigene_fotos",
    "both": "beidem", "image": "bild", "random": "zufall", "in_order": "der_reihe_nach", "dark": "duester",
    "calm": "ruhig", "off": "aus", "photo": "foto", "cinematic": "kino", "watercolor": "aquarell",
    "oil_painting": "oelgemaelde", "sketch": "skizze", "flat": "flach",
    "mon": "mo", "tue": "di", "wed": "mi", "thu": "do", "fri": "fr", "sat": "sa", "sun": "so",
}
EN_TAGE = {"mo": "mon", "di": "tue", "mi": "wed", "do": "thu", "fr": "fri", "sa": "sat", "so": "sun"}


def _schluessel_uebersetzen(roh):
    if isinstance(roh, dict):
        return {SCHLUESSEL_EN.get(k, k) if isinstance(k, str) else k: _schluessel_uebersetzen(v)
                for k, v in roh.items()}
    if isinstance(roh, list):
        return [_schluessel_uebersetzen(v) for v in roh]
    return roh


def _wert(x):
    """Auswahlwert, englisch oder deutsch geschrieben, als interner Wert."""
    w = str(x).strip().lower()
    return WERTE_EN.get(w, w)


class KitFehler(Exception):
    """Fehler, den ein Anfänger selbst beheben kann. Die Meldung erklärt, wie."""


def _farbe(wert, wo):
    if not isinstance(wert, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", wert.strip()):
        raise KitFehler(_t(f"{wo}: '{wert}' ist keine gültige Farbe. Format: \"#RRGGBB\", z.B. \"#FFFFFF\".",
                           f"{wo}: '{wert}' is not a valid colour. Format: \"#RRGGBB\", e.g. \"#FFFFFF\"."))
    return wert.strip()


def _uhrzeit(wert, wo):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(wert).strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise KitFehler(_t(f"{wo}: '{wert}' ist keine gültige Uhrzeit. Format: \"18:00\" (mit Anführungszeichen).",
                           f"{wo}: '{wert}' is not a valid time. Format: \"18:00\" (24-hour, with quotes)."))
    return int(m.group(1)), int(m.group(2))


def _tage(wert, wo):
    if not isinstance(wert, list) or not wert:
        raise KitFehler(_t(f"{wo}: Bitte die Tage als Liste angeben, z.B. [mo, mi, fr].",
                           f"{wo}: Please list the days, e.g. [mon, wed, fri]."))
    tage = []
    for t in wert:
        roh_tag = str(t).strip().lower()
        t = WERTE_EN.get(roh_tag[:3], roh_tag[:2])
        if t not in WOCHENTAGE:
            erlaubt = ", ".join(EN_TAGE.values()) if EN else ", ".join(WOCHENTAGE)
            raise KitFehler(_t(f"{wo}: '{roh_tag}' ist kein Wochentag. Erlaubt: {erlaubt}.",
                               f"{wo}: '{roh_tag}' is not a weekday. Allowed: {erlaubt}."))
        tage.append(WOCHENTAGE.index(t))
    return sorted(set(tage))


def laden(pfad=EINSTELLUNGEN):
    try:
        with open(pfad, encoding="utf-8") as f:
            roh = yaml.safe_load(f) or {}
    except FileNotFoundError as exc:
        raise KitFehler(_t("Die Datei einstellungen.yml fehlt im Hauptordner.",
                           "The file einstellungen.yml is missing from the main folder.")) from exc
    except yaml.YAMLError as exc:
        zeile = getattr(getattr(exc, "problem_mark", None), "line", None)
        wo = (_t(f" (ungefähr Zeile {zeile + 1})", f" (around line {zeile + 1})") if zeile is not None else "")
        raise KitFehler(_t(
            f"einstellungen.yml hat einen Tippfehler{wo}. Häufige Ursachen: Einrückung verändert, "
            "Anführungszeichen vergessen oder ein Doppelpunkt fehlt.",
            f"einstellungen.yml has a typo{wo}. Common causes: changed indentation, a missing quote "
            "or a missing colon.")) from exc
    return pruefen(roh)


def _pfad(*teile):
    """Ort einer Einstellung für Fehlermeldungen, in der Sprache des Kits."""
    if not EN:
        return " → ".join(teile)
    rueck = {v: k for k, v in SCHLUESSEL_EN.items()}
    return " → ".join(rueck.get(x, x) for x in teile)


def _erlaubt(werte):
    """Erlaubte Werte zum Anzeigen, auf Englisch mit englischen Namen."""
    if not EN:
        return ", ".join(werte)
    rueck = {}
    for k, v in WERTE_EN.items():
        rueck.setdefault(v, k)
    return ", ".join(rueck.get(w, w) for w in werte)


def _q(werte):
    return " / ".join(f'"{w}"' for w in _erlaubt(werte).split(", "))


def pruefen(roh):
    roh = _schluessel_uebersetzen(roh)
    name = str(roh.get("instagram_name", "")).strip().lstrip("@")
    if not name or name in ("dein_account_name", "your_account_name"):
        raise KitFehler(_t("Trage in einstellungen.yml bei instagram_name deinen Instagram-Namen ein (ohne @).",
                           "Enter your Instagram username at instagram_name in einstellungen.yml (without @)."))

    konto_id = str(roh.get("instagram_konto_id") or "").strip()
    if konto_id and not konto_id.isdigit():
        raise KitFehler(_t("instagram_konto_id darf nur aus Ziffern bestehen (oder leer bleiben).",
                           "instagram_account_id may only contain digits (or stay empty)."))

    zp = roh.get("zeitplan") or {}
    try:
        zone = ZoneInfo(str(zp.get("zeitzone", "Europe/Berlin")))
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise KitFehler(_t(f"Zeitzone '{zp.get('zeitzone')}' unbekannt. Beispiel: \"Europe/Berlin\".",
                           f"Unknown timezone '{zp.get('zeitzone')}'. Example: \"America/New_York\".")) from exc

    plan = {}
    for typ in ("bild", "reel"):
        teil = zp.get(typ) or {}
        plan[typ] = {
            "aktiv": bool(teil.get("aktiv", False)),
            "tage": _tage(teil.get("tage", WOCHENTAGE), _pfad("zeitplan", typ, "tage")),
            "uhrzeit": _uhrzeit(teil.get("uhrzeit", "18:00"), _pfad("zeitplan", typ, "uhrzeit")),
        }
    st = zp.get("story") or {}
    bei = _wert(st.get("bei", "beidem"))
    if bei not in ("beidem", "bild", "reel"):
        raise KitFehler(_t(f"{_pfad('zeitplan', 'story', 'bei')} muss {_q(('beidem', 'bild', 'reel'))} sein.",
                           f"{_pfad('zeitplan', 'story', 'bei')} must be {_q(('beidem', 'bild', 'reel'))}."))
    plan["story"] = {"aktiv": bool(st.get("aktiv", False)), "bei": bei}

    reihenfolge = _wert(roh.get("reihenfolge", "zufall"))
    if reihenfolge not in ("zufall", "der_reihe_nach"):
        raise KitFehler(_t(f"reihenfolge muss {_q(('zufall', 'der_reihe_nach'))} sein.",
                           f"order must be {_q(('zufall', 'der_reihe_nach'))}."))

    d = roh.get("design") or {}
    schrift = str(d.get("schrift", "Poppins-Bold")).removesuffix(".ttf")
    if not os.path.exists(os.path.join(SCHRIFTEN, schrift + ".ttf")):
        raise KitFehler(_t(f"Schrift '{schrift}' nicht gefunden. Lege {schrift}.ttf in den Ordner schriften.",
                           f"Font '{schrift}' not found. Put {schrift}.ttf into the schriften folder."))
    abdunkeln = d.get("abdunkeln", 40)
    if not isinstance(abdunkeln, (int, float)) or not 0 <= abdunkeln <= 100:
        raise KitFehler(_t("design → abdunkeln muss eine Zahl zwischen 0 und 100 sein.",
                           "design → darken must be a number between 0 and 100."))
    verlaeufe = []
    wo_v = _pfad("design", "farbverlaeufe")
    for paar in d.get("farbverlaeufe") or [["#0F2027", "#2C5364"]]:
        if not isinstance(paar, list) or len(paar) != 2:
            raise KitFehler(_t(f"{wo_v}: jedes Paar braucht genau 2 Farben, z.B. [\"#000000\", \"#333333\"].",
                               f"{wo_v}: each pair needs exactly 2 colours, e.g. [\"#000000\", \"#333333\"]."))
        verlaeufe.append((_farbe(paar[0], wo_v), _farbe(paar[1], wo_v)))

    cap = roh.get("caption") or {}
    tags = roh.get("hashtags") or {}
    reel = roh.get("reel") or {}
    lautstaerke = float(reel.get("musik_lautstaerke", 0.3))
    if not 0 <= lautstaerke <= 1:
        raise KitFehler(_t("reel → musik_lautstaerke muss zwischen 0.0 und 1.0 liegen.",
                           "reel → music_volume must be between 0.0 and 1.0."))

    art = _wert(roh.get("inhaltsart", "zitate"))
    if art not in INHALTSARTEN:
        raise KitFehler(_t(f"inhaltsart '{art}' gibt es nicht. Erlaubt: {_erlaubt(INHALTSARTEN)}.",
                           f"content_type '{art}' does not exist. Allowed: {_erlaubt(INHALTSARTEN)}."))
    g = roh.get("geschichten") or {}
    sprecher = _wert(g.get("sprecher", "auto")).replace("ü", "ue").replace("flüstern", "fluestern")
    from .sprecher import erlaubte_sprecher

    erlaubt = erlaubte_sprecher()
    if sprecher not in erlaubt:
        raise KitFehler(_t("geschichten → sprecher muss einer von diesen sein: ",
                           "stories → voice must be one of these: ") + _erlaubt(erlaubt) + ".")
    text_ki = _wert(g.get("text_ki", "cloudflare"))
    if text_ki not in ("cloudflare", "claude"):
        raise KitFehler(_t("geschichten → text_ki muss \"cloudflare\" oder \"claude\" sein.",
                           "stories → text_ai must be \"cloudflare\" or \"claude\"."))
    quelle = _wert(g.get("quelle", "wikipedia"))
    if quelle not in QUELLEN:
        raise KitFehler(_t(f"geschichten → quelle '{quelle}' gibt es nicht. Erlaubt: {_erlaubt(QUELLEN)}.",
                           f"stories → source '{quelle}' does not exist. Allowed: {_erlaubt(QUELLEN)}."))
    beschreibung = str((roh.get("account") or {}).get("beschreibung") or "").strip()
    if art == "geschichten" and quelle == "wikipedia" and not beschreibung and not (
            g.get("suchbegriffe") or g.get("suchbegriffe_englisch") or g.get("startartikel")):
        raise KitFehler(_t("geschichten: Trage mindestens einen Suchbegriff oder Startartikel ein.",
                           "stories: Enter at least one search term or start article."))
    stimmung = _wert(g.get("stimmung", "auto")).replace("ü", "ue")
    if stimmung not in ("auto", "neutral", "duester", "ruhig"):
        raise KitFehler(_t("geschichten → stimmung muss \"auto\", \"neutral\", \"düster\" oder \"ruhig\" sein.",
                           "stories → mood must be \"auto\", \"neutral\", \"dark\" or \"calm\"."))
    tempo = float(g.get("sprechtempo", 1.0))
    if not 0.6 <= tempo <= 1.5:
        raise KitFehler(_t("geschichten → sprechtempo muss zwischen 0.6 und 1.5 liegen.",
                           "stories → speech_rate must be between 0.6 and 1.5."))
    tx = roh.get("texte") or {}
    texte_quelle = _wert(tx.get("quelle", "datei"))
    erlaubte_texte = ("ki", "fakten", "zitate", "eigene_quellen", "datei")
    if texte_quelle not in erlaubte_texte:
        raise KitFehler(_t(f"texte → quelle muss {_q(erlaubte_texte)} sein.",
                           f"texts → source must be {_q(erlaubte_texte)}."))
    texte_ki = _wert(tx.get("text_ki", "cloudflare"))
    if texte_ki not in ("cloudflare", "claude"):
        raise KitFehler(_t("texte → text_ki muss \"cloudflare\" oder \"claude\" sein.",
                           "texts → text_ai must be \"cloudflare\" or \"claude\"."))
    if texte_quelle in ("ki", "zitate", "fakten", "eigene_quellen") and not str(tx.get("thema", "")).strip() \
            and not beschreibung:
        raise KitFehler(_t("Beschreibe deinen Account in einstellungen.yml unter account → beschreibung "
                           "(oder trag bei texte → thema ein Thema ein). Daraus schreibt die KI die Texte.",
                           "Describe your account in einstellungen.yml under account → description "
                           "(or enter a topic at texts → topic). The AI writes the texts from it."))
    bp = roh.get("bildpost") or {}
    from .ki_bilder import STILE

    anbieter = str(roh.get("ki_anbieter") or "").strip().lower()
    if anbieter == "pollinations":  # nur zum Testen/Ausweichen: Text und Bilder über pollinations.ai
        os.environ["KIT_TEXT_KI"] = os.environ["KIT_BILD_KI"] = "pollinations"
    modell = str(roh.get("ki_textmodell") or "").strip()
    if modell:
        os.environ["KIT_TEXT_MODELL"] = modell if modell.startswith("@cf/") else f"@cf/{modell}"

    look = _wert((roh.get("account") or {}).get("bildstil", "auto") or "auto")
    look = look.replace("ö", "oe").replace("ü", "ue").replace("ä", "ae").replace("3d-animation", "3d")
    if look != "auto" and look not in STILE:
        raise KitFehler(_t(f"account → bildstil '{look}' gibt es nicht. Erlaubt: auto, {_erlaubt(STILE)}.",
                           f"account → image_style '{look}' does not exist. Allowed: auto, {_erlaubt(STILE)}."))
    look_prompt = STILE[look][1] if look != "auto" else ""
    bildstil_post = _wert(bp.get("stil", "text"))
    if bildstil_post not in BILDSTILE:
        raise KitFehler(_t(f"bildpost → stil '{bildstil_post}' gibt es nicht. Erlaubt: {_erlaubt(BILDSTILE)}.",
                           f"image_post → style '{bildstil_post}' does not exist. Allowed: {_erlaubt(BILDSTILE)}."))
    mindestdauer = float(reel.get("mindestdauer", 0) or 0)
    if not 0 <= mindestdauer <= 60:
        raise KitFehler(_t("reel → mindestdauer muss zwischen 0 und 60 Sekunden liegen.",
                           "reel → min_duration must be between 0 and 60 seconds."))
    szenen = int(g.get("szenen", 6))
    if not 3 <= szenen <= 10:
        raise KitFehler(_t("geschichten → szenen muss zwischen 3 und 10 liegen.",
                           "stories → scenes must be between 3 and 10."))
    m = roh.get("eigene_medien") or {}
    pro_reel = int(m.get("pro_reel", 4))
    sek = float(m.get("sekunden_pro_clip", 2.5))
    if not 1 <= pro_reel <= 12 or not 1 <= sek <= 10:
        raise KitFehler(_t("eigene_medien: pro_reel 1 bis 12, sekunden_pro_clip 1 bis 10.",
                           "own_media: per_reel 1 to 12, seconds_per_clip 1 to 10."))

    return {
        "inhaltsart": art,
        "geschichten": {
            "quelle": quelle,
            "beschreibung": beschreibung,
            "thema": str(g.get("thema", "")).strip(),
            "szenen": szenen,
            "suchbegriffe": [str(x) for x in g.get("suchbegriffe") or []],
            "suchbegriffe_englisch": [] if EN else [str(x) for x in g.get("suchbegriffe_englisch") or []],
            "startartikel": [str(x) for x in g.get("startartikel") or []],
            "bildstil": str(g.get("bildstil", "")).strip() or look_prompt,
            "bilder": _bilder_wahl(g.get("bilder", "ki")),
            "akzentfarbe": _farbe(g.get("akzentfarbe", "#E5484D"), _pfad("geschichten", "akzentfarbe")),
            "sprecher": sprecher,
            "sprechtempo": tempo,
            "stimmung": stimmung,
            "text_ki": text_ki,
            "hashtags": [str(x) for x in g.get("hashtags") or []],
        },
        "texte": {
            "quelle": texte_quelle,
            "thema": str(tx.get("thema", "")).strip(),
            "stil": str(tx.get("stil", "")).strip(),
            "text_ki": texte_ki,
        },
        "eigene_medien": {
            "pro_reel": pro_reel,
            "sekunden_pro_clip": sek,
            "text_einblenden": bool(m.get("text_einblenden", True)),
        },
        "beschreibung": beschreibung,
        "bildpost": bildstil_post,
        "bildstil": str(bp.get("bildstil", "")).strip() or look_prompt,
        "bild_look": look,
        "bildmotiv": str(bp.get("motiv", "")).strip(),
        "mindestdauer": mindestdauer,
        "instagram_name": name,
        "instagram_konto_id": konto_id or None,
        "name_im_bild": str(roh.get("name_im_bild", f"@{name}") or ""),
        "zeitzone": zone,
        "plan": plan,
        "reihenfolge": reihenfolge,
        "schrift": schrift,
        "textfarbe": _farbe(d.get("textfarbe", "#FFFFFF"), _pfad("design", "textfarbe")),
        "abdunkeln": float(abdunkeln),
        "farbverlaeufe": verlaeufe,
        "caption_vorlage": str(cap.get("vorlage", "{text}\n\n{hashtags}")),
        "anzahl_hashtags": int(cap.get("anzahl_hashtags", 7)),
        "hashtags_allgemein": list(tags.get("allgemein") or []),
        "hashtags_kategorie": {str(k): list(v or []) for k, v in (tags.get("nach_kategorie") or {}).items()},
        "musik_lautstaerke": lautstaerke,
    }


def fehlende_cloudflare_secrets():
    """Namen der fehlenden Cloudflare-Secrets, leer wenn beide da sind."""
    return [n for n in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN") if not os.environ.get(n, "").strip()]


def cloudflare_hinweis():
    fehlt = fehlende_cloudflare_secrets()
    return _t(f"Auf GitHub fehlt das Secret {' und '.join(fehlt)} (oder es ist leer). Name genau so schreiben, "
              "ohne Leerzeichen, und den Wert einfügen. Anleitung: Rubrik 07 Cloudflare.",
              (f"The GitHub secrets {' and '.join(fehlt)} are missing (or empty). " if len(fehlt) > 1 else
               f"The GitHub secret {fehlt[0] if fehlt else ''} is missing (or empty). ")
              + "Write the name exactly like this, without spaces, and paste the value. Guide: section 07 Cloudflare.")


KONTINGENT_HINWEIS = _t(
    "Das kostenlose Tageskontingent der Cloudflare-KI ist für heute aufgebraucht (meist durch viele "
    "Testläufe am selben Tag). Es wird um 0 Uhr UTC zurückgesetzt (1 Uhr deutscher Zeit). "
    "Der Autopilot versucht es danach automatisch erneut.",
    "The free daily Cloudflare AI allowance is used up for today (usually from many test runs on the "
    "same day). It resets at 00:00 UTC. The autopilot automatically tries again after that.")


def kontingent_leer(antwort_text):
    return "daily free allocation" in (antwort_text or "")


def _bilder_wahl(wert):
    w = _wert(wert or "ki")
    if w not in ("ki", "eigene", "gemischt"):
        raise KitFehler(_t("geschichten → bilder muss \"ki\", \"eigene\" oder \"gemischt\" sein.",
                           "stories → images must be \"ai\", \"own\" or \"mixed\"."))
    return w
