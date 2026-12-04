import streamlit as st
import pandas as pd
import ccxt
import time
from datetime import datetime, timezone

st.set_page_config(page_title="VIP Crypto Trading Terminal", page_icon="⚡", layout="wide")
st.title("⚡ VIP Crypto Trading Terminal")
st.caption("Multi-exchange • Market scanner • Paper portfolio • Manual execution controls")

EXCHANGES = ["binance", "bybit", "okx", "kucoin", "gateio", "bitget", "kraken"]
DEFAULT_MARKETS = ["BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT", "XRP/USDT", "ADA/USDT", "DOGE/USDT"]

def make_exchange(exchange_id, key="", secret="", password=""):
    cls = getattr(ccxt, exchange_id)
    config = {"enableRateLimit": True, "timeout": 15000}
    if key and secret:
        config.update({"apiKey": key, "secret": secret})
    if password:
        config["password"] = password
    return cls(config)

def fetch_ticker(exchange, symbol):
    return exchange.fetch_ticker(symbol)

def get_signal(exchange, symbol, timeframe="1h"):
    candles = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=100)
    df = pd.DataFrame(candles, columns=["time","open","high","low","close","volume"])
    close = df["close"]
    ema20 = close.ewm(span=20, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, 1e-12)
    rsi = 100 - 100 / (1 + rs)
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    macd_sig = macd.ewm(span=9, adjust=False).mean()
    if ema20.iloc[-1] > ema50.iloc[-1] and macd.iloc[-1] > macd_sig.iloc[-1] and 35 < rsi.iloc[-1] < 68:
        signal = "BUY"
    elif ema20.iloc[-1] < ema50.iloc[-1] and macd.iloc[-1] < macd_sig.iloc[-1] and rsi.iloc[-1] > 32:
        signal = "SELL"
    else:
        signal = "WAIT"
    return {"symbol": symbol, "price": float(close.iloc[-1]), "rsi": float(rsi.iloc[-1]),
            "ema20": float(ema20.iloc[-1]), "ema50": float(ema50.iloc[-1]), "signal": signal, "df": df}

if "cash" not in st.session_state: st.session_state.cash = 1000.0
if "positions" not in st.session_state: st.session_state.positions = []
if "history" not in st.session_state: st.session_state.history = []
if "exchange_id" not in st.session_state: st.session_state.exchange_id = "binance"
if "connected_exchange" not in st.session_state: st.session_state.connected_exchange = None
if "last_scan" not in st.session_state: st.session_state.last_scan = []

with st.sidebar:
    st.header("Exchange connection")
    exchange_id = st.selectbox("Exchange", EXCHANGES, index=EXCHANGES.index(st.session_state.exchange_id))
    st.session_state.exchange_id = exchange_id
    api_key = st.text_input("API Key", type="password", help="Enter only your trading/read API key. Never enable withdrawals.")
    api_secret = st.text_input("API Secret", type="password")
    api_password = st.text_input("Passphrase (if required)", type="password")
    if st.button("Connect / Test exchange", use_container_width=True):
        try:
            ex = make_exchange(exchange_id, api_key, api_secret, api_password)
            markets = ex.load_markets()
            ticker = ex.fetch_ticker("BTC/USDT")
            st.session_state.connected_exchange = {"id": exchange_id, "key": api_key, "secret": api_secret, "password": api_password}
            st.success(f"Connected. BTC/USDT: {ticker.get('last')}")
        except Exception as e:
            st.error(f"Connection failed: {str(e)[:250]}")
    st.caption("Keys stay in this active app session; do not share screenshots containing credentials.")
    st.divider()
    mode = st.radio("Trading mode", ["Paper trading (safe)", "Live trading"], index=0)
    live_ack = st.checkbox("I understand live orders use real money", value=False, disabled=(mode != "Live trading"))
    st.warning("API key must have trading permission only. Disable withdrawals. Start with tiny size.")

exchange = None
if st.session_state.connected_exchange:
    try:
        c = st.session_state.connected_exchange
        exchange = make_exchange(c["id"], c["key"], c["secret"], c["password"])
    except Exception:
        exchange = None

