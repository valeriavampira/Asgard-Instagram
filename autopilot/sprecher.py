"""Sprecher-Stimme.

Deutsch: "killian" (Standard) ist eine Microsoft-Neural-Stimme über edge-tts: kostenlos, ohne Konto, braucht
Internet. Fällt sie aus, spricht automatisch Thorsten (Piper, offline). Stimmen von Thorsten Müller
(Thorsten-Voice, CC0: frei, auch kommerziell). "karlsson" stammt aus dem M-AILABS-Datensatz (Lizenz vor
kommerzieller Nutzung selbst prüfen).
Englisch: "andrew", "christopher", "guy", "brian" (US), "thomas" (GB), "emma", "ava" (US, weiblich),
"sonia" (GB, weiblich) über edge-tts. Rückfall offline: Piper-Stimme "libritts" (LibriTTS-R, CC BY 4.0).
Piper und die Stimme werden erst geladen, wenn sie gebraucht werden.
"""
import os
import subprocess
import sys
import wave

from .einstellungen import STIMMEN, KitFehler
from .sprache import EN, ES, t

# Name in einstellungen.yml → (Piper-Modell, Sprechstil im Modell)
SPRECHER = {
    "thorsten": ("de_DE-thorsten-high", None),
    "thorsten_ruhig": ("de_DE-thorsten_emotional-medium", "neutral"),
    "thorsten_fluestern": ("de_DE-thorsten_emotional-medium", "whisper"),
    "thorsten_muede": ("de_DE-thorsten_emotional-medium", "sleepy"),
    "karlsson": ("de_DE-karlsson-low", None),
    "libritts": ("en_US-libritts_r-medium", None),
    "daniela": ("es_AR-daniela-high", None),
}
RUECKFALL = "daniela" if ES else ("libritts" if EN else "thorsten")
STIMME = SPRECHER[RUECKFALL][0]


def _piper_bereit(stimme=STIMME):
    try:
        import piper  # noqa: F401
    except ImportError:
        print(t("Installiere Piper (Sprecher) …", "Installing Piper (voice) …"))
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "piper-tts==1.8.0"], check=True)
    modell = os.path.join(STIMMEN, stimme + ".onnx")
    if not os.path.exists(modell):
        os.makedirs(STIMMEN, exist_ok=True)
        print(t(f"Lade die Stimme {stimme} …", f"Downloading the voice {stimme} …"))
        ergebnis = subprocess.run([sys.executable, "-m", "piper.download_voices", stimme, "--download-dir", STIMMEN],
                                  capture_output=True, text=True, check=False)
        if ergebnis.returncode != 0 or not os.path.exists(modell):
            raise KitFehler(t("Die Sprecher-Stimme konnte nicht geladen werden. Beim nächsten Lauf wird es "
                              "erneut versucht (oder in einstellungen.yml sprecher: \"aus\").",
                              "The voice could not be downloaded. The next run tries again "
                              "(or set voice: \"off\" in einstellungen.yml)."))
    return modell


# Klangfarben: werden nach der Sprachausgabe mit ffmpeg angewendet.
#   duester: ca. 2 Halbtöne tiefer, leichter Hall, gedämpfte Höhen (für Grusel)
#   hall:    nur Raumhall, Tonhöhe bleibt (für das Flüstern)
STIMMUNGEN = {
    "neutral": None,
    "duester": "asetrate={sr}*0.89,aresample={sr},aecho=0.8:0.6:45|110:0.25|0.15,lowpass=f=6500,"
               "acompressor=threshold=0.1:ratio=3:attack=5:release=80,volume=1.6",
    "hall": "aecho=0.8:0.7:60|140:0.22|0.12,lowpass=f=8000",
    "ruhig": "lowpass=f=9000,aecho=0.8:0.5:30:0.12",
}
# Langsameres Sprechen je Klang (Piper "length_scale": größer = langsamer, klingt natürlich)
TEMPO = {"neutral": 1.0, "duester": 1.25, "hall": 1.15, "ruhig": 1.12}
DUESTER_WOERTER = ("düster", "duester", "grusel", "horror", "spannend", "unheimlich", "mystery", "dunkel", "schaurig",
                   "dark", "creepy", "scary", "spooky", "eerie", "haunted", "sinister", "thriller", "true crime")
