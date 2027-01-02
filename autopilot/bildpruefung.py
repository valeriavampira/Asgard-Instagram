"""Prüft KI-Bilder mit einem Bild-verstehenden Modell (Cloudflare Workers AI), bevor sie ins Reel kommen.

Abgelehnt wird nur bei deutlichen Fehlern: Schrift im Bild, verformte Körper (zusätzliche oder fehlende
Gliedmaßen, verschmolzene Figuren, verzerrte Gesichter), moderne Gegenstände, oder das Hauptmotiv fehlt.
Ist kein Prüfmodell erreichbar, gilt das Bild als in Ordnung (die Prüfung ist ein Zusatz, kein Muss).
"""
import base64
import io
import json
import os
import re

import requests

MODELLE = [
    "@cf/meta/llama-4-scout-17b-16e-instruct",
    "@cf/mistralai/mistral-small-3.1-24b-instruct",
]
FRAGE = """You are a strict quality inspector for AI-generated images in an Instagram Reel about Norse myths.
Intended scene: {szene}
{pflicht}
Inspect the image slowly, figure by figure. Then answer ONLY with this JSON (compact, no comments; for groups and
crowds list only the 5 most prominent figures):
{{"tiere": [{{"art": "wolf", "beine": 4}}],
  "personen": [{{"koepfe": 1, "gesicht_ok": true, "arme": 2, "beine": 2}}],
  "koepfe_gesamt": 1, "koerper_gesamt": 1,
  "schwebt": false,
  "schrift": false,
  "modern": false,
  "pflicht_erfuellt": true,
  "fehler": ["short description per defect"]}}
Rules for the fields:
- "tiere": every animal you see with the number of legs you can COUNT (count each visible leg and paw;
  if two animals overlap, count carefully which legs belong to which). Birds have 2 legs.
- "personen": every person or creature with a human-like body: how many heads are attached to THIS body (look
  closely where two figures stand close together: two heads growing out of one coat or one pair of shoulders
  means "koepfe": 2, unless the scene asks for a many-headed giant), is the face well-formed (not missing, blank,
  melted or monstrous unless the scene asks for a monster), and how many arms and legs are attached.
- "koepfe_gesamt" / "koerper_gesamt": count all human-like heads and all human-like bodies (torsos)
  separately. Heads without their own torso are a defect.
- "schwebt": true only if a person or animal that should stand, walk or run clearly floats: its shadow is far
  away from its feet, or it hangs in the air with no contact to the ground, and the scene does not ask for
  flying (Valkyries, birds, gods in the sky) or jumping. A runner with one foot just lifted is normal.
- "schrift": true if there is ANY text, letters, writing-like scribbles, signature or watermark.
- "modern": true only for clearly modern things (cars, phones, power lines, modern buildings or clothes).
- "pflicht_erfuellt": false if the MUST point above is not clearly visible exactly as described
  (true if there is no MUST point).
- "fehler": list ONLY clear defects and clear contradictions, not missing details. Clear contradictions are: an animal standing upright like a human
  or holding something in its paws, a wolf with a man's body, a figure that should be a person shown as a
  monster, Odin with two visible eyes, a person holding two of an object that exists only once (two hammers),
  an object shown that the scene says is missing or stolen, an object in a clearly different position.
Do NOT complain about setting details, age or size of a figure, colours, clothing or artistic style."""

_tot = set()  # Modelle, die in diesem Lauf nicht antworten
_aussetzer = {}  # unlesbare Antworten hintereinander je Modell


def _jpeg_base64(bild, kante=640):
    klein = bild.convert("RGB").copy()
    klein.thumbnail((kante, kante))
    puffer = io.BytesIO()
    klein.save(puffer, "JPEG", quality=85)
    return base64.b64encode(puffer.getvalue()).decode()


def _antwort(daten):
    erg = daten.get("result") or {}
    aus = erg.get("response")
    if aus is None and erg.get("choices"):
        aus = erg["choices"][0]["message"]["content"]
    if isinstance(aus, (dict, list)):
        return aus
    text = str(aus or "")
    return _json_lesen(text)


def _json_lesen(text):
    """Liest das JSON der Antwort, auch wenn das Modell Kommentare, Kommas zu viel oder einen abgeschnittenen
    Schluss liefert (passiert bei Bildern mit vielen Figuren). None, wenn nichts Brauchbares drinsteht."""
    start = text.find("{")
    if start < 0:
        return None
    roh = re.sub(r"//[^\n]*", "", text[start:])
    ende = roh.rfind("}")
    kandidaten = [roh[:ende + 1]] if ende >= 0 else []
    # abgeschnitten: hinter dem letzten vollständigen Eintrag schließen
    stapel, im_text, esc, letzte = [], False, False, None
    for i, z in enumerate(roh):
        if im_text:
            esc = (z == "\\") and not esc
            if z == '"' and not esc:
                im_text = False
            continue
        if z == '"':
            im_text = True
        elif z in "{[":
            stapel.append("}" if z == "{" else "]")
        elif z in "}]" and stapel:
            stapel.pop()
            letzte = (i, list(stapel))
    if letzte:
        i, rest = letzte
        kandidaten.append(roh[:i + 1] + "".join(reversed(rest)))
    for k in kandidaten:
        k = re.sub(r",\s*([}\]])", r"\1", k)
        try:
            daten = json.loads(k)
        except ValueError:
            continue
        if isinstance(daten, dict):
            return daten
    return None


