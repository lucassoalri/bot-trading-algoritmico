# bot_gmail_15min_undervalued.py
# Bot Técnico + Fundamental + Catalizadores + Sentimiento + Persistencia
#
# pip install pandas numpy yfinance pandas-ta python-dotenv rich requests
#
# .env:
# GMAIL_USER=tuemail@gmail.com
# GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
# TO_EMAIL=tuemail@gmail.com

import os, time, json, smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timezone
import pandas as pd
import yfinance as yf
import pandas_ta as ta
import requests
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

load_dotenv()
console = Console()

GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
TO_EMAIL = os.getenv("TO_EMAIL", GMAIL_USER)

SYMBOLS = {
    "ADBE": "ADBE", "MSFT": "MSFT", "CRM": "CRM",
    "META": "META", "GOOGL": "GOOGL", "VZ": "VZ", "T": "T",
    "BAC": "BAC", "JPM": "JPM", "BRK-B": "BRK-B",
    "UNH": "UNH", "JNJ": "JNJ", "ABBV": "ABBV",
    "LMT": "LMT", "RTX": "RTX",
    "AMD": "AMD", "AVGO": "AVGO",
    "YPFD": "YPFD.BA", "XOM": "XOM",
    "AAPL": "AAPL", "AMZN": "AMZN", "NVDA": "NVDA",
    "MELI": "MELI", "GGAL": "GGAL.BA",
}

TIMEFRAMES = {"short": "15m", "mid": "1h", "long": "1d"}
MIN_SCORE_ALERT = 7.0
MIN_SCORE_RECOMENDACION = 8.0
LOOP_MINUTES = 30
STALE_SCANS_THRESHOLD = 3
STALE_SCORE_LIMIT = 2.0
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot_state.json")

def load_state():
    default = {"stale_counter": {n: 0 for n in SYMBOLS}, "previous_state": {}, "fundamental_cache": {}, "catalyst_cache": {}, "last_scan": None}
    if not os.path.exists(STATE_FILE):
        return default
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for n in SYMBOLS:
            data.setdefault("stale_counter", {})[n] = data.get("stale_counter", {}).get(n, 0)
        data.setdefault("catalyst_cache", {})
        return data
    except Exception:
        return default