RUHIG_WOERTER = ("ruhig", "nachdenklich", "poetisch", "calm", "reflective", "poetic", "peaceful", "gentle",
                 "mindful", "soothing")


def sprecher_waehlen(wert, klang):
    """'auto' = natürliche Microsoft-Stimme: Killian (Deutsch), Christopher bei düster bzw. Andrew (Englisch)."""
    if wert != "auto":
        return wert
    if ES:
        return "tomas"
    if EN:
        return "christopher" if klang == "duester" else "andrew"
    return "killian"


def erlaubte_sprecher():
    if ES:
        return ("auto", *EDGE_STIMMEN_ES, "daniela", "aus")
    if EN:
        return ("auto", *EDGE_STIMMEN_EN, "libritts", "aus")
    return ("auto", "killian", "conrad", "thorsten", "thorsten_ruhig", "thorsten_fluestern", "thorsten_muede",
            "karlsson", "aus")


def stimmung_waehlen(wert, stil=""):
    """'auto' leitet die Klangfarbe aus dem Ton des Accounts ab."""
    if wert != "auto":
        return wert
    stil = (stil or "").lower()
    if any(w in stil for w in DUESTER_WOERTER):
        return "duester"
    if any(w in stil for w in RUHIG_WOERTER):
        return "ruhig"
    return "neutral"


def klang_anwenden(pfad, stimmung):
    """Wendet die Klangfarbe auf eine WAV-Datei an (in place)."""
    # Lautheit angleichen (Flüstern ist sonst deutlich leiser als Musik und Untertitel-Tempo)
    vorlage = ",".join(f for f in (STIMMUNGEN.get(stimmung), "loudnorm=I=-16:TP=-1.5:LRA=11") if f)
    from .video import ffmpeg_bereit

    ffmpeg_bereit()
    with wave.open(pfad, "rb") as w:
        sr = w.getframerate()
    roh = pfad + ".roh.wav"
    os.replace(pfad, roh)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", roh, "-af", vorlage.format(sr=sr), "-ar", str(sr), pfad],
                   check=True)
    os.remove(roh)


# ---- Killian: Microsoft-Neural-Stimme über edge-tts (kostenlos, kein Konto, braucht Internet)
EDGE_STIMMEN_DE = {"killian": "de-DE-KillianNeural", "conrad": "de-DE-ConradNeural"}
EDGE_STIMMEN_EN = {
    "andrew": "en-US-AndrewNeural", "christopher": "en-US-ChristopherNeural", "guy": "en-US-GuyNeural",
    "brian": "en-US-BrianNeural", "thomas": "en-GB-ThomasNeural",
    "emma": "en-US-EmmaNeural", "ava": "en-US-AvaNeural", "sonia": "en-GB-SoniaNeural",
}
# Spanisch (Argentinien) für spanische Posts
EDGE_STIMMEN_ES = {"tomas": "es-AR-TomasNeural", "elena": "es-AR-ElenaNeural"}
EDGE_STIMMEN = EDGE_STIMMEN_ES if ES else (EDGE_STIMMEN_EN if EN else EDGE_STIMMEN_DE)
STANDARD_EDGE = "tomas" if ES else ("andrew" if EN else "killian")
# Klang je Stimmung: Tempo und Tonhöhe direkt bei der Stimme, danach Feinschliff mit ffmpeg.
#   duester: tiefe Erzählerstimme. Tonhöhe ca. 13 % tiefer bei gleichem Tempo, Bass, Hall.
EDGE_KLANG = {
    "duester": {"rate": "+4%", "pitch": "-6Hz", "faktor": 0.87, "bass": 5, "hall": "0.85:0.6:70|140:0.16|0.08"},
    "ruhig": {"rate": "-6%", "pitch": "-2Hz", "faktor": 1.0, "bass": 2, "hall": "0.8:0.5:30:0.1"},
    "neutral": {"rate": "+0%", "pitch": "+0Hz", "faktor": 1.0, "bass": 0, "hall": ""},
}


