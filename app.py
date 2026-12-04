import streamlit as st
import pandas as pd
import requests

st.set_page_config(page_title="VIP Crypto AI Dashboard", page_icon="📈", layout="wide")
st.title("📈 VIP Crypto Market & Paper Trading Dashboard")
st.caption("Live public market data • Technical indicators • Simulated paper portfolio only")

@st.cache_data(ttl=60)
def load_klines(symbol, interval, limit):
    url = "https://api.binance.com/api/v3/klines"
    r = requests.get(url, params={"symbol": symbol, "interval": interval, "limit": limit}, timeout=15)
    r.raise_for_status()
    rows = r.json()
    df = pd.DataFrame(rows, columns=["time","open","high","low","close","volume","close_time","quote_volume","trades","tb_base","tb_quote","ignore"])
    for c in ["open","high","low","close","volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["time"] = pd.to_datetime(df["time"], unit="ms")
    return df

def indicators(df):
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
    symbol = st.selectbox("Market", ["BTCUSDT","ETHUSDT","BNBUSDT","SOLUSDT","XRPUSDT","ADAUSDT","DOGEUSDT"])
    interval = st.selectbox("Timeframe", ["5m","15m","1h","4h","1d"], index=2)
    limit = st.slider("Candles", 100, 500, 200, 50)
    st.caption("Data source: Binance public market API")

try:
    df = indicators(load_klines(symbol, interval, limit))
    last = df.iloc[-1]
    prev = df.iloc[-2]
    change = (last.close / prev.close - 1) * 100
    c1,c2,c3,c4 = st.columns(4)
    c1.metric("Last price", f"${last.close:,.4f}", f"{change:.2f}%")
    c2.metric("RSI (14)", f"{last.RSI:.1f}")
    c3.metric("EMA 20", f"${last.EMA20:,.4f}")
    c4.metric("EMA 50", f"${last.EMA50:,.4f}")

    trend_up = last.EMA20 > last.EMA50
    momentum_up = last.MACD > last.Signal
    if last.RSI < 30 and trend_up and momentum_up:
        signal = "Potential bullish setup"
    elif last.RSI > 70 and (not trend_up) and (not momentum_up):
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
    chart = df.set_index("time")[["close","EMA20","EMA50","BB_upper","BB_lower"]]
    st.line_chart(chart)

    st.subheader("Recent market data")
    st.dataframe(df[["time","open","high","low","close","volume","RSI","MACD"]].tail(20), use_container_width=True)

    st.divider()
    st.subheader("Paper trading calculator")
    st.write("This section only calculates a hypothetical trade. It does not place orders.")
    a,b,c = st.columns(3)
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
    st.error("Market data could not be loaded. Please try again in a moment.")
    st.caption(str(e))

st.warning("Safety: This version has no exchange login, no API keys, and no live trading. Never commit exchange secrets to GitHub.")
