"""Lektorat für spanische Reels (Argentinien): Rechtschreibung, Hook, Schlussfrage.

Nach dem Skript (und dessen Faktencheck) läuft:
1. Prüfung ohne KI:
   - Rechtschreibung mit dem Wörterbuch es_AR (LibreOffice, data/woerterbuch), z.B. "viciouso".
   - Hook nennt die Hauptfigur der Geschichte (Spalte "figura" in content/edda.csv).
   - Schlussfrage ist eine kurze Entweder-oder-Frage zur Geschichte (lief bei den Grusel-Reels am besten).
2. Lektorat durch die KI als Muttersprachler aus Buenos Aires, mit den gefundenen Problemen.
3. Faktencheck des überarbeiteten Texts: Szenen, an denen die KI etwas verfälscht hat, bekommen ihren
   alten (geprüften) Text zurück.
"""
import json
import os
import re
import unicodedata

from .einstellungen import DATEN
from .sprache import ES

WOERTERBUCH = os.path.join(DATEN, "woerterbuch", "es_AR")
_dict = None

# Wörter, die im Wörterbuch fehlen, aber hier richtig sind (Kleinschreibung, ohne Akzente verglichen)
ERLAUBT = {"ogresa", "ogro", "ogros", "jotun", "jotnar", "ases", "vanir", "aesir", "valquiria", "valquirias",
           "hidromiel", "einherjar", "berserker", "berserkers", "vikingo", "vikingos", "runa", "runas",
           "skald", "skalds", "escaldo", "escaldos", "contámelo", "contámela", "seguinos", "mirá", "fijate", "troll", "trolls", "trol",
           "troles", "potrillo", "potrillos", "tirándole", "tirándoles"}


def _normal(text):
    text = str(text).lower()
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def woerterbuch():
    global _dict
    if _dict is None:
        try:
            from spylls.hunspell import Dictionary

            _dict = Dictionary.from_files(WOERTERBUCH)
        except Exception as exc:  # noqa: BLE001 - ohne Wörterbuch keine Rechtschreibprüfung
            print(f"  Lektorat: Wörterbuch nicht geladen ({type(exc).__name__})")
            _dict = False
    return _dict or None


def _teile(skript):
    return ([("hook", skript["hook"]["text"])] + [(f"Szene {i}", s["text"]) for i, s in
                                                   enumerate(skript["szenen"], 1)] + [("frage", skript["frage"])])


def falsche_woerter(skript, namen=()):
    """Unbekannte, klein geschriebene Wörter. Groß geschriebene gelten als Namen (Grýla, Odín)."""
    d = woerterbuch()
    if not d:
        return []
    namen = {_normal(n) for n in namen}
    falsch = []
    for _, text in _teile(skript):
        for wort in re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñÞþÐðÆæÖöÝýŒœØø]+", text.replace("*", "")):
            if wort[0].isupper() or len(wort) < 3:
                continue
            n = _normal(wort)
            if n in ERLAUBT or wort.lower() in ERLAUBT or n in namen:
                continue
            if not d.lookup(wort) and not d.lookup(wort.lower()):
                falsch.append(wort)
    return list(dict.fromkeys(falsch))


def figuren(eintrag):
    """Hauptfiguren einer Geschichte (Spalte "figura", sonst "clave"), z.B. ["Grýla", "muchachos"]."""
    roh = eintrag.get("figura") or eintrag.get("clave") or ""
    return [w.strip() for w in roh.split("/") if w.strip()]


def hook_ok(skript, eintrag):
    namen = figuren(eintrag)
    if not namen:
        return True
    hook = _normal(skript["hook"]["text"].replace("*", ""))
    return any(_normal(n) in hook for n in namen)


