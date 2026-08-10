# app_web.py
# Dashboard web del Bot Algorítmico de Trading
#
# Ejecutar:
#   streamlit run app_web.py
#
# pip install streamlit streamlit-autorefresh pandas numpy yfinance pandas-ta python-dotenv requests curl_cffi

import os
import time
import json
import warnings
from datetime import datetime, timezone, date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

import streamlit as st
import pandas as pd
import yfinance as yf
import pandas_ta as ta
import requests
import logging
logging.getLogger('yfinance').setLevel(logging.CRITICAL)
from dotenv import load_dotenv

try:
    from streamlit_autorefresh import st_autorefresh
except ImportError:
    st_autorefresh = None

warnings.filterwarnings("ignore")
load_dotenv()

# ====================== CONFIG ======================
st.set_page_config(
    page_title="Bot Algorítmico Trading",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Auto-refresh cada 5 minutos (300_000 ms)
REFRESH_MS = 5 * 60 * 1000

# Estilos
st.markdown("""
<style>
    .stApp { background: linear-gradient(160deg, #0b1220 0%, #111827 50%, #0f172a 100%); }
    h1, h2, h3 { color: #e2e8f0 !important; }
    .metric-card {
        background: #1e293b; border: 1px solid #334155; border-radius: 12px;
        padding: 1rem 1.2rem; margin-bottom: 0.5rem;
    }
    .hot { color: #f97316; font-weight: 700; }
    .good { color: #22c55e; font-weight: 600; }
    .warn { color: #eab308; }
    .bad  { color: #ef4444; }
    div[data-testid="stMetricValue"] { font-size: 1.4rem; }
</style>
""", unsafe_allow_html=True)

# ====================== UNIVERSO ======================
SYMBOLS = {
    "AAPL": "AAPL", "MSFT": "MSFT", "NVDA": "NVDA", "GOOGL": "GOOGL", "META": "META",
    "AMZN": "AMZN", "TSLA": "TSLA", "AMD": "AMD", "AVGO": "AVGO", "CRM": "CRM",
    "ADBE": "ADBE", "ORCL": "ORCL", "INTC": "INTC", "QCOM": "QCOM", "TXN": "TXN",
    "NFLX": "NFLX", "PYPL": "PYPL", "XYZ": "XYZ", "SHOP": "SHOP", "UBER": "UBER",
    "ABNB": "ABNB", "COIN": "COIN", "PLTR": "PLTR", "SNOW": "SNOW", "CRWD": "CRWD",
    "PANW": "PANW", "NOW": "NOW", "INTU": "INTU", "MU": "MU", "AMAT": "AMAT",
    "JPM": "JPM", "BAC": "BAC", "WFC": "WFC", "GS": "GS", "MS": "MS",
    "C": "C", "BLK": "BLK", "SCHW": "SCHW", "AXP": "AXP", "V": "V",
    "MA": "MA", "BRK-B": "BRK-B",
    "UNH": "UNH", "JNJ": "JNJ", "LLY": "LLY", "ABBV": "ABBV", "MRK": "MRK",
    "PFE": "PFE", "TMO": "TMO", "ABT": "ABT", "DHR": "DHR", "BMY": "BMY",
    "AMGN": "AMGN", "GILD": "GILD", "ISRG": "ISRG", "MDT": "MDT",
    "WMT": "WMT", "COST": "COST", "HD": "HD", "MCD": "MCD", "NKE": "NKE",
    "SBUX": "SBUX", "TGT": "TGT", "LOW": "LOW", "DIS": "DIS", "CMCSA": "CMCSA",
    "PEP": "PEP", "KO": "KO", "PG": "PG", "PM": "PM",
    "XOM": "XOM", "CVX": "CVX", "COP": "COP", "SLB": "SLB", "EOG": "EOG",
    "OXY": "OXY", "FCX": "FCX", "NEM": "NEM", "LIN": "LIN",
    "CAT": "CAT", "DE": "DE", "GE": "GE", "HON": "HON", "UPS": "UPS",
    "LMT": "LMT", "RTX": "RTX", "BA": "BA", "NOC": "NOC", "GD": "GD",
    "VZ": "VZ", "T": "T", "TMUS": "TMUS", "NEE": "NEE", "DUK": "DUK",
    "YPFD": "YPFD.BA", "GGAL": "GGAL.BA", "BMA": "BMA.BA", "PAMP": "PAMP.BA",
    "MELI": "MELI", "GLOB": "GLOB", "DESP": "DESP", "LOMA": "LOMA.BA",
    "TX": "TX", "CRESY": "CRESY", "TEO": "TEO", "IRSA": "IRSA",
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
MIN_SCORE_FIABILIDAD = 8.0
TOP_N = 20
W_TECNICO, W_FUND, W_CAT = 0.40, 0.30, 0.30
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot_state_web.json")

# ====================== HELPERS DE ANÁLISIS (reutilizados) ======================
def get_vix():
    try:
        hist = yf.Ticker("^VIX").history(period="5d")
        if hist.empty:
            return None, "N/A"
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
    for url in ["https://api.alternative.me/fng/?limit=1", "https://feargreedchart.com/api/?action=all"]:
        try:
            r = requests.get(url, timeout=8)
            if r.status_code != 200:
                continue
            data = r.json()
            if "data" in data and data["data"]:
                item = data["data"][0]
                return round(float(item.get("value", 50)), 1), item.get("value_classification", "Neutral")
            if "score" in data and isinstance(data["score"], dict):
                s = float(data["score"].get("score", 50))
                if s <= 25: lab = "Extreme Fear"
                elif s <= 45: lab = "Fear"
                elif s <= 55: lab = "Neutral"
                elif s <= 75: lab = "Greed"
                else: lab = "Extreme Greed"
                return round(s, 1), lab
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
                events.append({"name": "FOMC Rate Decision", "date": ds, "days": delta, "impact": "ALTO"})
        except Exception:
            pass
    for m in range(0, 3):
        y, mo = today.year, today.month + m
        if mo > 12: mo -= 12; y += 1
        first = date(y, mo, 1)
        offset = (4 - first.weekday()) % 7
        nfp = first + timedelta(days=offset)
        delta = (nfp - today).days
        if 0 <= delta <= days_ahead:
            events.append({"name": "NFP", "date": nfp.isoformat(), "days": delta, "impact": "ALTO"})
    for m in range(0, 3):
        y, mo = today.year, today.month + m
        if mo > 12: mo -= 12; y += 1
        try:
            cpi = date(y, mo, 13)
            delta = (cpi - today).days
            if 0 <= delta <= days_ahead:
                events.append({"name": "US CPI", "date": cpi.isoformat(), "days": delta, "impact": "ALTO"})
        except Exception:
            pass
    events = sorted(events, key=lambda x: x["days"])
    risk = 0
    for ev in events:
        if ev["days"] <= 1: risk += 4
        elif ev["days"] <= 3: risk += 3
        elif ev["days"] <= 7: risk += 2
        elif ev["days"] <= 14: risk += 1
    risk = min(10, risk)
    label = "RIESGO MACRO ALTO" if risk >= 7 else ("RIESGO MACRO MEDIO" if risk >= 4 else ("RIESGO MACRO BAJO" if risk >= 1 else "SIN EVENTOS CERCANOS"))
    return {"events": events[:6], "risk": risk, "label": label}

@st.cache_data(ttl=21600, show_spinner=False)
def score_fundamental(ticker):
    try:
        info = yf.Ticker(ticker).info
        if not info or len(info) < 5:
            return {"score": 0, "label": "N/D", "reasons": ["Sin datos"]}
        score, reasons = 0.0, []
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
        rev = info.get("revenueGrowth")
        if rev is not None:
            rg = rev * 100
            if rg >= 15: score += 2.0; reasons.append(f"Crecimiento fuerte ({rg:.1f}%)")
            elif rg >= 5: score += 1.2; reasons.append(f"Crecimiento + ({rg:.1f}%)")
            elif rg > 0: score += 0.5
        roe = info.get("returnOnEquity")
        if roe is not None:
            r = roe * 100
            if r >= 20: score += 1.5; reasons.append(f"ROE excelente ({r:.1f}%)")
            elif r >= 12: score += 1.0; reasons.append(f"ROE sólido ({r:.1f}%)")
            elif r >= 5: score += 0.5
        de = info.get("debtToEquity")
        if de is not None:
            if de < 50: score += 0.5
            elif de > 150: score -= 0.5
        score = max(0, min(10, round(score, 1)))
        label = "FUERTE" if score >= 7.5 else ("ACEPTABLE" if score >= 5.5 else ("DÉBIL" if score >= 3.5 else "POBRE"))
        return {"score": score, "label": label, "reasons": reasons[:5]}
    except Exception as e:
        return {"score": 0, "label": "N/D", "reasons": [str(e)[:40]]}

@st.cache_data(ttl=21600, show_spinner=False)
def score_catalysts(ticker):
    try:
        t = yf.Ticker(ticker)
        info = t.info or {}
        score, reasons = 0.0, []
        price = info.get("currentPrice") or info.get("regularMarketPrice")
        target = info.get("targetMeanPrice")
        if price and target and price > 0:
            upside = (target - price) / price * 100
            if upside >= 25: score += 4.0; reasons.append(f"Upside +{upside:.0f}%")
            elif upside >= 15: score += 3.0; reasons.append(f"Upside +{upside:.0f}%")
            elif upside >= 8: score += 2.0; reasons.append(f"Upside +{upside:.0f}%")
            elif upside >= 0: score += 1.0
            else: reasons.append(f"Downside {upside:.0f}%")
        rec = info.get("recommendationMean")
        if rec is not None:
            if rec <= 1.5: score += 3.0; reasons.append(f"Strong Buy ({rec:.1f})")
            elif rec <= 2.2: score += 2.2; reasons.append(f"Buy ({rec:.1f})")
            elif rec <= 2.8: score += 1.2; reasons.append(f"Hold ({rec:.1f})")
        try:
            ts = info.get("earningsTimestamp") or info.get("earningsTimestampStart")
            if ts:
                earn_date = datetime.fromtimestamp(ts, tz=timezone.utc)
                days = (earn_date - datetime.now(timezone.utc)).days
                if 0 <= days <= 7: score += 2.0; reasons.append(f"Earnings en {days}d")
                elif 8 <= days <= 21: score += 1.2; reasons.append(f"Earnings en {days}d")
        except Exception:
            pass
        n_an = info.get("numberOfAnalystOpinions")
        if n_an:
            if n_an >= 20: score += 1.0
            elif n_an >= 10: score += 0.6
        score = max(0, min(10, round(score, 1)))
        label = "ALTO" if score >= 7.5 else ("MEDIO" if score >= 5.5 else ("BAJO" if score >= 3 else "MUY BAJO"))
        return {"score": score, "label": label, "reasons": reasons[:5]}
    except Exception as e:
        return {"score": 0, "label": "N/D", "reasons": [str(e)[:40]]}

def _safe_yf_download(ticker, period="5d", interval="1d", retries=2):
    """Download con reintentos y pausa ante rate-limit / crumb errors."""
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
                time.sleep(0.4)
    return None

def fetch_trending_symbols(limit=25):
    """Obtiene trending con fallback si yf.screen falla (Invalid Crumb / Unauthorized)."""
    trending = {}
    for screener in ["most_actives", "day_gainers"]:
        try:
            resp = yf.screen(screener, count=limit)
            quotes = resp.get("quotes", []) if isinstance(resp, dict) else getattr(resp, "quotes", [])
            for q in quotes:
                sym = q.get("symbol")
                if not sym or not isinstance(sym, str):
                    continue
                if any(x in sym for x in ["^", "="]) or (sym.count("-") > 1 and not sym.endswith(".BA")):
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
                        "source": screener,
                        "pct_change": round(float(pct), 2) if pct else 0,
                        "volume": int(vol) if vol else 0,
                        "rel_volume": round(rel_vol, 2),
                        "price": q.get("regularMarketPrice") or q.get("intradayprice"),
                        "name": q.get("shortName") or q.get("longName") or sym,
                    }
        except Exception:
            continue

    # Fallback: lista popular + % cambio del día vía download
    if len(trending) < 5:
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
                time.sleep(0.15)
            except Exception:
                continue
    return trending

def classify_trending(item):
    pct = item.get("pct_change", 0) or 0
    rel = item.get("rel_volume", 1) or 1
    if pct >= 5 and rel >= 2.0: return "🔥 HOT"
    if pct >= 3 and rel >= 1.5: return "📈 MOMENTUM"
    if rel >= 3.0: return "🔊 HIGH_VOLUME"
    if abs(pct) >= 6: return "⚡ VOLÁTIL"
    if pct >= 1.5: return "📈 MOMENTUM"
    if pct <= -4: return "📉 SELLOFF"
    return "🧊 NORMAL"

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
    """Score de COMPRA corto plazo + detección de VENTA."""
    last, prev = safe_last(df, 1), safe_last(df, 2)
    if last is None or prev is None:
        return {"score": 0, "sell_score": 0, "reasons": ["Datos insuficientes"], "sell_reasons": [], "signal": "NONE"}
    score, sell_score, reasons, sell_reasons = 0, 0, [], []
    above = last["Close"] > last.get("VWAP", last["Close"])
    if above:
        score += 3
        reasons.append("Precio > VWAP")
    else:
        sell_score += 2
        sell_reasons.append("Precio < VWAP")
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
        # Sobrecompra → posible venta
        if pk > 80 and k < d and k > 70:
            sell_score += 4
            sell_reasons.append(f"Stoch cruce sobrecompra (K={k:.1f})")
        elif k > 80:
            sell_score += 2
            sell_reasons.append(f"Stoch alto (K={k:.1f})")
    rsi = last.get("RSI", 50)
    if pd.notna(rsi):
        if rsi > 70:
            sell_score += 2
            sell_reasons.append(f"RSI sobrecompra ({rsi:.0f})")
        elif rsi < 30:
            score += 1
            reasons.append(f"RSI oversold ({rsi:.0f})")
    atr = last.get("ATR", 0)
    entry = round(last["Close"], 4)
    sl = round(last["Close"] - 1.5 * atr, 4) if pd.notna(atr) and atr > 0 else None
    tp = round(last["Close"] + 2.0 * atr, 4) if pd.notna(atr) and atr > 0 else None
    signal = "NONE"
    if score >= 6 and above:
        signal = "LONG"
    elif sell_score >= 6:
        signal = "SHORT/SELL"
    return {
        "score": min(score, 10), "sell_score": min(sell_score, 10),
        "reasons": reasons, "sell_reasons": sell_reasons,
        "entry": entry, "sl": sl, "tp": tp, "signal": signal
    }

def score_mid(df):
    last, prev = safe_last(df, 1), safe_last(df, 2)
    if last is None or prev is None:
        return {"score": 0, "sell_score": 0, "reasons": ["Datos insuficientes"], "sell_reasons": [], "signal": "NONE"}
    score, sell_score, reasons, sell_reasons = 0, 0, [], []
    if pd.notna(last.get("EMA_50")) and last["Close"] > last["EMA_50"]:
        score += 2
        reasons.append("Cierre > EMA50")
    elif pd.notna(last.get("EMA_50")) and last["Close"] < last["EMA_50"]:
        sell_score += 2
        sell_reasons.append("Cierre < EMA50")
    adx = last.get("ADX_14", 0)
    if not (pd.notna(adx) and adx > 25):
        reasons.append("ADX ≤ 25 (lateral)" if pd.notna(adx) else "ADX N/D")
        return {"score": 0, "sell_score": 0, "reasons": reasons, "sell_reasons": sell_reasons, "signal": "NONE"}
    score += 1
    reasons.append(f"ADX={adx:.1f}")
    macd, sig = last.get("MACD_12_26_9", 0), last.get("MACDs_12_26_9", 0)
    pm, ps = prev.get("MACD_12_26_9", 0), prev.get("MACDs_12_26_9", 0)
    if all(pd.notna(x) for x in [macd, sig, pm, ps]):
        # Cruce alcista
        if pm < ps and macd > sig:
            score += 4
            reasons.append("MACD cruce alcista")
        elif macd > sig:
            score += 1
            reasons.append("MACD > señal")
        # Cruce bajista → venta
        if pm > ps and macd < sig:
            sell_score += 4
            sell_reasons.append("MACD cruce bajista")
        elif macd < sig:
            sell_score += 1
            sell_reasons.append("MACD < señal")
    signal = "NONE"
    if score >= 7:
        signal = "LONG"
    elif sell_score >= 6:
        signal = "SHORT/SELL"
    return {
        "score": min(score, 10), "sell_score": min(sell_score, 10),
        "reasons": reasons, "sell_reasons": sell_reasons, "signal": signal
    }

def score_long(df):
    last = safe_last(df, 1)
    if last is None:
        return {"score": 0, "sell_score": 0, "reasons": ["Datos insuficientes"], "sell_reasons": [], "signal": "NONE"}
    score, sell_score, reasons, sell_reasons = 0, 0, [], []
    sma = last.get("SMA_200", 0)
    if pd.notna(sma) and last["Close"] > sma:
        score += 3
        reasons.append("Precio > SMA200")
    elif pd.notna(sma):
        sell_score += 3
        sell_reasons.append("Debajo SMA200")
        reasons.append("Debajo SMA200")
    rsi = last.get("RSI", 50)
    if pd.notna(rsi):
        if rsi < 35:
            score += 3
            reasons.append(f"RSI={rsi:.1f} descuento")
        elif rsi < 45:
            score += 1
            reasons.append(f"RSI={rsi:.1f}")
        elif rsi > 70:
            sell_score += 2
            sell_reasons.append(f"RSI sobrecompra ({rsi:.0f})")
    if len(df) >= 6:
        try:
            if df["Low"].iloc[-1] < df["Low"].iloc[-6] and df["OBV"].iloc[-1] > df["OBV"].iloc[-6]:
                score += 4
                reasons.append("Divergencia OBV alcista")
            if df["High"].iloc[-1] > df["High"].iloc[-6] and df["OBV"].iloc[-1] < df["OBV"].iloc[-6]:
                sell_score += 3
                sell_reasons.append("Divergencia OBV bajista")
        except Exception:
            pass
    signal = "NONE"
    if score >= 6:
        signal = "LONG/DCA"
    elif sell_score >= 6:
        signal = "SELL/EXIT"
    return {
        "score": min(score, 10), "sell_score": min(sell_score, 10),
        "reasons": reasons, "sell_reasons": sell_reasons, "signal": signal
    }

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
            time.sleep(0.05)  # micro-pausa anti rate-limit
        except Exception as e:
            msg = str(e)[:40]
            if "crumb" in msg.lower() or "unauthorized" in msg.lower():
                msg = "Yahoo bloqueó (crumb)"
            results[section] = {"score": 0, "reasons": [msg], "signal": "NONE"}
    return results, round(total / max(valid, 1), 1)

def rec_por_timeframe(section, res):
    score = res.get("score", 0)
    sell_score = res.get("sell_score", 0)
    signal = res.get("signal", "NONE")
    if "SELL" in signal or "SHORT" in signal or sell_score >= 6:
        return "VENDER"
    if section in ["short", "mid"]:
        if score >= 7 and "LONG" in signal:
            return "COMPRAR"
        if score >= 5:
            return "ESPERAR"
        return "EVITAR"
    if score >= 7 and "LONG" in signal:
        return "COMPRAR / DCA"
    if score >= 5:
        return "ESPERAR"
    return "EVITAR"

def composite_reliability(gscore, fund_score, cat_score):
    return round(gscore * W_TECNICO + fund_score * W_FUND + cat_score * W_CAT, 1)

def decide_action(results, fiab, fund_score, cat_score):
    """
    Decisión global:
    - COMPRAR: fiabilidad alta + señales LONG dominantes
    - VENDER: señales de salida en 2+ timeframes o sell_score alto
    - MANTENER: ya en tendencia pero sin nuevo setup de compra fuerte
    - ESPERAR / EVITAR: resto
    """
    buy_votes = 0
    sell_votes = 0
    sell_reasons = []
    buy_reasons = []
    for sec, res in results.items():
        sig = str(res.get("signal", ""))
        if "LONG" in sig:
            buy_votes += 1
        if "SELL" in sig or "SHORT" in sig:
            sell_votes += 1
            sell_reasons.extend(res.get("sell_reasons", [])[:2])
        if res.get("score", 0) >= 6:
            buy_reasons.extend(res.get("reasons", [])[:1])
        if res.get("sell_score", 0) >= 6:
            sell_votes += 1
            sell_reasons.extend(res.get("sell_reasons", [])[:1])

    avg_sell = 0
    n = 0
    for res in results.values():
        avg_sell += res.get("sell_score", 0)
        n += 1
    avg_sell = avg_sell / max(n, 1)

    if sell_votes >= 2 or avg_sell >= 6.5:
        return "VENDER", sell_reasons[:4] or ["Señales técnicas de salida"]
    if fiab >= 8.0 and buy_votes >= 2:
        return "COMPRAR", buy_reasons[:4] or ["Fiabilidad alta + setup técnico"]
    if fiab >= 7.0 and buy_votes >= 1 and fund_score >= 6:
        return "COMPRAR (precaución)", buy_reasons[:3] or ["Setup aceptable"]
    if sell_votes == 1 or avg_sell >= 5:
        return "MANTENER / vigilar salida", sell_reasons[:3] or ["Una señal de debilidad"]
    if fiab >= 5.5:
        return "ESPERAR", ["Sin setup claro todavía"]
    return "EVITAR", ["Fiabilidad baja"]

def analyze_one(name, ticker):
    try:
        results, gscore = analyze(name, ticker)
        fund = score_fundamental(ticker)
        cat = score_catalysts(ticker)
        fiab = composite_reliability(gscore, fund["score"], cat["score"])
        action, action_reasons = decide_action(results, fiab, fund["score"], cat["score"])
        sell_scores = [r.get("sell_score", 0) for r in results.values()]
        avg_sell = round(sum(sell_scores) / max(len(sell_scores), 1), 1)
        return {
            "name": name, "ticker": ticker, "results": results, "gscore": gscore,
            "fund": fund, "cat": cat, "fiabilidad": fiab,
            "action": action, "action_reasons": action_reasons,
            "sell_score": avg_sell, "error": None
        }
    except Exception as e:
        return {
            "name": name, "ticker": ticker, "results": {}, "gscore": 0,
            "fund": {"score": 0, "label": "N/D", "reasons": []},
            "cat": {"score": 0, "label": "N/D", "reasons": []},
            "fiabilidad": 0, "action": "EVITAR", "action_reasons": [],
            "sell_score": 0, "error": str(e)[:60]
        }

# ====================== UI ======================
st.title("📈 Bot Algorítmico de Trading")
st.caption("Análisis masivo · Top 20 por fiabilidad ≥ 8 · Acciones populares clasificadas · Auto-refresh 5 min")

# Session state
if "last_results" not in st.session_state:
    st.session_state.last_results = None
if "last_trending" not in st.session_state:
    st.session_state.last_trending = None
if "last_scan_time" not in st.session_state:
    st.session_state.last_scan_time = None
if "sentiment" not in st.session_state:
    st.session_state.sentiment = None
if "macro" not in st.session_state:
    st.session_state.macro = None
if "auto_scan_count" not in st.session_state:
    st.session_state.auto_scan_count = 0

with st.sidebar:
    st.header("⚙️ Configuración")
    auto_refresh = st.checkbox("🔄 Auto-refresh cada 5 min", value=True)
    min_fiab = st.slider("Umbral fiabilidad", 6.0, 9.5, float(MIN_SCORE_FIABILIDAD), 0.5)
    top_n = st.slider("Cantidad Top N", 10, 30, TOP_N, 5)
    max_workers = st.slider("Workers paralelos", 2, 8, 4)
    incluir_trending_extra = st.checkbox("Analizar trending extras", value=True)
    st.markdown("---")
    st.markdown(f"**Universo base:** {len(SYMBOLS)} acciones")
    st.markdown("**Pesos fiabilidad:**")
    st.markdown(f"- Técnico {int(W_TECNICO*100)}%")
    st.markdown(f"- Fundamental {int(W_FUND*100)}%")
    st.markdown(f"- Catalizadores {int(W_CAT*100)}%")
    st.markdown("---")
    run_btn = st.button("🚀 Ejecutar scan ahora", type="primary", use_container_width=True)
    st.caption("El scan completo puede tardar 1–3 minutos. Si Yahoo bloquea (Invalid Crumb), esperá unos minutos o bajá workers.")

# Auto-refresh trigger
refresh_count = 0
if auto_refresh and st_autorefresh is not None:
    refresh_count = st_autorefresh(interval=REFRESH_MS, key="auto_refresh_5min")
elif auto_refresh and st_autorefresh is None:
    st.sidebar.warning("Instalá: pip install streamlit-autorefresh")

# Disparar scan automático en el primer load o en cada refresh
need_auto_scan = False
if auto_refresh:
    if st.session_state.last_scan_time is None:
        need_auto_scan = True
    elif refresh_count > st.session_state.auto_scan_count:
        need_auto_scan = True
        st.session_state.auto_scan_count = refresh_count

if run_btn or need_auto_scan:
    trigger = "manual" if run_btn else "auto-refresh 5 min"
    progress = st.progress(0, text=f"Iniciando scan ({trigger})...")
    status = st.empty()

    # Sentimiento + macro
    status.info("Obteniendo sentimiento de mercado y eventos macro...")
    vix_val, vix_regime = get_vix()
    fg_val, fg_label = get_fear_greed()
    sentiment = sentiment_bias(vix_regime, fg_label)
    macro = get_macro_events()
    st.session_state.sentiment = {
        "vix_val": vix_val, "vix_regime": vix_regime,
        "fg_val": fg_val, "fg_label": fg_label, **sentiment
    }
    st.session_state.macro = macro
    progress.progress(10, text="Sentimiento OK")

    # Trending
    status.info("Detectando acciones populares / trending...")
    trending_raw = fetch_trending_symbols(limit=25)
    trending_list = []
    for sym, data in trending_raw.items():
        data["class"] = classify_trending(data)
        data["symbol"] = sym
        trending_list.append(data)
    rank_order = {"🔥 HOT": 0, "📈 MOMENTUM": 1, "🔊 HIGH_VOLUME": 2, "⚡ VOLÁTIL": 3, "📉 SELLOFF": 4, "🧊 NORMAL": 5}
    trending_list.sort(key=lambda x: (rank_order.get(x["class"], 9), -x.get("rel_volume", 0)))
    st.session_state.last_trending = trending_list
    progress.progress(20, text=f"Trending: {len(trending_list)} detectados")

    # Universo
    extra = []
    if incluir_trending_extra:
        for t in trending_list[:12]:
            sym = t["symbol"]
            if sym not in SYMBOLS:
                extra.append((sym, sym))
    universe = list(SYMBOLS.items()) + extra
    status.info(f"Analizando {len(universe)} tickers en paralelo...")

    all_results = []
    done = 0
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(analyze_one, n, t): n for n, t in universe}
        for fut in as_completed(futures):
            res = fut.result()
            all_results.append(res)
            done += 1
            pct = 20 + int(70 * done / len(universe))
            progress.progress(min(pct, 90), text=f"Analizados {done}/{len(universe)} — {res['name']}")

    # Ranking
    candidates = []
    for r in all_results:
        short_rec = rec_por_timeframe("short", r["results"].get("short", {"score": 0, "signal": "NONE"}))
        mid_rec = rec_por_timeframe("mid", r["results"].get("mid", {"score": 0, "signal": "NONE"}))
        long_rec = rec_por_timeframe("long", r["results"].get("long", {"score": 0, "signal": "NONE"}))
        candidates.append({
            "name": r["name"],
            "ticker": r["ticker"],
            "fiabilidad": r["fiabilidad"],
            "gscore": r["gscore"],
            "fund_score": r["fund"]["score"],
            "fund_label": r["fund"]["label"],
            "cat_score": r["cat"]["score"],
            "cat_label": r["cat"]["label"],
            "short": short_rec,
            "mid": mid_rec,
            "long": long_rec,
            "action": r.get("action", "ESPERAR"),
            "action_reasons": r.get("action_reasons", []),
            "sell_score": r.get("sell_score", 0),
            "fund_reasons": r["fund"].get("reasons", []),
            "cat_reasons": r["cat"].get("reasons", []),
            "results": r["results"],
        })

    high = [c for c in candidates if c["fiabilidad"] >= min_fiab]
    high.sort(key=lambda x: (-x["fiabilidad"], -x["gscore"]))
    top = high[:top_n]
    # Señales de venta (aunque no estén en top por fiabilidad de compra)
    sells = [c for c in candidates if "VENDER" in str(c.get("action", ""))]
    sells.sort(key=lambda x: -x.get("sell_score", 0))
    rest = sorted([c for c in candidates if c not in top], key=lambda x: -x["fiabilidad"])[:15]

    st.session_state.last_results = {"top": top, "rest": rest, "all": candidates, "sells": sells}
    st.session_state.last_scan_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    progress.progress(100, text="Scan completado")
    n_buy = sum(1 for c in top if "COMPRAR" in str(c.get("action", "")))
    n_sell = len(sells)
    status.success(f"Scan listo — Top {len(top)} | Señales COMPRAR: {n_buy} | Señales VENDER: {n_sell}")
    time.sleep(0.4)
    progress.empty()
    status.empty()

