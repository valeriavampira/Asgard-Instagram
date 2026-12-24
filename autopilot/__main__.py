"""Insta-Autopilot – Befehle:

  python -m autopilot lauf --aktion automatisch   alles, was der GitHub-Workflow braucht
  python -m autopilot pruefen                     Einrichtung prüfen
  python -m autopilot vorschau                    alles erzeugen, nichts posten
  python -m autopilot erstellen --typ reel        einzelnen Post erzeugen (zum Testen)
"""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime

from . import design, inhalte, instagram, profil, reel, reels, sprueche
from .einstellungen import AUSGABE, INHALTE, MEDIEN, ROOT, VERLAUF, KitFehler, laden
from .sprache import EN, t

AKTIONEN = ("automatisch", "setup-pruefen", "vorschau", "stimmproben", "bildstile", "kit-update", "jetzt-posten",
            "jetzt-story-posten", "token-erneuern", "figurenbilder")
# Englische Namen der Aktionen (Auswahl im GitHub-Workflow des englischen Kits)
AKTIONEN_EN = {"automatic": "automatisch", "check-setup": "setup-pruefen", "preview": "vorschau",
               "voice-samples": "stimmproben", "image-styles": "bildstile", "post-now": "jetzt-posten",
               "post-story-now": "jetzt-story-posten", "renew-token": "token-erneuern",
               "character-images": "figurenbilder"}
TYP_NAME = {"bild": t("Bild", "Image"), "reel": "Reel", "story": "Story"}


def _zusammenfassung(text):
    pfad = os.environ.get("GITHUB_STEP_SUMMARY")
    if pfad:
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def _maskieren(wert):
    if wert and os.environ.get("GITHUB_ACTIONS"):
        print(f"::add-mask::{wert}")


def _token():
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not token:
        raise KitFehler(t("Das GitHub-Secret IG_ACCESS_TOKEN fehlt. Siehe Anleitung, Instagram-Zugang.",
                          "The GitHub secret IG_ACCESS_TOKEN is missing. See the guide, Instagram access."))
    _maskieren(token)
    return token


def _jetzt(cfg):
    return datetime.now(cfg["zeitzone"])


def _lesen(typ):
    pfad = os.path.join(AUSGABE, f"{typ}.json")
    if not os.path.exists(pfad):
        return None
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def _schreiben(post):
    os.makedirs(AUSGABE, exist_ok=True)
    with open(os.path.join(AUSGABE, f"{post['typ']}.json"), "w", encoding="utf-8") as f:
        json.dump(post, f, ensure_ascii=False, indent=2)
    print(t("Erstellt: ", "Created: ") + f"{post['datei']}  ({post['text'][:60]})")
    return post


def _rel(pfad):
    return os.path.relpath(pfad, ROOT).replace("\\", "/")


# ---------------------------------------------------------------- erstellen

def haupt_heute(cfg, jetzt):
    """Welcher Post ist heute der Haupt-Post (für die Story)? Das Bild, wenn heute eins geplant ist,
    sonst das Reel. Ist heute nichts geplant: das zuerst aktive Format."""
    plan, tag = cfg["plan"], jetzt.weekday()
    bei = plan["story"].get("bei", "beidem")
    for typ in ("bild", "reel") if bei == "beidem" else (bei, "bild", "reel"):
        if plan[typ]["aktiv"] and tag in plan[typ]["tage"]:
            return typ
    return "bild" if plan["bild"]["aktiv"] else "reel"


def _hintergrund_fuer(cfg, verlauf, eintrag, stempel, hoch=False):
    """Hintergrund-Schlüssel je nach bildpost → stil. KI-Bilder fallen bei Ausfall auf Farbverläufe zurück."""
    stil = cfg["bildpost"]
    if stil.startswith("ki"):
        from . import ki_bilder

        motiv = eintrag.get("bild") or cfg["bildmotiv"] or cfg["texte"]["thema"]
        bild = ki_bilder.erzeugen(f"{motiv}, {cfg['bildstil'] or 'cinematic photo, soft light'}, "
                                  f"{'vertical 9:16' if hoch else 'portrait 4:5'}, no text, no letters")
        if bild is not None:
            datei = os.path.join(AUSGABE, f"hg_{stempel}{'_hoch' if hoch else ''}.png")
            bild.save(datei)
            return "datei:" + _rel(datei)
        print(t("Hinweis: KI-Bild nicht verfügbar, nehme Farbverlauf.",
                "Note: AI image not available, using a colour gradient."))
    if stil == "eigene_fotos":
        fotos = [f for f in reels.eigene_medien_liste() if f.lower().endswith(design.BILDENDUNGEN + (".heic", ".heif"))]
        if fotos:
            zuletzt = verlauf.get("fotos_benutzt", [])
            frei = [f for f in fotos if f not in zuletzt] or fotos
            wahl = random.choice(frei)
            verlauf["fotos_benutzt"] = (zuletzt + [wahl])[-max(1, len(fotos) - 1):]
            return "datei:" + _rel(os.path.join(MEDIEN, wahl))
        print(t("Hinweis: keine Fotos im Ordner medien, nehme Farbverlauf.",
                "Note: no photos in the media folder, using a colour gradient."))
    return design.hintergrund_waehlen(cfg, verlauf)


def _hg_gueltig(schluessel):
    if not schluessel or not schluessel.startswith("datei:"):
        return bool(schluessel)
    return os.path.exists(os.path.join(ROOT, schluessel[6:]))


def mit_profil(cfg, verlauf):
    """Leere Einstellungen aus der Account-Beschreibung ergänzen (KI, einmalig, im Verlauf gemerkt)."""
    if cfg["beschreibung"]:
        profil.anwenden(cfg, profil.holen(cfg, verlauf))
    return cfg


def _zitat_fuer_story(cfg, verlauf, eintraege):
    """Die Story zeigt den Text des heutigen Haupt-Posts (beim Bild mit gleichem Hintergrund)."""
    if haupt_heute(cfg, _jetzt(cfg)) == "reel":
        rp = _lesen("reel")
        if rp and rp.get("eintrag"):
            return rp["eintrag"], None
    bild = _lesen("bild")
    if bild and bild.get("eintrag"):
        return bild["eintrag"], bild["hintergrund"] if _hg_gueltig(bild["hintergrund"]) else None
    heute = verlauf.get("heute_bild") or {}
    if heute.get("datum") == _jetzt(cfg).date().isoformat():
        if heute.get("eintrag"):
            hg = heute.get("hintergrund")
            return heute["eintrag"], hg if _hg_gueltig(hg) else None
        if cfg["texte"]["quelle"] == "datei":
            eintraege = eintraege or inhalte.posts_laden()
            treffer = [e for e in eintraege if e["id"] == heute.get("id")]
            if treffer:
                return treffer[0], heute.get("hintergrund")
    return sprueche.naechster_spruch(cfg, verlauf, "bild", eintraege), None


