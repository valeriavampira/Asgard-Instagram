"""Nordische Mythologie: feste Geschichtenliste aus der Edda (content/edda.csv) und Figurenblatt für KI-Bilder.

Quelle "edda" (settings.yml → stories → source: "edda"):
- Jede Zeile in content/edda.csv ist eine Geschichte mit genauer Fundstelle (z.B. Gylfaginning XXXIV).
- Der Originaltext (Prosa-Edda von Snorri Sturluson in der Übersetzung von A. G. Brodeur, Lieder-Edda in der
  Übersetzung von H. A. Bellows, beide gemeinfrei) wird beim Lauf geladen und nur die genannten Kapitel
  werden der KI gegeben. Die KI erzählt nur daraus nach, danach läuft der Faktencheck gegen diesen Text.
- Klappt das nicht, nimmt das Kit den englischen Wikipedia-Artikel aus der Spalte "wikipedia".
- Geschichten mit passendem Monat (Spalte "meses", z.B. 12 für Yule) kommen in dem Monat zuerst.
"""
import csv
import datetime
import os
import re
import unicodedata

import requests

from .einstellungen import INHALTE, KitFehler
from .sprache import aus, t

LISTE = os.path.join(INHALTE, "edda.csv")
MAX_ZEICHEN = 16000
HTTP = requests.Session()
HTTP.headers["User-Agent"] = "Insta-Autopilot/2.0 (Edda-Geschichten)"

# Kurzname in edda.csv → Adressen (erste zuerst, die zweite als Ersatz)
QUELLEN = {
    "gylfaginning": ["https://archive.sacred-texts.com/neu/pre/pre04.htm",
                     "https://sacred-texts.com/book/the-prose-edda/gylfaginning"],
    "skaldskaparmal": ["https://archive.sacred-texts.com/neu/pre/pre05.htm",
                       "https://sacred-texts.com/book/the-prose-edda/skaldskaparmal"],
}
POETISCH = "https://sacred-texts.com/book/the-poetic-edda/{}"


def _normal(text):
    """Klein, ohne Akzente (Fenrir = Fenrír, Skaði ≈ Skadi), für den Abgleich der Prüfwörter."""
    text = str(text).lower().replace("ð", "d").replace("þ", "th").replace("æ", "ae").replace("ø", "o")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def laden(pfad=LISTE):
    """Liste der Geschichten als Dicts. Zeilen mit # am Anfang sind Erklärungen."""
    if not os.path.exists(pfad):
        raise KitFehler(t("content/edda.csv fehlt.", "content/edda.csv is missing."))
    with open(pfad, encoding="utf-8-sig") as f:
        zeilen = [z for z in f if z.strip() and not z.lstrip().startswith("#")]
    eintraege = []
    for z in csv.DictReader(zeilen, delimiter=";"):
        z = {k.strip(): (v or "").strip() for k, v in z.items() if k}
        if z.get("id") and z.get("titulo"):
            z["meses"] = [int(m) for m in re.findall(r"\d+", z.get("meses", ""))]
            eintraege.append(z)
    return eintraege


def reihenfolge(eintraege, benutzt, abgelehnt=(), heute=None):
    """Noch nicht gepostete Geschichten, die zum Monat passenden zuerst. Alles durch: wieder von vorn."""
    monat = (heute or datetime.date.today()).month
    frei = [e for e in eintraege if f"edda:{e['id']}" not in benutzt]
    if not frei:
        frei = list(eintraege)
    # außerhalb ihres Monats kommen Saison-Geschichten (z.B. Yule) nicht dran
    frei = [e for e in frei if not e["meses"] or monat in e["meses"]] or frei
    frei.sort(key=lambda e: (f"edda:{e['id']}" in abgelehnt, not (e["meses"] and monat in e["meses"])))
    return frei


# ---------------------------------------------------------------- Originaltext laden

def _seitentext(url, http=HTTP):
    from .eigene_quellen import _NurText, _sauber

    resp = http.get(url, timeout=40)
    resp.raise_for_status()
    p = _NurText()
    p.feed(resp.text)
    text = _sauber("".join(p.teile))
    # Seitenzahlen der Buchausgabe ("p. 87", "{p. 87}") stören beim Nacherzählen
    return re.sub(r"\{?\s*p\.\s*\d+\s*\}?", " ", text)


