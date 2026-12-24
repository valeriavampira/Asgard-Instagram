"""Freigabe per Telegram: das Reel kommt 2,5 Stunden vor dem Post aufs Handy, mit drei Knöpfen.

    ✅ Posten          -> wird zur geplanten Zeit veröffentlicht (mit Story, wenn eingestellt)
    🔄 Neues Reel      -> eine andere Geschichte wird erstellt und neu geschickt
    ⏭ Überspringen    -> dieser Termin fällt aus, die Geschichte kommt später dran

Ohne Antwort bis zur Postzeit wird NICHT gepostet.

Einrichtung: Secrets TELEGRAM_BOT_TOKEN (vom @BotFather) und TELEGRAM_CHAT_ID (eigene Chat-ID).
Ohne diese Secrets postet das Kit wie bisher automatisch.

Ablauf über die stündlichen Läufe (Minute 17): Ein Lauf ab 2,5 Stunden vor der Postzeit erstellt das Reel,
legt es in den Branch "media" und schickt es per Telegram. Solange eine Antwort offen ist, wartet jeder
Lauf bis zu ca. 35 Minuten auf einen Klick. Ist das Reel freigegeben und die Postzeit nah, wartet der Lauf
bis zur Postzeit und veröffentlicht dann. Der Zustand steht in data/verlauf.json unter "freigabe".
"""
import os
import time
from datetime import datetime, timedelta

import requests

from .sprache import t

VORLAUF = timedelta(hours=2, minutes=30)
WARTEN_BIS = 38 * 60  # so lange darf ein Lauf insgesamt dauern (Workflow-Grenze 45 Minuten)
START = time.time()
POSTEN, NEU, SKIP = "ok", "neu", "skip"


def eingerichtet():
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() and os.environ.get("TELEGRAM_CHAT_ID", "").strip())


class Telegram:
    def __init__(self, http=requests):
        self.token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
        self.chat = os.environ["TELEGRAM_CHAT_ID"].strip()
        self.http = http

    def _rufen(self, methode, dateien=None, frist=60, **daten):
        for versuch in range(4):  # Telegram trennt gelegentlich die Verbindung: kurz warten, neu versuchen
            try:
                for f in (dateien or {}).values():
                    f.seek(0)
                resp = self.http.post(f"https://api.telegram.org/bot{self.token}/{methode}", data=daten,
                                      files=dateien, timeout=frist)
                break
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
                if versuch == 3:
                    raise
                time.sleep(5 * (versuch + 1))
        ergebnis = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if not ergebnis.get("ok"):
            raise RuntimeError(f"Telegram {methode}: HTTP {resp.status_code} {str(ergebnis)[:200]}")
        return ergebnis["result"]

    def text(self, nachricht):
        return self._rufen("sendMessage", chat_id=self.chat, text=nachricht[:4000])

    def video(self, pfad, beschriftung, schluessel):
        import json

        knoepfe = {"inline_keyboard": [
            [{"text": t("✅ Posten", "✅ Post"), "callback_data": f"{POSTEN}:{schluessel}"}],
            [{"text": t("🔄 Neues Reel", "🔄 New Reel"), "callback_data": f"{NEU}:{schluessel}"},
             {"text": t("⏭ Überspringen", "⏭ Skip"), "callback_data": f"{SKIP}:{schluessel}"}]]}
        with open(pfad, "rb") as f:
            return self._rufen("sendVideo", dateien={"video": f}, frist=300, chat_id=self.chat,
                               caption=beschriftung[:1024], supports_streaming="true",
                               reply_markup=json.dumps(knoepfe))

    def knoepfe_weg(self, nachricht_id):
        try:
            self._rufen("editMessageReplyMarkup", chat_id=self.chat, message_id=nachricht_id,
                        reply_markup='{"inline_keyboard": []}')
        except RuntimeError:
            pass

    def klicks(self, offset, warten=50):
        """Neue Knopfdrücke aus dem eigenen Chat: Liste (update_id, daten, callback_id)."""
        updates = self._rufen("getUpdates", frist=warten + 20, offset=offset, timeout=warten,
                              allowed_updates='["callback_query"]')
        aus = []
        for u in updates:
            cq = u.get("callback_query") or {}
            chat = str(((cq.get("message") or {}).get("chat") or {}).get("id", ""))
            aus.append((u["update_id"], cq.get("data", "") if chat == self.chat else "", cq.get("id")))
        return aus

    def antworten(self, callback_id, text):
        try:
            self._rufen("answerCallbackQuery", callback_query_id=callback_id, text=text)
        except RuntimeError:
            pass


def postzeit(cfg, jetzt):
    """Heutige Reel-Zeit als datetime, oder None wenn heute kein Reel-Tag ist."""
    plan = cfg["plan"]["reel"]
    # Ein fertiges Reel für ein bestimmtes Datum (content/fertig/JJJJ-MM-TT/) macht den Tag zum Reel-Tag,
    # z.B. ein Fest-Reel an einem Freitag. Gepostet wird zur üblichen Uhrzeit, ebenfalls nur nach Freigabe.
    from .einstellungen import INHALTE

    extra = os.path.isfile(os.path.join(INHALTE, "fertig", jetzt.date().isoformat(), "posts.json"))
    if not plan["aktiv"] or (jetzt.weekday() not in plan["tage"] and not extra):
        return None
    h, m = plan["uhrzeit"]
    return jetzt.replace(hour=h, minute=m, second=0, microsecond=0)


def beschriftung(post, zeit):
    text = (post.get("caption") or post.get("text") or "").strip()
    kopf = t(f"Reel für heute {zeit:%H:%M}. Posten?", f"Reel for today {zeit:%H:%M}. Post it?")
    return f"{kopf}\n\n{text}"
