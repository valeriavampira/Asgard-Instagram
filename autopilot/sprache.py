"""Sprache des Kits: Deutsch ("de") oder Englisch ("en").

Steht oben in einstellungen.yml als `sprache:` / `language:`. Davon hängen ab: Meldungen im Log,
Texte und Stimme der Posts, Wikipedia-/Wikiquote-Sprache und die Bibelübersetzung.
Die Sprache wird beim Start einmal gelesen, damit auch feste Texte (Konstanten) passen.
"""
import os
import re

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))


# Englische Kits heißen settings.yml, deutsche einstellungen.yml
DATEINAME = "settings.yml" if os.path.exists(os.path.join(ROOT, "settings.yml")) else "einstellungen.yml"


def _aus_datei():
    try:
        with open(os.path.join(ROOT, DATEINAME), encoding="utf-8") as f:
            for zeile in f:
                m = re.match(r"\s*(?:sprache|language)\s*:\s*[\"']?([a-zA-Z]{2})", zeile)
                if m:
                    return m.group(1).lower()
    except OSError:
        pass
    return "en" if DATEINAME == "settings.yml" else None


def _ausgabe_aus_datei():
    """Sprache der Posts. Neben "de"/"en" auch Spanisch: "es", "latam", "es-ar", "spanish", "español"."""
    try:
        with open(os.path.join(ROOT, DATEINAME), encoding="utf-8") as f:
            for zeile in f:
                m = re.match(r"\s*(?:sprache|language)\s*:\s*[\"']?([^\"'#\n]+)", zeile)
                if m:
                    return m.group(1).strip().lower()
    except OSError:
        pass
    return ""


SPRACHE = (os.environ.get("KIT_SPRACHE") or _aus_datei() or "de").lower()
if SPRACHE not in ("de", "en"):
    SPRACHE = "de"
EN = SPRACHE == "en"
WIKI = "en" if EN else "de"  # Sprache für Wikipedia, Wikiquote, Wikisource, Wikivoyage
SPRACHNAME = "English" if EN else "Deutsch"

# Sprache der Instagram-Texte und der Stimme. Meldungen und Einstellungen bleiben Englisch (EN),
# die Posts kommen auf Spanisch (Argentinien), wenn language "latam", "es", "es-ar" o.ä. ist.
_AUSGABE_ROH = (os.environ.get("KIT_AUSGABE") or _ausgabe_aus_datei()).lower()
ES = EN and (_AUSGABE_ROH in ("es", "es-ar", "es_ar", "latam", "spanish", "español", "espanol", "castellano")
             or _AUSGABE_ROH.startswith("es-"))
AUSGABE = "es" if ES else ("en" if EN else "de")


def t(de, en):
    """Text in der eingestellten Sprache. Englische Texte nennen die Datei settings.yml."""
    if not EN:
        return de
    return en.replace("einstellungen-vorlage.yml", "settings-template.yml").replace("einstellungen.yml",
                                                                                     "settings.yml")


def ordner(de, en):
    """Ordnername: englische Kits haben englische Ordner (z.B. media statt medien)."""
    if os.path.isdir(os.path.join(ROOT, en)) and not os.path.isdir(os.path.join(ROOT, de)):
        return en
    return en if EN and not os.path.isdir(os.path.join(ROOT, de)) else de


def aus(en, es):
    """Text, der in den Posts landet: Englisch oder (bei ES) Spanisch."""
    return es if ES else en


# Wie die Posts auf Spanisch klingen sollen (für jeden KI-Auftrag).
SPANISCH_REGEL = (
    "\n\nOUTPUT LANGUAGE: SPANISH FROM ARGENTINA (español rioplatense). The instructions above are in English, "
    "but every text you write for Instagram (titel, hook, scenes, frage, hashtags) must be in natural Argentine "
    "Spanish with voseo where you address the viewer (vos sabías, mirá, imaginate, contame), as people speak in "
    "Buenos Aires. Never output English sentences. Use the usual Spanish forms of Norse names: Odín, Thor, Loki, "
    "Frigg, Freya, Frey, Baldr, Tyr, Heimdall, Fenrir, Jörmungandr (la Serpiente de Midgard), Sleipnir, Mjölnir, "
    "Yggdrasil, Asgard, Midgard, Valhalla, Ragnarök, los Æsir (ases), los Vanir, los gigantes (jotun). "
    "Only the \"bild\" image descriptions stay in English.")


def ausgabesprache_regel():
    """Zusatz für jeden KI-Auftrag: in welcher Sprache die Texte für Instagram geschrieben werden."""
    if ES:
        return SPANISCH_REGEL
    if EN:
        return ("\n\nOUTPUT LANGUAGE: ENGLISH. The instructions above are in German, but every text you write "
                "for Instagram (titles, hooks, scenes, questions, captions, quotes, facts, hashtags) must be in "
                "natural, simple international English. Never output German sentences.")
    return ""


# Häufige Funktionswörter: verraten, ob ein Satz in der falschen Sprache geschrieben ist.
_ENGLISCH = {"the", "and", "were", "with", "when", "of", "from", "yet", "already", "has", "have", "been", "its", "it",
             "is", "are", "they", "their", "this", "that", "which", "including", "ensuring", "often", "visit",
             "experience", "first", "protected", "found", "added", "list", "life", "lakeside", "thick", "long",
             "years", "ago", "as", "by"}
# Englische Wörter, die es im Spanischen nicht gibt (ohne "a", "no", "son" usw.)
_ENGLISCH_ES = {"the", "and", "were", "with", "when", "of", "from", "yet", "already", "has", "have", "been", "its",
                "it", "is", "are", "they", "their", "this", "that", "which", "would", "could", "his", "her", "she",
                "he", "was", "who", "what", "into", "after", "before"}
_DEUTSCH = {"der", "das", "und", "ist", "nicht", "ein", "eine", "einen", "mit", "von", "zu", "auf", "für",
            "sich", "auch", "wird", "wurde", "sind", "über", "bei", "aus", "dem", "des", "im", "wenn",
            "noch", "nur", "oder", "aber", "doch", "wie", "dass", "ich", "du", "wir", "ihr", "sein", "seine"}


def falsche_sprache(text):
    """True, wenn ein Satz offensichtlich (teilweise) nicht in der Sprache des Kits geschrieben ist."""
    woerter = re.findall(r"[a-zA-ZäöüÄÖÜß']+", str(text).lower())
    if ES:  # spanische Posts: englische (oder deutsche) Sätze sind falsch
        return sum(w in _ENGLISCH_ES for w in woerter) >= 2 or sum(w in _DEUTSCH for w in woerter) >= 3
    fremd = _DEUTSCH if EN else _ENGLISCH
    return sum(w in fremd for w in woerter) >= 2