def erstellen(cfg, typ, verlauf=None, eintraege=None, sprecher_fabrik=None):
    verlauf = verlauf if verlauf is not None else inhalte.verlauf_laden()
    os.makedirs(AUSGABE, exist_ok=True)
    stempel = _jetzt(cfg).strftime("%Y%m%d_%H%M")
    art = cfg["inhaltsart"]

    if typ == "story" and haupt_heute(cfg, _jetzt(cfg)) == "reel" and art != "zitate":
        reel_post = _lesen("reel")
        if not reel_post or not reel_post.get("titelbild"):
            raise KitFehler(t("Die Story zeigt das Titelbild des Reels. Es gibt heute noch kein Reel.",
                              "The story shows the Reel's cover image. There is no Reel yet today."))
        datei = os.path.join(AUSGABE, f"story_{stempel}.jpg")
        shutil.copy(os.path.join(ROOT, reel_post["titelbild"]), datei)
        return _schreiben({"typ": "story", "datei": _rel(datei), "caption": "", "text": reel_post["text"],
                           "hintergrund": None})

    if typ in ("bild", "story"):
        if typ == "story":
            eintrag, hg = _zitat_fuer_story(cfg, verlauf, eintraege)
        else:
            eintrag, hg = sprueche.naechster_spruch(cfg, verlauf, "bild", eintraege), None
        hg = hg or _hintergrund_fuer(cfg, verlauf, eintrag, stempel, hoch=typ == "story")
        datei = os.path.join(AUSGABE, f"{typ}_{stempel}_{eintrag['id']}.jpg")
        design.bild_zeichnen(cfg, eintrag, hg, design.FEED if typ == "bild" else design.HOCH, datei,
                             mit_text=cfg["bildpost"] != "ki_ohne_text")
        return _schreiben({"typ": typ, "datei": _rel(datei), "eintrag_id": eintrag["id"], "text": eintrag["text"],
                           "hintergrund": hg, "eintrag": eintrag,
                           "caption": "" if typ == "story" else inhalte.caption_bauen(cfg, eintrag)})

    # ---- Reel
    stil = cfg["texte"]["stil"] or cfg.get("beschreibung", "")
    from .sprecher import stimmung_waehlen

    musik = reel.musik_waehlen(stimmung=stimmung_waehlen(cfg["geschichten"]["stimmung"], stil))
    if art == "zitate":
        eintrag = sprueche.naechster_spruch(cfg, verlauf, "reel", eintraege)
        hg = _hintergrund_fuer(cfg, verlauf, eintrag, stempel, hoch=True)
        datei = os.path.join(AUSGABE, f"reel_{stempel}_{eintrag['id']}.mp4")
        reel.reel_bauen(cfg, eintrag, hg, datei, musik=musik)
        return _schreiben({"typ": "reel", "datei": _rel(datei), "eintrag_id": eintrag["id"], "text": eintrag["text"],
                           "hintergrund": hg, "eintrag": eintrag, "caption": inhalte.caption_bauen(cfg, eintrag)})

    if art == "geschichten":
        from . import geschichten, sprecher

        skript = geschichten.neue_geschichte(cfg["geschichten"], verlauf)
        fabrik = sprecher_fabrik or sprecher.erstellen
        g = cfg["geschichten"]
        klang = sprecher.stimmung_waehlen(g["stimmung"], cfg["texte"]["stil"] or cfg.get("beschreibung", ""))
        if g["sprecher"] == "aus":
            stimme = None
        elif sprecher_fabrik:
            stimme = fabrik(g["sprechtempo"])
        else:
            name = sprecher.sprecher_waehlen(g["sprecher"], klang)
            stimme = fabrik(g["sprechtempo"], klang, name)
            print(t(f"Sprecher: {name}, Klang „{klang}“", f"Voice: {name}, sound \"{klang}\""))
        datei = os.path.join(AUSGABE, f"reel_{stempel}.mp4")
        dauer, titel, quellen = reels.geschichten_reel(cfg, skript, datei, musik, stimme)
        return _schreiben({"typ": "reel", "datei": _rel(datei), "titelbild": _rel(titel),
                           "text": skript["hook"]["text"].replace("*", ""), "skript": skript,
                           "merken": skript["merken"], "bildquellen": quellen, "dauer": dauer,
                           "caption": reels.geschichten_caption(cfg, skript), "hintergrund": None})

    # eigene_medien
    dateien = reels.medien_waehlen(cfg, verlauf)
    if not dateien:
        raise KitFehler(t("Im Ordner medien liegen noch keine Fotos oder Videos. Lade welche hoch (Anleitung).",
                          "The media folder has no photos or videos yet. Upload some (see the guide)."))
    eintrag = None
    if cfg["eigene_medien"]["text_einblenden"]:
        eintrag = sprueche.naechster_spruch(cfg, verlauf, "reel", eintraege)
    datei = os.path.join(AUSGABE, f"reel_{stempel}.mp4")
    dauer, titel = reels.medien_reel(cfg, dateien, datei, eintrag, musik)
    leer = {"text": "", "autor": "", "kategorie": ""}
    return _schreiben({"typ": "reel", "datei": _rel(datei), "titelbild": _rel(titel), "medien": dateien,
                       "eintrag_id": eintrag["id"] if eintrag else None, "eintrag": eintrag,
                       "text": eintrag["text"] if eintrag else ", ".join(dateien), "dauer": dauer,
                       "caption": inhalte.caption_bauen(cfg, eintrag or leer), "hintergrund": None})


# ---------------------------------------------------------------- posten

def posten(cfg, typ):
    post = _lesen(typ)
    if not post:
        raise KitFehler(t(f"Für {typ} wurde nichts erzeugt.", f"Nothing was created for {typ}."))
    token = _token()
    uid = instagram.konto_pruefen(token, cfg["instagram_name"], cfg["instagram_konto_id"])
    media_id = instagram.veroeffentlichen(token, uid, post)

    verlauf = inhalte.verlauf_laden()
    heute = _jetzt(cfg).date().isoformat()
    verlauf["zuletzt"][typ] = heute
    eintrag = post.get("eintrag") or {}
    if eintrag.get("ki") and typ in ("bild", "reel"):
        sprueche.merken(verlauf, eintrag["text"], eintrag.get("fakten_artikel", ""))
    elif post.get("eintrag_id") and typ in ("bild", "reel"):
        alle = [e["id"] for e in inhalte.posts_laden()]
        inhalte.als_benutzt_markieren(verlauf, typ, post["eintrag_id"], alle)
    if typ == "bild":
        verlauf["heute_bild"] = {"datum": heute, "id": post["eintrag_id"], "eintrag": post.get("eintrag"),
                                 "hintergrund": post.get("hintergrund")}
    if post.get("merken"):
        verlauf["wiki_benutzt"] = (verlauf.get("wiki_benutzt", []) + post["merken"])[-2000:]
    if post.get("medien"):
        alle = reels.eigene_medien_liste()
        benutzt = [m for m in verlauf.get("medien_benutzt", []) if m in alle and m not in post["medien"]]
        if set(alle) <= set(benutzt + post["medien"]):
            benutzt = []  # Runde komplett, neue beginnt
        verlauf["medien_benutzt"] = benutzt + post["medien"]
    if post.get("hintergrund"):
        verlauf["hintergruende"] = (verlauf.get("hintergruende", []) + [post["hintergrund"]])[-design.MERKEN:]
    inhalte.verlauf_speichern(verlauf)
    print(t(f"✅ {typ} veröffentlicht (Instagram-ID {media_id})", f"✅ {typ} published (Instagram ID {media_id})"))
    _zusammenfassung(f"✅ **{TYP_NAME.get(typ, typ)}** " + t("veröffentlicht: ", "published: ") + post["text"][:120])


