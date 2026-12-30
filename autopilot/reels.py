"""Reels für die Inhaltsarten "geschichten" (KI-Story-Reel) und "eigene_medien" (eigene Fotos/Videos)."""
import os
import random
import re
import shutil
import tempfile

from PIL import Image

from . import design, ki_bilder, video
from .einstellungen import MEDIEN, KitFehler
from .sprache import EN, ES, aus, t

BILDENDUNGEN = (".jpg", ".jpeg", ".png", ".webp", ".heic")

try:  # iPhone-Fotos (HEIC) lesen können
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass
PAUSE = 0.35  # kurze Pause nach jedem gesprochenen Satz


def lesezeit(text):
    return max(2.5, len(text.replace("*", "").split()) / 2.6 + 1.0)


def _titelbild(hintergrund_png, text_ebene, ziel):
    basis = Image.open(hintergrund_png).convert("RGBA")
    Image.alpha_composite(basis, text_ebene).convert("RGB").save(ziel, "JPEG", quality=90)
    return ziel


# ---------------------------------------------------------------- Story-Reel

def segmente(cfg, skript):
    name = cfg["name_im_bild"] or f"@{cfg['instagram_name']}"
    teile = [{"text": skript["hook"]["text"], "bild": 0, "gross": True}]
    teile += [{"text": s["text"], "bild": i + 1, "gross": False} for i, s in enumerate(skript["szenen"])]
    teile.append({"text": skript["frage"], "bild": 0, "gross": True,
                  "unterzeile": t(f"Folge {name} für mehr", aus(f"Follow {name} for more",
                                                                     f"Seguí a {name} para más historias")),
                  "sprechen": skript["frage"].replace("*", "") + t(" Schreib es in die Kommentare.",
                                                                   aus(" Tell me in the comments.",
                                                                       " Contámelo en los comentarios."))})
    if skript.get("quelle_art") == "edda" and ES:  # Serien-Abschluss, gesprochen und im Bild
        teile[-1]["unterzeile"] = "Seguinos para más historias nórdicas"
        teile[-1]["sprechen"] += " Seguinos para más historias nórdicas."
    return teile


def eigene_fotos():
    """Nur Fotos (keine Videos) aus dem Ordner medien."""
    return [os.path.join(MEDIEN, f) for f in eigene_medien_liste() if f.lower().endswith(BILDENDUNGEN)]


def _bildquelle(wahl, zufall=random):
    """Bilder für Sprecher-Reels: "ki", "eigene" (Fotos aus medien) oder "gemischt" (abwechselnd)."""
    if wahl == "ki":
        return ki_bilder.erzeugen
    fotos = eigene_fotos()
    if not fotos:
        print(t("Hinweis: geschichten → bilder will eigene Fotos, aber im Ordner medien liegen keine. Nehme KI-Bilder.",
                "Note: stories → images wants your own photos, but the media folder has none. Using AI images."))
        return ki_bilder.erzeugen
    zufall.shuffle(fotos)
    zaehler = {"n": 0}

    def quelle(prompt):
        from PIL import Image, ImageOps

        i = zaehler["n"]
        zaehler["n"] += 1
        if wahl == "gemischt" and i % 2 == 1:
            return ki_bilder.erzeugen(prompt)
        with Image.open(fotos[i % len(fotos)]) as bild:
            return ImageOps.exif_transpose(bild).convert("RGB")

    return quelle


def _sprechen(teile, sprecher, arbeit):
    stimmen, dauern = [], []
    for i, teil in enumerate(teile):
        if sprecher:
            wav = os.path.join(arbeit, f"stimme_{i}.wav")
            gesagt = teil.get("sprechen", teil["text"])
            if ES:  # nordische Namen richtig aussprechen (z.B. "Tyr" -> "Tir")
                from . import nordisch

                gesagt = nordisch.aussprechen(gesagt)
            d = sprecher.sprechen(gesagt, wav) + PAUSE
            stimmen.append(wav)
        else:
            d = lesezeit(teil["text"])
            stimmen.append(None)
        dauern.append(round(max(2.0, d), 2))
    return stimmen, dauern


