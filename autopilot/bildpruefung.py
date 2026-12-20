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
    "@cf/google/gemma-3-12b-it",
]
FRAGE = """You check an AI-generated image for an Instagram Reel about Norse mythology.
Intended scene: {szene}
Look closely. Answer ONLY with JSON: {{"ok": true or false, "fehler": ["short description per defect"]}}
Set "ok": false ONLY for clear, clearly visible defects:
- ANY text, letters, scribbles that look like writing, signs or boards with words, open books with writing,
  numbers, signatures or watermarks (also small ones in a corner)
- deformed bodies: count the legs of every animal (a wolf has exactly 4) and the arms and legs of every
  person; extra or missing arms, legs, paws, hands or heads, merged figures or animals, people or creatures
  whose face is missing, blank or melted, extra fingers, wrong number of eyes (one eye is correct only for
  Odin, one hand only for Tyr after he lost it)
- modern objects (cars, phones, power lines, modern buildings or clothes)
- the main subject of the scene is completely missing (e.g. no wolf at all in a scene about a wolf)
- an important detail is clearly wrong: an animal standing upright like a human or holding an object with
  its paws, Odin with two visible eyes, an object in a clearly different place than described
{pflicht}
Apart from the points above (and anything under "THIS MUST BE VISIBLE"), do NOT judge mythological
accuracy, setting (wooden or golden hall, island or shore), age or size of a figure, colours, clothing,
missing side details, number of side figures or whether a figure "looks like" a god. Simple Viking Age tools,
anvils, pots and buckles are NOT modern. Artistic style, darkness and small imperfections are fine."""

_tot = set()  # Modelle, die in diesem Lauf nicht antworten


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
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else None


def pruefen(bild, szene, http=requests, pflicht=""):
    """(ok, fehler). ok=True auch dann, wenn nicht geprüft werden konnte."""
    konto = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not konto or not token:
        return True, []
    inhalt = [{"type": "text", "text": FRAGE.format(szene=szene[:400], pflicht=(
        "- THIS MUST BE VISIBLE EXACTLY LIKE THIS, otherwise ok=false: " + pflicht) if pflicht else "")},
              {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _jpeg_base64(bild)}}]
    for modell in MODELLE:
        if modell in _tot:
            continue
        try:
            resp = http.post(f"https://api.cloudflare.com/client/v4/accounts/{konto}/ai/run/{modell}",
                             headers={"Authorization": f"Bearer {token}"}, timeout=90,
                             json={"messages": [{"role": "user", "content": inhalt}], "max_tokens": 300,
                                   "temperature": 0.1})
            if not resp.ok:
                print(f"  Bildprüfung {modell.split('/')[-1]}: HTTP {resp.status_code}")
                _tot.add(modell)
                continue
            daten = _antwort(resp.json())
            if not isinstance(daten, dict) or "ok" not in daten:
                _tot.add(modell)
                continue
            fehler = [str(x) for x in daten.get("fehler") or []][:4]
            return bool(daten["ok"]) or not fehler, fehler
        except Exception as exc:  # noqa: BLE001 - nächstes Prüfmodell
            print(f"  Bildprüfung {modell.split('/')[-1]}: {type(exc).__name__}")
            _tot.add(modell)
    return True, []
