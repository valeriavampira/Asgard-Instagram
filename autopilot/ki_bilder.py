"""KI-Bilder über Cloudflare Workers AI (kostenloses Tageskontingent).

FLUX-1 Schnell braucht ca. 60 der 10.000 kostenlosen "Neurons" pro Tag und Bild,
ein Story-Reel mit 7 Bildern also ca. 420. Fällt alles aus, gibt es einen Farbverlauf.
"""
import base64
import io
import os
import time

import requests
from PIL import Image

from .sprache import EN, t

# Wichtig: Diese Bild-KIs kennen keine Verneinung. Was im Text vorkommt ("no blood"), malen sie eher hinein.
# Deshalb nur beschreiben, was man sehen will.

# Bildstile zur Auswahl (account → bildstil). Cloudflare hat keine fertigen Stil-Voreinstellungen,
# der Stil wird über die Bildbeschreibung gesteuert. Bewusst ohne Namen von Studios oder Künstlern.
STILE = {
    "foto": ("Realistisch (Foto)", "realistic photograph, natural light, high detail, 35mm lens"),
    "kino": ("Kinofilm", "cinematic film still, dramatic lighting, shallow depth of field, color graded"),
    "anime": ("Anime, handgezeichnet", ("hand-drawn anime illustration, soft painted backgrounds, gentle pastel "
                                       "colors, whimsical and warm, detailed scenery")),
    "comic": ("Comic", "comic book illustration, bold black ink outlines, flat vibrant colors, halftone shading"),
    "3d": ("3D-Animation", "3D animated movie style, soft rounded shapes, warm global illumination, colorful, cute"),
    "aquarell": ("Aquarell", "watercolor painting, soft washes, visible paper texture, delicate colors"),
    "oelgemaelde": ("Ölgemälde", "classical oil painting, visible brush strokes, rich deep colors, museum quality"),
    "skizze": ("Bleistiftskizze", "detailed pencil sketch, graphite on paper, cross-hatching, monochrome"),
    "pixel": ("Pixel-Art", ("8-bit pixel art, large clearly visible square pixels, low resolution retro video game "
                            "scene, limited color palette")),
    "flach": ("Flache Illustration", "flat vector illustration, minimal clean shapes, limited color palette, modern"),
    "vintage": ("Vintage-Foto", "vintage 1970s photograph, film grain, faded warm colors, light leaks"),
    "duester": ("Dunkel und düster", "dark moody photograph, low key lighting, fog, desaturated cold colors"),
    "fantasy": ("Fantasy", "epic fantasy concept art, magical glowing atmosphere, highly detailed, dramatic sky"),
}
# Englische Namen der Stile (Schlüssel in einstellungen.yml, Anzeige)
STILE_EN = {
    "foto": ("photo", "Realistic (photo)"), "kino": ("cinematic", "Cinematic film"),
    "anime": ("anime", "Anime, hand-drawn"), "comic": ("comic", "Comic"), "3d": ("3d", "3D animation"),
    "aquarell": ("watercolor", "Watercolor"), "oelgemaelde": ("oil_painting", "Oil painting"),
    "skizze": ("sketch", "Pencil sketch"), "pixel": ("pixel", "Pixel art"), "flach": ("flat", "Flat illustration"),
    "vintage": ("vintage", "Vintage photo"), "duester": ("dark", "Dark and moody"), "fantasy": ("fantasy", "Fantasy"),
}


def stil_name(schluessel):
    """(Schlüssel wie in einstellungen.yml, Anzeigename) in der Sprache des Kits."""
    if EN:
        return STILE_EN[schluessel]
    return schluessel, STILE[schluessel][0]


STIL_PROBE_MOTIV = "a small cozy house by a lake with mountains behind it, a cat sitting on the porch, evening"

OHNE_TEXT = "clean composition, plain unmarked surfaces, no text"
# FLUX.2 klein zuerst: deutlich weniger Fehler bei Körpern, Händen und Gegenständen als FLUX.1 schnell,
# braucht aber nur ca. 160 der 10.000 kostenlosen Neurons pro Bild. schnell bleibt als Ersatz.
MODELLE = ["@cf/black-forest-labs/flux-2-klein-4b", "@cf/black-forest-labs/flux-1-schnell"]
BREITE, HOEHE = 768, 1344


def _bild_aus(resp):
    if resp.headers.get("content-type", "").startswith("image/"):
        return resp.content
    bild = (resp.json().get("result") or {}).get("image")
    if not bild:
        raise RuntimeError(t("Antwort ohne Bild", "response without image"))
    return base64.b64decode(bild)


# Referenzbilder (JPEG-Bytes, höchstens 4, kleiner als 512x512) für FLUX.2: gleiche Figuren in jedem Bild.
# Wird von reels.py pro Bild gesetzt und danach geleert.
REFERENZEN = []


