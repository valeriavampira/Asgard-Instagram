"""Tägliche Story aus einem Bilder-Ordner, der Reihe nach (z.B. die 24 Runen des Futhark).

settings.yml:
    daily_story:
      active: true
      start: "2026-12-28"        # erster Tag
      days: [mon, tue, wed, thu, fri]
      time: "17:00"              # Uhrzeit (Zeitzone aus schedule → timezone)
      folder: "content/runas"    # Bilder; Reihenfolge aus orden.txt im Ordner (ein Dateiname pro Zeile)

Jedes Bild einmal pro Runde. Sind alle durch, beginnt die Reihe wieder von vorn.
Läuft gerade eine Reel-Freigabe (Reel wartet oder ist freigegeben), wird die Story erst danach gepostet,
damit die Dateien des Reels im Branch "media" bleiben.
"""
import os
import subprocess
from datetime import date

import yaml
from PIL import Image, ImageFilter

from .einstellungen import AUSGABE, ROOT
from .sprache import DATEINAME, t

B, H = 1080, 1920
TAGE = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
        "mo": 0, "di": 1, "mi": 2, "do": 3, "fr": 4, "sa": 5, "so": 6}


def einstellungen():
    try:
        with open(os.path.join(ROOT, DATEINAME), encoding="utf-8") as f:
            roh = (yaml.safe_load(f) or {}).get("daily_story") or {}
    except OSError:
        return None
    if not roh.get("active"):
        return None
    h, _, m = str(roh.get("time", "10:00")).partition(":")
    tage = [TAGE[str(x).lower()[:3]] for x in roh.get("days") or list(TAGE)[:7] if str(x).lower()[:3] in TAGE]
    return {"start": date.fromisoformat(str(roh.get("start"))), "stunde": int(h), "minute": int(m or 0),
            "tage": tage, "ordner": os.path.join(ROOT, str(roh.get("folder", "content/runas"))),
            "musik": os.path.join(ROOT, str(roh["music"])) if roh.get("music") else None,
            "dauer": int(roh.get("seconds", 15))}


def reihenfolge(ordner):
    datei = os.path.join(ordner, "orden.txt")
    if os.path.exists(datei):
        with open(datei, encoding="utf-8") as f:
            namen = [z.strip() for z in f if z.strip() and not z.startswith("#")]
    else:
        namen = sorted(n for n in os.listdir(ordner) if n.lower().endswith((".png", ".jpg", ".jpeg", ".webp")))
    return [n for n in namen if os.path.exists(os.path.join(ordner, n))]


def story_bild(quelle, ziel):
    """Quadratisches Bild mittig auf 1080x1920, Hintergrund: dasselbe Bild stark vergrößert, unscharf, dunkel."""
    bild = Image.open(quelle).convert("RGBA")
    grund = Image.new("RGBA", bild.size, (20, 15, 10, 255))
    grund.alpha_composite(bild)
    bild = grund.convert("RGB")
    hinten = bild.resize((H, H)).crop(((H - B) // 2, 0, (H - B) // 2 + B, H))
    hinten = hinten.resize((B // 4, H // 4)).filter(ImageFilter.GaussianBlur(12)).resize((B, H))
    hinten = Image.blend(hinten, Image.new("RGB", (B, H), (0, 0, 0)), 0.55)
    breite = 1000
    vorne = bild.resize((breite, int(bild.height * breite / bild.width)), Image.LANCZOS)
    hinten.paste(vorne, ((B - breite) // 2, (H - vorne.height) // 2))
    hinten.save(ziel, "JPEG", quality=92)
    return ziel


def story_video(bild, musik, ziel, dauer=15):
    """Macht aus dem Story-Bild ein kurzes Video: langsamer Zoom, Musik mit Ein- und Ausblenden."""
    from . import video
    video.ffmpeg_bereit()
    fps, frames = 30, dauer * 30
    befehl = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(fps), "-i", bild,
              "-stream_loop", "-1", "-i", musik, "-filter_complex",
              f"[0:v]scale=2160:3840,zoompan=z='1+0.06*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":d={frames}:s=1080x1920:fps={fps},format=yuv420p[v];"
              f"[1:a]afade=t=in:d=0.3,afade=t=out:st={dauer - 1.5}:d=1.5,loudnorm=I=-14:TP=-1.5[a]",
              "-map", "[v]", "-map", "[a]", "-t", str(dauer), "-c:v", "libx264", "-preset", "veryfast",
              "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-movflags", "+faststart", ziel]
    subprocess.run(befehl, check=True)


def faellig(cfg, verlauf, jetzt):
    """Name des heute zu postenden Bildes oder None."""
    e = einstellungen()
    if not e or jetzt.date() < e["start"] or jetzt.weekday() not in e["tage"]:
        return None
    st = verlauf.get("tagesstory") or {}
    if st.get("zuletzt") == jetzt.date().isoformat():
        return None
    if (jetzt.hour, jetzt.minute) < (e["stunde"], e["minute"]):
        return None
    freigabe = verlauf.get("freigabe") or {}
    if freigabe.get("datum") == jetzt.date().isoformat() and freigabe.get("status") in ("wartet", "frei"):
        return None  # erst nach dem Reel, sonst fehlen dessen Dateien im Branch media
    alle = reihenfolge(e["ordner"])
    offen = [n for n in alle if n not in st.get("benutzt", [])]
    return offen[0] if offen else (alle[0] if alle else None)  # alle durch: von vorn


def lauf(cfg, verlauf, jetzt, bereitstellen, token, uid, veroeffentlichen, speichern):
    """Postet die heutige Story, falls fällig. Gibt den Namen zurück oder None."""
    name = faellig(cfg, verlauf, jetzt)
    if not name:
        return None
    e = einstellungen()
    os.makedirs(AUSGABE, exist_ok=True)
    datei = os.path.join(AUSGABE, f"tagesstory_{os.path.splitext(name)[0]}_{jetzt:%Y%m%d}.jpg")
    story_bild(os.path.join(e["ordner"], name), datei)
    if e.get("musik") and os.path.exists(e["musik"]):
        bild, datei = datei, datei[:-4] + ".mp4"
        story_video(bild, e["musik"], datei, e["dauer"])
        os.remove(bild)
    bereitstellen()
    post = {"typ": "story", "datei": os.path.relpath(datei, ROOT), "caption": "", "text": name}
    veroeffentlichen(token, uid, post)
    st = verlauf.setdefault("tagesstory", {})
    st["zuletzt"] = jetzt.date().isoformat()
    alle = reihenfolge(e["ordner"])
    benutzt = [n for n in st.get("benutzt", []) if n in alle]
    if set(alle) <= set(benutzt):  # Runde komplett: neue Runde beginnt mit diesem Bild
        benutzt = []
    st["benutzt"] = benutzt + [name]
    speichern(verlauf)
    print(t(f"✅ Tages-Story gepostet: {name}", f"✅ Daily story posted: {name}"))
    return name