def pruefen(bild, szene, http=requests, pflicht=""):
    """(ok, fehler). ok=True auch dann, wenn nicht geprüft werden konnte."""
    konto = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not konto or not token:
        return True, []
    inhalt = [{"type": "text", "text": FRAGE.format(szene=szene[:400], pflicht=(
        "MUST point (has to be visible exactly like this): " + pflicht) if pflicht else "")},
              {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _jpeg_base64(bild)}}]
    for modell in MODELLE:
        if modell in _tot:
            continue
        try:
            resp = http.post(f"https://api.cloudflare.com/client/v4/accounts/{konto}/ai/run/{modell}",
                             headers={"Authorization": f"Bearer {token}"}, timeout=90,
                             json={"messages": [{"role": "user", "content": inhalt}], "max_tokens": 900,
                                   "temperature": 0.1})
            if not resp.ok:
                print(f"  Bildprüfung {modell.split('/')[-1]}: HTTP {resp.status_code}")
                _tot.add(modell)
                continue
            daten = _antwort(resp.json())
            if not isinstance(daten, dict) or not ({"tiere", "fehler", "pflicht_erfuellt"} & set(daten)):
                # eine unlesbare Antwort ist kein Grund, das Modell für den ganzen Lauf abzuschalten
                _aussetzer[modell] = _aussetzer.get(modell, 0) + 1
                print(f"  Bildprüfung {modell.split('/')[-1]}: Antwort unlesbar")
                if _aussetzer[modell] >= 3:
                    _tot.add(modell)
                continue
            _aussetzer[modell] = 0
            return auswerten(daten, pflicht)
        except Exception as exc:  # noqa: BLE001 - nächstes Prüfmodell
            print(f"  Bildprüfung {modell.split('/')[-1]}: {type(exc).__name__}")
            _tot.add(modell)
    return True, []


ECHT = re.compile(r"upright|standing like a human|holding|holds|two eyes|both eyes|two hammers|extra|missing (arm|leg|"
                  r"hand|head|face|paw)|deform|merged|melted|distort|monster|werewolf|text|letter|writing|watermark|"
                  r"signature|modern|stolen|should be missing", re.I)


def auswerten(daten, pflicht=""):
    """(ok, fehler) aus der strukturierten Antwort: Beine zählen, Gesichter, Schrift, Pflichtpunkt."""
    # Freitext-Fehler nur zählen, wenn es echte Fehler sind (die Modelle bemängeln sonst Nebensachen wie
    # Mantelfarbe oder fehlende Details, und die Ersatzbilder sind aufgebraucht, bevor die wichtigen Szenen kommen)
    fehler = [str(x) for x in daten.get("fehler") or [] if ECHT.search(str(x))][:4]
    for tier in daten.get("tiere") or []:
        art = str(tier.get("art", "")).lower()
        try:
            beine = int(tier.get("beine"))
        except (TypeError, ValueError):
            continue
        soll = 2 if any(w in art for w in ("bird", "raven", "eagle", "falcon", "hawk", "crow", "owl", "vogel", "rabe",
                                          "adler", "falke", "pájaro", "cuervo", "águila", "halcón")) else 4
        if art.startswith(("serpent", "snake", "fish", "sleipnir")) or "eight" in art:
            continue
        if beine and beine != soll:
            fehler.insert(0, f"{art or 'animal'} with {beine} legs")
    for p in daten.get("personen") or []:
        try:
            if int(p.get("koepfe", 1)) > 1:
                fehler.insert(0, "a figure with two heads")
        except (TypeError, ValueError):
            pass
        if p.get("gesicht_ok") is False:
            fehler.insert(0, "a face is missing or deformed")
        for teil, soll in (("arme", 2), ("beine", 2)):
            try:
                n = int(p.get(teil))
            except (TypeError, ValueError):
                continue
            if n > soll:
                fehler.insert(0, f"a person with {n} {'arms' if teil == 'arme' else 'legs'}")
    try:
        if int(daten.get("koepfe_gesamt", 0)) > int(daten.get("koerper_gesamt", 99)) >= 1:
            fehler.insert(0, "more heads than bodies (a body with two heads)")
    except (TypeError, ValueError):
        pass
    if daten.get("schwebt"):
        fehler.insert(0, "a figure floats above the ground (shadow detached)")
    if daten.get("schrift"):
        fehler.insert(0, "text or writing in the image")
    if daten.get("modern"):
        fehler.insert(0, "modern objects")
    if pflicht and daten.get("pflicht_erfuellt") is False:
        fehler.insert(0, "the MUST point is not visible as described")
    fehler = list(dict.fromkeys(fehler))
    return not fehler, fehler[:5]
