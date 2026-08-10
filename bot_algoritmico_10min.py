# bot_algoritmico_10min.py
# Bot Algorítmico de Trading – Análisis masivo cada 10 min
#
# Características principales:
# - Universo de ~100 acciones líquidas (US + CEDEARs AR)
# - Cada 10 minutos analiza el universo completo
# - Calcula score de FIABILIDAD compuesto (técnico + fundamental + catalizadores)
# - Selecciona las TOP 20 con score ≥ 8.0
# - Detecta acciones POPULARES / TRENDING (most actives + gainers) y las clasifica por rango
# - Alertas inteligentes por email (Gmail)
# - Persistencia de estado + caché de fundamentales/catalizadores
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
from datetime import datetime, timezone, date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import yfinance as yf
import pandas_ta as ta
import requests
import logging
logging.getLogger('yfinance').setLevel(logging.CRITICAL)
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

load_dotenv()
console = Console()

GMAIL_USER = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
TO_EMAIL = os.getenv("TO_EMAIL", GMAIL_USER)

# ====================== UNIVERSO DE ~100 ACCIONES ======================
# Core líquido US + CEDEARs/AR más relevantes. Se puede ampliar fácilmente.
SYMBOLS = {
    # Tech / Growth
    "AAPL": "AAPL", "MSFT": "MSFT", "NVDA": "NVDA", "GOOGL": "GOOGL", "META": "META",
    "AMZN": "AMZN", "TSLA": "TSLA", "AMD": "AMD", "AVGO": "AVGO", "CRM": "CRM",
    "ADBE": "ADBE", "ORCL": "ORCL", "INTC": "INTC", "QCOM": "QCOM", "TXN": "TXN",
    "NFLX": "NFLX", "PYPL": "PYPL", "XYZ": "XYZ", "SHOP": "SHOP", "UBER": "UBER",
    "ABNB": "ABNB", "COIN": "COIN", "PLTR": "PLTR", "SNOW": "SNOW", "CRWD": "CRWD",
    "PANW": "PANW", "NOW": "NOW", "INTU": "INTU", "MU": "MU", "AMAT": "AMAT",
    # Finance
    "JPM": "JPM", "BAC": "BAC", "WFC": "WFC", "GS": "GS", "MS": "MS",
    "C": "C", "BLK": "BLK", "SCHW": "SCHW", "AXP": "AXP", "V": "V",
    "MA": "MA", "BRK-B": "BRK-B",
    # Healthcare / Pharma
    "UNH": "UNH", "JNJ": "JNJ", "LLY": "LLY", "ABBV": "ABBV", "MRK": "MRK",
    "PFE": "PFE", "TMO": "TMO", "ABT": "ABT", "DHR": "DHR", "BMY": "BMY",
    "AMGN": "AMGN", "GILD": "GILD", "ISRG": "ISRG", "MDT": "MDT",
    # Consumer / Retail
    "WMT": "WMT", "COST": "COST", "HD": "HD", "MCD": "MCD", "NKE": "NKE",
    "SBUX": "SBUX", "TGT": "TGT", "LOW": "LOW", "DIS": "DIS", "CMCSA": "CMCSA",
    "PEP": "PEP", "KO": "KO", "PG": "PG", "PM": "PM",
    # Energy / Materials
    "XOM": "XOM", "CVX": "CVX", "COP": "COP", "SLB": "SLB", "EOG": "EOG",
    "OXY": "OXY", "FCX": "FCX", "NEM": "NEM", "LIN": "LIN",
    # Industrials / Defense
    "CAT": "CAT", "DE": "DE", "GE": "GE", "HON": "HON", "UPS": "UPS",
    "LMT": "LMT", "RTX": "RTX", "BA": "BA", "NOC": "NOC", "GD": "GD",
    # Telecom / Utilities
    "VZ": "VZ", "T": "T", "TMUS": "TMUS", "NEE": "NEE", "DUK": "DUK",
    # Argentina / CEDEARs populares
    "YPFD": "YPFD.BA", "GGAL": "GGAL.BA", "BMA": "BMA.BA", "PAMP": "PAMP.BA",
    "MELI": "MELI", "GLOB": "GLOB", "DESP": "DESP", "LOMA": "LOMA.BA",
    "TX": "TX", "CRESY": "CRESY", "TEO": "TEO", "IRSA": "IRSA",
    # Otros líquidos de moda / high beta
    "SOFI": "SOFI", "RIVN": "RIVN", "LCID": "LCID", "MARA": "MARA",
    "RIOT": "RIOT", "AFRM": "AFRM", "UPST": "UPST", "HOOD": "HOOD",
    "DKNG": "DKNG", "RBLX": "RBLX", "U": "U", "PATH": "PATH",
    # Usuario + short-term / momentum
    "SPCX": "SPCX", "YPF": "YPF", "MP": "MP", "USAR": "USAR",
    "RKLB": "RKLB", "ASTS": "ASTS", "ARM": "ARM", "SMCI": "SMCI",
    "APP": "APP", "VST": "VST", "CEG": "CEG", "IONQ": "IONQ",
    "OKLO": "OKLO", "HIMS": "HIMS", "TEM": "TEM", "MSTR": "MSTR",
}


TIMEFRAMES = {"short": "15m", "mid": "1h", "long": "1d"}
MIN_SCORE_FIABILIDAD = 8.0          # Umbral para entrar al top 20
TOP_N = 20
LOOP_MINUTES = 10
STALE_SCANS_THRESHOLD = 3
STALE_SCORE_LIMIT = 2.0
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot_state.json")

# Pesos del score compuesto de FIABILIDAD (suma = 1.0)
W_TECNICO = 0.40
W_FUND = 0.30
W_CAT = 0.30