ROEMISCH = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def roemisch(zahl):
    wert, vorher = 0, 0
    for z in reversed(zahl.upper()):
        n = ROEMISCH[z]
        wert = wert - n if n < vorher else wert + n
        vorher = max(vorher, n)
    return wert


def kapitel_bereiche(angabe):
    """'XLV-XLVII, L' → [(45, 47), (50, 50)]"""
    bereiche = []
    for teil in re.split(r"[,+]", angabe):
        teil = teil.strip().upper()
        if not teil:
            continue
        von, _, bis = teil.partition("-")
        bereiche.append((roemisch(von.strip()), roemisch((bis or von).strip())))
    return bereiche


def kapitel(text, angabe):
    """Schneidet die genannten Kapitel aus einem Text, in dem jedes Kapitel mit "XIV. " beginnt."""
    marken = []
    for m in re.finditer(r"(?m)^[ \t]*([IVXLC]{1,7})\.\s+(?=\S)", text):
        n = roemisch(m.group(1))
        if not marken or n == marken[-1][0] + 1:  # nur fortlaufende Kapitel, keine Aufzählungen im Text
            marken.append((n, m.start()))
    if not marken:
        return ""
    stuecke = []
    for von, bis in kapitel_bereiche(angabe):
        start = next((pos for n, pos in marken if n == von), None)
        if start is None:
            return ""
        ende = next((pos for n, pos in marken if n == bis + 1), len(text))
        stuecke.append(text[start:ende].strip())
    return "\n\n".join(stuecke)


def _pruefwort_ok(text, clave):
    if not clave:
        return True
    n = _normal(text)
    return any(_normal(w.strip()) in n for w in clave.split("/") if w.strip())


def originaltext(eintrag, http=HTTP):
    """(Quelltext, Art) für einen Eintrag: Art "edda" (Original) oder "wikipedia" (Ersatz), sonst (None, "")."""
    quelle = eintrag.get("url", "").strip()
    adressen = []
    if quelle in QUELLEN:
        adressen = QUELLEN[quelle]
    elif quelle.startswith("poema:"):
        adressen = [POETISCH.format(quelle.removeprefix("poema:").strip())]
    elif quelle.startswith("https://"):
        adressen = [quelle]
    for url in adressen:
        try:
            text = _seitentext(url, http)
        except Exception as exc:  # noqa: BLE001 - nächste Adresse oder Wikipedia
            print(t(f"  {url} nicht erreichbar ({type(exc).__name__})", f"  {url} not reachable ({type(exc).__name__})"))
            continue
        if eintrag.get("capitulos"):
            text = kapitel(text, eintrag["capitulos"])
        if len(text) >= 400 and _pruefwort_ok(text, eintrag.get("clave", "")):
            return text[:MAX_ZEICHEN], "edda"
        print(t(f"  {url}: Kapitel {eintrag.get('capitulos', '')} nicht gefunden oder passt nicht",
                f"  {url}: chapter {eintrag.get('capitulos', '')} not found or does not match"))
    if eintrag.get("wikipedia"):
        from .geschichten import _wissensartikel

        a = _wissensartikel(eintrag["wikipedia"])
        if a and _pruefwort_ok(a[2], eintrag.get("clave", "")):
            eintrag["wikipedia_titel"] = a[1]
            return a[2][:MAX_ZEICHEN], "wikipedia"
    return None, ""


def auftrag(eintrag, art="edda"):
    """Text für die KI: worauf sie sich konzentrieren soll, dann der Quelltext."""
    kopf = f'Story: "{eintrag["titulo"]}" ({eintrag.get("fuente", "")}).\n'
    if eintrag.get("foco"):
        kopf += ("Retell ONLY this part of the source, leave out everything else: " + eintrag["foco"] + "\n")
    if art == "edda":
        kopf += ("The source is an old English translation with footnotes and verse. Ignore footnotes, page "
                 "numbers and scholarly remarks; tell only the story itself.\n")
    figur = " / ".join(w for w in (eintrag.get("figura") or "").split("/") if w.strip())
    kopf += ERZAEHLEN.replace("{figur}", figur or "the main character")
    return kopf