def save_state(stale_counter, previous_state, fundamental_cache, catalyst_cache):
    try:
        data = {
            "stale_counter": stale_counter,
            "previous_state": previous_state,
            "fundamental_cache": fundamental_cache,
            "catalyst_cache": catalyst_cache,
            "last_scan": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        console.print(f"[yellow]No se pudo guardar estado: {e}[/yellow]")

_state = load_state()
stale_counter = _state["stale_counter"]
previous_state = _state["previous_state"]
fundamental_cache = _state.get("fundamental_cache", {})
catalyst_cache = _state.get("catalyst_cache", {})

# ====================== SENTIMIENTO ======================
def get_vix():
    try:
        hist = yf.Ticker("^VIX").history(period="5d")
        if hist.empty: return None, "N/A"
        v = float(hist["Close"].iloc[-1])
        if v >= 30: r = "EXTREME FEAR"
        elif v >= 25: r = "FEAR"
        elif v >= 18: r = "NEUTRAL"
        elif v >= 14: r = "GREED"
        else: r = "EXTREME GREED"
        return round(v, 2), r
    except Exception:
        return None, "N/A"

def get_fear_greed():
    for url in ["https://feargreedchart.com/api/?action=all", "https://api.alternative.me/fng/?limit=1"]:
        try:
            r = requests.get(url, timeout=8)
            if r.status_code != 200: continue
            data = r.json()
            if "score" in data and isinstance(data["score"], dict):
                s = data["score"].get("score")
                if s is not None:
                    s = float(s)
                    if s <= 25: lab = "Extreme Fear"
                    elif s <= 45: lab = "Fear"
                    elif s <= 55: lab = "Neutral"
                    elif s <= 75: lab = "Greed"
                    else: lab = "Extreme Greed"
                    return round(s, 1), lab
            if "data" in data and data["data"]:
                item = data["data"][0]
                return round(float(item.get("value", 50)), 1), item.get("value_classification", "Neutral")
        except Exception:
            continue
    return None, "N/A"

def sentiment_bias(vix_regime, fg_label):
    bias, comment = 0, []
    if vix_regime in ["EXTREME FEAR", "FEAR"]:
        bias += 1; comment.append(f"VIX en {vix_regime} → sesgo alcista")
    elif vix_regime in ["EXTREME GREED", "GREED"]:
        bias -= 1; comment.append(f"VIX en {vix_regime} → más cautela")
    if fg_label in ["Extreme Fear", "Fear"]:
        bias += 1; comment.append(f"Fear&Greed {fg_label} → oportunidad")
    elif fg_label in ["Extreme Greed", "Greed"]:
        bias -= 1; comment.append(f"Fear&Greed {fg_label} → evitar FOMO")
    overall = "FAVORABLE (miedo)" if bias >= 1 else ("DESFAVORABLE (codicia)" if bias <= -1 else "NEUTRAL")
    return {"bias": bias, "overall": overall, "comments": comment}


# ====================== IMPACTO DE EVENTOS MACRO ======================
# Calendario de alto impacto (USD) + riesgo macro
# Fuentes: fechas FOMC 2026 públicas + lógica recurrente NFP/CPI

FOMC_2026 = [
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17",
    "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-16",
]

def _next_weekday(d, weekday):
    """Próxima fecha con weekday (0=lun ... 4=vie)."""
    from datetime import timedelta
    days = (weekday - d.weekday()) % 7
    if days == 0:
        days = 7
    return d + timedelta(days=days)

def get_macro_events(days_ahead=21):
    """
    Devuelve eventos macro de alto impacto en los próximos days_ahead días
    y un score de riesgo macro 0-10.
    """
    from datetime import date, timedelta
    today = date.today()
    events = []

    # 1) FOMC
    for ds in FOMC_2026:
        try:
            d = date.fromisoformat(ds)
            delta = (d - today).days
            if 0 <= delta <= days_ahead:
                events.append({
                    "name": "FOMC Rate Decision",
                    "date": ds,
                    "days": delta,
                    "impact": "ALTO",
                    "effect": "Volatilidad fuerte en tasas, bancos, growth stocks"
                })
        except Exception:
            pass

    # 2) NFP = primer viernes de cada mes (aprox.)
    for m in range(0, 3):
        y = today.year
        mo = today.month + m
        if mo > 12:
            mo -= 12
            y += 1
        first = date(y, mo, 1)
        # primer viernes
        offset = (4 - first.weekday()) % 7
        nfp = first + timedelta(days=offset)
        delta = (nfp - today).days
        if 0 <= delta <= days_ahead:
            events.append({
                "name": "NFP (Non-Farm Payrolls)",
                "date": nfp.isoformat(),
                "days": delta,
                "impact": "ALTO",
                "effect": "Movimiento fuerte en USD, índices y employment-sensitive"
            })

    # 3) CPI típico ~ día 10-15 del mes (usamos día 13 como proxy)
    for m in range(0, 3):
        y = today.year
        mo = today.month + m
        if mo > 12:
            mo -= 12
            y += 1
        try:
            cpi = date(y, mo, 13)
            delta = (cpi - today).days
            if 0 <= delta <= days_ahead:
                events.append({
                    "name": "US CPI (inflación)",
                    "date": cpi.isoformat(),
                    "days": delta,
                    "impact": "ALTO",
                    "effect": "Impacto en tasas, growth vs value, tech"
                })
        except Exception:
            pass

    # Ordenar por cercanía
    events = sorted(events, key=lambda x: x["days"])

    # Score de riesgo macro
    risk = 0
    comments = []
    for ev in events:
        if ev["days"] <= 1:
            risk += 4
            comments.append(f"{ev['name']} HOY/mañana → riesgo muy alto")
        elif ev["days"] <= 3:
            risk += 3
            comments.append(f"{ev['name']} en {ev['days']} días → riesgo alto")
        elif ev["days"] <= 7:
            risk += 2
            comments.append(f"{ev['name']} en {ev['days']} días → precaución")
        elif ev["days"] <= 14:
            risk += 1
            comments.append(f"{ev['name']} en {ev['days']} días")

    risk = min(10, risk)
    if risk >= 7:
        label = "RIESGO MACRO ALTO"
    elif risk >= 4:
        label = "RIESGO MACRO MEDIO"
    elif risk >= 1:
        label = "RIESGO MACRO BAJO"
    else:
        label = "SIN EVENTOS CERCANOS"

    return {
        "events": events[:6],
        "risk": risk,
        "label": label,
        "comments": comments[:4]
    }


# ====================== FUNDAMENTAL ======================
def score_fundamental(ticker):
    global fundamental_cache
    if ticker in fundamental_cache and fundamental_cache[ticker].get("score", 0) > 0:
        return fundamental_cache[ticker]
    try:
        info = yf.Ticker(ticker).info
        if not info or len(info) < 5:
            res = {"score": 0, "label": "N/D", "reasons": ["Sin datos"]}
            fundamental_cache[ticker] = res
            return res
        score, reasons = 0, []
        pe = info.get("trailingPE")
        if pe and pe > 0:
            if 8 <= pe <= 18: score += 2.5; reasons.append(f"P/E atractivo ({pe:.1f})")
            elif 18 < pe <= 28: score += 1.5; reasons.append(f"P/E ok ({pe:.1f})")
            elif pe < 8: score += 1.0; reasons.append(f"P/E bajo ({pe:.1f})")
            else: reasons.append(f"P/E alto ({pe:.1f})")
        fpe = info.get("forwardPE")
        if fpe and fpe > 0 and pe and fpe < pe and fpe < 25:
            score += 1.5; reasons.append(f"Fwd P/E mejor ({fpe:.1f})")
        margin = info.get("profitMargins")
        if margin is not None:
            m = margin * 100
            if m >= 20: score += 2.0; reasons.append(f"Margen alto ({m:.1f}%)")
            elif m >= 10: score += 1.5; reasons.append(f"Margen bueno ({m:.1f}%)")
            elif m >= 5: score += 0.8
            else: reasons.append(f"Margen bajo ({m:.1f}%)")
        rev = info.get("revenueGrowth")
        if rev is not None:
            rg = rev * 100
            if rg >= 15: score += 2.0; reasons.append(f"Crecimiento fuerte ({rg:.1f}%)")
            elif rg >= 5: score += 1.2; reasons.append(f"Crecimiento + ({rg:.1f}%)")
            elif rg > 0: score += 0.5
            else: reasons.append(f"Revenue baja ({rg:.1f}%)")
        roe = info.get("returnOnEquity")
        if roe is not None:
            r = roe * 100
            if r >= 20: score += 1.5; reasons.append(f"ROE excelente ({r:.1f}%)")
            elif r >= 12: score += 1.0; reasons.append(f"ROE sólido ({r:.1f}%)")
            elif r >= 5: score += 0.5
        de = info.get("debtToEquity")
        if de is not None:
            if de < 50: score += 0.5; reasons.append(f"Deuda baja")
            elif de > 150: score -= 0.5; reasons.append(f"Deuda alta")
        score = max(0, min(10, round(score, 1)))
        label = "FUERTE" if score >= 7.5 else ("ACEPTABLE" if score >= 5.5 else ("DÉBIL" if score >= 3.5 else "POBRE"))
        res = {"score": score, "label": label, "reasons": reasons[:5]}
        fundamental_cache[ticker] = res
        return res
    except Exception as e:
        res = {"score": 0, "label": "N/D", "reasons": [str(e)[:40]]}
        fundamental_cache[ticker] = res
        return res

# ====================== CATALIZADORES ======================
def score_catalysts(ticker):
    """
    Rating de catalizadores 0-10:
    - Upside vs precio objetivo de analistas
    - Recomendación media de analistas
    - Cercanía a earnings
    - Número de analistas cubriendo
    """
    global catalyst_cache
    if ticker in catalyst_cache and catalyst_cache[ticker].get("score", -1) >= 0:
        return catalyst_cache[ticker]
    try:
        t = yf.Ticker(ticker)
        info = t.info or {}
        score, reasons = 0.0, []

        # 1) Upside del precio objetivo (0-4 pts)
        price = info.get("currentPrice") or info.get("regularMarketPrice")
        target = info.get("targetMeanPrice")
        if price and target and price > 0:
            upside = (target - price) / price * 100
            if upside >= 25:
                score += 4.0; reasons.append(f"Upside alto +{upside:.0f}%")
            elif upside >= 15:
                score += 3.0; reasons.append(f"Upside bueno +{upside:.0f}%")
            elif upside >= 8:
                score += 2.0; reasons.append(f"Upside moderado +{upside:.0f}%")
            elif upside >= 0:
                score += 1.0; reasons.append(f"Upside leve +{upside:.0f}%")
            else:
                reasons.append(f"Downside {upside:.0f}%")
        else:
            reasons.append("Sin precio objetivo")

        # 2) Recomendación de analistas (0-3 pts)
        # recommendationMean: 1=Strong Buy ... 5=Sell
        rec = info.get("recommendationMean")
        rec_key = info.get("recommendationKey", "")
        if rec is not None:
            if rec <= 1.5:
                score += 3.0; reasons.append(f"Analistas: Strong Buy ({rec:.1f})")
            elif rec <= 2.2:
                score += 2.2; reasons.append(f"Analistas: Buy ({rec:.1f})")
            elif rec <= 2.8:
                score += 1.2; reasons.append(f"Analistas: Hold ({rec:.1f})")
            else:
                reasons.append(f"Analistas: {rec_key or 'Sell/Under'} ({rec:.1f})")
        elif rec_key:
            reasons.append(f"Analistas: {rec_key}")

        # 3) Cercanía a earnings (0-2 pts) — catalizador de volatilidad/evento
        try:
            cal = t.calendar
            earn_date = None
            if isinstance(cal, dict):
                earn_date = cal.get("Earnings Date") or cal.get("earningsDate")
            elif hasattr(cal, "get") or isinstance(cal, pd.DataFrame):
                # a veces viene DataFrame
                try:
                    if "Earnings Date" in getattr(cal, "index", []):
                        earn_date = cal.loc["Earnings Date"]
                except Exception:
                    pass
            # earningsTimestamp from info
            if not earn_date:
                ts = info.get("earningsTimestamp") or info.get("earningsTimestampStart")
                if ts:
                    earn_date = datetime.fromtimestamp(ts, tz=timezone.utc)
            if earn_date is not None:
                if isinstance(earn_date, (list, tuple)):
                    earn_date = earn_date[0]
                if isinstance(earn_date, pd.Timestamp):
                    earn_date = earn_date.to_pydatetime()
                if isinstance(earn_date, datetime):
                    if earn_date.tzinfo is None:
                        earn_date = earn_date.replace(tzinfo=timezone.utc)
                    days = (earn_date - datetime.now(timezone.utc)).days
                    if 0 <= days <= 7:
                        score += 2.0; reasons.append(f"Earnings en {days} días")
                    elif 8 <= days <= 21:
                        score += 1.2; reasons.append(f"Earnings en {days} días")
                    elif 22 <= days <= 45:
                        score += 0.5; reasons.append(f"Earnings en {days} días")
        except Exception:
            pass

        # 4) Cobertura de analistas (0-1 pt)
        n_an = info.get("numberOfAnalystOpinions")
        if n_an:
            if n_an >= 20:
                score += 1.0; reasons.append(f"Alta cobertura ({n_an} analistas)")
            elif n_an >= 10:
                score += 0.6; reasons.append(f"Buena cobertura ({n_an})")
            elif n_an >= 5:
                score += 0.3

        score = max(0, min(10, round(score, 1)))
        if score >= 7.5: label = "ALTO"
        elif score >= 5.5: label = "MEDIO"
        elif score >= 3.0: label = "BAJO"
        else: label = "MUY BAJO"

        res = {"score": score, "label": label, "reasons": reasons[:5]}
        catalyst_cache[ticker] = res
        return res
    except Exception as e:
        res = {"score": 0, "label": "N/D", "reasons": [str(e)[:40]]}
        catalyst_cache[ticker] = res
        return res

# ====================== REDACCIÓN IA ======================
def redactar_alerta_ia(item, vix_val, vix_regime, fg_val, fg_label, sentiment):
    name, gscore, global_rec, level = item["name"], item["gscore"], item["global_rec"], item["level"]
    short_rec, mid_rec, long_rec = item["short"], item["mid"], item["long"]
    results, fund = item["results"], item.get("fund", {})
    cat = item.get("cat", {})

    intro = {
        "FUERTE": f"Acabo de detectar una señal de alta convicción en {name}.",
        "ESTANCADA": f"{name} lleva demasiado tiempo sin setup claro.",
        "RECUPERO": f"{name} está saliendo del estancamiento.",
        "CAMBIO": f"Hubo un cambio relevante en {name}."
    }.get(level, f"Nueva alerta en {name}.")

    lectura = f"Score técnico: {gscore}/10. Fundamental: {fund.get('score', 0)}/10 ({fund.get('label', 'N/D')}). Catalizadores: {cat.get('score', 0)}/10 ({cat.get('label', 'N/D')})."
    if cat.get("reasons"):
        lectura += " Catalizadores: " + "; ".join(cat["reasons"][:3]) + "."

    tf_text = f"Corto: {short_rec}. Medio: {mid_rec}. Largo: {long_rec}."
    sent_text = f"Mercado: VIX {vix_val} ({vix_regime}), F&G {fg_val} ({fg_label}). Sesgo: {sentiment['overall']}."
    macro = item.get("macro", {})
    if macro:
        sent_text += f" Riesgo macro: {macro.get('risk', 0)}/10 ({macro.get('label', 'N/A')})."
        for ev in macro.get("events", [])[:2]:
            sent_text += f" Próximo: {ev['name']} en {ev['days']}d."
    conclusion = f"Recomendación: {global_rec}."

    detalle = "Detalle técnico:\n"
    for sec, res in results.items():
        detalle += f"• {sec.upper()}: {res['score']}/10 — {res.get('signal', 'NONE')}\n"
        for r in res.get("reasons", [])[:2]:
            detalle += f"  - {r}\n"
        if res.get("sl"):
            detalle += f"  - SL: {res['sl']}\n"

    return f"""{intro}

{lectura}

{tf_text}

{sent_text}

{conclusion}

{detalle}
----------------------------------------
Operá en IOL según tu criterio. NO es consejo financiero.
Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}
"""

def send_gmail(subject, body):
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        console.print("[yellow]Gmail no configurado[/yellow]"); return False
    try:
        msg = MIMEMultipart()
        msg["From"], msg["To"], msg["Subject"] = GMAIL_USER, TO_EMAIL, subject
        msg.attach(MIMEText(body, "plain"))
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
            s.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            s.send_message(msg)
        return True
    except Exception as e:
        console.print(f"[red]Error email: {e}[/red]"); return False

def should_alert(name, gscore, global_rec, is_stale):
    prev = previous_state.get(name, {})
    prev_score, prev_rec, prev_stale = prev.get("gscore", -1), prev.get("rec", ""), prev.get("stale", False)
    if gscore >= MIN_SCORE_RECOMENDACION and (prev_score < MIN_SCORE_RECOMENDACION or "FUERTE" not in str(prev_rec)):
        return True, "FUERTE"
    if gscore >= MIN_SCORE_ALERT and prev_score < MIN_SCORE_ALERT:
        return True, "ALERTA"
    if is_stale and not prev_stale: return True, "ESTANCADA"
    if not is_stale and prev_stale and gscore >= 5: return True, "RECUPERO"
    if prev_score >= 0 and abs(gscore - prev_score) >= 3: return True, "CAMBIO"
    return False, ""

# ====================== TÉCNICO ======================
def add_indicators(df, timeframe):
    df = df.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df["EMA_50"] = ta.ema(df["Close"], length=50)
    df["RSI"] = ta.rsi(df["Close"], length=14)
    macd = ta.macd(df["Close"])
    if macd is not None: df = pd.concat([df, macd], axis=1)
    stoch = ta.stoch(df["High"], df["Low"], df["Close"], k=14, d=3, smooth_k=3)
    if stoch is not None: df = pd.concat([df, stoch], axis=1)
    df["ATR"] = ta.atr(df["High"], df["Low"], df["Close"], length=14)
    adx = ta.adx(df["High"], df["Low"], df["Close"], length=14)
    if adx is not None: df = pd.concat([df, adx], axis=1)
    df["OBV"] = ta.obv(df["Close"], df["Volume"])
    try: df["VWAP"] = ta.vwap(df["High"], df["Low"], df["Close"], df["Volume"])
    except Exception: df["VWAP"] = df["Close"].rolling(20).mean()
    df["SMA_200"] = ta.sma(df["Close"], length=200) if timeframe in ["mid", "long"] else df["EMA_50"]
    return df

def safe_last(df, n=1):
    return None if df is None or len(df) < n else df.iloc[-n]

def score_short(df):
    last, prev = safe_last(df, 1), safe_last(df, 2)
    if last is None or prev is None: return {"score": 0, "reasons": ["Datos insuficientes"], "signal": "NONE"}
    score, reasons = 0, []
    above = last["Close"] > last.get("VWAP", last["Close"])
    if above: score += 3; reasons.append("Precio > VWAP")
    else: reasons.append("Precio debajo VWAP")
    k, d, pk = last.get("STOCHk_14_3_3", 50), last.get("STOCHd_14_3_3", 50), prev.get("STOCHk_14_3_3", 50)
    if pd.notna(k) and pd.notna(d) and pd.notna(pk):
        if pk < 20 and k > d and k < 30: score += 4; reasons.append(f"Stoch cruce OV (K={k:.1f})")
        elif k < 25: score += 1; reasons.append(f"Stoch bajo (K={k:.1f})")
    atr = last.get("ATR", 0)
    sl = round(last["Close"] - 1.5 * atr, 4) if pd.notna(atr) and atr > 0 else None
    return {"score": min(score, 10), "reasons": reasons, "entry": round(last["Close"], 4), "sl": sl,
            "signal": "LONG" if score >= 6 and above else "NONE"}

def score_mid(df):
    last, prev = safe_last(df, 1), safe_last(df, 2)
    if last is None or prev is None: return {"score": 0, "reasons": ["Datos insuficientes"], "signal": "NONE"}
    score, reasons = 0, []
    if pd.notna(last.get("EMA_50")) and last["Close"] > last["EMA_50"]: score += 2; reasons.append("Cierre > EMA50")
    adx = last.get("ADX_14", 0)
    if not (pd.notna(adx) and adx > 25):
        reasons.append("ADX ≤ 25 (lateral)" if pd.notna(adx) else "ADX N/D")
        return {"score": 0, "reasons": reasons, "signal": "NONE"}
    score += 3; reasons.append(f"ADX={adx:.1f}")
    macd, sig = last.get("MACD_12_26_9", 0), last.get("MACDs_12_26_9", 0)
    pm, ps = prev.get("MACD_12_26_9", 0), prev.get("MACDs_12_26_9", 0)
    if all(pd.notna(x) for x in [macd, sig, pm, ps]):
        if pm < ps and macd > sig and macd < 0: score += 4; reasons.append("MACD cruce <0")
        elif macd > sig: score += 1; reasons.append("MACD > señal")
    return {"score": min(score, 10), "reasons": reasons, "signal": "LONG" if score >= 7 else "NONE",
            "exit": "Cerrar cuando MACD cruza a la baja"}

def score_long(df):
    last = safe_last(df, 1)
    if last is None: return {"score": 0, "reasons": ["Datos insuficientes"], "signal": "NONE"}
    score, reasons = 0, []
    sma = last.get("SMA_200", 0)
    if pd.notna(sma) and last["Close"] > sma: score += 3; reasons.append("Precio > SMA200")
    else: reasons.append("Debajo SMA200" if pd.notna(sma) else "SMA200 N/D")
    rsi = last.get("RSI", 50)
    if pd.notna(rsi):
        if rsi < 35: score += 3; reasons.append(f"RSI={rsi:.1f} descuento")
        elif rsi < 45: score += 1; reasons.append(f"RSI={rsi:.1f}")
    if len(df) >= 6:
        try:
            if df["Low"].iloc[-1] < df["Low"].iloc[-6] and df["OBV"].iloc[-1] > df["OBV"].iloc[-6]:
                score += 4; reasons.append("Divergencia OBV")
        except Exception: pass
    return {"score": min(score, 10), "reasons": reasons, "signal": "LONG/DCA" if score >= 6 else "NONE"}

def analyze(name, ticker):
    results, total, valid = {}, 0, 0
    for section, tf in TIMEFRAMES.items():
        try:
            period = "10d" if tf == "15m" else ("60d" if tf == "1h" else "2y")
            df = yf.download(ticker, period=period, interval=tf, progress=False, auto_adjust=True)
            if df is None or df.empty or len(df) < 30:
                results[section] = {"score": 0, "reasons": ["Datos insuficientes"], "signal": "NONE"}; continue
            df = add_indicators(df, section)
            crit = [c for c in ["Close", "EMA_50", "RSI", "ATR"] if c in df.columns]
            df = df.dropna(subset=crit)
            if len(df) < 5:
                results[section] = {"score": 0, "reasons": ["Pocos datos"], "signal": "NONE"}; continue
            res = score_short(df) if section == "short" else (score_mid(df) if section == "mid" else score_long(df))
            results[section] = res; total += res["score"]; valid += 1
        except Exception as e:
            console.print(f"[red]Error {name} {tf}: {e}[/red]")
            results[section] = {"score": 0, "reasons": [str(e)[:40]], "signal": "NONE"}
    return results, round(total / max(valid, 1), 1)

def rec_por_timeframe(section, res):
    score, signal = res.get("score", 0), res.get("signal", "NONE")
    if section in ["short", "mid"]:
        return "COMPRAR" if score >= 7 and "LONG" in signal else ("ESPERAR" if score >= 5 else "EVITAR")
    return "COMPRAR / DCA" if score >= 7 and "LONG" in signal else ("ESPERAR" if score >= 5 else "EVITAR")

def global_recommendation(gscore, results, sentiment, is_stale, fund_score, cat_score, macro_risk=0):
    if is_stale: return "ESTANCADA (mucho tiempo en 0/ESPERAR)"
    longs = sum(1 for r in results.values() if "LONG" in str(r.get("signal", "")))
    base = "EVITAR"
    if gscore >= 8 and longs >= 2: base = "RECOMENDACIÓN FUERTE"
    elif gscore >= 7: base = "COMPRAR con precaución"
    elif gscore >= 5.5: base = "ESPERAR"
    # Boost si fundamental + catalizadores son fuertes aunque técnico sea medio
    if gscore >= 5 and fund_score >= 7 and cat_score >= 6.5:
        if base == "ESPERAR": base = "COMPRAR con precaución (Fund+Cat)"
        elif base == "EVITAR" and gscore >= 4: base = "ESPERAR (Fund+Cat interesantes)"
    if fund_score >= 7 and "COMPRAR" in base: base += " + Fund. sólido"
    if cat_score >= 7 and "COMPRAR" in base: base += " + Cat. alto"
    if sentiment["bias"] >= 1 and "ESPERAR" in base: base += " + sesgo alcista"
    if sentiment["bias"] <= -1 and "COMPRAR" in base: base += " (cautela codicia)"
    # Impacto macro: cerca de FOMC/CPI/NFP → más cautela
    if macro_risk >= 7 and "COMPRAR" in base:
        base += " ⚠ macro alto"
    elif macro_risk >= 4 and "COMPRAR" in base:
        base += " (macro cerca)"
    return base

def run_scan():
    global stale_counter, previous_state, fundamental_cache, catalyst_cache
    console.print(f"\n[bold cyan]Scan {datetime.now().strftime('%Y-%m-%d %H:%M')}[/bold cyan]")

    vix_val, vix_regime = get_vix()
    fg_val, fg_label = get_fear_greed()
    sentiment = sentiment_bias(vix_regime, fg_label)
    macro = get_macro_events(days_ahead=21)

    sent_text = f"VIX: {vix_val or 'N/A'} → {vix_regime}\nFear & Greed: {fg_val or 'N/A'} → {fg_label}\nSesgo: {sentiment['overall']}"
    if sentiment["comments"]:
        sent_text += "\n• " + "\n• ".join(sentiment["comments"])
    console.print(Panel(sent_text, title="[bold]SENTIMIENTO DE MERCADO[/bold]", border_style="magenta"))

    # Panel de impacto macro
    macro_lines = [f"Riesgo macro: {macro['risk']}/10 → {macro['label']}"]
    for ev in macro.get("events", []):
        macro_lines.append(f"• {ev['date']} ({ev['days']}d) | {ev['impact']} | {ev['name']}")
        macro_lines.append(f"  → {ev['effect']}")
    if not macro.get("events"):
        macro_lines.append("• No hay eventos de alto impacto en los próximos 21 días")
    console.print(Panel("\n".join(macro_lines), title="[bold]IMPACTO EVENTOS MACRO[/bold]", border_style="red" if macro["risk"] >= 7 else ("yellow" if macro["risk"] >= 4 else "blue")))

    table = Table(title="Análisis Técnico + Fundamental + Catalizadores")
    table.add_column("Activo", style="cyan", no_wrap=True)
    table.add_column("Técnico", justify="center")
    table.add_column("Fund.", justify="center")
    table.add_column("Cataliz.", justify="center")
    table.add_column("SHORT", justify="center")
    table.add_column("MID", justify="center")
    table.add_column("LONG", justify="center")
    table.add_column("Recomendación", style="bold")

    table_recs = Table(title="★ RECOMENDACIONES FUERTES ★", style="bold green")
    table_recs.add_column("Activo", style="bold cyan")
    table_recs.add_column("Téc", justify="center")
    table_recs.add_column("Fund", justify="center")
    table_recs.add_column("Cat", justify="center")
    table_recs.add_column("S", justify="center")
    table_recs.add_column("M", justify="center")
    table_recs.add_column("L", justify="center")

    strong, alerts, stale_list = [], [], []

    for name, ticker in SYMBOLS.items():
        results, gscore = analyze(name, ticker)
        fund = score_fundamental(ticker)
        cat = score_catalysts(ticker)

        if gscore <= STALE_SCORE_LIMIT:
            stale_counter[name] = stale_counter.get(name, 0) + 1
        else:
            stale_counter[name] = 0
        is_stale = stale_counter[name] >= STALE_SCANS_THRESHOLD

        global_rec = global_recommendation(gscore, results, sentiment, is_stale, fund["score"], cat["score"], macro["risk"])
        short_rec = rec_por_timeframe("short", results.get("short", {"score": 0, "signal": "NONE"}))
        mid_rec = rec_por_timeframe("mid", results.get("mid", {"score": 0, "signal": "NONE"}))
        long_rec = rec_por_timeframe("long", results.get("long", {"score": 0, "signal": "NONE"}))

        def colorize(rec):
            if "COMPRAR" in rec or "FUERTE" in rec: return f"[green]{rec}[/green]"
            if "ESPERAR" in rec: return f"[yellow]{rec}[/yellow]"
            if "ESTANCADA" in rec: return f"[bold yellow]{rec}[/bold yellow]"
            return f"[red]{rec}[/red]"

        def color_num(s):
            if s >= 7.5: return f"[green]{s}/10[/green]"
            if s >= 5.5: return f"[yellow]{s}/10[/yellow]"
            if s > 0: return f"[red]{s}/10[/red]"
            return "N/D"

        table.add_row(name, f"{gscore}/10", color_num(fund["score"]), color_num(cat["score"]),
                      colorize(short_rec), colorize(mid_rec), colorize(long_rec), colorize(global_rec))

        if is_stale: stale_list.append(name)
        if gscore >= MIN_SCORE_RECOMENDACION:
            table_recs.add_row(name, f"{gscore}/10", f"{fund['score']}/10", f"{cat['score']}/10", short_rec, mid_rec, long_rec)
            strong.append(name)

        must, level = should_alert(name, gscore, global_rec, is_stale)
        if must:
            alerts.append({"name": name, "ticker": ticker, "gscore": gscore, "short": short_rec, "mid": mid_rec,
                           "long": long_rec, "results": results, "global_rec": global_rec, "level": level,
                           "fund": fund, "cat": cat, "macro": macro})
        previous_state[name] = {"gscore": gscore, "rec": global_rec, "stale": is_stale}

    save_state(stale_counter, previous_state, fundamental_cache, catalyst_cache)
    console.print(table)

    if strong:
        console.print()
        console.print(Panel.fit("[bold green]★ RECOMENDACIONES FUERTES ★[/bold green]", border_style="green"))
        console.print(table_recs)
        console.print(f"[bold green]→ Fuertes: {', '.join(strong)}[/bold green]")
    else:
        console.print("\n[yellow]No hay recomendaciones fuertes (Score técnico ≥ 8.0)[/yellow]")

    if stale_list:
        console.print(f"[yellow]→ Estancadas: {', '.join(stale_list)}[/yellow]")

    if alerts:
        console.print(f"\n[bold magenta]🔔 {len(alerts)} alerta(s)...[/bold magenta]")
    for item in alerts:
        prefix = {"FUERTE": "★ RECOMENDACIÓN FUERTE ★", "ESTANCADA": "⚠ ESTANCADA",
                  "RECUPERO": "🔄 RECUPERÓ", "CAMBIO": "📈 CAMBIO"}.get(item["level"], "ALERTA")
        body = redactar_alerta_ia(item, vix_val, vix_regime, fg_val, fg_label, sentiment)
        subject = f"[BOT] {prefix} {item['name']} | Téc {item['gscore']} | Fund {item['fund']['score']} | Cat {item['cat']['score']}"
        if send_gmail(subject, body):
            console.print(f"[green]✓ {item['name']} ({item['level']})[/green]")
        else:
            console.print(f"[red]✗ {item['name']}[/red]")
    if not alerts:
        console.print("[yellow]Ninguna alerta nueva[/yellow]")

if __name__ == "__main__":
    console.print("[bold cyan]Bot – Técnico + Fundamental + Catalizadores + Persistencia[/bold cyan]")
    if _state.get("last_scan"):
        console.print(f"[dim]Último scan: {_state['last_scan']}[/dim]")
    console.print(f"Estado: {STATE_FILE}")
    console.print(f"Loop cada {LOOP_MINUTES} min | Ctrl+C para detener\n")
    while True:
        try:
            run_scan()
            console.print(f"\nEsperando {LOOP_MINUTES} minutos...\n")
            time.sleep(LOOP_MINUTES * 60)
        except KeyboardInterrupt:
            save_state(stale_counter, previous_state, fundamental_cache, catalyst_cache)
            console.print("\n[bold]Bot detenido. Estado guardado.[/bold]")
            break
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            time.sleep(60)