def _erzeugen_cloudflare(prompt, http=requests, schlafen=time.sleep):
    """Gibt ein PIL-Bild zurück oder None, wenn kein Modell geliefert hat."""
    konto = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not konto or not token:
        return None
    if "no text" not in prompt:
        prompt = f"{prompt}, {OHNE_TEXT}"
    for modell in MODELLE:
        url = f"https://api.cloudflare.com/client/v4/accounts/{konto}/ai/run/{modell}"
        for versuch in range(3):
            try:
                if "flux-2" in modell:
                    form = {"prompt": prompt, "width": str(BREITE), "height": str(HOEHE)}
                    teile = {k: (None, v) for k, v in form.items()}
                    for nr, daten in enumerate(REFERENZEN[:4]):
                        teile[f"input_image_{nr}"] = (f"ref{nr}.jpg", daten, "image/jpeg")
                    resp = http.post(url, headers={"Authorization": f"Bearer {token}"}, files=teile, timeout=180)
                else:
                    resp = http.post(url, headers={"Authorization": f"Bearer {token}"},
                                     json={"prompt": prompt, "steps": 8}, timeout=180)
                if resp.ok:
                    return Image.open(io.BytesIO(_bild_aus(resp))).convert("RGB")
                if "daily free allocation" in resp.text:
                    print(t("Bild-KI: Tageskontingent von Cloudflare aufgebraucht, nehme Farbverlauf.",
                            "Image AI: Cloudflare daily allowance used up, using a colour gradient."))
                    return None
                if resp.status_code not in (429, 500, 502, 503, 504):
                    print(t("Bild-KI", "Image AI") + f" {modell}: HTTP {resp.status_code}")
                    break
            except (requests.RequestException, RuntimeError, OSError) as exc:
                print(t("Bild-KI", "Image AI") + f" {modell}: {type(exc).__name__}")
            schlafen(8 * (versuch + 1))
    return None


def _erzeugen_pollinations(prompt, http=requests):
    """Optionaler Ersatz: pollinations.ai (Secret POLLINATIONS_API_KEY). None, wenn nicht eingerichtet."""
    schluessel = os.environ.get("POLLINATIONS_API_KEY", "").strip()
    if not schluessel:
        return None
    from urllib.parse import quote

    for versuch in range(2):
        try:
            resp = http.get(f"https://gen.pollinations.ai/image/{quote(prompt[:1500], safe='')}",
                            params={"model": "flux", "width": BREITE, "height": HOEHE, "nologo": "true"},
                            headers={"Authorization": f"Bearer {schluessel}"}, timeout=180)
            if resp.ok and resp.headers.get("Content-Type", "").startswith("image/"):
                return Image.open(io.BytesIO(resp.content)).convert("RGB")
            print(t("Bild-KI", "Image AI") + f" Pollinations: HTTP {resp.status_code}")
        except (requests.RequestException, OSError) as exc:
            print(t("Bild-KI", "Image AI") + f" Pollinations: {type(exc).__name__}")
        time.sleep(10)
    return None


def erzeugen(prompt, *args, **kwargs):
    """Erst Cloudflare, bei Ausfall oder leerem Kontingent Pollinations (falls eingerichtet)."""
    if os.environ.get("KIT_BILD_KI") == "pollinations":
        return _erzeugen_pollinations(prompt if "no text" in prompt else f"{prompt}, {OHNE_TEXT}") or \
            _erzeugen_cloudflare(prompt, *args, **kwargs)
    return _erzeugen_cloudflare(prompt, *args, **kwargs) or _erzeugen_pollinations(
        prompt if "no text" in prompt else f"{prompt}, {OHNE_TEXT}")


def stilproben(ordner, motiv=STIL_PROBE_MOTIV, erzeugen_fn=None):
    """Erzeugt dasselbe Motiv in allen Bildstilen, mit Namen im Bild. Gibt die Dateien zurück."""
    from PIL import ImageDraw, ImageFont

    from .design import _schrift

    erzeugen_fn = erzeugen_fn or erzeugen
    os.makedirs(ordner, exist_ok=True)
    fertig = []
    for intern, (_, stil) in STILE.items():
        schluessel, name = stil_name(intern)
        bild = erzeugen_fn(f"{motiv}, {stil}")
        if bild is None:
            print(t(f"Bildstil {schluessel}: kein Bild", f"Image style {schluessel}: no image"))
            continue
        bild.thumbnail((640, 640))
        zeichnen = ImageDraw.Draw(bild)
        try:
            font = _schrift("Poppins-Bold", 30)
        except Exception:  # noqa: BLE001
            font = ImageFont.load_default()
        text = f"{name}  ·  {schluessel}"
        zeichnen.rectangle([0, bild.height - 56, bild.width, bild.height], fill=(0, 0, 0))
        zeichnen.text((16, bild.height - 48), text, fill=(255, 255, 255), font=font)
        ziel = os.path.join(ordner, t(f"bildstil_{schluessel}.jpg", f"style_{schluessel}.jpg"))
        bild.save(ziel, quality=85)
        fertig.append(ziel)
        print(t(f"Bildstil {schluessel} erstellt", f"Image style {schluessel} created"))
    return fertig