# ====================== DASHBOARD ======================
col1, col2, col3, col4 = st.columns(4)

sent = st.session_state.sentiment
macro = st.session_state.macro

with col1:
    if sent:
        st.metric("VIX", f"{sent['vix_val'] or 'N/A'}", sent.get("vix_regime", ""))
    else:
        st.metric("VIX", "—")
with col2:
    if sent:
        st.metric("Fear & Greed", f"{sent['fg_val'] or 'N/A'}", sent.get("fg_label", ""))
    else:
        st.metric("Fear & Greed", "—")
with col3:
    if sent:
        st.metric("Sesgo", sent.get("overall", "—"))
    else:
        st.metric("Sesgo", "—")
with col4:
    if macro:
        st.metric("Riesgo Macro", f"{macro['risk']}/10", macro.get("label", ""))
    else:
        st.metric("Riesgo Macro", "—")

if st.session_state.last_scan_time:
    st.caption(f"Último scan: {st.session_state.last_scan_time}")

# Trending
st.subheader("🔥 Acciones populares / trending")
if st.session_state.last_trending:
    tdf = pd.DataFrame([
        {
            "Símbolo": t["symbol"],
            "Clase": t["class"],
            "% Día": t["pct_change"],
            "Vol Rel": t.get("rel_volume", 0),
            "Fuente": t.get("source", ""),
            "Nombre": t.get("name", "")[:40],
        }
        for t in st.session_state.last_trending[:20]
    ])
    st.dataframe(
        tdf.style.format({"% Día": "{:+.1f}%", "Vol Rel": "{:.1f}x"}).apply(
            lambda s: ["background-color: #14532d" if "HOT" in str(v) or "MOMENTUM" in str(v)
                       else ("background-color: #7f1d1d" if "SELLOFF" in str(v) else "")
                       for v in s], axis=1, subset=["Clase"]
        ),
        use_container_width=True,
        hide_index=True,
    )