# ---------------------------------------------------------------- token

def token_erneuern(cfg):
    token = _token()
    if instagram.ist_systemnutzer_token(token):
        print(t("Der Token ist ein Systemnutzer-Token und läuft nie ab. Nichts zu tun.",
                "The token is a system user token and never expires. Nothing to do."))
        _zusammenfassung(t("🔑 Systemnutzer-Token: läuft nie ab, keine Verlängerung nötig.",
                           "🔑 System user token: never expires, no renewal needed."))
        return
    neu, tage = instagram.token_erneuern(token)
    _maskieren(neu)
    if neu != token:
        instagram.secret_speichern("IG_ACCESS_TOKEN", neu)
    verlauf = inhalte.verlauf_laden()
    verlauf["token_erneuert"] = _jetzt(cfg).date().isoformat()
    inhalte.verlauf_speichern(verlauf)
    print(t(f"✅ Token verlängert, gültig noch {tage} Tage.", f"✅ Token renewed, valid for {tage} more days."))
    _zusammenfassung(t(f"🔑 Token verlängert, gültig noch {tage} Tage.", f"🔑 Token renewed, valid for {tage} more days."))


# ---------------------------------------------------------------- pruefen

def _cloudflare_ok():
    konto = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not konto or not token:
        from .einstellungen import cloudflare_hinweis
        return False, cloudflare_hinweis()
    _maskieren(token)
    kopf = {"Authorization": f"Bearer {token}"}
    for url in (f"https://api.cloudflare.com/client/v4/accounts/{konto}/tokens/verify",
                "https://api.cloudflare.com/client/v4/user/tokens/verify"):
        try:
            if instagram.SITZUNG.get(url, headers=kopf, timeout=30).ok:
                return True, t("Cloudflare-Zugang gültig", "Cloudflare access valid")
        except Exception:  # noqa: BLE001, S112 - nächste Prüfadresse versuchen
            continue
    return False, t("Cloudflare lehnt den API-Token ab. Account-ID und Token prüfen (Anleitung: Cloudflare)",
                    "Cloudflare rejects the API token. Check the account ID and token (guide: Cloudflare)")


NAMEN = {"zitate": t("Text-Reels", "text Reels"), "geschichten": t("Sprecher-Reels", "voiced Reels"),
         "eigene_medien": t("Reels aus eigenen Medien", "Reels from your own media")}