tabs = st.tabs(["Overview & Scanner", "Trade", "Portfolio", "Trade history", "Risk & Help"])
with tabs[0]:
    st.subheader("Market scanner")
    col1, col2 = st.columns([2,1])
    with col1:
        symbols_text = st.text_input("Markets (comma separated)", value=", ".join(DEFAULT_MARKETS))
    with col2:
        timeframe = st.selectbox("Timeframe", ["5m","15m","1h","4h","1d"], index=2)
    scan_btn = st.button("Scan markets", type="primary")
    if scan_btn:
        try:
            public_ex = exchange if exchange else make_exchange(exchange_id)
            rows = []
            with st.spinner("Scanning markets..."):
                for sym in [s.strip() for s in symbols_text.split(",") if s.strip()][:20]:
                    try:
                        r = get_signal(public_ex, sym, timeframe)
                        rows.append({k:r[k] for k in ["symbol","price","rsi","ema20","ema50","signal"]})
                    except Exception as e:
                        rows.append({"symbol":sym,"price":None,"rsi":None,"ema20":None,"ema50":None,"signal":f"Error: {str(e)[:70]}"})
            st.session_state.last_scan = rows
        except Exception as e:
            st.error(str(e))
    if st.session_state.last_scan:
        st.dataframe(pd.DataFrame(st.session_state.last_scan), use_container_width=True, hide_index=True)
        st.caption("Signals are simple technical rules, not guaranteed predictions. Scanner does not place orders.")
    else:
        st.info("Press Scan markets to fetch current prices and technical signals.")
    st.subheader("Selected market chart")
    chart_symbol = st.selectbox("Chart market", [s.strip() for s in symbols_text.split(",") if s.strip()] or DEFAULT_MARKETS)
    if st.button("Load chart"):
        try:
            pub = exchange if exchange else make_exchange(exchange_id)
            d = get_signal(pub, chart_symbol, timeframe)["df"]
            d["EMA20"] = d["close"].ewm(span=20, adjust=False).mean()
            d["EMA50"] = d["close"].ewm(span=50, adjust=False).mean()
            d["time"] = pd.to_datetime(d["time"], unit="ms")
            st.line_chart(d.set_index("time")[["close","EMA20","EMA50"]])
        except Exception as e: st.error(f"Chart error: {e}")

with tabs[1]:
    st.subheader("Place an order")
    st.write(f"Current mode: **{mode}**")
    a,b,c = st.columns(3)
    with a: symbol = st.text_input("Trading pair", "BTC/USDT", key="order_symbol").upper().replace("-", "/")
    with b: side = st.selectbox("Side", ["buy","sell"])
    with c: amount = st.number_input("Amount (base coin)", min_value=0.000001, value=0.001, format="%.6f")
    stop_pct = st.number_input("Stop-loss % (paper monitoring)", min_value=0.0, max_value=50.0, value=2.0, step=0.5)
    take_pct = st.number_input("Take-profit % (paper monitoring)", min_value=0.0, max_value=200.0, value=4.0, step=0.5)
    if st.button("Get current price"):
        try:
            pub = exchange if exchange else make_exchange(exchange_id)
            st.session_state.order_price = float(pub.fetch_ticker(symbol)["last"])
        except Exception as e: st.error(str(e))
    price = st.number_input("Order price (market estimate)", min_value=0.0, value=float(st.session_state.get("order_price", 0.0)), format="%.8f")
    if st.button("BUY / SELL", type="primary"):
        if price <= 0:
            st.error("First get a valid current price.")
        elif mode == "Paper trading (safe)":
            cost = amount * price
            if side == "buy":
                if cost > st.session_state.cash: st.error("Not enough paper cash.")
                else:
                    st.session_state.cash -= cost
                    st.session_state.positions.append({"time":datetime.now(timezone.utc).isoformat(),"symbol":symbol,"side":"buy","amount":amount,"entry":price,"stop":price*(1-stop_pct/100),"take":price*(1+take_pct/100)})
                    st.session_state.history.append({"time":datetime.now(timezone.utc).isoformat(),"symbol":symbol,"side":"BUY","amount":amount,"price":price,"mode":"PAPER","result":"Filled"})
                    st.success("Paper BUY filled.")
            else:
                matching = next((p for p in st.session_state.positions if p["symbol"]==symbol and p["side"]=="buy" and p["amount"]>=amount),None)
                if not matching: st.error("No matching paper position to sell.")
                else:
                    pnl=(price-matching["entry"])*amount
                    matching["amount"]-=amount
                    st.session_state.cash += amount*price
                    st.session_state.history.append({"time":datetime.now(timezone.utc).isoformat(),"symbol":symbol,"side":"SELL","amount":amount,"price":price,"mode":"PAPER","result":f"Realized P/L {pnl:.4f} USDT"})
                    st.success(f"Paper SELL filled. Realized P/L: {pnl:.4f} USDT")
                    if matching["amount"] < 1e-9: st.session_state.positions.remove(matching)
        elif not (exchange and live_ack):
            st.error("For live trading, connect the exchange and tick the live-money confirmation.")
        else:
            try:
                if side == "buy":
                    order = exchange.create_market_buy_order(symbol, amount)
                else:
                    order = exchange.create_market_sell_order(symbol, amount)
                st.session_state.history.append({"time":datetime.now(timezone.utc).isoformat(),"symbol":symbol,"side":side.upper(),"amount":amount,"price":price,"mode":"LIVE","result":str(order.get("id","Order sent"))})
                st.success(f"Live order submitted. Exchange order ID: {order.get('id','see exchange order history')}")
            except Exception as e: st.error(f"Exchange rejected order: {e}")
    st.caption("Live order button sends a market order. Software stop-loss/take-profit fields apply only to paper positions; use exchange-native protective orders for live trades.")