def frage_probleme(frage):
    f = frage.replace("*", "").strip()
    p = []
    if not f.startswith("¿") or not f.endswith("?"):
        p.append("frage must start with ¿ and end with ?")
    if len(f.split()) > 9:
        p.append("frage has more than 8 words")
    if not re.search(r"\so\s|\su\s", f):
        p.append('frage must be an either/or question with "o"')
    if _normal(f) in {_normal(b) for b in BEISPIELFRAGEN}:
        p.append("frage copies an example. Write a NEW either/or question about what happens in THIS story")
    return p


BEISPIELFRAGEN = ["¿Castigo justo o venganza cruel?", "¿Loki era genio o traidor?", "¿Vos le habrías abierto la puerta?"]


ERKLAEREN = re.compile(r"es una leyenda|es una tradici[oó]n|son una leyenda|se remonta|nombre descriptivo|"
                       r"tiene un nombre|seg[uú]n la tradici[oó]n|la leyenda (de|dice)|escribi[oó] sobre|se convirti[oó] en parte|"
                       r"es una parte importante|hoy en d[ií]a|en la actualidad", re.I)
BILD_SCHRIFT = re.compile(r"\b(sign|signs|signpost|book|books|scroll|letter|letters|runes?|inscription|map|"
                          r"banner|plaque|name ?tag|label|text|writing|written)\b", re.I)


def probleme(skript, eintrag, namen=()):
    p = []
    for i, s in enumerate(skript["szenen"], 1):
        if ERKLAEREN.search(s["text"]):
            p.append(f"Scene {i} explains the legend from outside instead of telling what happens. Rewrite it "
                     "as an event in the story")
    bilder = [("hook", skript["hook"]["bild"])] + [(f"scene {i}", x["bild"]) for i, x in enumerate(skript["szenen"], 1)]
    for wo, b in bilder:
        if BILD_SCHRIFT.search(b):
            p.append(f'The "bild" of {wo} contains something with writing ({BILD_SCHRIFT.search(b).group(0)}). '
                     "Rewrite that bild as a different moment of the scene without any signs, books or writing")
    texte = " ".join(x for _, x in _teile(skript)).replace("*", "")
    if re.search(r"\blos yule\b", texte, re.I):
        p.append('Do not write "los Yule": say "los muchachos de Navidad"')
    if re.search(r"\bsiglo\s+\d", texte, re.I):
        p.append("Write centuries in Roman numerals (siglo XVII, not siglo 17)")
    falsch = falsche_woerter(skript, namen)
    if falsch:
        p.append("These words are not correct Spanish (typos, invented words or anglicisms): "
                 + ", ".join(falsch) + ". Replace them with correct, common Argentine Spanish words")
    if not hook_ok(skript, eintrag):
        p.append("The hook must be about the MAIN character of this story and name them: "
                 + " or ".join(figuren(eintrag)) + ". Do not open with a side character or another story")
    p += frage_probleme(skript.get("frage", ""))
    inhalt = {w for w in re.findall(r"\w{4,}", _normal(" ".join([skript["hook"]["text"]] + [x["text"] for x in skript["szenen"]])))}
    if not set(re.findall(r"\w{4,}", _normal(skript.get("frage", "")))) & inhalt:
        p.append("frage must mention a character, object or event from the scenes (e.g. a name)")
    return p