def pruefen():
    zeilen, fehler = [t("## Einrichtung prüfen", "## Setup check"), ""], 0

    def ok(text):
        zeilen.append(f"- ✅ {text}")

    def schlecht(text):
        nonlocal fehler
        fehler += 1
        zeilen.append(f"- ❌ {text}")

    try:
        cfg = laden()
        formate = [n for typ, n in (("bild", t("Bild-Posts", "image posts")), ("reel", NAMEN[cfg["inhaltsart"]]))
                   if cfg["plan"][typ]["aktiv"]]
        ok(t("einstellungen.yml in Ordnung: ", "einstellungen.yml is fine: ") + f"@{cfg['instagram_name']}, "
           + (" + ".join(formate) or t("nichts geplant", "nothing scheduled")))
    except KitFehler as exc:
        schlecht(str(exc))
        cfg = None

    art = cfg["inhaltsart"] if cfg else None
    if cfg and cfg["beschreibung"]:
        verlauf = inhalte.verlauf_laden()
        try:
            mit_profil(cfg, verlauf)
            ok(profil.zusammenfassung(cfg))
            if os.environ.get("GITHUB_ACTIONS"):
                inhalte.verlauf_speichern(verlauf)
        except KitFehler as exc:
            from .einstellungen import fehlende_cloudflare_secrets
            if not fehlende_cloudflare_secrets():  # fehlende Secrets meldet die Cloudflare-Zeile weiter unten
                schlecht(str(exc))
    braucht_text = cfg is not None and (art == "zitate" or cfg["plan"]["bild"]["aktiv"]
                                         or (art == "eigene_medien" and cfg["eigene_medien"]["text_einblenden"]))
    braucht_cf = False
    if braucht_text and cfg["texte"]["quelle"] in ("ki", "zitate", "fakten"):
        from .bibel import UEBERSETZUNG_LANG

        ok(t("Texte: die KI schreibt jeden Tag neue, passend zu deiner Beschreibung",
             "Texts: the AI writes new ones every day, matching your description") if cfg["texte"]["quelle"] == "ki"
           else t(f"Texte: echte Zitate mit Quelle, geprüft ({UEBERSETZUNG_LANG}, Wikiquote)",
                  f"Texts: real quotes with source, checked ({UEBERSETZUNG_LANG}, Wikiquote)")
           if cfg["texte"]["quelle"] == "zitate"
           else t("Texte: Fakten aus Wikipedia, mit Faktencheck und Quelle im Bild",
                  "Texts: facts from Wikipedia, fact-checked, with the source in the image"))
        braucht_cf = True
    elif braucht_text:
        try:
            ok(f"posts.csv: {len(inhalte.posts_laden())} " + t("Sprüche gefunden", "texts found"))
        except KitFehler as exc:
            schlecht(str(exc))
    if cfg and cfg["bildpost"].startswith("ki") and cfg["plan"]["bild"]["aktiv"]:
        braucht_cf = True
    if art == "zitate":
        fotos = design.eigene_hintergruende()
        ok(t(f"Hintergründe: {len(fotos)} eigene Fotos", f"Backgrounds: {len(fotos)} of your own photos") if fotos
           else t("Hintergründe: Farbverläufe (keine eigenen Fotos)", "Backgrounds: colour gradients (no own photos)"))
    if art == "geschichten":
        from . import geschichten
        quelle = cfg["geschichten"]["quelle"]
        if quelle == "eigene_texte":
            n = len(geschichten.eigene_texte_laden())
            datei = _rel(geschichten.EIGENE_TEXTE)
            (ok if n else schlecht)(t(f"{datei}: {n} eigene Texte", f"{datei}: {n} of your own texts") if n else
                                    t(f"{datei} enthält noch keinen Text", f"{datei} has no text yet"))
        elif quelle == "edda":
            from . import nordisch
            try:
                n = len(nordisch.laden())
            except Exception:
                n = 0
            datei = _rel(nordisch.LISTE)
            (ok if n else schlecht)(t(f"Quelle: Edda-Geschichten aus {datei} ({n} Einträge, Originaltext wird geprüft)",
                                      f"Source: Norse myths from {datei} ({n} entries, checked against the original Edda text)")
                                    if n else t(f"{datei} fehlt oder ist leer", f"{datei} is missing or empty"))
        elif quelle != "eigene_quellen":
            from .bibel import UEBERSETZUNG_LANG

            ok({"wissen": t("Quelle: Wissen und Tipps zu deinem Thema", "Source: knowledge and tips on your topic"),
                "wikipedia": t("Quelle: Wikipedia (wahre Geschichten mit Quellenangabe)",
                               "Source: Wikipedia (true stories with source)"),
                "nacherzaehlung": t(f"Quelle: bekannte Erzählungen, nacherzählt (Bibel im Wortlaut der {UEBERSETZUNG_LANG})",
                                    f"Source: well-known stories, retold (Bible wording from the {UEBERSETZUNG_LANG})"),
                "fiktion": t("Quelle: Fiktion (frei erfundene Geschichten, in der Caption gekennzeichnet)",
                             "Source: fiction (made-up stories, labelled in the caption)")}[quelle])
        braucht_cf = True
        if cfg["geschichten"]["bilder"] != "ki":
            n = len(reels.eigene_fotos())
            (ok if n else schlecht)(t(f"Reel-Bilder: {n} eigene Fotos im Ordner medien",
                                      f"Reel images: {n} of your own photos in the media folder") if n else
                                    t("geschichten → bilder will eigene Fotos, aber der Ordner medien ist leer",
                                      "stories → images wants your own photos, but the media folder is empty"))
        if cfg["geschichten"]["text_ki"] == "claude":
            if os.environ.get("ANTHROPIC_API_KEY", "").strip():
                ok(t("Claude-API-Schlüssel hinterlegt (kostenpflichtige Option)",
                     "Claude API key present (paid option)"))
            else:
                schlecht(t("text_ki ist \"claude\", aber das Secret ANTHROPIC_API_KEY fehlt",
                           "text_ai is \"claude\", but the secret ANTHROPIC_API_KEY is missing"))
    if cfg and (cfg["texte"]["quelle"] == "eigene_quellen" or
                (art == "geschichten" and cfg["geschichten"]["quelle"] == "eigene_quellen")):
        from . import eigene_quellen

        d, links = eigene_quellen.dateien(), eigene_quellen.links()
        if d or links:
            ok(t(f"Eigene Quellen: {len(d)} Dateien und {len(links)} Webseiten im Ordner quellen",
                 f"Own sources: {len(d)} files and {len(links)} websites in the sources folder"))
        else:
            schlecht(t("Eigene Quellen gewählt, aber im Ordner quellen liegt noch nichts (PDFs, Textdateien "
                       "oder Webseiten in quellen/links.txt)",
                       "Own sources selected, but the sources folder is still empty (PDFs, text files "
                       "or websites in sources/links.txt)"))
    if braucht_cf:
        erfolg, text = _cloudflare_ok()
        (ok if erfolg else schlecht)(text)
    if art == "eigene_medien":
        anzahl, n = len(reels.eigene_medien_liste()), cfg["eigene_medien"]["pro_reel"]
        if anzahl == 0:
            schlecht(t("Der Ordner medien ist leer. Lade Fotos oder Videos hoch",
                       "The media folder is empty. Upload photos or videos"))
        else:
            ok(t(f"{anzahl} Fotos/Videos im Ordner medien (reicht für {max(1, anzahl // n)} Reels ohne Wiederholung)",
                 f"{anzahl} photos/videos in the media folder (enough for {max(1, anzahl // n)} Reels without repeats)"))
    if cfg:
        ok(t("Musik für Reels gefunden", "Music for Reels found") if reel.musik_waehlen()
           else t("Keine Musik im Ordner musik: Reels ohne Musik", "No music in the music folder: Reels without music"))

    repo = os.environ.get("GITHUB_REPOSITORY")
    if repo:
        try:
            antwort = instagram.SITZUNG.get(f"https://api.github.com/repos/{repo}", timeout=30,
                                            headers={"Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}"})
            if antwort.ok and antwort.json().get("private"):
                schlecht(t("Das Repository ist privat. Settings → General → ganz unten 'Change visibility' → Public",
                           "The repository is private. Settings → General → at the very bottom 'Change visibility' "
                           "→ Public"))
            elif antwort.ok:
                ok(t("Repository ist öffentlich", "Repository is public"))
        except Exception as exc:  # noqa: BLE001
            print(t(f"Hinweis: Sichtbarkeit nicht prüfbar ({type(exc).__name__})",
                    f"Note: visibility could not be checked ({type(exc).__name__})"))

    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not token:
        schlecht(t("Secret IG_ACCESS_TOKEN fehlt", "Secret IG_ACCESS_TOKEN is missing"))
    else:
        _maskieren(token)
        try:
            _, name = instagram.konto(token, cfg["instagram_konto_id"] if cfg else None)
            if cfg and name.lower() != cfg["instagram_name"].lower():
                schlecht(t(f"Token gehört zu @{name}, in einstellungen.yml steht @{cfg['instagram_name']}",
                           f"The token belongs to @{name}, but einstellungen.yml says @{cfg['instagram_name']}"))
            else:
                ok(t(f"Instagram-Token gültig für @{name}", f"Instagram token valid for @{name}"))
        except KitFehler as exc:
            schlecht(str(exc))

    if token and instagram.ist_systemnutzer_token(token):
        ok(t("Systemnutzer-Token: läuft nie ab, SECRETS_WRITE_TOKEN wird nicht gebraucht",
             "System user token: never expires, SECRETS_WRITE_TOKEN is not needed"))
    elif os.environ.get("GH_TOKEN"):
        ok(t("SECRETS_WRITE_TOKEN hinterlegt (Token-Verlängerung läuft automatisch)",
             "SECRETS_WRITE_TOKEN present (token renewal runs automatically)"))
    elif token:
        schlecht(t("Secret SECRETS_WRITE_TOKEN fehlt: dein Instagram-Token (IGAA…) läuft sonst nach 60 Tagen ab",
                   "Secret SECRETS_WRITE_TOKEN is missing: otherwise your Instagram token (IGAA…) expires after "
                   "60 days"))

    if cfg:
        tage_namen = (["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] if EN
                      else ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"])
        for typ in ("bild", "reel"):
            p = cfg["plan"][typ]
            if p["aktiv"]:
                tage = ", ".join(tage_namen[x] for x in p["tage"])
                zeit = f"{p['uhrzeit'][0]:02d}:{p['uhrzeit'][1]:02d}"
                ok(f"{TYP_NAME[typ]}: {tage} " + t(f"ab {zeit} Uhr", f"from {zeit}"))
        if cfg["plan"]["story"]["aktiv"]:
            ok("Story: " + {"beidem": t("zu jedem Post des Tages", "with every post of the day"),
                             "bild": t("nur an Bild-Tagen", "only on image days"),
                             "reel": t("nur an Reel-Tagen", "only on Reel days")}[cfg["plan"]["story"]["bei"]])
        if not cfg["plan"]["bild"]["aktiv"] and not cfg["plan"]["reel"]["aktiv"]:
            schlecht(t("Im Zeitplan ist weder Bild noch Reel aktiv: es wird nichts gepostet",
                       "Neither image nor Reel is active in the schedule: nothing will be posted"))

    zeilen += ["", t("**Alles bereit!** 🎉", "**All set!** 🎉") if not fehler
               else t(f"**{fehler} Punkt(e) noch offen.** Siehe ❌ oben.",
                      f"**{fehler} item(s) still open.** See ❌ above.")]
    text = "\n".join(zeilen)
    print(text)
    _zusammenfassung(text)
    return fehler == 0


# ---------------------------------------------------------------- vorschau

def vorschau(cfg, sprecher_fabrik=None):
    os.environ["KIT_VORSCHAU"] = "1"
    verlauf = inhalte.verlauf_laden()  # wird NICHT gespeichert
    mit_profil(cfg, verlauf)
    typen = [x for x in ("bild", "reel") if cfg["plan"][x]["aktiv"]] + ["story"]
    teile = [t("## Vorschau (nichts wurde gepostet)", "## Preview (nothing was posted)"), "",
             t("Unten unter **Artifacts** → *vorschau* herunterladen.",
               "Download it below under **Artifacts** → *preview*."), ""]
    for typ in typen:
        post = erstellen(cfg, typ, verlauf, sprecher_fabrik=sprecher_fabrik)
        autor = (post.get("eintrag") or {}).get("autor")
        teile.append(f"- **{TYP_NAME.get(typ, typ)}**: {post['text'][:240]}" + (f" — {autor}" if autor else ""))
        if post["caption"]:
            teile.append(f"  Caption: `{post['caption'][:400].replace(chr(10), ' ')}`")
        if post.get("skript"):
            sk = post["skript"]
            zeilen = [sk["hook"]["text"]] + [x["text"] for x in sk["szenen"]] + [sk["frage"]]
            teile.append(t("  Skript: ", "  Script: ") + " / ".join(z.replace("*", "") for z in zeilen))
            if sk.get("quelle"):
                teile.append(t("  Quelle: ", "  Source: ") + f"{sk['quelle']} {sk.get('quelle_projekt', '')}".rstrip())
        if "farbverlauf" in post.get("bildquellen", []):
            teile.append(t("  ⚠️ Einige KI-Bilder fehlten und wurden durch Farbverläufe ersetzt.",
                           "  ⚠️ Some AI images were missing and were replaced by colour gradients."))
    _zusammenfassung("\n".join(teile))
    print("\n".join(teile))
    if os.environ.get("GITHUB_ACTIONS"):
        try:  # zusätzlich im Branch "vorschau" ablegen: dort ansehen, ohne die ZIP herunterzuladen
            medien_bereitstellen("vorschau", "\n".join(teile) + "\n")
            repo = os.environ.get("GITHUB_REPOSITORY", "")
            print(t(f"Auch hier: https://github.com/{repo}/tree/vorschau", f"Also here: https://github.com/{repo}/tree/vorschau"))
        except Exception as exc:  # noqa: BLE001 - die Vorschau gibt es trotzdem unter Artifacts
            print(t(f"Branch vorschau nicht aktualisiert ({type(exc).__name__})",
                    f"Branch vorschau not updated ({type(exc).__name__})"))


# ---------------------------------------------------------------- git

def _git(*args, cwd=ROOT, check=True):
    return subprocess.run(["git", *args], cwd=cwd, check=check, capture_output=True, text=True)


def medien_bereitstellen(zweig="media", text=None):
    """Legt die fertigen Dateien in den Branch "media", den Instagram öffentlich abrufen kann.
    Der Branch wird jedes Mal ersetzt, damit das Repository klein bleibt.
    zweig="vorschau": die Vorschau zum Ansehen im Repository (ohne Artifacts herunterzuladen)."""
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not repo or not token:
        raise KitFehler(t("GITHUB_REPOSITORY/GITHUB_TOKEN fehlen (läuft das außerhalb von GitHub?).",
                          "GITHUB_REPOSITORY/GITHUB_TOKEN are missing (is this running outside GitHub?)."))
    ordner = tempfile.mkdtemp(prefix="media_")
    for datei in os.listdir(AUSGABE):
        if datei.lower().endswith((".jpg", ".mp4", ".m4a")):
            shutil.copy(os.path.join(AUSGABE, datei), ordner)
    if text:
        with open(os.path.join(ordner, "README.md"), "w", encoding="utf-8") as f:
            f.write(text)
    wer = ["-c", "user.name=autopilot", "-c", "user.email=autopilot@users.noreply.github.com"]
    _git("init", "-q", "-b", zweig, cwd=ordner)
    _git(*wer, "add", "-A", cwd=ordner)
    _git(*wer, "commit", "-qm", "Vorschau" if zweig == "vorschau" else "Medien", cwd=ordner)
    _git("push", "-qf", f"https://x-access-token:{token}@github.com/{repo}.git", zweig, cwd=ordner)
    if zweig == "media":
        time.sleep(20)  # bis die Dateien öffentlich abrufbar sind


def verlauf_sichern():
    if not os.path.exists(VERLAUF) or not os.environ.get("GITHUB_ACTIONS"):
        return
    _git("config", "user.name", "autopilot")
    _git("config", "user.email", "autopilot@users.noreply.github.com")
    _git("add", os.path.relpath(VERLAUF, ROOT))
    if _git("diff", "--cached", "--quiet", check=False).returncode == 0:
        return
    _git("commit", "-qm", "Verlauf aktualisiert")
    for _ in range(3):
        if _git("pull", "-q", "--rebase", check=False).returncode == 0 and _git("push", "-q", check=False).returncode == 0:
            return
        time.sleep(5)
    print("::warning::" + t("Verlauf konnte nicht gespeichert werden.", "The history could not be saved."))


# ---------------------------------------------------------------- lauf

def kit_aktualisieren():
    from . import kit_update

    alt, neu, workflow_neu = kit_update.aktualisieren()
    if os.environ.get("GITHUB_ACTIONS"):
        for _ in range(3):
            if _git("pull", "-q", "--rebase", check=False).returncode == 0 and _git("push", "-q", check=False).returncode == 0:
                break
            time.sleep(5)
        else:
            raise KitFehler(t("Das Update ließ sich nicht speichern (push fehlgeschlagen). Bitte kit-update erneut starten.",
                              "The update could not be saved (push failed). Please run kit-update again."))
    from .kit_update import HILFE

    zeilen = [t(f"Kit aktualisiert: Version {alt} → {neu}. Deine Einstellungen und Inhalte sind unverändert.",
                f"Kit updated: version {alt} → {neu}. Your settings and content are unchanged."),
              t(f"Neue Optionen stehen in {HILFE}/einstellungen-vorlage.yml (ohne Eintrag gelten Standardwerte).",
                f"New options are listed in {HILFE}/einstellungen-vorlage.yml (without an entry, defaults apply)."),
              t("Als Nächstes: Aktion setup-pruefen starten.", "Next: run the action check-setup.")]
    if workflow_neu:
        zeilen.insert(1, t(f"WICHTIG: Auch die Workflow-Datei hat sich geändert. Öffne {HILFE}/autopilot.yml, kopiere "
                           "den ganzen Inhalt und ersetze damit .github/workflows/autopilot.yml (Stift → alles markieren "
                           "→ einfügen → Commit changes). Das darf GitHub aus Sicherheitsgründen nicht automatisch tun.",
                           f"IMPORTANT: the workflow file has changed too. Open {HILFE}/autopilot.yml, copy the whole "
                           "content and replace .github/workflows/autopilot.yml with it (pencil → select all → paste → "
                           "Commit changes). For security reasons GitHub does not allow this automatically."))
    print("\n".join(zeilen))
    _zusammenfassung("## Kit-Update\n\n" + "\n\n".join(zeilen))
    return 0


def lauf(aktion, bereitstellen=None):
    aktion = AKTIONEN_EN.get(aktion, aktion)
    if aktion == "kit-update":
        return kit_aktualisieren()
    if aktion == "setup-pruefen":
        ergebnis = pruefen()
        from . import freigabe

        if freigabe.eingerichtet():  # Telegram-Bot testen
            try:
                freigabe.Telegram().text(t("✅ Der Bot ist verbunden. Vor jedem Reel kommt hier die Freigabe.",
                                           "✅ The bot is connected. Before each Reel the approval arrives here."))
                print(t("✅ Telegram: Testnachricht gesendet", "✅ Telegram: test message sent"))
            except Exception as exc:  # noqa: BLE001
                print(f"::error::Telegram: {exc}"[:300])
                ergebnis = False
        verlauf_sichern()
        return 0 if ergebnis else 1
    cfg = laden()
    if aktion == "vorschau":
        vorschau(cfg)
        return 0
    if aktion == "bildstile":
        from . import ki_bilder

        cfg = laden()
        try:  # Motiv passend zum eigenen Thema, sonst ein neutrales Beispiel
            cfg = mit_profil(cfg, inhalte.verlauf_laden())
        except KitFehler as exc:
            print(t(f"Profil nicht verfügbar ({exc}), nehme Beispielmotiv",
                    f"Profile not available ({exc}), using a sample motif"))
        motiv = cfg.get("bildmotiv") or ki_bilder.STIL_PROBE_MOTIV
        ok = ki_bilder.stilproben(AUSGABE, motiv)
        if ok and os.environ.get("GITHUB_ACTIONS"):
            (bereitstellen or medien_bereitstellen)()
            repo = os.environ.get("GITHUB_REPOSITORY", "")
            print(t(f"Ansehen: https://github.com/{repo}/tree/media (Bilder antippen) oder unten bei Artifacts.",
                    f"View: https://github.com/{repo}/tree/media (tap the images) or below under Artifacts."))
        return 0 if ok else 1
    if aktion == "figurenbilder":
        return figurenbilder(cfg)
    if aktion == "stimmproben":
        from . import sprecher

        ok = sprecher.stimmproben(AUSGABE)
        print(t(f"{len(ok)} Stimmproben fertig: unten bei Artifacts → vorschau herunterladen.",
                f"{len(ok)} voice samples ready: download them below under Artifacts → preview."))
        if ok and os.environ.get("GITHUB_ACTIONS"):
            (bereitstellen or medien_bereitstellen)()
            repo = os.environ.get("GITHUB_REPOSITORY", "")
            print(t(f"Anhören: https://github.com/{repo}/tree/media (Datei antippen, dann „View raw“).",
                    f"Listen: https://github.com/{repo}/tree/media (tap a file, then \"View raw\")."))
        return 0 if ok else 1

    bereitstellen = bereitstellen or medien_bereitstellen
    verlauf = inhalte.verlauf_laden()
    jetzt = _jetzt(cfg)
    haupt = haupt_heute(cfg, jetzt)
    nur_story = aktion == "jetzt-story-posten"
    freigabe_fehler = 0
    if aktion == "automatisch":
        from . import freigabe

        if freigabe.eingerichtet() and cfg["plan"]["reel"]["aktiv"]:
            # Reel und Story laufen über die Freigabe per Telegram
            try:
                freigabe_fehler = freigabe_lauf(cfg, bereitstellen)
            finally:
                verlauf = inhalte.verlauf_laden()
        freigabe_fehler = max(freigabe_fehler, tagesstory_lauf(cfg, bereitstellen))
        verlauf = inhalte.verlauf_laden()
        typen = inhalte.faellig(cfg, verlauf, _jetzt(cfg))
        if freigabe.eingerichtet() and cfg["plan"]["reel"]["aktiv"]:
            typen = [x for x in typen if x not in ("reel", "story")]
        token = (not instagram.ist_systemnutzer_token(os.environ.get("IG_ACCESS_TOKEN", "").strip())
                 and inhalte.token_faellig(verlauf, _jetzt(cfg).date()))
        inhalte.verlauf_speichern(verlauf)
    elif aktion == "jetzt-posten":
        heute = [x for x in ("bild", "reel") if cfg["plan"][x]["aktiv"] and jetzt.weekday() in cfg["plan"][x]["tage"]]
        typen, token = (heute or [haupt]) + (["story"] if cfg["plan"]["story"]["aktiv"] else []), False
    elif nur_story:
        typen, token = ([haupt, "story"] if haupt == "reel" and cfg["inhaltsart"] != "zitate" else ["story"]), False
    else:
        typen, token = [], aktion == "token-erneuern"
    if not typen and not token:
        print(t("Gerade ist nichts dran. Der nächste Lauf prüft in einer Stunde wieder.",
                "Nothing is due right now. The next run checks again in an hour."))
        verlauf_sichern()
        return freigabe_fehler

    fehler = 0
    try:
        mit_profil(cfg, verlauf)
        erzeugt = []
        for typ in typen:
            try:
                erstellen(cfg, typ, verlauf)
                erzeugt.append(typ)
            except KitFehler as exc:
                print(f"::error::{exc}")
                _zusammenfassung(f"❌ {typ}: {exc}")
                fehler = 1
        merken = {k: verlauf[k] for k in ("wiki_abgelehnt", "profil", "fotos_benutzt") if k in verlauf}
        if merken:  # z.B. ungeeignete Artikel nicht jeden Tag erneut prüfen
            gespeichert = inhalte.verlauf_laden()
            gespeichert.update(merken)
            inhalte.verlauf_speichern(gespeichert)
        posten_liste = [x for x in erzeugt if not (nur_story and x == "reel" and haupt == "reel")]
        if posten_liste:
            bereitstellen()
        for typ in posten_liste:
            try:
                posten(cfg, typ)
            except KitFehler as exc:
                print(f"::error::{exc}")
                _zusammenfassung(f"❌ {typ}: {exc}")
                fehler = 1
        if token:
            token_erneuern(cfg)
    finally:
        verlauf_sichern()
    return fehler or freigabe_fehler


def tagesstory_lauf(cfg, bereitstellen):
    """Tägliche Story aus einem Ordner (tagesstory.py). Gibt 1 bei Fehler zurück, sonst 0."""
    from . import tagesstory

    verlauf = inhalte.verlauf_laden()
    jetzt = _jetzt(cfg)
    if not tagesstory.faellig(cfg, verlauf, jetzt):
        return 0
    try:
        token = _token()
        uid = instagram.konto_pruefen(token, cfg["instagram_name"], cfg["instagram_konto_id"])
        name = tagesstory.lauf(cfg, verlauf, jetzt, bereitstellen, token, uid, instagram.veroeffentlichen,
                               inhalte.verlauf_speichern)
        if name:
            _zusammenfassung(f"✅ Story: {name}")
            from . import freigabe

            if freigabe.eingerichtet():
                try:
                    freigabe.Telegram().text(t(f"✅ Tages-Story gepostet: {os.path.splitext(name)[0]}",
                                               f"✅ Daily story posted: {os.path.splitext(name)[0]}"))
                except Exception:  # noqa: BLE001 - nur eine Info
                    pass
        return 0
    except Exception as exc:  # noqa: BLE001 - Fehler melden, nächster Lauf versucht es erneut
        print(f"::error::{exc}")
        _zusammenfassung(f"❌ Story: {exc}")
        return 1


def freigabe_lauf(cfg, bereitstellen):
    """Reel per Telegram freigeben lassen (siehe freigabe.py). Gibt 1 bei Fehler zurück, sonst 0."""
    import secrets

    from . import freigabe as fg

    tg = fg.Telegram()
    verlauf = inhalte.verlauf_laden()
    jetzt = _jetzt(cfg)
    zeit = fg.postzeit(cfg, jetzt)
    heute = jetzt.date().isoformat()
    if zeit is None or verlauf.get("zuletzt", {}).get("reel") == heute or jetzt < zeit - fg.VORLAUF:
        return 0
    st = verlauf.get("freigabe") if (verlauf.get("freigabe") or {}).get("datum") == heute else {}

    def speichern():
        verlauf["freigabe"] = st
        inhalte.verlauf_speichern(verlauf)

    def vorbereiten(fertig_erlaubt=True):
        nonlocal st
        for datei in os.listdir(AUSGABE) if os.path.isdir(AUSGABE) else []:
            os.remove(os.path.join(AUSGABE, datei))
        os.makedirs(AUSGABE, exist_ok=True)
        # Für diesen Tag schon fertig erstelltes Reel (content/fertig/JJJJ-MM-TT/), z.B. ein Fest-Reel
        fertig = os.path.join(INHALTE, "fertig", heute)
        if fertig_erlaubt and os.path.isfile(os.path.join(fertig, "posts.json")):
            with open(os.path.join(fertig, "posts.json"), encoding="utf-8") as f:
                posts = json.load(f)
            for datei in os.listdir(fertig):
                if datei.lower().endswith((".mp4", ".jpg")):
                    shutil.copy(os.path.join(fertig, datei), AUSGABE)
            print(t(f"Fertiges Reel für heute: {posts['reel']['text'][:60]}", f"Ready-made Reel for today"))
        else:
            mit_profil(cfg, verlauf)
            posts = {"reel": erstellen(cfg, "reel", verlauf)}
            if cfg["plan"]["story"]["aktiv"]:
                posts["story"] = erstellen(cfg, "story", verlauf)
        bereitstellen()
        schluessel = secrets.token_hex(4)
        nachricht = tg.video(os.path.join(ROOT, posts["reel"]["datei"]), fg.beschriftung(posts["reel"], zeit),
                             schluessel)
        st = {"datum": heute, "status": "wartet", "schluessel": schluessel, "nachricht": nachricht["message_id"],
              "posts": posts}
        speichern()
        print(t("Reel per Telegram zur Freigabe geschickt.", "Reel sent via Telegram for approval."))

    def veroeffentlichen():
        for typ in ("reel", "story"):
            if typ in st["posts"]:
                _schreiben(st["posts"][typ])
        speichern()
        posten(cfg, "reel")
        if "story" in st["posts"]:
            posten(cfg, "story")
        frisch = inhalte.verlauf_laden()
        verlauf.clear()
        verlauf.update(frisch)
        st["status"] = "gepostet"
        speichern()
        try:  # das Posten ist geschafft; eine fehlende Bestätigung darf den Lauf nicht rot machen
            tg.text(t("✅ Das Reel ist online.", "✅ The Reel is live."))
        except Exception as exc:  # noqa: BLE001
            print(f"Telegram: {type(exc).__name__}")

    try:
        if not st and jetzt < zeit:
            vorbereiten()
        while st:
            jetzt = _jetzt(cfg)
            rest = fg.WARTEN_BIS - (time.time() - fg.START)
            if st["status"] == "frei" and jetzt >= zeit:
                veroeffentlichen()
                break
            if st["status"] != "wartet" and st["status"] != "frei":
                break
            if st["status"] == "wartet" and jetzt >= zeit:
                st["status"] = "verpasst"
                speichern()
                tg.knoepfe_weg(st["nachricht"])
                tg.text(t("⏰ Keine Freigabe bis zur Postzeit: heute wird nichts gepostet.",
                          "⏰ No approval by posting time: nothing is posted today."))
                break
            if rest <= 0:
                break
            if st["status"] == "frei":
                bis = (zeit - jetzt).total_seconds()
                if bis > rest:
                    break  # ein späterer Lauf postet
                time.sleep(max(1, bis + 5))
                continue
            for update_id, daten, cb in tg.klicks(verlauf.get("telegram_offset"), warten=int(min(50, max(1, rest)))):
                verlauf["telegram_offset"] = update_id + 1
                aktion, _, schluessel = daten.partition(":")
                if schluessel != st.get("schluessel") or st["status"] != "wartet":
                    if cb:
                        tg.antworten(cb, t("Dieses Reel ist nicht mehr aktuell.", "This Reel is no longer current."))
                    continue
                tg.knoepfe_weg(st["nachricht"])
                if aktion == fg.POSTEN:
                    st["status"] = "frei"
                    tg.antworten(cb, t(f"Wird um {zeit:%H:%M} gepostet ✅", f"Will be posted at {zeit:%H:%M} ✅"))
                    tg.text(t(f"✅ Freigegeben. Das Reel geht um {zeit:%H:%M} online.",
                              f"✅ Approved. The Reel goes live at {zeit:%H:%M}."))
                elif aktion == fg.SKIP:
                    st["status"] = "skip"
                    tg.antworten(cb, t("Übersprungen ⏭", "Skipped ⏭"))
                    tg.text(t("⏭ Heute wird nichts gepostet. Die Geschichte kommt später dran.",
                              "⏭ Nothing is posted today. The story comes up later."))
                elif aktion == fg.NEU:
                    tg.antworten(cb, t("Neues Reel wird erstellt 🔄", "Creating a new Reel 🔄"))
                    tg.text(t("🔄 Ich erstelle ein neues Reel mit einer anderen Geschichte, das dauert ein paar "
                              "Minuten.", "🔄 Creating a new Reel with another story, this takes a few minutes."))
                    alte = (st.get("posts", {}).get("reel") or {}).get("merken") or []
                    verlauf["wiki_abgelehnt"] = (verlauf.get("wiki_abgelehnt", []) + alte)[-500:]
                    if _jetzt(cfg) < zeit:
                        vorbereiten(fertig_erlaubt=False)
                        continue
                speichern()
            speichern()
    except Exception as exc:  # noqa: BLE001 - Fehler melden, nichts posten
        print(f"::error::{exc}")
        _zusammenfassung(f"❌ Telegram: {exc}")
        try:
            tg.text(t(f"❌ Fehler bei der Freigabe: {exc}", f"❌ Approval error: {exc}")[:500])
        except Exception:  # noqa: BLE001
            pass
        return 1
    return 0


def figurenbilder(cfg):
    """Erstellt für jede Figur mit "referencia": true ein Referenzbild (content/personajes/<id>.jpg), damit sie in
    jedem Reel gleich aussieht. Vorhandene Bilder bleiben; zum Neu-Erstellen das Bild im Repository löschen.
    Die Übersicht kommt in den Branch "vorschau"."""
    from PIL import Image, ImageDraw

    from . import bildpruefung, design, ki_bilder, nordisch

    stil = cfg["geschichten"].get("bildstil") or "cinematic painting, dramatic light"
    os.makedirs(nordisch.REF_ORDNER, exist_ok=True)
    os.makedirs(AUSGABE, exist_ok=True)
    neu, alle = [], []
    for p in nordisch.personajes():
        if not p.get("referencia"):
            continue
        pfad = os.path.join(nordisch.REF_ORDNER, f"{p['id']}.jpg")
        alle.append((p["nombre"], pfad))
        if os.path.isfile(pfad):
            continue
        tier = any(w in p["aspecto"].lower() for w in ("wolf", "serpent", "horse", "raven", "eagle"))
        if tier:  # bei Tieren kein "Porträt" (die Bild-KI stellt sonst einen Menschen dazu)
            prompt = f"{p['aspecto']}, the whole animal clearly visible, wildlife painting, {stil}, sharp focus"
        else:
            prompt = (f"character reference portrait of {p['aspecto']}, full body from head to feet, standing upright "
                      f"in a relaxed pose, front view, face clearly visible, alone, plain dark grey background, {stil}, "
                      "sharp focus")
        bild, bestes_n = None, 99
        for versuch in range(3):
            kandidat = ki_bilder.erzeugen(prompt)
            if kandidat is None:
                break
            ok, fehler = bildpruefung.pruefen(kandidat, p["aspecto"], pflicht=f"exactly ONE figure: {p['nombre']}, "
                                                                        "matching the description")
            if ok:
                bild = kandidat
                break
            print(f"  {p['nombre']}: " + "; ".join(fehler)[:160])
            if len(fehler) < bestes_n:
                bild, bestes_n = kandidat, len(fehler)
        if bild is None:
            print(t(f"{p['nombre']}: kein Bild (Kontingent?)", f"{p['nombre']}: no image (allowance?)"))
            continue
        w, h = bild.size  # Ränder abschneiden: dort setzen Bild-KIs gern kleine Signaturen
        bild = bild.crop((int(w * 0.06), int(h * 0.04), int(w * 0.94), int(h * 0.94)))
        bild.thumbnail((500, 500))  # FLUX.2 nimmt Referenzbilder bis 512x512
        bild.save(pfad, quality=90)
        neu.append(p["nombre"])
        print(t(f"✅ Referenzbild: {p['nombre']}", f"✅ Reference image: {p['nombre']}"))
    # Übersicht mit Namen
    vorhanden = [(n, pf) for n, pf in alle if os.path.isfile(pf)]
    if vorhanden:
        spalten, w, h = 5, 300, 450
        blatt = Image.new("RGB", (spalten * w, ((len(vorhanden) + spalten - 1) // spalten) * (h + 40)), (20, 20, 24))
        zeichnen = ImageDraw.Draw(blatt)
        font = design._schrift("Poppins-Bold", 26)
        for i, (name, pf) in enumerate(vorhanden):
            b = Image.open(pf).convert("RGB")
            b.thumbnail((w, h))
            x, y = (i % spalten) * w, (i // spalten) * (h + 40)
            blatt.paste(b, (x + (w - b.width) // 2, y))
            zeichnen.text((x + 10, y + h + 4), name, fill=(240, 240, 240), font=font)
        blatt.save(os.path.join(AUSGABE, "personajes.jpg"), quality=85)
    if os.environ.get("GITHUB_ACTIONS"):
        if neu:
            _git("config", "user.name", "autopilot")
            _git("config", "user.email", "autopilot@users.noreply.github.com")
            _git("add", os.path.relpath(nordisch.REF_ORDNER, ROOT))
            _git("commit", "-qm", "Referenzbilder der Figuren")
            for _ in range(3):
                if _git("pull", "-q", "--rebase", check=False).returncode == 0 and \
                        _git("push", "-q", check=False).returncode == 0:
                    break
                time.sleep(5)
        if vorhanden:
            medien_bereitstellen("vorschau", t("Referenzbilder der Figuren: personajes.jpg\n",
                                               "Character reference images: personajes.jpg\n"))
            repo = os.environ.get("GITHUB_REPOSITORY", "")
            print(t(f"Übersicht: https://github.com/{repo}/blob/vorschau/personajes.jpg",
                    f"Overview: https://github.com/{repo}/blob/vorschau/personajes.jpg"))
    print(t(f"{len(neu)} neue Referenzbilder, {len(vorhanden)} insgesamt.",
            f"{len(neu)} new reference images, {len(vorhanden)} in total."))
    return 0 if vorhanden else 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog="autopilot")
    unter = parser.add_subparsers(dest="befehl", required=True)
    unter.add_parser("lauf").add_argument("--aktion", default="automatisch", choices=AKTIONEN + tuple(AKTIONEN_EN))
    unter.add_parser("erstellen").add_argument("--typ", choices=["bild", "story", "reel"], required=True)
    unter.add_parser("pruefen")
    unter.add_parser("vorschau")
    args = parser.parse_args(argv)
    try:
        if args.befehl == "lauf":
            return lauf(args.aktion)
        if args.befehl == "pruefen":
            return 0 if pruefen() else 1
        cfg = laden()
        if args.befehl == "vorschau":
            vorschau(cfg)
        else:
            verlauf = inhalte.verlauf_laden()
            mit_profil(cfg, verlauf)
            erstellen(cfg, args.typ, verlauf)
    except KitFehler as exc:
        print(f"::error::{exc}" if os.environ.get("GITHUB_ACTIONS") else t("FEHLER: ", "ERROR: ") + str(exc))
        _zusammenfassung(f"❌ {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