else:
    st.info("Ejecutá un scan para ver las acciones populares.")

# Alertas COMPRAR / VENDER
st.subheader("🔔 Alertas de compra y venta")
if st.session_state.last_results:
    buys = [c for c in st.session_state.last_results.get("top", []) if "COMPRAR" in str(c.get("action", ""))]
    sells = st.session_state.last_results.get("sells", [])
    a1, a2 = st.columns(2)
    with a1:
        st.markdown("**🟢 Señales COMPRAR**")
        if buys:
            bdf = pd.DataFrame([
                {"Activo": c["name"], "Fiab.": c["fiabilidad"], "Acción": c["action"],
                 "Motivo": " · ".join(c.get("action_reasons", [])[:2])}
                for c in buys
            ])
            st.dataframe(bdf, use_container_width=True, hide_index=True)
        else:
            st.caption("Ninguna señal fuerte de compra en este scan.")
    with a2:
        st.markdown("**🔴 Señales VENDER**")
        if sells:
            sdf = pd.DataFrame([
                {"Activo": c["name"], "Sell score": c.get("sell_score", 0), "Acción": c["action"],
                 "Motivo": " · ".join(c.get("action_reasons", [])[:2])}
                for c in sells[:15]
            ])
            st.dataframe(sdf, use_container_width=True, hide_index=True)
        else:
            st.caption("Ninguna señal fuerte de venta en este scan.")