def _edge_filter(k):
    kette = []
    if abs(k["faktor"] - 1.0) > 1e-3:
        kette.append(f"asetrate=24000*{k['faktor']},aresample=44100,atempo={1 / k['faktor']:.5f}")
    else:
        kette.append("aresample=44100")
    kette += [f"equalizer=f=110:t=q:w=1:g={k['bass']}", "equalizer=f=4000:t=q:w=1.5:g=-3", "highpass=f=50",
              "acompressor=threshold=-20dB:ratio=3:attack=8:release=250:makeup=2"]
    if k["hall"]:
        kette.append(f"aecho={k['hall']}")
    kette.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    return ",".join(kette)


def _rate(basis, tempo):
    """Sprechtempo aus einstellungen.yml (1.1 = langsamer) mit dem Tempo des Klangs verrechnen."""
    prozent = int(basis.rstrip("%")) + round((1 / tempo - 1) * 100)
    return f"{prozent:+d}%"


class EdgeSprecher:
    def __init__(self, tempo=1.0, stimmung="neutral", name=STANDARD_EDGE):
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            print(t("Installiere edge-tts (Sprecher) …", "Installing edge-tts (voice) …"))
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "edge-tts==7.3.1"], check=True)
        from .video import ffmpeg_bereit

        ffmpeg_bereit()
        self.stimme = EDGE_STIMMEN.get(name, EDGE_STIMMEN[STANDARD_EDGE])
        self.klang = EDGE_KLANG.get(stimmung, EDGE_KLANG["neutral"])
        self.tempo, self.stimmung = tempo, stimmung
        self.rate = _rate(self.klang["rate"], tempo)

    def sprechen(self, text, ziel):
        import asyncio
        import time

        import edge_tts

        roh = ziel + ".mp3"
        sauber = _sprechtext(text)
        for versuch in range(3):  # der Dienst liefert gelegentlich kurz kein Audio
            try:
                com = edge_tts.Communicate(sauber, self.stimme, rate=self.rate, pitch=self.klang["pitch"],
                                           proxy=os.environ.get("HTTPS_PROXY") or None)
                asyncio.run(com.save(roh))
                break
            except Exception:
                if versuch == 2:
                    raise
                time.sleep(3 * (versuch + 1))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", roh, "-af", _edge_filter(self.klang),
                        "-ar", "44100", "-ac", "1", ziel], check=True)
        os.remove(roh)
        return wav_laenge(ziel)


def _sprechtext(text):
    """Text für die Online-Stimme: ohne Markierungen und Sonderzeichen, an denen sie scheitern kann."""
    import re

    t = text.replace("*", "").replace("—", ", ").replace("–", ", ").replace("…", "...")
    t = re.sub(r"[“”„\"«»]", "", t)
    t = re.sub(r"[^\w\s.,;:!?'()%&/+-]", " ", t)
    return re.sub(r"\s+", " ", t).strip() or "..."


def ersatz(tempo=1.0, stimmung="neutral"):
    """Offline-Stimme, wenn die Online-Stimme mitten im Reel ausfällt."""
    return Sprecher(tempo, stimmung, RUECKFALL)


def erstellen(tempo=1.0, stimmung="neutral", name=STANDARD_EDGE):
    """Baut den passenden Sprecher. Klappt die Online-Stimme nicht (kein Internet o.ä.), übernimmt Piper."""
    if name in EDGE_STIMMEN:
        try:
            s = EdgeSprecher(tempo, stimmung, name)
            os.makedirs(STIMMEN, exist_ok=True)
            s.sprechen("Test.", os.path.join(STIMMEN, "_test.wav"))
            return s
        except Exception as e:  # noqa: BLE001  Rückfall statt Abbruch
            print(t(f"Sprecher {name} nicht erreichbar ({e}), nehme Thorsten.",
                    f"Voice {name} not reachable ({e}), using the offline voice instead."))
            name = RUECKFALL
    return Sprecher(tempo, stimmung, name)