LEKTORAT = """You are a native Spanish editor from Buenos Aires and an expert storyteller for Instagram Reels.
You get a Reel script (JSON) that retells a Norse myth. Improve it and answer ONLY with the full JSON, same keys.

1. Language: perfect, natural Spanish from Argentina (rioplatense). Fix every grammar or spelling error, every
   invented word and every anglicism (e.g. "viciouso" -> "malvado"). Use voseo only when talking to the viewer
   (mirá, imaginate). Simple words a 12-year-old understands. Norse names in their usual Spanish form.
2. The story is told as a gripping MINI STORY: it starts in the middle of the action, every scene follows
   from the one before and raises the tension, the last scene brings the outcome or the twist. No list of
   facts, no summaries like "Esta es la historia de...". Every scene ONE vivid sentence of 12 to 18 words.
3. hook.text: ONE sentence of 6 to 14 words about the MAIN character ({figuren}) that makes people curious:
   a concrete, surprising detail from THIS story, not a summary and not a question.
   (Style only, do not copy: "Thor se despertó y su martillo ya no estaba.")
4. "frage": a short either/or question (max 8 words) about a decision, a character or the moral of THIS
   story, that anyone can answer after watching. It names a character or thing from the story. Style only,
   never copy: "¿Loki era genio o traidor?". It must fit what actually happens (no "venganza" if nobody
   takes revenge). Never a question that makes no sense or needs knowledge the Reel did not give.
6. Tell EVENTS, never explain from outside ("es una leyenda", "es una tradición", "se remonta al siglo",
   "cada uno tiene un nombre" are forbidden). Groups by their Spanish name ("los muchachos de Navidad",
   never "los Yule"). Centuries in Roman numerals.
5. Do NOT add facts, names, numbers or events that are not already in the script. Keep exactly one *keyword*
   in asterisks per scene, keep the number of scenes, and do not change any "bild" value unless a problem
   below asks you to.
{probleme}"""


def lektorieren(skript, eintrag, quelltext, chat, modelle, faktencheck=None, namen=()):
    """(Skript, offene Probleme). Das Skript ist das beste aus allen Versuchen (oder das alte)."""
    if not ES:
        return skript, []
    from .geschichten import _json_aus, aufraeumen, pruefen

    soll = len(skript["szenen"])
    vorher = probleme(skript, eintrag, namen)
    bestes, bestes_n = skript, len(vorher)
    offen = vorher
    for modell in modelle:
        for _ in range(2):
            zusatz = ("\nProblems found in the current script (fix them all):\n- " + "\n- ".join(offen)) if offen else ""
            system = LEKTORAT.replace("{figuren}", " / ".join(figuren(eintrag)) or "the main character") \
                .replace("{probleme}", zusatz)
            try:
                neu = _json_aus(chat([{"role": "system", "content": system},
                                      {"role": "user", "content": json.dumps(bestes, ensure_ascii=False)}], modell))
                neu = aufraeumen({**bestes, **{k: neu[k] for k in ("titel", "hook", "szenen", "frage") if k in neu}})
            except Exception as exc:  # noqa: BLE001 - nächster Versuch
                print(f"  Lektorat {modell}: {type(exc).__name__}")
                break
            if len(neu["szenen"]) != soll:
                offen = [f"Keep exactly {soll} scenes"] + offen
                continue
            # Bilder bleiben wie geprüft, außer eine Beschreibung mit Schrift wurde ersetzt
            for alt, n in zip([bestes["hook"]] + bestes["szenen"], [neu["hook"]] + neu["szenen"]):
                if not (BILD_SCHRIFT.search(alt["bild"]) and n.get("bild") and not BILD_SCHRIFT.search(n["bild"])):
                    n["bild"] = alt["bild"]
            if faktencheck and quelltext:
                falsch = faktencheck(neu, quelltext, chat, modell)
                nummern = {int(m) for m in re.findall(r"^Szene (\d+):", "\n".join(falsch), re.MULTILINE)}
                for n in nummern:  # verfälschte Szene: alten, geprüften Text zurück
                    if n == 0:
                        neu["hook"] = dict(bestes["hook"])
                    elif 1 <= n <= soll:
                        neu["szenen"][n - 1] = dict(bestes["szenen"][n - 1])
                if nummern:
                    print(f"  Lektorat: Szene(n) {sorted(nummern)} zurückgesetzt (Faktencheck)")
            offen = probleme(neu, eintrag, namen) + pruefen(neu, soll)
            if len(offen) <= bestes_n:
                bestes, bestes_n = neu, len(offen)
            if not offen:
                print("  Lektorat: ok")
                return bestes, []
        if not offen:
            break
    rest = probleme(bestes, eintrag, namen) + pruefen(bestes, soll)
    if rest:
        print("  Lektorat: offen: " + "; ".join(rest)[:300])
    return bestes, rest