def sprechen_mit_ersatz(teile, sprecher, arbeit):
    """Fällt die Online-Stimme mitten im Reel aus, spricht die Offline-Stimme das ganze Reel."""
    try:
        return _sprechen(teile, sprecher, arbeit)
    except Exception as exc:
        from . import sprecher as sprecher_modul

        if not isinstance(sprecher, sprecher_modul.EdgeSprecher):
            raise
        print(t(f"Online-Stimme ausgefallen ({type(exc).__name__}), nehme die Offline-Stimme.",
                f"Online voice failed ({type(exc).__name__}), using the offline voice."))
        return _sprechen(teile, sprecher_modul.ersatz(sprecher.tempo, sprecher.stimmung), arbeit)


def _gepruefter_versuch(bild_quelle, voll, szene, nr, budget, pflicht="", einfach=None):
    """Bild erzeugen und prüfen (bildpruefung.py). Bei deutlichen Fehlern neu erzeugen, höchstens 3 Versuche;
    sonst das Bild mit den wenigsten Fehlern."""
    from . import bildpruefung

    bestes, bestes_n, fehler = None, 99, []
    for versuch in range(3):
        if versuch == 2 and einfach:  # letzter Versuch: einfachere Szene, die die Bild-KI sicher kann
            voll, szene, pflicht = einfach, einfach, ""
        if versuch == 0 or (versuch == 2 and einfach):
            prompt = voll
        else:  # beim neuen Versuch genau das vermeiden, was bemängelt wurde
            prompt = voll + ", anatomically correct, clean, simple composition"
            if any(re.search(r"text|letter|sign|writ|book|watermark|signature", f, re.I) for f in fehler):
                prompt += ", absolutely no signs, no books, no writing, no letters anywhere"
        bild = bild_quelle(prompt)
        if bild is None:
            return bestes
        ok, fehler = bildpruefung.pruefen(bild, szene, pflicht=pflicht)
        if ok:
            if versuch:
                print(t(f"  Bild {nr + 1}: Versuch {versuch + 1} ok", f"  Image {nr + 1}: attempt {versuch + 1} ok"))
            return bild
        print(t(f"  Bild {nr + 1} verworfen: ", f"  Image {nr + 1} rejected: ") + "; ".join(fehler)[:200])
        if len(fehler) < bestes_n:
            bestes, bestes_n = bild, len(fehler)
        if budget["neu"] <= 0:
            break
        budget["neu"] -= 1
    return bestes


