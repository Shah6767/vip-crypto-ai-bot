import streamlit as st
import pandas as pd
import requests

st.set_page_config(page_title="VIP Crypto AI Dashboard", page_icon="📈", layout="wide")
st.title("📈 VIP Crypto Market & Paper Trading Dashboard")
st.caption("Live public market data • Technical indicators • Simulated paper portfolio only")

BINANCE_URLS = [
    "https://api.binance.com/api/v3/klines",
    "https://api1.binance.com/api/v3/klines",
    "https://api2.binance.com/api/v3/klines",
    "https://api3.binance.com/api/v3/klines",
]
KRAKEN_PAIRS = {
    "BTCUSDT": "XBTUSD", "ETHUSDT": "ETHUSD", "BNBUSDT": "BNBUSD",
    "SOLUSDT": "SOLUSD", "XRPUSDT": "XRPUSD", "ADAUSDT": "ADAUSD",
    "DOGEUSDT": "DOGEUSD",
}
INTERVALS = {"5m": ("5m", 5), "15m": ("15m", 15), "1h": ("1h", 60), "4h": ("4h", 240), "1d": ("1d", 1440)}

def normalize_binance(rows):
    cols = ["time", "open", "high", "low", "close", "volume", "close_time",
            "quote_volume", "trades", "tb_base", "tb_quote", "ignore"]
    df = pd.DataFrame(rows, columns=cols)
    df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True).dt.tz_convert(None)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df[["time", "open", "high", "low", "close", "volume"]].dropna()

def load_kraken(symbol, interval, limit):
    pair = KRAKEN_PAIRS[symbol]
    minutes = INTERVALS[interval][1]
    url = "https://api.kraken.com/0/public/OHLC"
    response = requests.get(url, params={"pair": pair, "interval": minutes}, timeout=12,
                            headers={"User-Agent": "VIP-Crypto-Dashboard/1.0"})
    response.raise_for_status()
    payload = response.json()
    if payload.get("error"):
        raise RuntimeError("; ".join(payload["error"]))
    result = payload.get("result", {})
    keys = [k for k in result if k != "last"]
    if not keys:
        raise RuntimeError("Kraken returned no candle data")
    rows = result[keys[0]][-limit:]
    df = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close", "vwap", "volume", "count"])
    df["time"] = pd.to_datetime(pd.to_numeric(df["time"]), unit="s", utc=True).dt.tz_convert(None)
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df[["time", "open", "high", "low", "close", "volume"]].dropna()

@st.cache_data(ttl=45, show_spinner=False)
def load_klines(symbol, interval, limit):
    errors = []
    for url in BINANCE_URLS:
        try:
            r = requests.get(url, params={"symbol": symbol, "interval": interval, "limit": limit},
                             timeout=10, headers={"User-Agent": "VIP-Crypto-Dashboard/1.0"})
            r.raise_for_status()
            df = normalize_binance(r.json())
            if len(df) >= 60:
                return df.tail(limit), "Binance"
            errors.append("Binance: insufficient candles")
        except Exception as exc:
            errors.append(f"{url.split('/')[2]}: {str(exc)[:180]}")
    try:
        df = load_kraken(symbol, interval, limit)
        if len(df) >= 60:
            return df.tail(limit), "Kraken (automatic backup)"
        errors.append("Kraken: insufficient candles")
    except Exception as exc:
        errors.append(f"Kraken: {str(exc)[:180]}")
    raise RuntimeError("All public market-data sources failed. " + " | ".join(errors))

def indicators(df):
    df = df.copy()
    close = df["close"]
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, 1e-12)
    df["RSI"] = 100 - (100 / (1 + rs))
    df["EMA20"] = close.ewm(span=20, adjust=False).mean()
    df["EMA50"] = close.ewm(span=50, adjust=False).mean()
    fast = close.ewm(span=12, adjust=False).mean()
    slow = close.ewm(span=26, adjust=False).mean()
    df["MACD"] = fast - slow
    df["Signal"] = df["MACD"].ewm(span=9, adjust=False).mean()
    df["BB_mid"] = close.rolling(20).mean()
    std = close.rolling(20).std()
    df["BB_upper"] = df["BB_mid"] + 2 * std
    df["BB_lower"] = df["BB_mid"] - 2 * std
    return df

with st.sidebar:
    st.header("Settings")
    symbol = st.selectbox("Market", list(KRAKEN_PAIRS))
    interval = st.selectbox("Timeframe", list(INTERVALS), index=2)
    limit = st.slider("Candles", 100, 500, 200, 50)
    st.caption("Primary: Binance • Automatic backup: Kraken")
    if st.button("Refresh market data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

try:
    with st.spinner("Loading live market data…"):
        raw_df, data_source = load_klines(symbol, interval, limit)
    df = indicators(raw_df)
    if len(df) < 2:
        st.error("Not enough market candles returned. Please refresh.")
        st.stop()
    last = df.iloc[-1]
    prev = df.iloc[-2]
    change = (last["close"] / prev["close"] - 1) * 100
    st.caption(f"Data source: {data_source} • Last candle: {last['time']} UTC")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Last price", f"${last.close:,.4f}", f"{change:.2f}%")
    c2.metric("RSI (14)", f"{last['RSI']:.1f}")
    c3.metric("EMA 20", f"${last['EMA20']:,.4f}")
    c4.metric("EMA 50", f"${last['EMA50']:,.4f}")

    trend_up = last["EMA20"] > last["EMA50"]
    momentum_up = last["MACD"] > last["Signal"]
    if last["RSI"] < 30 and trend_up and momentum_up:
        signal = "Potential bullish setup"
    elif last["RSI"] > 70 and (not trend_up) and (not momentum_up):
        signal = "Potential bearish setup"
    elif trend_up and momentum_up:
        signal = "Bullish momentum (not a guarantee)"
    elif (not trend_up) and (not momentum_up):
        signal = "Bearish momentum (not a guarantee)"
    else:
        signal = "Mixed / wait for confirmation"
    st.subheader("Rule-based market assessment")
    st.info(signal)
    st.caption("Educational indicator output only. It is not an AI prediction or a guarantee of profit.")

    st.subheader("Price chart")
    chart = df.set_index("time")[["close", "EMA20", "EMA50", "BB_upper", "BB_lower"]]
    st.line_chart(chart)

    st.subheader("Recent market data")
    st.dataframe(df[["time", "open", "high", "low", "close", "volume", "RSI", "MACD"]].tail(20),
                 use_container_width=True)

    st.divider()
    st.subheader("Paper trading calculator")
    st.write("This section only calculates a hypothetical trade. It does not place orders.")
    a, b, c = st.columns(3)
    with a:
        cash = st.number_input("Paper cash (USDT)", min_value=10.0, value=1000.0, step=50.0)
    with b:
        allocation = st.slider("Allocation (%)", 1, 50, 10)
    with c:
        stop = st.slider("Stop-loss (%)", 1, 20, 5)
    amount = cash * allocation / 100
    st.write(f"Hypothetical position size: **{amount:.2f} USDT**")
    st.write(f"Estimated stop-loss amount: **{amount * stop / 100:.2f} USDT**")
    st.caption("Fees, slippage, liquidity, taxes and execution differences are not included.")
except Exception as e:
    st.error("Live market data could not be loaded from either provider.")
    with st.expander("Technical details"):
        st.code(str(e))
    st.info("Use the Refresh market data button to retry. No trade has been placed.")

st.warning("Safety: This version has no exchange login, no API keys, and no live trading. Never commit exchange secrets to GitHub.")
