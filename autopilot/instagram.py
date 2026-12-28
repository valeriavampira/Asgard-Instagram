"""Veröffentlichen über die offizielle Instagram-API von Meta. Kein Login-Bot, keine Facebook-Seite nötig.

Zwei Token-Arten werden erkannt:
- "EAA…" Systemnutzer-Token aus der Meta-Einrichtung "API setup with Unified login" (seit 2026 Standard
  für neue Apps). Läuft nie ab, spricht graph.facebook.com.
- "IGAA…" Instagram-Token aus der älteren "API-Einrichtung mit Instagram-Login". Läuft nach 60 Tagen ab
  und wird automatisch verlängert, spricht graph.instagram.com.
"""
import os
import subprocess
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .einstellungen import KitFehler
from .sprache import EN, t

API_VERSION = "v25.0"  # gültig bis mindestens Juli 2028
IG_API = f"https://graph.instagram.com/{API_VERSION}"
FB_API = f"https://graph.facebook.com/{API_VERSION}"
REFRESH_URL = "https://graph.instagram.com/refresh_access_token"
WARTEN_SEKUNDEN = 10
WARTEN_VERSUCHE = 30


def _sitzung():
    s = requests.Session()
    s.mount("https://", HTTPAdapter(max_retries=Retry(
        total=4, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=["GET", "POST"],
    )))
    return s


SITZUNG = _sitzung()

# Häufige Meta-Fehler in verständlicher Form
ERKLAERUNGEN = {
    190: "Der Instagram-Token ist ungültig oder abgelaufen. Erzeuge im Meta-Dashboard einen neuen "
         "(Anleitung: Meta-App, Token generieren) und ersetze das GitHub-Secret IG_ACCESS_TOKEN.",
    10: "Der App fehlt die Berechtigung zum Posten. Beim Token-Erzeugen alle Häkchen bestätigen "
        "(instagram_content_publish).",
    9004: "Instagram konnte die Datei nicht abrufen. Ist das GitHub-Repository öffentlich (public)?",
    2207026: "Das Video hat ein Format, das Instagram ablehnt.",
}
if EN:
    ERKLAERUNGEN = {
        190: "The Instagram token is invalid or expired. Generate a new one in the Meta dashboard "
             "(guide: Meta app, generate token) and replace the GitHub secret IG_ACCESS_TOKEN.",
        10: "The app lacks the permission to post. Confirm all checkboxes when generating the token "
            "(instagram_content_publish).",
        9004: "Instagram could not fetch the file. Is the GitHub repository public?",
        2207026: "The video has a format that Instagram rejects.",
    }


def _fehler(resp):
    try:
        err = resp.json().get("error", {})
    except ValueError:
        err = {}
    code, sub = err.get("code"), err.get("error_subcode")
    hilfe = ERKLAERUNGEN.get(sub) or ERKLAERUNGEN.get(code) or ""
    meldung = err.get("message") or resp.text[:200]
    return KitFehler((t(f"Instagram meldet einen Fehler (HTTP {resp.status_code}): ",
                        f"Instagram reports an error (HTTP {resp.status_code}): ") + f"{meldung}. {hilfe}").strip())


def ist_systemnutzer_token(token):
    """True für Facebook-/Systemnutzer-Tokens (EAA…), die nie ablaufen."""
    return token.startswith("EA")


def _api(token):
    return FB_API if ist_systemnutzer_token(token) else IG_API


def _get(pfad, token, **params):
    resp = SITZUNG.get(f"{_api(token)}/{pfad}", params={**params, "access_token": token}, timeout=30)
    if not resp.ok:
        raise _fehler(resp)
    return resp.json()


def _konto_id_finden(token):
    """Liest die Instagram-Konto-ID aus den Freigaben des Systemnutzer-Tokens."""
    ids = []
    try:
        daten = _get("debug_token", token, input_token=token).get("data", {})
        for freigabe in daten.get("granular_scopes", []):
            if freigabe.get("scope", "").startswith("instagram"):
                ids += [str(i) for i in freigabe.get("target_ids", []) if str(i) not in ids]
        if not ids:
            print(t("Hinweis: debug_token ohne Instagram-Konto (Freigaben: ",
                    "Note: debug_token without Instagram account (scopes: ")
                  + f"{[f.get('scope') for f in daten.get('granular_scopes', [])]})")
    except KitFehler as exc:
        print(t(f"Hinweis: debug_token nicht möglich ({exc})", f"Note: debug_token not possible ({exc})"))
    if not ids:
        try:
            for seite in _get("me/accounts", token, fields="instagram_business_account").get("data", []):
                iba = (seite.get("instagram_business_account") or {}).get("id")
                if iba and str(iba) not in ids:
                    ids.append(str(iba))
        except KitFehler as exc:
            print(t(f"Hinweis: me/accounts nicht möglich ({exc})", f"Note: me/accounts not possible ({exc})"))
    if len(ids) == 1:
        return ids[0]
    if not ids:
        raise KitFehler(t(
            "Die Instagram-Konto-ID ließ sich nicht automatisch ermitteln. Trage sie in einstellungen.yml bei "
            "instagram_konto_id ein: die lange Zahl (beginnt meist mit 1784) unter deinem Kontonamen im "
            "Meta-Dashboard bei 'Zugriffstokens generieren'.",
            "The Instagram account ID could not be found automatically. Enter it in einstellungen.yml at "
            "instagram_account_id: the long number (usually starting with 1784) below your account name in the "
            "Meta dashboard under 'Generate access tokens'."))
    raise KitFehler(t(
        f"Der Token hat Zugriff auf mehrere Instagram-Konten ({', '.join(ids)}). Trage in einstellungen.yml bei "
        "instagram_konto_id die richtige ID ein.",
        f"The token has access to several Instagram accounts ({', '.join(ids)}). Enter the right ID in "
        "einstellungen.yml at instagram_account_id."))