def geschichten_reel(cfg, skript, ziel, musik=None, sprecher=None, bild_quelle=None, zufall=random):
    """Baut das Reel. Gibt (dauer, titelbild_jpg, bildquellen) zurück."""
    g = cfg["geschichten"]
    bild_quelle = bild_quelle or _bildquelle(g.get("bilder", "ki"), zufall)
    video.ffmpeg_bereit()
    arbeit = tempfile.mkdtemp(prefix="reel_")
    try:
        prompts = [skript["hook"]["bild"]] + [s["bild"] for s in skript["szenen"]]
        bilder, quellen = [], []
        edda = skript.get("quelle_art") == "edda"
        budget = {"neu": 14}  # höchstens 14 zusätzliche Bilder pro Reel, wenn die Prüfung Fehler findet
        if edda:
            from . import nordisch
        for i, prompt in enumerate(prompts):
            stil = g['bildstil'] or 'cinematic painting, dramatic light'
            if edda and i == 0 and skript.get("wiki_bild"):  # echtes Gemälde als erstes Bild
                try:
                    info = nordisch.illustration(skript["wiki_bild"])
                    if info:
                        bild = nordisch.illustration_bild(info)
                        bilder.append(design.ki_bild_vorbereiten(bild, os.path.join(arbeit, f"bild_{i}.png")))
                        quellen.append("commons")
                        skript["titelbild_info"] = info
                        print(t(f"Bild 1: echtes Gemälde ({info['datei']})", f"Image 1: real artwork ({info['datei']})"))
                        continue
                except Exception as exc:
                    print(t(f"Echtes Titelbild nicht ladbar ({type(exc).__name__}), nehme KI-Bild.",
                            f"Real cover image not loadable ({type(exc).__name__}), using an AI image."))
            if edda:  # Figuren so malen, wie die Edda sie beschreibt, und jedes Bild prüfen
                teil = skript["hook"] if i == 0 else skript["szenen"][i - 1]
                einfach = teil.get("bild_einfach")
                from . import ki_bilder

                refs = nordisch.referenzen(prompt)  # Referenzbilder der Figuren: gleiches Aussehen in jedem Reel
                ki_bilder.REFERENZEN[:] = [open(pf, "rb").read() for _, pf in refs]
                if refs:
                    print(t(f"  Bild {i + 1}: Referenz ", f"  Image {i + 1}: reference ") + ", ".join(n for n, _ in refs))
                try:
                    bild = _gepruefter_versuch(
                        bild_quelle, nordisch.mit_referenzen(nordisch.bild_prompt(prompt, stil), refs), prompt, i,
                        budget, teil.get("pruefen", ""),
                        nordisch.mit_referenzen(nordisch.bild_prompt(einfach, stil), refs) if einfach else None)
                finally:
                    ki_bilder.REFERENZEN[:] = []
            else:
                bild = bild_quelle(f"{prompt}, {stil}, vertical 9:16, no text")
            if bild is None:
                bild = design.hintergrund(cfg, f"verlauf:{zufall.randrange(len(cfg['farbverlaeufe']))}", design.HOCH)
                quellen.append("farbverlauf")
            else:
                if edda:
                    bild = nordisch.farblook(bild)
                quellen.append("ki")
            bilder.append(design.ki_bild_vorbereiten(bild, os.path.join(arbeit, f"bild_{i}.png")))
        # Wie bei den Grusel-Reels: lieber nicht posten als ein Reel mit vielen leeren Farbflächen.
        if edda and quellen.count("farbverlauf") > 2:
            raise KitFehler(t(f"{quellen.count('farbverlauf')} von {len(quellen)} Bildern konnten nicht erzeugt werden. "
                              "Das Reel wird nicht gepostet, die Geschichte bleibt für den nächsten Lauf.",
                              f"{quellen.count('farbverlauf')} of {len(quellen)} images could not be made. "
                              "The Reel is not posted, the story stays for the next run."))

        teile = segmente(cfg, skript)
        stimmen, dauern = sprechen_mit_ersatz(teile, sprecher, arbeit)

        clips, titelbild = [], None
        for i, teil in enumerate(teile):
            ebene = design.untertitel_ebene(teil["text"], g["akzentfarbe"], teil["gross"], teil.get("unterzeile", ""),
                                            cfg["textfarbe"])
            ebene_png = os.path.join(arbeit, f"text_{i}.png")
            ebene.save(ebene_png)
            if i == 0:
                titelbild = _titelbild(bilder[0], ebene, os.path.splitext(ziel)[0] + "_titel.jpg")
            letzter = i == len(teile) - 1
            dauer = dauern[i] + (0 if letzter else video.UEBERBLENDUNG)
            c = os.path.join(arbeit, f"clip_{i}.mp4")
            video.clip(bilder[teil["bild"]], dauer, c, ebene_png, zoom_rein=i % 2 == 0)
            clips.append(c)

        stumm = os.path.join(arbeit, "stumm.mp4")
        video.zusammenfuegen(clips, dauern, stumm)
        stumm = video.wasserzeichen(stumm, os.path.join(arbeit, "stumm_logo.mp4"))
        stimme = None
        if sprecher:
            stimme = os.path.join(arbeit, "stimme.wav")
            video.tonspur(stimmen, dauern, stimme)
        gesamt = sum(dauern)
        video.fertigstellen(stumm, ziel, gesamt, stimme, musik, cfg["musik_lautstaerke"])
        return round(gesamt, 1), titelbild, quellen
    finally:
        shutil.rmtree(arbeit, ignore_errors=True)


