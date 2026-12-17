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


SPRACHE = (os.environ.get("KIT_SPRACHE") or _aus_datei() or "de").lower()
if SPRACHE not in ("de", "en"):
    SPRACHE = "de"
EN = SPRACHE == "en"
WIKI = "en" if EN else "de"  # Sprache für Wikipedia, Wikiquote, Wikisource, Wikivoyage
SPRACHNAME = "English" if EN else "Deutsch"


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


def ausgabesprache_regel():
    """Zusatz für jeden KI-Auftrag: in welcher Sprache die Texte für Instagram geschrieben werden."""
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
_DEUTSCH = {"der", "das", "und", "ist", "nicht", "ein", "eine", "einen", "mit", "von", "zu", "auf", "für",
            "sich", "auch", "wird", "wurde", "sind", "über", "bei", "aus", "dem", "des", "im", "wenn",
            "noch", "nur", "oder", "aber", "doch", "wie", "dass", "ich", "du", "wir", "ihr", "sein", "seine"}


def falsche_sprache(text):
    """True, wenn ein Satz offensichtlich (teilweise) nicht in der Sprache des Kits geschrieben ist."""
    woerter = re.findall(r"[a-zA-ZäöüÄÖÜß']+", str(text).lower())
    fremd = _DEUTSCH if EN else _ENGLISCH
    return sum(w in fremd for w in woerter) >= 2
