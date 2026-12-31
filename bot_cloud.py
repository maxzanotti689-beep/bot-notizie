import calendar, html, json, os
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import feedparser, httpx

TOKEN = os.environ["TELEGRAM_TOKEN"].strip()
CHAT_ID = int(os.environ["TELEGRAM_CHAT_ID"])
API = f"https://api.telegram.org/bot{TOKEN}"
TZ = ZoneInfo("Europe/Rome")
CITTA_METEO = {"Forlì": (44.22, 12.04), "Cervia": (44.26, 12.35)}
BASE = "https://news.google.com/rss"
LOC = "hl=it&gl=IT&ceid=IT:it"
STATO = "stato.json"


def cerca(testo):
    return f"{BASE}/search?q={quote(testo + ' when:1d')}&{LOC}"


def notizie(url, titolo, quante=6):
    try:
        r = httpx.get(url, timeout=20, follow_redirects=True)
        r.raise_for_status()
    except httpx.HTTPError:
        return f"<b>{html.escape(titolo)}</b>\nFonte non raggiungibile."
    oggi = datetime.now(TZ).date()
    trovate = []
    for e in feedparser.parse(r.content).entries:
        if not e.get("published_parsed"):
            continue
        q = datetime.fromtimestamp(calendar.timegm(e.published_parsed), TZ)
        if q.date() == oggi:
            trovate.append((q, e))
    trovate.sort(key=lambda x: x[0], reverse=True)
    righe = [f'• {q:%H:%M} <a href="{html.escape(e.link)}">{html.escape(e.title)}</a>'
             for q, e in trovate[:quante]]
    return f"<b>{html.escape(titolo)}</b>\n" + ("\n".join(righe) or "Nessuna notizia di oggi.")


def meteo():
    testo = ["<b>Meteo di oggi</b>"]
    for nome, (lat, lon) in CITTA_METEO.items():
        try:
            r = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=20, params={
                "latitude": lat, "longitude": lon, "timezone": "Europe/Rome", "forecast_days": 1,
                "daily": "temperature_2m_min,temperature_2m_max,precipitation_probability_max,wind_speed_10m_max"})
            r.raise_for_status()
            d = r.json()["daily"]
            testo.append(f"{nome}: {d['temperature_2m_min'][0]}° / {d['temperature_2m_max'][0]}°, "
                         f"pioggia {d['precipitation_probability_max'][0]}%, "
                         f"vento max {d['wind_speed_10m_max'][0]} km/h")
        except (httpx.HTTPError, KeyError, ValueError):
            testo.append(f"{nome}: meteo non disponibile")
    return "\n".join(testo)


def invia(testo):
    r = httpx.post(f"{API}/sendMessage", timeout=20, json={
        "chat_id": CHAT_ID, "text": testo, "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True}})
    r.raise_for_status()


def bollettino():
    invia(meteo())
    invia(notizie(f"{BASE}/headlines/section/topic/WORLD?{LOC}", "Internazionali"))
    invia(notizie(cerca('"Emilia-Romagna"'), "Emilia-Romagna"))
    invia(notizie(cerca("Forlì"), "Forlì"))


def main():
    try:
        with open(STATO) as f:
            stato = json.load(f)
    except (FileNotFoundError, ValueError):
        stato = {"offset": 0, "ultimo_invio": ""}

    ora = datetime.now(TZ)
    oggi = ora.strftime("%Y-%m-%d")
    if (ora.hour, ora.minute) >= (7, 30) and stato["ultimo_invio"] != oggi:
        bollettino()
        stato["ultimo_invio"] = oggi

    r = httpx.get(f"{API}/getUpdates", timeout=20, params={"offset": stato["offset"]})
    r.raise_for_status()
    for u in r.json()["result"]:
        stato["offset"] = u["update_id"] + 1
        m = u.get("message") or {}
        if m.get("chat", {}).get("id") != CHAT_ID or not m.get("text"):
            continue
        t = m["text"].strip()
        if t.startswith("/oggi"):
            bollettino()
        elif not t.startswith("/"):
            invia(notizie(cerca(f'"{t[:60]}"'), t[:60], 8))

    with open(STATO, "w") as f:
        json.dump(stato, f)


if __name__ == "__main__":
    main()