HERKUNFT = {
    "eigene_quellen": "Quelle: {quelle}. Bilder KI-generiert.",
    "wissen": "Bilder KI-generiert.",
    "nacherzaehlung": "Nacherzählt nach {quelle}. Bilder KI-generiert.",
    "wikipedia": "Quelle: Wikipedia ({titel}). Bilder KI-generiert.",
    "fiktion": "Fiktive Geschichte, frei erfunden. Bilder KI-generiert.",
    "eigene_texte": "Bilder KI-generiert.",
}
if EN:
    HERKUNFT = {
        "eigene_quellen": "Source: {quelle}. Images AI-generated.",
        "wissen": "Images AI-generated.",
        "nacherzaehlung": "Retold from {quelle}. Images AI-generated.",
        "wikipedia": "Source: Wikipedia ({titel}). Images AI-generated.",
        "fiktion": "Fictional story, made up. Images AI-generated.",
        "eigene_texte": "Images AI-generated.",
    }
if ES:
    HERKUNFT = {
        "eigene_quellen": "Fuente: {quelle}. Imágenes generadas con IA.",
        "wissen": "Imágenes generadas con IA.",
        "nacherzaehlung": "Basado en {quelle}. Imágenes generadas con IA.",
        "wikipedia": "Fuente: Wikipedia ({titel}). Imágenes generadas con IA.",
        "fiktion": "Historia ficticia. Imágenes generadas con IA.",
        "eigene_texte": "Imágenes generadas con IA.",
    }
KI_BILDER = t("Bilder KI-generiert.", aus("Images AI-generated.", "Imágenes generadas con IA."))


def _herkunft(skript):
    art = skript.get("quelle_art", "wikipedia")
    if art == "edda":
        from . import nordisch

        return nordisch.herkunft(skript)
    if art == "nacherzaehlung":
        q = skript.get("quelle") or ""
        if skript.get("quelle_projekt") == "wikipedia" and skript.get("quelle_artikel"):
            herkunft = f"{q}, " if q and q.lower() not in skript.get("titel", "").lower() else ""
            return t(f"Nacherzählt ({herkunft}Inhalt nach Wikipedia: {skript['quelle_artikel']}). ",
                     f"Retold ({herkunft}plot from Wikipedia: {skript['quelle_artikel']}). ") + KI_BILDER
        if skript.get("quelle_projekt") == "wikisource":
            zusatz = q if q and q.lower() not in skript.get("titel", "").lower() else skript.get("titel", "")
            return HERKUNFT["nacherzaehlung"].format(quelle=f"{zusatz} ({t('Originaltext', 'original text')}: Wikisource)")
        if q and q.lower() not in skript.get("titel", "").lower():
            from . import bibel
            q = f"{q} ({bibel.UEBERSETZUNG})" if bibel.ist_stelle(q) else q
            return HERKUNFT["nacherzaehlung"].format(quelle=q)
        return t("Nacherzählt nach der Überlieferung. ", "Retold from tradition. ") + KI_BILDER
    if art == "wissen" and skript.get("quelle"):
        if skript.get("quelle_projekt") == "wikivoyage":
            return f"{t('Infos', 'Info')}: Wikivoyage ({skript['quelle']}). " + KI_BILDER
        return f"{t('Fakten', 'Facts')}: Wikipedia ({skript['quelle']}). " + KI_BILDER
    return HERKUNFT.get(art, "").format(titel=skript.get("titel", ""), quelle=skript.get("quelle", ""))


def geschichten_caption(cfg, skript, zufall=random):
    hook = skript["hook"]["text"].replace("*", "")
    tags = list(dict.fromkeys(skript.get("hashtags", []) + cfg["geschichten"]["hashtags"]))[:8]
    teile = [hook, "", skript["frage"].replace("*", "") + " 👇", "",
             _herkunft(skript),
             "", " ".join(tags)]
    return "\n".join(teile).strip()[:2200]