else:
    st.info("Ejecutá un scan para ver alertas de compra/venta.")

# Top N
st.subheader(f"★ Top {top_n} por fiabilidad (≥ {min_fiab})")
if st.session_state.last_results and st.session_state.last_results["top"]:
    top = st.session_state.last_results["top"]
    tdf = pd.DataFrame([
        {
            "#": i,
            "Activo": c["name"],
            "Acción": c.get("action", "—"),
            "Fiabilidad": c["fiabilidad"],
            "Técnico": c["gscore"],
            "Fund": c["fund_score"],
            "Cat": c["cat_score"],
            "Short": c["short"],
            "Mid": c["mid"],
            "Long": c["long"],
        }
        for i, c in enumerate(top, 1)
    ])
    st.dataframe(
        tdf.style.format({
            "Fiabilidad": "{:.1f}",
            "Técnico": "{:.1f}",
            "Fund": "{:.1f}",
            "Cat": "{:.1f}",
        }).background_gradient(subset=["Fiabilidad"], cmap="Greens"),
        use_container_width=True,
        hide_index=True,
    )

    with st.expander("Ver detalle de cada activo del Top"):
        for c in top:
            st.markdown(f"### {c['name']} — **{c.get('action', '—')}** · Fiabilidad {c['fiabilidad']}/10")
            c1, c2, c3 = st.columns(3)
            c1.markdown(f"**Técnico:** {c['gscore']}/10")
            c2.markdown(f"**Fundamental:** {c['fund_score']}/10 ({c['fund_label']})")
            c3.markdown(f"**Catalizadores:** {c['cat_score']}/10 ({c['cat_label']})")
            st.markdown(f"Short: `{c['short']}` · Mid: `{c['mid']}` · Long: `{c['long']}`")
            if c.get("action_reasons"):
                st.caption("Motivo acción: " + " · ".join(c["action_reasons"][:4]))
            if c.get("fund_reasons"):
                st.caption("Fund: " + " · ".join(c["fund_reasons"][:4]))
            if c.get("cat_reasons"):
                st.caption("Cat: " + " · ".join(c["cat_reasons"][:4]))
            st.divider()