# Wie bei den Grusel-Reels: Mini-Geschichte statt Faktenliste, Hook mit konkretem Detail, Entweder-oder-Frage.
ERZAEHLEN = """How to tell it:
- A gripping MINI STORY, not a list of facts: start in the middle of the action, every scene follows from the
  one before and raises the tension, the last scene brings the outcome or the twist. Never open with
  "Esta es la historia de..." or a summary.
- The MAIN character is {figur}. The hook names them and shows a concrete, surprising detail from this story.
  Side characters from other stories (e.g. the Yule Cat in a story about Grýla) do not go in the hook.
- "frage": a short either/or question (max 8 words) about a decision, a character or the moral of THIS story,
  naming a character or thing from it. It must fit what really happens and make sense to anyone who just
  watched the Reel.
- Write the story as EVENTS that happen, with the characters acting (who does what, then what happens).
  Never explain the legend from outside: no sentences like "es una leyenda", "es una tradición",
  "se remonta al siglo...", "cada uno tiene un nombre". Use the usual Spanish names for groups
  ("los muchachos de Navidad", never "los Yule"). Centuries in Roman numerals (siglo XVII).
- "bild": NEVER signs, books, scrolls, letters, runes, maps or anything with writing in the image.
  Every image description names the setting and era ("Viking Age Iceland", "Asgard, Norse myth"),
  describes each figure fully (age, hair, clothes) the same way in every scene, and shows ONE clear moment
  of the scene. Creatures and gods look as the myth describes them.
"""

# Namen, die die Rechtschreibprüfung nicht als Fehler melden soll (auch klein geschrieben)
NAMEN = ["jotun", "jötunn", "mjölnir", "mjolnir", "gungnir", "gleipnir", "draupnir", "bifröst", "bifrost",
         "seiðr", "seidr", "jól", "jól", "yule", "ragnarök", "ragnarok"]


def herkunft(skript):
    """Quellenangabe für die Caption."""
    text = _herkunft_text(skript)
    if skript.get("titelbild_info"):
        text += " " + bildnachweis(skript["titelbild_info"])
    return text


def _herkunft_text(skript):
    if skript.get("quelle_projekt") == "wikipedia":
        return aus(f"Retold from {skript.get('quelle', '')} (summary after Wikipedia: {skript.get('quelle_artikel', '')}). "
                   "Images AI-generated.",
                   f"Basado en {skript.get('quelle', '')} (resumen según Wikipedia: {skript.get('quelle_artikel', '')}). "
                   "Imágenes generadas con IA.")
    return aus(f"Retold from {skript.get('quelle', '')}. Images AI-generated.",
               f"Basado en {skript.get('quelle', '')}. Imágenes generadas con IA.")


# ---------------------------------------------------------------- Echtes Titelbild (wie bei den Grusel-Reels)

# Erstes Bild des Reels: das Titelbild des englischen Wikipedia-Artikels, wenn es frei lizenziert auf
# Wikimedia Commons liegt (meist Gemälde und Buchillustrationen aus dem 19. Jahrhundert, gemeinfrei).
# Ein echtes Kunstwerk hat keine KI-Fehler; die Quelle kommt in die Caption.
# Nur gemeinfreie Werke (alte Gemälde und Buchillustrationen). CC-BY-Dateien sind fast immer moderne Fotos
# (z.B. eine Grýla-Figur am Flughafen), die nicht zum gemalten Look passen.
FREI = re.compile(r"public domain|\bpd\b|cc0", re.I)
NICHT_FREI = re.compile(r"fair use|non-free|copyrighted", re.I)
BILDBREITE = 1600