# ---------------------------------------------------------------- Reel aus eigenen Fotos/Videos

def eigene_medien_liste():
    if not os.path.isdir(MEDIEN):
        return []
    endungen = BILDENDUNGEN + video.VIDEOENDUNGEN
    return sorted(f for f in os.listdir(MEDIEN) if f.lower().endswith(endungen) and not f.startswith("."))


def medien_waehlen(cfg, verlauf, zufall=random):
    """N unbenutzte Dateien; sind nicht genug übrig, beginnt eine neue Runde."""
    alle = eigene_medien_liste()
    n = cfg["eigene_medien"]["pro_reel"]
    benutzt = [m for m in verlauf.get("medien_benutzt", []) if m in alle]
    frei = [m for m in alle if m not in benutzt]
    if len(frei) >= n:
        wahl = zufall.sample(frei, n)
    else:  # Rest der Runde plus die am längsten nicht genutzten
        wahl = frei + benutzt[: n - len(frei)]
    return sorted(wahl, key=alle.index)


def _foto_vorbereiten(pfad, ziel):
    """Handy-Fotos richtig drehen (EXIF) und als PNG speichern, damit ffmpeg sie sicher liest."""
    from PIL import ImageOps

    ImageOps.exif_transpose(Image.open(pfad)).convert("RGB").save(ziel, "PNG")
    return ziel


def medien_reel(cfg, dateien, ziel, eintrag=None, musik=None):
    """Clips aus eigenen Fotos/Videos mit Überblendung, optional ein Spruch darüber."""
    m = cfg["eigene_medien"]
    video.ffmpeg_bereit()
    arbeit = tempfile.mkdtemp(prefix="medien_")
    try:
        ebene_png, titel_ebene = None, None
        if eintrag and m["text_einblenden"]:
            titel_ebene = design.untertitel_ebene(eintrag["text"], "#FFFFFF", True,
                                                  cfg["name_im_bild"], cfg["textfarbe"])
            ebene_png = os.path.join(arbeit, "text.png")
            titel_ebene.save(ebene_png)
        dauern = [m["sekunden_pro_clip"]] * len(dateien)
        clips = []
        quellen = []
        for i, datei in enumerate(dateien):
            pfad = os.path.join(MEDIEN, datei)
            if not video.ist_video(pfad):
                pfad = _foto_vorbereiten(pfad, os.path.join(arbeit, f"foto_{i}.png"))
            quellen.append(pfad)
            letzter = i == len(dateien) - 1
            c = os.path.join(arbeit, f"clip_{i}.mp4")
            video.clip(pfad, dauern[i] + (0 if letzter else video.UEBERBLENDUNG), c, ebene_png, zoom_rein=i % 2 == 0)
            clips.append(c)
        stumm = os.path.join(arbeit, "stumm.mp4")
        video.zusammenfuegen(clips, dauern, stumm)
        stumm = video.wasserzeichen(stumm, os.path.join(arbeit, "stumm_logo.mp4"))
        gesamt = sum(dauern)
        video.fertigstellen(stumm, ziel, gesamt, None, musik, cfg["musik_lautstaerke"])

        # Titelbild: erstes Foto (bzw. erstes Bild aus dem ersten Video) mit Text
        titel_png = os.path.join(arbeit, "titel.png")
        erstes = quellen[0]
        if video.ist_video(erstes):
            video._ff(["-i", erstes, "-frames:v", "1", os.path.join(arbeit, "frame.png")])
            erstes = os.path.join(arbeit, "frame.png")
        design._cover(Image.open(erstes).convert("RGB"), design.HOCH).save(titel_png)
        ebene = titel_ebene or Image.new("RGBA", design.HOCH, (0, 0, 0, 0))
        titelbild = _titelbild(titel_png, ebene, os.path.splitext(ziel)[0] + "_titel.jpg")
        return round(gesamt, 1), titelbild
    finally:
        shutil.rmtree(arbeit, ignore_errors=True)


def text_ohne_markierung(text):
    return re.sub(r"\*", "", text)