else:
    st.info("Todavía no hay Top. Ejecutá un scan.")

# Resto
if st.session_state.last_results and st.session_state.last_results["rest"]:
    with st.expander("Siguiente nivel (fuera del Top)"):
        rest = st.session_state.last_results["rest"]
        rdf = pd.DataFrame([
            {
                "Activo": c["name"],
                "Acción": c.get("action", "—"),
                "Fiabilidad": c["fiabilidad"],
                "Técnico": c["gscore"],
                "Fund": c["fund_score"],
                "Cat": c["cat_score"],
                "Short": c["short"],
                "Mid": c["mid"],
                "Long": c["long"],
            }
            for c in rest
        ])
        st.dataframe(rdf, use_container_width=True, hide_index=True)

# Macro events
if macro and macro.get("events"):
    with st.expander("Eventos macro próximos"):
        for ev in macro["events"]:
            st.markdown(f"- **{ev['date']}** ({ev['days']}d) · {ev['impact']} · {ev['name']}")

st.markdown("---")
st.caption("⚠️ Esto NO es consejo financiero. Solo análisis técnico + fundamental + sentimiento automatizado.")
st.caption("Si ves errores `Invalid Crumb` / `Unauthorized` de Yahoo: bajá workers a 2–3, esperá 2–5 min y volvé a escanear. También podés borrar la caché de yfinance (~/.cache/py-yfinance).")