def _ohne_html(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", str(text or ""))).strip()


def _api(url, params, http=None):
    http = http or HTTP
    resp = http.get(url, params={"format": "json", "formatversion": 2, **params}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def illustration(wiki_titel, http=None):
    """{url, datei, autor, lizenz} des freien Titelbilds zum Artikel oder None."""
    if not wiki_titel:
        return None
    daten = _api("https://en.wikipedia.org/w/api.php",
                 {"action": "query", "prop": "pageimages", "piprop": "name", "titles": wiki_titel, "redirects": 1},
                 http)
    seiten = daten.get("query", {}).get("pages", [])
    name = seiten[0].get("pageimage") if seiten else None
    if not name:
        return None
    info = _api("https://commons.wikimedia.org/w/api.php",
                {"action": "query", "titles": f"File:{name}", "prop": "imageinfo",
                 "iiprop": "url|extmetadata|mime|size", "iiurlwidth": BILDBREITE}, http)
    seiten = info.get("query", {}).get("pages", [])
    if not seiten or seiten[0].get("missing") or not seiten[0].get("imageinfo"):
        return None  # nicht auf Commons (z.B. Fair-Use-Bild der englischen Wikipedia): nie verwenden
    ii = seiten[0]["imageinfo"][0]
    if ii.get("mime") not in ("image/jpeg", "image/png") or min(ii.get("width", 0), ii.get("height", 0)) < 500:
        return None
    meta = ii.get("extmetadata", {})
    lizenz = _ohne_html(meta.get("LicenseShortName", {}).get("value"))
    nutzung = _ohne_html(meta.get("UsageTerms", {}).get("value"))
    if not FREI.search(f"{lizenz} {nutzung}") or NICHT_FREI.search(f"{lizenz} {nutzung}"):
        return None
    autor = _ohne_html(meta.get("Artist", {}).get("value")) or aus("unknown", "autor desconocido")
    return {"url": ii.get("thumburl") or ii["url"], "datei": name, "autor": autor[:80], "lizenz": lizenz or nutzung}


def illustration_bild(info, http=None):
    """Lädt das Bild und bringt es auf 9:16. Querformat wird nicht beschnitten, sondern vor einen
    unscharfen, abgedunkelten Hintergrund aus demselben Bild gesetzt (sonst fehlt bei Gemälden die Hälfte)."""
    import io

    from PIL import Image, ImageFilter

    resp = (http or HTTP).get(info["url"], timeout=60)
    resp.raise_for_status()
    bild = Image.open(io.BytesIO(resp.content)).convert("RGB")
    w, h = 1080, 1920
    if bild.width / bild.height <= 0.8:
        f = max(w / bild.width, h / bild.height)
        gross = bild.resize((round(bild.width * f) + 1, round(bild.height * f) + 1), Image.LANCZOS)
        l, o = (gross.width - w) // 2, (gross.height - h) // 2
        return gross.crop((l, o, l + w, o + h))
    f = max(w / bild.width, h / bild.height)
    hinten = bild.resize((round(bild.width * f) + 1, round(bild.height * f) + 1), Image.LANCZOS)
    l, o = (hinten.width - w) // 2, (hinten.height - h) // 2
    hinten = hinten.crop((l, o, l + w, o + h)).filter(ImageFilter.GaussianBlur(40))
    hinten = Image.blend(hinten, Image.new("RGB", (w, h), (0, 0, 0)), 0.45)
    f = w / bild.width
    vorne = bild.resize((w, round(bild.height * f)), Image.LANCZOS)
    hinten.paste(vorne, (0, (h - vorne.height) // 2))
    return hinten


def bildnachweis(info):
    return aus(f"Cover image: {info['autor']} / Wikimedia Commons ({info['lizenz']}).",
               f"Imagen de portada: {info['autor']} / Wikimedia Commons ({info['lizenz']}).")


def farblook(bild):
    """Einheitlicher kalter Nordlook für alle KI-Bilder eines Reels (aus den Grusel-Reels übernommen):
    weniger Sättigung, etwas Kontrast, Blau-Schimmer. Die Bilder wirken so wie aus einer Serie, und
    kleine Farbfehler der Bild-KI fallen weniger auf."""
    from PIL import Image, ImageEnhance

    bild = ImageEnhance.Contrast(bild.convert("RGB")).enhance(1.08)
    bild = ImageEnhance.Color(bild).enhance(0.7)
    bild = Image.blend(bild, Image.new("RGB", bild.size, (20, 40, 70)), 0.10)
    return ImageEnhance.Brightness(bild).enhance(0.92)


# ---------------------------------------------------------------- Figurenblatt für KI-Bilder

# Damit die Bild-KI die Figuren so malt, wie die Überlieferung sie beschreibt (z.B. Mjölnir mit kurzem Stiel,
# Odin mit einem Auge). Nur sichtbare Merkmale, auf Englisch.
FIGUREN = [
    (r"\bthor\b", "Thor: muscular red-bearded Norse god in a simple tunic and iron belt, holding a short-handled "
                  "iron war hammer"),
    (r"\bgods\b|\baesir\b|\bæsir\b", "the Norse gods: dignified warriors and nobles in Viking Age clothes, cloaks "
                                      "and tunics, human-sized with noble human faces"),
    (r"\bodin\b|\bodín\b", "Odin: old Norse god with a long grey beard, a black leather eye patch over his left "
                           "eye (he has only one eye), a battered grey wide-brimmed wanderer's felt hat with a "
                           "rounded crown and soft drooping brim (European traveller's hat, not conical, not a "
                           "straw hat), a long dark blue cloak, holding a spear"),
    (r"\bloki\b", "Loki: slender, clean-shaven trickster god with dark red hair and a sly smile"),
    (r"\bfreyja\b|\bfreya\b", "Freyja: Norse goddess with long golden hair, a cloak of falcon feathers and a "
                              "golden necklace"),
    (r"\bfrigg\b", "Frigg: dignified Norse queen with braided hair, a blue robe and a spindle"),
    (r"\btyr\b|\btýr\b", "Tyr: stern Norse war god with a sword, his right hand missing"),
    (r"\bbaldr\b|\bbalder\b", "Baldr: young fair-haired god surrounded by soft light"),
    (r"\bheimdall", "Heimdall: armoured watchman god holding a long curved horn, standing at a rainbow bridge"),
    (r"\bfenrir\b|\bfenris\b|\bwolf\b|\bwolves\b", "the wolf: an enormous grey wolf with glowing yellow eyes, "
                                                    "a real wolf on four legs with paws, never standing upright, "
                                                    "never holding anything"),
    (r"midgard serpent|world serpent|j[öo]rmungand", "the Midgard Serpent: a colossal sea serpent rising out of a "
                                                    "stormy sea"),
    (r"\bsleipnir\b", "Sleipnir: Odin's grey horse with eight legs, seen from the side at a distance"),
    (r"\bravens?\b|huginn|muninn", "two black ravens"),
    (r"yggdrasil", "Yggdrasil: a colossal ash tree whose branches reach into the sky and whose roots go deep "
                   "into the earth"),
    (r"(thor|chariot|tanngrisnir|tanngnjostr).*\bgoats?\b|\bgoats?\b.*(thor|chariot)",
     "Thor's goats: two large grey billy goats with curved horns"),
    (r"(freyj?a|chariot).*\bcats?\b|\bcats?\b.*(freyj?a|chariot)",
     "Freyja's cats: two large grey Norwegian forest cats pulling a chariot"),
    (r"\bvalkyries?\b", "a valkyrie: woman warrior in a mail shirt and helmet, riding through the clouds"),
    (r"\bymir\b", "Ymir: a primeval giant made of ice and frost"),
    (r"\bhel\b", "Hel: pale stern goddess of the underworld, one half of her face in deep shadow"),
    (r"angrbo[ðd]a", "Angrboda: a tall, gaunt giantess with long black hair, pale skin and a dark ragged fur "
                     "cloak, a human woman's face and body (not a monster, not a werewolf)"),
    (r"gr[ýy]la", "Grýla: a huge, ugly old troll woman with wild grey hair, hooked nose and ragged dark clothes, "
                  "carrying an empty sack, in a snowy Icelandic mountain landscape"),
    (r"lepp?al[úu]ð|leppaludi", "Leppalúði: Grýla's lazy, scruffy troll husband sitting in a dark cave"),
    (r"yule lads?|j[óo]lasvein", "the Yule Lads: mischievous, scruffy Icelandic troll-like men in old wool clothes, "
                                 "long beards, sneaking around turf farmhouses at night"),
    (r"\bsif\b", "Sif: Norse goddess with very long shining golden hair"),
    (r"\bfreyr?\b|\bfrey\b", "Frey: handsome Norse god with blond hair in a green cloak"),
    (r"i[ðd]unn|idun", "Idunn: young Norse goddess with long brown hair carrying a basket of golden apples"),
    (r"ska[ðd]i", "Skadi: Norse giantess huntress in furs with a bow, on skis in snowy mountains"),
    (r"thjazi|[þt]jazi", "Thjazi: a giant in the shape of an enormous eagle"),
    (r"hrungnir", "Hrungnir: a giant whose head and heart are made of stone"),
    (r"surtr?\b", "Surtr: a colossal fire giant with a flaming sword"),
    # "giant" nur als Wesen ("a frost giant", "the giant laughs"), nicht als Adjektiv ("a giant chain")
    (r"\bgiants\b|\bgiant\b(?=\s*(?:[,.;]|$|\s(?:with|in|on|at|who|is|was|named|called|standing|sitting|"
     r"walking|holding|from|and|laughing|shouting|towering|falling)\b))|j[öo]tun", "a jötunn: a huge, rough frost giant with a long beard, in furs"),
    (r"\bdwarf|\bdwarves|\bdwarfs|andvari|alv[íi]ss", "a dwarf: a very short, stocky bearded smith, only half "
                                                   "the height of a man, in a leather apron, face visible, "
                                                   "in an underground forge"),
    (r"mj[öo]lnir|\bhammer\b", "Mjölnir: a short-handled iron war hammer with a heavy square head"),
    (r"gleipnir", "Gleipnir: a thin, silky ribbon that shines softly"),
    (r"sk[öo]ll|\bhati\b", "two huge grey wolves chasing the sun and the moon across the sky"),
    (r"\bhymir\b", "Hymir: a grim frost giant with a frozen beard"),
    (r"\bmistletoe\b", "a small sprig of mistletoe"),
    (r"yule cat|j[óo]lak[öo]tt", "the Yule Cat: a huge black cat with glowing eyes prowling through snowy "
                                 "Icelandic farmland"),
]
# Bildaufbau, bei dem die Bild-KI am wenigsten Fehler macht (Hände, Gesichter, Menschenmengen)
# Nur Regeln für Figuren, die die Szene selbst nennt: "höchstens zwei Figuren" allein ließ die Bild-KI in fast
# jedes Bild zwei Männer im Vordergrund malen, auch in Landschaften und leere Höhlen.
AUFBAU = ("cinematic composition, show only what the description names and no additional people, "
          "any figures clearly separated from each other with well-formed faces, coherent anatomy, natural "
          "proportions, every person with two arms and two legs, every animal with four legs, sharp focus")
EPOCHE = "Norse mythology, Viking Age Scandinavia"


PERSONAJES = os.path.join(INHALTE, "personajes.json")


REF_ORDNER = os.path.join(INHALTE, "personajes")


def personajes():
    import json

    try:
        with open(PERSONAJES, encoding="utf-8") as f:
            return [p for p in json.load(f).get("personajes", []) if p.get("aspecto")]
    except (OSError, ValueError):
        return []


def referenzen(prompt):
    """Figuren im Bild, für die ein Referenzbild existiert (content/personajes/<id>.jpg): [(name, pfad)], max. 3."""
    klein = _normal(prompt)
    treffer = []
    for p in personajes():
        pfad = os.path.join(REF_ORDNER, f"{p['id']}.jpg")
        if p.get("referencia") and os.path.isfile(pfad) and re.search(_normal("|".join(p["buscar"])), klein):
            treffer.append((klein.find(_normal(p["nombre"]).split()[0]), p["nombre"], pfad))
    treffer.sort(key=lambda x: x[0] if x[0] >= 0 else 9999)
    return [(n, pf) for _, n, pf in treffer][:3]


def mit_referenzen(prompt, refs):
    if not refs:
        return prompt
    ordnung = ["first", "second", "third"]
    teile = [f"the {ordnung[i]} reference image shows {name}" for i, (name, _) in enumerate(refs)]
    return (prompt + ". Reference images: " + "; ".join(teile) + ". Paint these characters with exactly the same "
            "face, hair, beard, body and clothing as in their reference image, in the new pose and scene")


def figuren():
    """Feste Figurenblätter aus content/personajes.json (wie eine Serie: jede Figur sieht immer gleich aus).
    Fehlt die Datei, gilt die eingebaute Liste FIGUREN."""
    import json

    liste = [("|".join(p["buscar"]), p["aspecto"]) for p in personajes()]
    return liste or FIGUREN


def bild_prompt(prompt, stil):
    """Ergänzt die Bildbeschreibung um die Merkmale der genannten Figuren (höchstens 3) und den Bildaufbau."""
    klein = _normal(prompt)
    zusatz = [text for muster, text in figuren() if re.search(_normal(muster), klein)][:3]
    epoche = [] if re.search(r"viking|norse|iceland|asgard|scandinavi", klein + _normal(" ".join(zusatz))) else [EPOCHE]
    if re.search(r"\bhalls?\b|throne|asgard|valhalla|palace|castle|tower", klein):
        # sonst malt die Bild-KI gotische Kathedralen mit Spitzbogenfenstern
        epoche.append("Viking Age wooden longhouse architecture with carved beams, no gothic arches")
    teile = [prompt.rstrip(". ")] + zusatz + epoche + [stil, AUFBAU, "vertical 9:16, no text, no letters"]
    return ", ".join(x for x in teile if x)


# ---------------------------------------------------------------- Aussprache (spanische Stimme)

# Die spanische Stimme liest nordische Namen sonst falsch (z.B. "Tyr" Buchstabe für Buchstabe,
# "Thor" mit englischem th, "Hel" wie "el"). Nur der gesprochene Text wird angepasst, nicht der im Bild.
AUSSPRACHE = {
    "Tyr": "Tir", "Týr": "Tir", "Thor": "Tor", "Thrym": "Trim", "Thjazi": "Tiasi", "Thjálfi": "Tiálfi",
    "Mjölnir": "Miólnir", "Jörmungandr": "Iórmungand", "Yggdrasil": "Ígdrasil", "Heimdall": "Jéimdal",
    "Hel": "Jel", "Höd": "Jod", "Hœnir": "Jénir", "Hymir": "Jímir", "Hrungnir": "Rúngnir",
    "Hreidmar": "Réidmar", "Huginn": "Júguin", "Muninn": "Múnin", "Hlidskjalf": "Lídskialf", "Hati": "Jati",
    "Sköll": "Skol", "Gleipnir": "Gléipnir", "Sleipnir": "Sléipnir", "Ragnarök": "Ragnarok", "Ymir": "Ímir",
    "Skadi": "Scadi", "Skírnir": "Squírnir", "Skrýmir": "Scrímir", "Freya": "Fréia", "Freyja": "Fréia",
    "Frey": "Frei", "Sigyn": "Síguin", "Njord": "Niord", "Idunn": "Ídun", "Röskva": "Róskva",
    "Gjallarhorn": "Iálarjorn", "Himinbjörg": "Íminbiorg", "Bifröst": "Bífrost", "Jötunheim": "Iótunjeim",
    "Niflheim": "Nífljeim", "Muspelheim": "Múspeljeim", "Hermod": "Jérmod", "Hringhorni": "Ringjorni",
    "Ginnungagap": "Guínungagap", "Grýla": "Grila", "Gunnlöd": "Gúnlod", "Gullfaxi": "Gúlfaxi",
    "Geirröd": "Guéirrod", "Mýsing": "Mísing", "Menja": "Menia", "Lífthrasir": "Líftrasir",
    "Leyding": "Léiding", "Nídhögg": "Nídjog", "Ratatösk": "Ratatosk", "Hugi": "Júgui", "Logi": "Lógui",
    "Geri": "Gueri", "Tanngrisnir": "Tangrísnir", "Tanngnjóstr": "Tangniostr", "Fródi": "Fródi",
    "Yule": "Iul", "Yuletide": "Iúltaid", "Jólnir": "Iólnir", "Jul": "Iul", "Haakon": "Jákon",
    "Jólakötturinn": "Ióla-kéturin", "Jólasveinar": "Iólasvéinar", "skyr": "squir", "Oskoreia": "Óskoreia",
    "nisse": "nise", "Julbock": "Iúlbok", "Joulupukki": "Ióulupuki", "Thorrablót": "Tórablot",
    "Útgarda-Loki": "Útgarda Loki", "Alvíss": "Álvis", "Angrboda": "Ángrboda", "Svadilfari": "Svádilfari",
}
_AUSSPRACHE_RE = re.compile(r"(?<![\wÀ-ÿ])(" + "|".join(sorted(map(re.escape, AUSSPRACHE), key=len, reverse=True))
                            + r")(?![\wÀ-ÿ])")


def aussprechen(text):
    return _AUSSPRACHE_RE.sub(lambda m: AUSSPRACHE[m.group(1)], text)


# ---------------------------------------------------------------- Handgeschriebene Skripte

GUIONES = os.path.join(INHALTE, "edda_guiones.json")


def guion(eintrag):
    """Fertiges, von Hand nach der Edda geschriebenes Skript (content/edda_guiones.json) oder None."""
    import json

    try:
        with open(GUIONES, encoding="utf-8") as f:
            alle = json.load(f)
    except (OSError, ValueError):
        return None
    g = alle.get(eintrag["id"])
    if not g:
        return None
    return {"geeignet": True, "titel": g.get("titulo") or eintrag["titulo"],
            "hook": dict(g["hook"]), "szenen": [dict(s) for s in g["szenen"]], "frage": g["frage"],
            "hashtags": list(g.get("hashtags") or [])}