with tabs[2]:
    st.subheader("Portfolio")
    st.metric("Paper cash (USDT)", f"{st.session_state.cash:,.2f}")
    if st.session_state.positions:
        st.dataframe(pd.DataFrame(st.session_state.positions), use_container_width=True)
        if st.button("Refresh paper stop/take checks"):
            try:
                pub=exchange if exchange else make_exchange(exchange_id)
                for p in list(st.session_state.positions):
                    px=float(pub.fetch_ticker(p["symbol"])["last"])
                    if px <= p["stop"] or px >= p["take"]:
                        proceeds=p["amount"]*px
                        pnl=(px-p["entry"])*p["amount"]
                        st.session_state.cash += proceeds
                        st.session_state.history.append({"time":datetime.now(timezone.utc).isoformat(),"symbol":p["symbol"],"side":"AUTO EXIT","amount":p["amount"],"price":px,"mode":"PAPER","result":f"Stop/target exit; P/L {pnl:.4f} USDT"})
                        st.session_state.positions.remove(p)
                        st.warning(f"{p['symbol']} paper position exited at {px}")
            except Exception as e: st.error(str(e))
    else: st.info("No open paper positions.")
    if exchange and st.session_state.connected_exchange and st.session_state.connected_exchange["key"]:
        if st.button("Load exchange balance"):
            try:
                bal=exchange.fetch_balance()
                rows=[{"asset":k,"free":v.get("free"),"used":v.get("used"),"total":v.get("total")} for k,v in bal.items() if isinstance(v,dict) and (v.get("total") or 0)>0]
                st.dataframe(pd.DataFrame(rows),use_container_width=True)
            except Exception as e: st.error(f"Balance unavailable: {e}")

with tabs[3]:
    st.subheader("Order history")
    if st.session_state.history:
        st.dataframe(pd.DataFrame(st.session_state.history).iloc[::-1],use_container_width=True,hide_index=True)
    else: st.info("No orders yet.")
    if st.button("Reset paper account"):
        st.session_state.cash=1000.0
        st.session_state.positions=[]
        st.session_state.history=[]
        st.success("Paper account reset to 1,000 USDT.")

with tabs[4]:
    st.subheader("Risk controls and important limits")
    st.markdown("""
- Start in **Paper trading**. It uses live prices but simulated fills.
- The scanner uses EMA20/EMA50, RSI and MACD rules; it is not an AI profit predictor.
- Live orders require an exchange connection and a separate live-money confirmation.
- This version does not run unattended in the background; the app must be open for you to interact with it.
- Paper stop/target checks happen only when you press the check button. They are not exchange-side orders.
- Never enable withdrawals on API keys. Use IP restrictions and the smallest possible trading permissions.
- Test with tiny amounts. Market orders can slip, incur fees, and lose money.
""")
    st.warning("Live trading involves risk of loss. No bot can guarantee profit. I'm not a financial advisor.")