def load_state():
    default = {
        "stale_counter": {n: 0 for n in SYMBOLS},
        "previous_state": {},
        "fundamental_cache": {},
        "catalyst_cache": {},
        "last_scan": None,
        "top20_history": []
    }
    if not os.path.exists(STATE_FILE):
        return default
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for n in SYMBOLS:
            data.setdefault("stale_counter", {})[n] = data.get("stale_counter", {}).get(n, 0)
        data.setdefault("catalyst_cache", {})
        data.setdefault("top20_history", [])
        return data
    except Exception:
        return default

def save_state(stale_counter, previous_state, fundamental_cache, catalyst_cache, top20_history=None):
    try:
        data = {
            "stale_counter": stale_counter,
            "previous_state": previous_state,
            "fundamental_cache": fundamental_cache,
            "catalyst_cache": catalyst_cache,
            "last_scan": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "top20_history": top20_history or []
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
top20_history = _state.get("top20_history", [])

# ====================== SENTIMIENTO ======================
def get_vix():
    try:
        hist = yf.Ticker("^VIX").history(period="5d")
        if hist.empty:
            return None, "N/A"
        v = float(hist["Close"].iloc[-1])
        if v >= 30:
            r = "EXTREME FEAR"
        elif v >= 25:
            r = "FEAR"
        elif v >= 18:
            r = "NEUTRAL"
        elif v >= 14:
            r = "GREED"
        else:
            r = "EXTREME GREED"
        return round(v, 2), r
    except Exception:
        return None, "N/A"

def get_fear_greed():
    for url in ["https://feargreedchart.com/api/?action=all", "https://api.alternative.me/fng/?limit=1"]:
        try:
            r = requests.get(url, timeout=8)
            if r.status_code != 200:
                continue
            data = r.json()
            if "score" in data and isinstance(data["score"], dict):
                s = data["score"].get("score")
                if s is not None:
                    s = float(s)
                    if s <= 25:
                        lab = "Extreme Fear"
                    elif s <= 45:
                        lab = "Fear"
                    elif s <= 55:
                        lab = "Neutral"
                    elif s <= 75:
                        lab = "Greed"
                    else:
                        lab = "Extreme Greed"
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
        bias += 1
        comment.append(f"VIX en {vix_regime} → sesgo alcista")
    elif vix_regime in ["EXTREME GREED", "GREED"]:
        bias -= 1
        comment.append(f"VIX en {vix_regime} → más cautela")
    if fg_label in ["Extreme Fear", "Fear"]:
        bias += 1
        comment.append(f"Fear&Greed {fg_label} → oportunidad")
    elif fg_label in ["Extreme Greed", "Greed"]:
        bias -= 1
        comment.append(f"Fear&Greed {fg_label} → evitar FOMO")
    overall = "FAVORABLE (miedo)" if bias >= 1 else ("DESFAVORABLE (codicia)" if bias <= -1 else "NEUTRAL")
    return {"bias": bias, "overall": overall, "comments": comment}

# ====================== IMPACTO DE EVENTOS MACRO ======================
FOMC_2026 = [
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17",
    "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-16",
]

def get_macro_events(days_ahead=21):
    today = date.today()
    events = []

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

    for m in range(0, 3):
        y = today.year
        mo = today.month + m
        if mo > 12:
            mo -= 12
            y += 1
        first = date(y, mo, 1)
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

    events = sorted(events, key=lambda x: x["days"])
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
    # Cache válido 6 horas
    cached = fundamental_cache.get(ticker)
    if cached and cached.get("ts") and (time.time() - cached["ts"]) < 21600 and cached.get("score", -1) >= 0:
        return cached
    try:
        info = yf.Ticker(ticker).info
        if not info or len(info) < 5:
            res = {"score": 0, "label": "N/D", "reasons": ["Sin datos"], "ts": time.time()}
            fundamental_cache[ticker] = res
            return res
        score, reasons = 0.0, []
        pe = info.get("trailingPE")
        if pe and pe > 0:
            if 8 <= pe <= 18:
                score += 2.5
                reasons.append(f"P/E atractivo ({pe:.1f})")
            elif 18 < pe <= 28:
                score += 1.5
                reasons.append(f"P/E ok ({pe:.1f})")
            elif pe < 8:
                score += 1.0
                reasons.append(f"P/E bajo ({pe:.1f})")
            else:
                reasons.append(f"P/E alto ({pe:.1f})")
        fpe = info.get("forwardPE")
        if fpe and fpe > 0 and pe and fpe < pe and fpe < 25:
            score += 1.5
            reasons.append(f"Fwd P/E mejor ({fpe:.1f})")
        margin = info.get("profitMargins")
        if margin is not None:
            m = margin * 100
            if m >= 20:
                score += 2.0
                reasons.append(f"Margen alto ({m:.1f}%)")
            elif m >= 10:
                score += 1.5
                reasons.append(f"Margen bueno ({m:.1f}%)")
            elif m >= 5:
                score += 0.8
            else:
                reasons.append(f"Margen bajo ({m:.1f}%)")
        rev = info.get("revenueGrowth")
        if rev is not None:
            rg = rev * 100
            if rg >= 15:
                score += 2.0
                reasons.append(f"Crecimiento fuerte ({rg:.1f}%)")
            elif rg >= 5:
                score += 1.2
                reasons.append(f"Crecimiento + ({rg:.1f}%)")
            elif rg > 0:
                score += 0.5
            else:
                reasons.append(f"Revenue baja ({rg:.1f}%)")
        roe = info.get("returnOnEquity")
        if roe is not None:
            r = roe * 100
            if r >= 20:
                score += 1.5
                reasons.append(f"ROE excelente ({r:.1f}%)")
            elif r >= 12:
                score += 1.0
                reasons.append(f"ROE sólido ({r:.1f}%)")
            elif r >= 5:
                score += 0.5
        de = info.get("debtToEquity")
        if de is not None:
            if de < 50:
                score += 0.5
                reasons.append("Deuda baja")
            elif de > 150:
                score -= 0.5
                reasons.append("Deuda alta")
        score = max(0, min(10, round(score, 1)))
        label = "FUERTE" if score >= 7.5 else ("ACEPTABLE" if score >= 5.5 else ("DÉBIL" if score >= 3.5 else "POBRE"))
        res = {"score": score, "label": label, "reasons": reasons[:5], "ts": time.time()}
        fundamental_cache[ticker] = res
        return res
    except Exception as e:
        res = {"score": 0, "label": "N/D", "reasons": [str(e)[:40]], "ts": time.time()}
        fundamental_cache[ticker] = res
        return res

# ====================== CATALIZADORES ======================
def score_catalysts(ticker):
    global catalyst_cache
    cached = catalyst_cache.get(ticker)
    if cached and cached.get("ts") and (time.time() - cached["ts"]) < 21600 and cached.get("score", -1) >= 0:
        return cached
    try:
        t = yf.Ticker(ticker)
        info = t.info or {}
        score, reasons = 0.0, []

        price = info.get("currentPrice") or info.get("regularMarketPrice")
        target = info.get("targetMeanPrice")
        if price and target and price > 0:
            upside = (target - price) / price * 100
            if upside >= 25:
                score += 4.0
                reasons.append(f"Upside alto +{upside:.0f}%")
            elif upside >= 15:
                score += 3.0
                reasons.append(f"Upside bueno +{upside:.0f}%")
            elif upside >= 8:
                score += 2.0
                reasons.append(f"Upside moderado +{upside:.0f}%")
            elif upside >= 0:
                score += 1.0
                reasons.append(f"Upside leve +{upside:.0f}%")
            else:
                reasons.append(f"Downside {upside:.0f}%")
        else:
            reasons.append("Sin precio objetivo")

        rec = info.get("recommendationMean")
        rec_key = info.get("recommendationKey", "")
        if rec is not None:
            if rec <= 1.5:
                score += 3.0
                reasons.append(f"Analistas: Strong Buy ({rec:.1f})")
            elif rec <= 2.2:
                score += 2.2
                reasons.append(f"Analistas: Buy ({rec:.1f})")
            elif rec <= 2.8:
                score += 1.2
                reasons.append(f"Analistas: Hold ({rec:.1f})")
            else:
                reasons.append(f"Analistas: {rec_key or 'Sell/Under'} ({rec:.1f})")
        elif rec_key:
            reasons.append(f"Analistas: {rec_key}")

        try:
            cal = t.calendar
            earn_date = None
            if isinstance(cal, dict):
                earn_date = cal.get("Earnings Date") or cal.get("earningsDate")
            elif hasattr(cal, "get") or isinstance(cal, pd.DataFrame):
                try:
                    if "Earnings Date" in getattr(cal, "index", []):
                        earn_date = cal.loc["Earnings Date"]
                except Exception:
                    pass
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
                        score += 2.0
                        reasons.append(f"Earnings en {days} días")
                    elif 8 <= days <= 21:
                        score += 1.2
                        reasons.append(f"Earnings en {days} días")
                    elif 22 <= days <= 45:
                        score += 0.5
                        reasons.append(f"Earnings en {days} días")
        except Exception:
            pass

        n_an = info.get("numberOfAnalystOpinions")
        if n_an:
            if n_an >= 20:
                score += 1.0
                reasons.append(f"Alta cobertura ({n_an} analistas)")
            elif n_an >= 10:
                score += 0.6
                reasons.append(f"Buena cobertura ({n_an})")
            elif n_an >= 5:
                score += 0.3

        score = max(0, min(10, round(score, 1)))
        if score >= 7.5:
            label = "ALTO"
        elif score >= 5.5:
            label = "MEDIO"
        elif score >= 3.0:
            label = "BAJO"
        else:
            label = "MUY BAJO"

        res = {"score": score, "label": label, "reasons": reasons[:5], "ts": time.time()}
        catalyst_cache[ticker] = res
        return res
    except Exception as e:
        res = {"score": 0, "label": "N/D", "reasons": [str(e)[:40]], "ts": time.time()}
        catalyst_cache[ticker] = res
        return res

# ====================== TRENDING / POPULARES ======================
def fetch_trending_symbols(limit=30):
    """Obtiene símbolos populares vía yfinance screen (most_actives + day_gainers)."""
    trending = {}
    try:
        # most_actives
        try:
            resp = yf.screen("most_actives", count=limit)
            quotes = resp.get("quotes", []) if isinstance(resp, dict) else getattr(resp, "quotes", [])
            for q in quotes:
                sym = q.get("symbol")
                if not sym or not isinstance(sym, str):
                    continue
                # Filtrar preferentes, warrants, etc.
                if any(x in sym for x in [".", "-", "^", "="]) and not sym.endswith(".BA"):
                    if sym.count("-") > 1 or "." in sym:
                        continue
                pct = q.get("regularMarketChangePercent") or q.get("percentchange") or 0
                vol = q.get("regularMarketVolume") or q.get("dayvolume") or 0
                avg = q.get("averageDailyVolume3Month") or q.get("avgvol3m") or 1
                rel_vol = (vol / avg) if avg else 1.0
                trending[sym] = {
                    "source": "most_actives",
                    "pct_change": round(float(pct), 2) if pct else 0,
                    "volume": int(vol) if vol else 0,
                    "rel_volume": round(rel_vol, 2),
                    "price": q.get("regularMarketPrice") or q.get("intradayprice"),
                    "name": q.get("shortName") or q.get("longName") or sym,
                }
        except Exception as e:
            console.print(f"[dim]most_actives falló: {e}[/dim]")

        # day_gainers
        try:
            resp = yf.screen("day_gainers", count=limit)
            quotes = resp.get("quotes", []) if isinstance(resp, dict) else getattr(resp, "quotes", [])
            for q in quotes:
                sym = q.get("symbol")
                if not sym or not isinstance(sym, str):
                    continue
                if any(x in sym for x in [".", "-", "^", "="]) and not sym.endswith(".BA"):
                    if sym.count("-") > 1 or "." in sym:
                        continue
                pct = q.get("regularMarketChangePercent") or q.get("percentchange") or 0
                vol = q.get("regularMarketVolume") or q.get("dayvolume") or 0
                avg = q.get("averageDailyVolume3Month") or q.get("avgvol3m") or 1
                rel_vol = (vol / avg) if avg else 1.0
                if sym in trending:
                    trending[sym]["source"] = "actives+gainers"
                    trending[sym]["pct_change"] = round(float(pct), 2) if pct else trending[sym]["pct_change"]
                else:
                    trending[sym] = {
                        "source": "day_gainers",
                        "pct_change": round(float(pct), 2) if pct else 0,
                        "volume": int(vol) if vol else 0,
                        "rel_volume": round(rel_vol, 2),
                        "price": q.get("regularMarketPrice") or q.get("intradayprice"),
                        "name": q.get("shortName") or q.get("longName") or sym,
                    }
        except Exception as e:
            console.print(f"[dim]day_gainers falló: {e}[/dim]")
    except Exception as e:
        console.print(f"[yellow]No se pudo obtener trending: {e}[/yellow]")

    # Fallback si Yahoo screen falla (Invalid Crumb / Unauthorized)
    if len(trending) < 5:
        console.print("[dim]Usando fallback de trending...[/dim]")
        popular = ["NVDA", "TSLA", "AAPL", "AMD", "META", "AMZN", "PLTR", "SOFI",
                   "MARA", "COIN", "HOOD", "RIVN", "INTC", "BAC", "NFLX", "MSFT"]
        for sym in popular:
            if sym in trending:
                continue
            try:
                df = _safe_yf_download(sym, period="5d", interval="1d", retries=1)
                if df is None or len(df) < 2:
                    continue
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                closes = df["Close"].dropna()
                if len(closes) < 2:
                    continue
                pct = float((closes.iloc[-1] / closes.iloc[-2] - 1) * 100)
                vol = int(df["Volume"].iloc[-1]) if "Volume" in df.columns else 0
                avg_vol = float(df["Volume"].mean()) if "Volume" in df.columns else 1
                trending[sym] = {
                    "source": "fallback",
                    "pct_change": round(pct, 2),
                    "volume": vol,
                    "rel_volume": round(vol / avg_vol, 2) if avg_vol else 1.0,
                    "price": float(closes.iloc[-1]),
                    "name": sym,
                }
                time.sleep(0.12)
            except Exception:
                continue
    return trending

def classify_trending(item):
    """
    Clasifica una acción popular/trending por su rango:
    - 🔥 HOT: sube fuerte + volumen relativo alto
    - 📈 MOMENTUM: sube moderado/fuerte
    - 🔊 HIGH_VOLUME: volumen muy alto aunque el % sea moderado
    - ⚡ VOLÁTIL: movimiento grande (sube o baja fuerte)
    - 🧊 COOLING: estaba caliente pero ahora moderado (simplificado)
    """
    pct = item.get("pct_change", 0) or 0
    rel = item.get("rel_volume", 1) or 1
    if pct >= 5 and rel >= 2.0:
        return "🔥 HOT"
    if pct >= 3 and rel >= 1.5:
        return "📈 MOMENTUM"
    if rel >= 3.0:
        return "🔊 HIGH_VOLUME"
    if abs(pct) >= 6:
        return "⚡ VOLÁTIL"
    if pct >= 1.5:
        return "📈 MOMENTUM"
    if pct <= -4:
        return "📉 SELLOFF"
    return "🧊 NORMAL"

# ====================== TÉCNICO ======================
def add_indicators(df, timeframe):
    df = df.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df["EMA_50"] = ta.ema(df["Close"], length=50)
    df["RSI"] = ta.rsi(df["Close"], length=14)
    macd = ta.macd(df["Close"])
    if macd is not None:
        df = pd.concat([df, macd], axis=1)
    stoch = ta.stoch(df["High"], df["Low"], df["Close"], k=14, d=3, smooth_k=3)
    if stoch is not None:
        df = pd.concat([df, stoch], axis=1)
    df["ATR"] = ta.atr(df["High"], df["Low"], df["Close"], length=14)
    adx = ta.adx(df["High"], df["Low"], df["Close"], length=14)
    if adx is not None:
        df = pd.concat([df, adx], axis=1)
    df["OBV"] = ta.obv(df["Close"], df["Volume"])
    try:
        df["VWAP"] = ta.vwap(df["High"], df["Low"], df["Close"], df["Volume"])
    except Exception:
        df["VWAP"] = df["Close"].rolling(20).mean()
    df["SMA_200"] = ta.sma(df["Close"], length=200) if timeframe in ["mid", "long"] else df["EMA_50"]
    return df

def safe_last(df, n=1):
    return None if df is None or len(df) < n else df.iloc[-n]

def score_short(df):
    last, prev = safe_last(df, 1), safe_last(df, 2)
    if last is None or prev is None:
        return {"score": 0, "reasons": ["Datos insuficientes"], "signal": "NONE"}
    score, reasons = 0, []
    above = last["Close"] > last.get("VWAP", last["Close"])
    if above:
        score += 3
        reasons.append("Precio > VWAP")
    else:
        reasons.append("Precio debajo VWAP")
    k = last.get("STOCHk_14_3_3", 50)
    d = last.get("STOCHd_14_3_3", 50)
    pk = prev.get("STOCHk_14_3_3", 50)
    if pd.notna(k) and pd.notna(d) and pd.notna(pk):
        if pk < 20 and k > d and k < 30:
            score += 4
            reasons.append(f"Stoch cruce OV (K={k:.1f})")
        elif k < 25:
            score += 1
            reasons.append(f"Stoch bajo (K={k:.1f})")
    atr = last.get("ATR", 0)
    sl = round(last["Close"] - 1.5 * atr, 4) if pd.notna(atr) and atr > 0 else None
    return {
        "score": min(score, 10),
        "reasons": reasons,
        "entry": round(last["Close"], 4),
        "sl": sl,
        "signal": "LONG" if score >= 6 and above else "NONE"
    }

def score_mid(df):
    last, prev = safe_last(df, 1), safe_last(df, 2)
    if last is None or prev is None:
        return {"score": 0, "reasons": ["Datos insuficientes"], "signal": "NONE"}
    score, reasons = 0, []
    if pd.notna(last.get("EMA_50")) and last["Close"] > last["EMA_50"]:
        score += 2
        reasons.append("Cierre > EMA50")
    adx = last.get("ADX_14", 0)
    if not (pd.notna(adx) and adx > 25):
        reasons.append("ADX ≤ 25 (lateral)" if pd.notna(adx) else "ADX N/D")
        return {"score": 0, "reasons": reasons, "signal": "NONE"}
    score += 3
    reasons.append(f"ADX={adx:.1f}")
    macd = last.get("MACD_12_26_9", 0)
    sig = last.get("MACDs_12_26_9", 0)
    pm = prev.get("MACD_12_26_9", 0)
    ps = prev.get("MACDs_12_26_9", 0)
    if all(pd.notna(x) for x in [macd, sig, pm, ps]):
        if pm < ps and macd > sig and macd < 0:
            score += 4
            reasons.append("MACD cruce <0")
        elif macd > sig:
            score += 1
            reasons.append("MACD > señal")
    return {
        "score": min(score, 10),
        "reasons": reasons,
        "signal": "LONG" if score >= 7 else "NONE",
        "exit": "Cerrar cuando MACD cruza a la baja"
    }

def score_long(df):
    last = safe_last(df, 1)
    if last is None:
        return {"score": 0, "reasons": ["Datos insuficientes"], "signal": "NONE"}
    score, reasons = 0, []
    sma = last.get("SMA_200", 0)
    if pd.notna(sma) and last["Close"] > sma:
        score += 3
        reasons.append("Precio > SMA200")
    else:
        reasons.append("Debajo SMA200" if pd.notna(sma) else "SMA200 N/D")
    rsi = last.get("RSI", 50)
    if pd.notna(rsi):
        if rsi < 35:
            score += 3
            reasons.append(f"RSI={rsi:.1f} descuento")
        elif rsi < 45:
            score += 1
            reasons.append(f"RSI={rsi:.1f}")
    if len(df) >= 6:
        try:
            if df["Low"].iloc[-1] < df["Low"].iloc[-6] and df["OBV"].iloc[-1] > df["OBV"].iloc[-6]:
                score += 4
                reasons.append("Divergencia OBV")
        except Exception:
            pass
    return {
        "score": min(score, 10),
        "reasons": reasons,
        "signal": "LONG/DCA" if score >= 6 else "NONE"
    }

def _safe_yf_download(ticker, period="5d", interval="1d", retries=2):
    """Download con reintentos ante rate-limit / Invalid Crumb."""
    last_err = None
    for attempt in range(retries + 1):
        try:
            df = yf.download(ticker, period=period, interval=interval, progress=False, auto_adjust=True, threads=False)
            if df is not None and not df.empty:
                return df
        except Exception as e:
            last_err = e
            msg = str(e).lower()
            if "rate" in msg or "too many" in msg or "crumb" in msg or "unauthorized" in msg:
                time.sleep(1.5 * (attempt + 1))
            else:
                time.sleep(0.3)
    return None

def analyze(name, ticker):
    results, total, valid = {}, 0, 0
    for section, tf in TIMEFRAMES.items():
        try:
            period = "10d" if tf == "15m" else ("60d" if tf == "1h" else "2y")
            df = _safe_yf_download(ticker, period=period, interval=tf, retries=2)
            if df is None or df.empty or len(df) < 20:
                results[section] = {"score": 0, "reasons": ["Datos insuficientes"], "signal": "NONE"}
                continue
            df = add_indicators(df, section)
            crit = [c for c in ["Close", "EMA_50", "RSI", "ATR"] if c in df.columns]
            df = df.dropna(subset=crit)
            if len(df) < 5:
                results[section] = {"score": 0, "reasons": ["Pocos datos"], "signal": "NONE"}
                continue
            res = score_short(df) if section == "short" else (score_mid(df) if section == "mid" else score_long(df))
            results[section] = res
            total += res["score"]
            valid += 1
        except Exception as e:
            results[section] = {"score": 0, "reasons": [str(e)[:40]], "signal": "NONE"}
    return results, round(total / max(valid, 1), 1)

def rec_por_timeframe(section, res):
    score, signal = res.get("score", 0), res.get("signal", "NONE")
    if section in ["short", "mid"]:
        return "COMPRAR" if score >= 7 and "LONG" in signal else ("ESPERAR" if score >= 5 else "EVITAR")
    return "COMPRAR / DCA" if score >= 7 and "LONG" in signal else ("ESPERAR" if score >= 5 else "EVITAR")

def composite_reliability(gscore, fund_score, cat_score):
    """Score de FIABILIDAD 0-10 ponderado."""
    return round(
        gscore * W_TECNICO + fund_score * W_FUND + cat_score * W_CAT,
        1
    )

def global_recommendation(gscore, results, sentiment, is_stale, fund_score, cat_score, macro_risk=0, fiabilidad=0):
    if is_stale:
        return "ESTANCADA (mucho tiempo en 0/ESPERAR)"
    longs = sum(1 for r in results.values() if "LONG" in str(r.get("signal", "")))
    base = "EVITAR"
    if fiabilidad >= 8.5 and longs >= 2:
        base = "RECOMENDACIÓN FUERTE"
    elif fiabilidad >= 8.0:
        base = "COMPRAR (alta fiabilidad)"
    elif gscore >= 7:
        base = "COMPRAR con precaución"
    elif gscore >= 5.5:
        base = "ESPERAR"
    if gscore >= 5 and fund_score >= 7 and cat_score >= 6.5:
        if base == "ESPERAR":
            base = "COMPRAR con precaución (Fund+Cat)"
        elif base == "EVITAR" and gscore >= 4:
            base = "ESPERAR (Fund+Cat interesantes)"
    if fund_score >= 7 and "COMPRAR" in base:
        base += " + Fund. sólido"
    if cat_score >= 7 and "COMPRAR" in base:
        base += " + Cat. alto"
    if sentiment["bias"] >= 1 and "ESPERAR" in base:
        base += " + sesgo alcista"
    if sentiment["bias"] <= -1 and "COMPRAR" in base:
        base += " (cautela codicia)"
    if macro_risk >= 7 and "COMPRAR" in base:
        base += " ⚠ macro alto"
    elif macro_risk >= 4 and "COMPRAR" in base:
        base += " (macro cerca)"
    return base

# ====================== ALERTAS ======================
def redactar_alerta_ia(item, vix_val, vix_regime, fg_val, fg_label, sentiment):
    name = item["name"]
    gscore = item["gscore"]
    fiab = item.get("fiabilidad", gscore)
    global_rec = item["global_rec"]
    level = item["level"]
    short_rec, mid_rec, long_rec = item["short"], item["mid"], item["long"]
    results, fund = item["results"], item.get("fund", {})
    cat = item.get("cat", {})

    intro = {
        "FUERTE": f"Acabo de detectar una señal de alta convicción en {name} (Fiabilidad {fiab}/10).",
        "TOP20": f"{name} entró / se mantiene en el TOP 20 de fiabilidad ({fiab}/10).",
        "ESTANCADA": f"{name} lleva demasiado tiempo sin setup claro.",
        "RECUPERO": f"{name} está saliendo del estancamiento.",
        "CAMBIO": f"Hubo un cambio relevante en {name}.",
        "TRENDING": f"{name} aparece como acción POPULAR/TRENDING ({item.get('trend_class', '')})."
    }.get(level, f"Nueva alerta en {name}.")

    lectura = f"Fiabilidad: {fiab}/10 | Técnico: {gscore}/10 | Fundamental: {fund.get('score', 0)}/10 ({fund.get('label', 'N/D')}) | Catalizadores: {cat.get('score', 0)}/10 ({cat.get('label', 'N/D')})."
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
Operá en IOL / broker según tu criterio. NO es consejo financiero.
Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M')}
"""

def send_gmail(subject, body):
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        console.print("[yellow]Gmail no configurado[/yellow]")
        return False
    try:
        msg = MIMEMultipart()
        msg["From"], msg["To"], msg["Subject"] = GMAIL_USER, TO_EMAIL, subject
        msg.attach(MIMEText(body, "plain"))
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
            s.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            s.send_message(msg)
        return True
    except Exception as e:
        console.print(f"[red]Error email: {e}[/red]")
        return False

def should_alert(name, gscore, fiabilidad, global_rec, is_stale, in_top20):
    prev = previous_state.get(name, {})
    prev_score = prev.get("gscore", -1)
    prev_fiab = prev.get("fiabilidad", -1)
    prev_rec = prev.get("rec", "")
    prev_stale = prev.get("stale", False)
    prev_top = prev.get("in_top20", False)

    if fiabilidad >= MIN_SCORE_FIABILIDAD and (prev_fiab < MIN_SCORE_FIABILIDAD or "FUERTE" not in str(prev_rec)):
        return True, "FUERTE"
    if in_top20 and not prev_top:
        return True, "TOP20"
    if gscore >= 7.0 and prev_score < 7.0:
        return True, "ALERTA"
    if is_stale and not prev_stale:
        return True, "ESTANCADA"
    if not is_stale and prev_stale and gscore >= 5:
        return True, "RECUPERO"
    if prev_fiab >= 0 and abs(fiabilidad - prev_fiab) >= 2.5:
        return True, "CAMBIO"
    return False, ""

# ====================== ANÁLISIS PARALELO ======================
def analyze_one(name, ticker):
    """Wrapper para ejecutar en threads."""
    try:
        results, gscore = analyze(name, ticker)
        fund = score_fundamental(ticker)
        cat = score_catalysts(ticker)
        fiab = composite_reliability(gscore, fund["score"], cat["score"])
        return {
            "name": name,
            "ticker": ticker,
            "results": results,
            "gscore": gscore,
            "fund": fund,
            "cat": cat,
            "fiabilidad": fiab,
            "error": None
        }
    except Exception as e:
        return {
            "name": name,
            "ticker": ticker,
            "results": {},
            "gscore": 0,
            "fund": {"score": 0, "label": "N/D", "reasons": []},
            "cat": {"score": 0, "label": "N/D", "reasons": []},
            "fiabilidad": 0,
            "error": str(e)[:60]
        }

def run_scan():
    global stale_counter, previous_state, fundamental_cache, catalyst_cache, top20_history
    console.print(f"\n[bold cyan]═══ SCAN ALGORÍTMICO {datetime.now().strftime('%Y-%m-%d %H:%M')} ═══[/bold cyan]")
    console.print(f"[dim]Universo: {len(SYMBOLS)} acciones | Loop: {LOOP_MINUTES} min | Top {TOP_N} con fiabilidad ≥ {MIN_SCORE_FIABILIDAD}[/dim]")

    vix_val, vix_regime = get_vix()
    fg_val, fg_label = get_fear_greed()
    sentiment = sentiment_bias(vix_regime, fg_label)
    macro = get_macro_events(days_ahead=21)

    sent_text = f"VIX: {vix_val or 'N/A'} → {vix_regime}\nFear & Greed: {fg_val or 'N/A'} → {fg_label}\nSesgo: {sentiment['overall']}"
    if sentiment["comments"]:
        sent_text += "\n• " + "\n• ".join(sentiment["comments"])
    console.print(Panel(sent_text, title="[bold]SENTIMIENTO DE MERCADO[/bold]", border_style="magenta"))

    macro_lines = [f"Riesgo macro: {macro['risk']}/10 → {macro['label']}"]
    for ev in macro.get("events", []):
        macro_lines.append(f"• {ev['date']} ({ev['days']}d) | {ev['impact']} | {ev['name']}")
        macro_lines.append(f"  → {ev['effect']}")
    if not macro.get("events"):
        macro_lines.append("• No hay eventos de alto impacto en los próximos 21 días")
    console.print(Panel("\n".join(macro_lines), title="[bold]IMPACTO EVENTOS MACRO[/bold]",
                        border_style="red" if macro["risk"] >= 7 else ("yellow" if macro["risk"] >= 4 else "blue")))

    # ---- 1) TRENDING / POPULARES ----
    console.print("\n[bold]🔍 Detectando acciones populares / trending...[/bold]")
    trending_raw = fetch_trending_symbols(limit=25)
    trending_classified = []
    for sym, data in trending_raw.items():
        cls = classify_trending(data)
        data["class"] = cls
        data["symbol"] = sym
        trending_classified.append(data)
    # Ordenar por interés (HOT primero, luego rel_volume)
    rank_order = {"🔥 HOT": 0, "📈 MOMENTUM": 1, "🔊 HIGH_VOLUME": 2, "⚡ VOLÁTIL": 3, "📉 SELLOFF": 4, "🧊 NORMAL": 5, "🧊 COOLING": 5}
    trending_classified.sort(key=lambda x: (rank_order.get(x["class"], 9), -x.get("rel_volume", 0)))

    if trending_classified:
        ttable = Table(title="Acciones POPULARES / TRENDING (clasificadas por rango)")
        ttable.add_column("Símbolo", style="cyan")
        ttable.add_column("Clase", style="bold")
        ttable.add_column("% Día", justify="right")
        ttable.add_column("Vol Rel", justify="right")
        ttable.add_column("Fuente")
        for t in trending_classified[:20]:
            pct_str = f"{t['pct_change']:+.1f}%"
            color = "green" if t["pct_change"] > 0 else "red"
            ttable.add_row(
                t["symbol"],
                t["class"],
                f"[{color}]{pct_str}[/{color}]",
                f"{t.get('rel_volume', 0):.1f}x",
                t.get("source", "")
            )
        console.print(ttable)
    else:
        console.print("[yellow]No se obtuvieron datos de trending en este scan[/yellow]")

    # Añadir al universo temporalmente los trending más interesantes que no estén
    extra_to_analyze = []
    for t in trending_classified[:12]:
        sym = t["symbol"]
        if sym not in SYMBOLS and sym not in [x[0] for x in extra_to_analyze]:
            extra_to_analyze.append((sym, sym))

    full_universe = list(SYMBOLS.items()) + extra_to_analyze
    console.print(f"[dim]Analizando {len(full_universe)} tickers (core + trending extras)...[/dim]")

    # ---- 2) ANÁLISIS MASIVO (paralelo) ----
    all_results = []
    max_workers = 4  # Evitar rate-limit / Invalid Crumb
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(analyze_one, name, ticker): name for name, ticker in full_universe}
        for fut in as_completed(futures):
            res = fut.result()
            if res.get("error"):
                console.print(f"[dim red]Error {res['name']}: {res['error']}[/dim red]")
            all_results.append(res)

    # ---- 3) SCORING + TOP 20 ----
    candidates = []
    for r in all_results:
        name = r["name"]
        gscore = r["gscore"]
        fiab = r["fiabilidad"]
        fund = r["fund"]
        cat = r["cat"]
        results = r["results"]

        if gscore <= STALE_SCORE_LIMIT:
            stale_counter[name] = stale_counter.get(name, 0) + 1
        else:
            stale_counter[name] = 0
        is_stale = stale_counter.get(name, 0) >= STALE_SCANS_THRESHOLD

        global_rec = global_recommendation(
            gscore, results, sentiment, is_stale,
            fund["score"], cat["score"], macro["risk"], fiab
        )
        short_rec = rec_por_timeframe("short", results.get("short", {"score": 0, "signal": "NONE"}))
        mid_rec = rec_por_timeframe("mid", results.get("mid", {"score": 0, "signal": "NONE"}))
        long_rec = rec_por_timeframe("long", results.get("long", {"score": 0, "signal": "NONE"}))

        item = {
            "name": name,
            "ticker": r["ticker"],
            "gscore": gscore,
            "fiabilidad": fiab,
            "fund": fund,
            "cat": cat,
            "results": results,
            "global_rec": global_rec,
            "short": short_rec,
            "mid": mid_rec,
            "long": long_rec,
            "is_stale": is_stale,
            "macro": macro,
        }
        candidates.append(item)

    # Filtrar y ordenar por fiabilidad
    high_quality = [c for c in candidates if c["fiabilidad"] >= MIN_SCORE_FIABILIDAD]
    high_quality.sort(key=lambda x: (-x["fiabilidad"], -x["gscore"]))
    top20 = high_quality[:TOP_N]
    top20_names = {c["name"] for c in top20}

    # Tabla principal TOP 20
    table_top = Table(title=f"★ TOP {TOP_N} por FIABILIDAD (≥ {MIN_SCORE_FIABILIDAD}) ★", style="bold green")
    table_top.add_column("#", style="dim", width=3)
    table_top.add_column("Activo", style="bold cyan")
    table_top.add_column("Fiab.", justify="center")
    table_top.add_column("Téc", justify="center")
    table_top.add_column("Fund", justify="center")
    table_top.add_column("Cat", justify="center")
    table_top.add_column("S", justify="center")
    table_top.add_column("M", justify="center")
    table_top.add_column("L", justify="center")
    table_top.add_column("Recomendación")

    def color_num(s):
        if s >= 7.5:
            return f"[green]{s}/10[/green]"
        if s >= 5.5:
            return f"[yellow]{s}/10[/yellow]"
        if s > 0:
            return f"[red]{s}/10[/red]"
        return "N/D"

    def colorize(rec):
        if "COMPRAR" in rec or "FUERTE" in rec:
            return f"[green]{rec}[/green]"
        if "ESPERAR" in rec:
            return f"[yellow]{rec}[/yellow]"
        if "ESTANCADA" in rec:
            return f"[bold yellow]{rec}[/bold yellow]"
        return f"[red]{rec}[/red]"

    for i, c in enumerate(top20, 1):
        table_top.add_row(
            str(i),
            c["name"],
            f"[bold green]{c['fiabilidad']}/10[/bold green]",
            f"{c['gscore']}/10",
            color_num(c["fund"]["score"]),
            color_num(c["cat"]["score"]),
            colorize(c["short"]),
            colorize(c["mid"]),
            colorize(c["long"]),
            colorize(c["global_rec"])
        )

    if top20:
        console.print()
        console.print(table_top)
        console.print(f"[bold green]→ Top {len(top20)}: {', '.join(c['name'] for c in top20)}[/bold green]")
    else:
        console.print(f"\n[yellow]Ninguna acción alcanzó fiabilidad ≥ {MIN_SCORE_FIABILIDAD} en este scan[/yellow]")

    # Resumen de todo el universo (solo los mejores 15 restantes)
    others = [c for c in candidates if c["name"] not in top20_names]
    others.sort(key=lambda x: -x["fiabilidad"])
    if others:
        table_rest = Table(title="Siguiente nivel (mejores fuera del Top 20)", show_header=True)
        table_rest.add_column("Activo", style="cyan")
        table_rest.add_column("Fiab.", justify="center")
        table_rest.add_column("Téc", justify="center")
        table_rest.add_column("Fund", justify="center")
        table_rest.add_column("Cat", justify="center")
        table_rest.add_column("Recomendación")
        for c in others[:12]:
            table_rest.add_row(
                c["name"],
                f"{c['fiabilidad']}/10",
                f"{c['gscore']}/10",
                color_num(c["fund"]["score"]),
                color_num(c["cat"]["score"]),
                colorize(c["global_rec"])
            )
        console.print(table_rest)

    # ---- 4) ALERTAS ----
    alerts = []
    for c in candidates:
        in_top = c["name"] in top20_names
        must, level = should_alert(
            c["name"], c["gscore"], c["fiabilidad"],
            c["global_rec"], c["is_stale"], in_top
        )
        # También alertar si es trending HOT y tiene fiabilidad decente
        if not must and c["name"] in trending_raw and c["fiabilidad"] >= 6.5:
            tdata = trending_raw[c["name"]]
            if classify_trending(tdata).startswith("🔥") or classify_trending(tdata).startswith("📈"):
                must, level = True, "TRENDING"
                c["trend_class"] = classify_trending(tdata)

        if must:
            c["level"] = level
            alerts.append(c)

        previous_state[c["name"]] = {
            "gscore": c["gscore"],
            "fiabilidad": c["fiabilidad"],
            "rec": c["global_rec"],
            "stale": c["is_stale"],
            "in_top20": in_top
        }

    # Guardar historial corto de top20
    top20_history.append({
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "names": [c["name"] for c in top20],
        "scores": [c["fiabilidad"] for c in top20]
    })
    top20_history = top20_history[-48:]  # ~8 horas si es cada 10 min

    save_state(stale_counter, previous_state, fundamental_cache, catalyst_cache, top20_history)

    if alerts:
        console.print(f"\n[bold magenta]🔔 {len(alerts)} alerta(s) relevantes...[/bold magenta]")
        for item in alerts:
            prefix = {
                "FUERTE": "★ RECOMENDACIÓN FUERTE ★",
                "TOP20": "🏆 ENTRÓ AL TOP 20",
                "ESTANCADA": "⚠ ESTANCADA",
                "RECUPERO": "🔄 RECUPERÓ",
                "CAMBIO": "📈 CAMBIO RELEVANTE",
                "TRENDING": "🔥 TRENDING / POPULAR",
                "ALERTA": "ALERTA"
            }.get(item["level"], "ALERTA")
            body = redactar_alerta_ia(item, vix_val, vix_regime, fg_val, fg_label, sentiment)
            subject = f"[BOT ALG] {prefix} {item['name']} | Fiab {item['fiabilidad']} | Téc {item['gscore']}"
            if send_gmail(subject, body):
                console.print(f"[green]✓ {item['name']} ({item['level']})[/green]")
            else:
                console.print(f"[red]✗ {item['name']}[/red]")
    else:
        console.print("[yellow]Ninguna alerta nueva en este ciclo[/yellow]")

    # Resumen final
    console.print(Panel(
        f"Analizadas: {len(candidates)} | Top20 (≥{MIN_SCORE_FIABILIDAD}): {len(top20)} | "
        f"Trending detectados: {len(trending_classified)} | Alertas: {len(alerts)}",
        title="Resumen del scan",
        border_style="cyan"
    ))

if __name__ == "__main__":
    console.print("[bold cyan]Bot Algorítmico – Análisis masivo cada 10 min[/bold cyan]")
    console.print(f"[dim]Universo base: {len(SYMBOLS)} acciones | Fiabilidad ≥ {MIN_SCORE_FIABILIDAD} → Top {TOP_N}[/dim]")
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
            save_state(stale_counter, previous_state, fundamental_cache, catalyst_cache, top20_history)
            console.print("\n[bold]Bot detenido. Estado guardado.[/bold]")
            break
        except Exception as e:
            console.print(f"[red]Error en loop: {e}[/red]")
            time.sleep(60)