class Sprecher:
    def __init__(self, tempo=1.0, stimmung="neutral", name=RUECKFALL):
        if name == "thorsten_fluestern" and stimmung == "duester":
            stimmung = "hall"  # Flüstern nicht tiefer stellen, das klingt sonst verzerrt
        self.stimmung = stimmung
        datei, stil = SPRECHER.get(name, SPRECHER[RUECKFALL])
        modell = _piper_bereit(datei)  # installiert Piper bei Bedarf, darum erst danach importieren
        import importlib

        importlib.invalidate_caches()
        from piper import PiperVoice, SynthesisConfig

        self.stimme = PiperVoice.load(modell)
        sprecher_id = None
        if stil:
            ids = getattr(self.stimme.config, "speaker_id_map", None) or {}
            sprecher_id = ids.get(stil, 0)
        self.config = SynthesisConfig(length_scale=tempo * TEMPO.get(stimmung, 1.0), speaker_id=sprecher_id)

    def sprechen(self, text, ziel):
        """Schreibt eine WAV-Datei und gibt ihre Länge in Sekunden zurück."""
        with wave.open(ziel, "wb") as wav:
            self.stimme.synthesize_wav(text.replace("*", ""), wav, syn_config=self.config)
        klang_anwenden(ziel, self.stimmung)
        return wav_laenge(ziel)


def wav_laenge(pfad):
    with wave.open(pfad, "rb") as w:
        return w.getnframes() / float(w.getframerate())


PROBE_TEXT = t("Um Mitternacht hörst du Schritte im leeren Sanatorium. "
               "Doch als du die Tür öffnest, ist der Flur voller Staub, ohne eine einzige Spur.",
               "At midnight you hear footsteps in the empty sanatorium. "
               "But when you open the door, the hallway is covered in dust, without a single footprint.")
PROBEN = [  # (Dateiname, Sprecher, Klang)
    ("1_killian_duester", "killian", "duester"),
    ("2_killian_ruhig", "killian", "ruhig"),
    ("3_killian_normal", "killian", "neutral"),
    ("4_thorsten_fluestern", "thorsten_fluestern", "duester"),
]
if ES:
    PROBE_TEXT = ("A medianoche, el lobo Fenrir rompió sus cadenas. "
                  "Y en Asgard, nadie se animó a mirar hacia el norte.")
    PROBEN = [
        ("1_tomas_oscuro", "tomas", "duester"),
        ("2_tomas_calmo", "tomas", "ruhig"),
        ("3_tomas_normal", "tomas", "neutral"),
        ("4_elena_calma", "elena", "ruhig"),
        ("5_elena_normal", "elena", "neutral"),
    ]
elif EN:
    PROBEN = [
        ("1_christopher_dark", "christopher", "duester"),
        ("2_andrew_calm", "andrew", "ruhig"),
        ("3_andrew_normal", "andrew", "neutral"),
        ("4_guy_dark", "guy", "duester"),
        ("5_thomas_normal", "thomas", "neutral"),
        ("6_brian_normal", "brian", "neutral"),
        ("7_emma_calm", "emma", "ruhig"),
        ("8_sonia_normal", "sonia", "neutral"),
    ]


def stimmproben(ordner):
    """Spricht denselben Satz mit allen Stimmen, als M4A zum Anhören am Handy."""
    from .video import ffmpeg_bereit

    ffmpeg_bereit()
    os.makedirs(ordner, exist_ok=True)
    fertig = []
    for name, sprecher, klang in PROBEN:
        try:
            wav = os.path.join(ordner, t(f"stimme_{name}.wav", f"voice_{name}.wav"))
            erstellen(1.0, klang, sprecher).sprechen(PROBE_TEXT, wav)
            m4a = wav[:-4] + ".m4a"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", wav, "-c:a", "aac", "-b:a", "128k", m4a], check=True)
            os.remove(wav)
            fertig.append(m4a)
            print(t(f"Stimmprobe erstellt: {os.path.basename(m4a)}", f"Voice sample created: {os.path.basename(m4a)}"))
        except Exception as e:  # noqa: BLE001  eine fehlende Stimme soll die anderen nicht aufhalten
            print(t(f"Stimmprobe {name} fehlgeschlagen: {e}", f"Voice sample {name} failed: {e}"))
    return fertig