def konto(token, konto_id=None):
    """Gibt (konto_id, username) des Tokens zurück."""
    if ist_systemnutzer_token(token):
        uid = str(konto_id or _konto_id_finden(token))
        return uid, _get(uid, token, fields="username").get("username", "")
    daten = _get("me", token, fields="user_id,username")
    return str(daten.get("user_id") or daten.get("id")), daten.get("username", "")


def konto_pruefen(token, erwartet, konto_id=None):
    uid, name = konto(token, konto_id)
    if name.lower() != erwartet.lower():
        raise KitFehler(t(
            f"Der Token gehört zu @{name}, in einstellungen.yml steht aber @{erwartet}. "
            "Es wurde NICHT gepostet. Bitte instagram_name oder den Token korrigieren.",
            f"The token belongs to @{name}, but einstellungen.yml says @{erwartet}. "
            "NOTHING was posted. Please fix instagram_name or the token."))
    return uid


def oeffentliche_url(datei, branch="media"):
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        raise KitFehler(t("GITHUB_REPOSITORY fehlt (läuft das außerhalb von GitHub Actions?).",
                          "GITHUB_REPOSITORY is missing (is this running outside GitHub Actions?)."))
    return f"https://raw.githubusercontent.com/{repo}/{branch}/{os.path.basename(datei)}"


def _container(uid, token, post, url):
    daten = {"access_token": token}
    if post["typ"] == "reel":
        daten.update(media_type="REELS", video_url=url, caption=post["caption"])
    elif post["typ"] == "story" and str(post.get("datei", "")).lower().endswith(".mp4"):
        daten.update(media_type="STORIES", video_url=url)
    elif post["typ"] == "story":
        daten.update(media_type="STORIES", image_url=url)
    else:
        daten.update(image_url=url, caption=post["caption"])
    resp = SITZUNG.post(f"{_api(token)}/{uid}/media", data=daten, timeout=60)
    if not resp.ok:
        raise _fehler(resp)
    return resp.json()["id"]


def _warten(container_id, token, schlafen=time.sleep):
    for _ in range(WARTEN_VERSUCHE):
        status = _get(container_id, token, fields="status_code,status").get("status_code")
        if status == "FINISHED":
            return
        if status == "ERROR":
            raise KitFehler(t("Instagram konnte die Datei nicht verarbeiten (status ERROR).",
                              "Instagram could not process the file (status ERROR)."))
        schlafen(WARTEN_SEKUNDEN)
    raise KitFehler(t("Instagram hat die Datei nicht rechtzeitig verarbeitet. Beim nächsten Lauf wird es erneut versucht.",
                      "Instagram did not process the file in time. The next run tries again."))


def veroeffentlichen(token, uid, post, schlafen=time.sleep):
    url = oeffentliche_url(post["datei"])
    for runde in (1, 2):
        cid = _container(uid, token, post, url)
        _warten(cid, token, schlafen)
        resp = SITZUNG.post(f"{_api(token)}/{uid}/media_publish", data={"creation_id": cid, "access_token": token},
                            timeout=60)
        if resp.ok:
            return resp.json().get("id")
        if runde == 2 or "2207006" not in resp.text:  # 2207006 = Container verschwunden, neu anlegen hilft
            raise _fehler(resp)
        schlafen(20)
    return None


# ---------------------------------------------------------------- Token-Erneuerung

def token_erneuern(token):
    """Verlängert einen Instagram-Token (IGAA…) um 60 Tage. Gibt (neuer_token, tage) zurück.
    Systemnutzer-Tokens laufen nie ab: dann (token, None)."""
    if ist_systemnutzer_token(token):
        return token, None
    resp = SITZUNG.get(REFRESH_URL, params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=30)
    if not resp.ok:
        raise _fehler(resp)
    daten = resp.json()
    return daten["access_token"], int(daten.get("expires_in", 0)) // 86400


def secret_speichern(name, wert, ausfuehren=subprocess.run):
    """Speichert das GitHub-Secret mit der GitHub-CLI (Wert über stdin, nie im Log)."""
    if not os.environ.get("GH_TOKEN"):
        raise KitFehler(t(
            "Das Secret SECRETS_WRITE_TOKEN fehlt, deshalb kann der verlängerte Token nicht gespeichert "
            "werden. Anleitung Schritt 6.",
            "The secret SECRETS_WRITE_TOKEN is missing, so the renewed token cannot be saved. See the guide, "
            "section 06."))
    befehl = ["gh", "secret", "set", name, "--repo", os.environ.get("GITHUB_REPOSITORY", "")]
    ergebnis = ausfuehren(befehl, input=wert, text=True, capture_output=True)
    if ergebnis.returncode != 0:
        raise KitFehler(t(
            "Der neue Token konnte nicht gespeichert werden. Hat SECRETS_WRITE_TOKEN die Berechtigung "
            "'Secrets: Read and write' für genau dieses Repository?",
            "The new token could not be saved. Does SECRETS_WRITE_TOKEN have the permission "
            "'Secrets: Read and write' for exactly this repository?"))
