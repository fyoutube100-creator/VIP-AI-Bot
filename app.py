from flask import Flask, jsonify, send_from_directory, request
import yfinance as yf
import ta
import pandas as pd
import os
import traceback
from datetime import datetime, timedelta
import urllib.request
import json
import time
import threading

app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ADMIN_CHAT_ID = "6196972235"

VIP_USERS = {
    "admin": "12345", "Fahim": "fahim", "vip1": "blackshoter", "boss": "gold99",
    "FARHAD": "Fm889896@", "trader_pro": "pro2026", "gold_king": "kingXAU",
    "fx_sniper": "sniper@123", "vip2": "pass2vip", "bull_master": "bullrun99",
    "bear_hunter": "hunter2026", "smart_money": "smc2026", "profit_maker": "profit#100",
    "signal_boss": "boss@2026", "alpha_trader": "alpha!fx", "pip_catcher": "catch100",
    "whale_alert": "whale999", "Jahidul_Islam": "@Jahid1234#", "free": "free",
    "free1": "free1",
}

# 🚀 FIREBASE CLOUD DATABASE SETUP (Permanent Storage)
FIREBASE_URL = "https://vip-ai-bot-db-default-rtdb.firebaseio.com/"

def load_firebase(node, default_data):
    url = f"{FIREBASE_URL}{node}.json"
    try:
        req = urllib.request.Request(url)
        response = urllib.request.urlopen(req, timeout=10)
        data = json.loads(response.read().decode('utf-8'))
        if data is not None:
            return data
    except: pass
    return default_data

def save_firebase(node, data):
    url = f"{FIREBASE_URL}{node}.json"
    try:
        req = urllib.request.Request(url, data=json.dumps(data).encode('utf-8'), method='PUT')
        req.add_header('Content-Type', 'application/json')
        urllib.request.urlopen(req, timeout=10)
    except Exception as e: print(f"Firebase Save Error ({node}):", e)

def load_users_data(): return load_firebase('users_data', {})
def save_users_data(data): save_firebase('users_data', data)
def load_devices(): return load_firebase('devices', {})
def save_devices(data): save_firebase('devices', data)
def load_state():
    data = load_firebase('state', {"active_trade_forex": None, "active_trade_binary": None, "trade_history": []})
    if "active_trade_binary" not in data: data["active_trade_binary"] = None
    if "trade_history" not in data: data["trade_history"] = []
    return data
def save_state(state): save_firebase('state', state)

# 🚀 Permanent Gold Price Offset (GC=F vs XAUUSD Spot)
def load_price_offset():
    data = load_firebase('price_settings', {"gold_offset": 0.0})
    try: return float(data.get("gold_offset", 0.0))
    except: return 0.0

def save_price_offset(offset_val):
    save_firebase('price_settings', {"gold_offset": round(float(offset_val), 2)})

# Smart Cache (M5/M1: 60s, H1: 30 mins to prevent rate limits)
market_cache = {
    "time_m5": 0, "spot_m5": None, "eu_m1": None,
    "time_h1": 0, "spot_h1": None
}

def get_bd_time(): return datetime.utcnow() + timedelta(hours=6)

def send_telegram_alert(msg):
    botToken = os.environ.get('TELEGRAM_BOT_TOKEN')
    if botToken:
        try:
            url = f"https://api.telegram.org/bot{botToken}/sendMessage"
            req = urllib.request.Request(
                url,
                data=json.dumps({'chat_id': ADMIN_CHAT_ID, 'text': msg, 'parse_mode': 'Markdown'}).encode('utf-8'),
                headers={'Content-Type': 'application/json'}
            )
            urllib.request.urlopen(req, timeout=10)
        except Exception as e: pass

def clean_yf_df(df):
    if df is None or df.empty:
        return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0].lower() for c in df.columns]
    else:
        df.columns = [c.lower() for c in df.columns]
    return df

def hourly_profit_updater():
    while True:
        try:
            now = get_bd_time()
            current_date = now.strftime("%Y-%m-%d")
            current_hour_str = now.strftime("%Y-%m-%d %H")
            
            users = load_users_data()
            updated = False
            
            for username, data in users.items():
                deposit = float(data.get('deposit', 0.0))
                if deposit > 0:
                    last_date = data.get('last_profit_date', '')
                    if last_date != current_date:
                        data['last_profit_date'] = current_date
                        data['today_ticks'] = 0
                        data['profit'] = "0.00"
                        updated = True
                        
                    today_ticks = data.get('today_ticks', 0)
                    last_tick_hour = data.get('last_tick_hour', '')
                    
                    if today_ticks < 10 and last_tick_hour != current_hour_str:
                        hourly_profit = deposit * 0.05
                        current_balance = float(data.get('balance', 0.0))
                        current_total_profit = float(data.get('total_profit', 0.0))
                        current_daily_profit = float(data.get('profit', 0.0))
                        
                        data['profit'] = f"{(current_daily_profit + hourly_profit):.2f}"
                        data['balance'] = f"{(current_balance + hourly_profit):.2f}"
                        data['total_profit'] = f"{(current_total_profit + hourly_profit):.2f}"
                        
                        data['today_ticks'] = today_ticks + 1
                        data['last_tick_hour'] = current_hour_str
                        updated = True
                        
            if updated: save_users_data(users)
        except Exception as e: pass
        time.sleep(60)

threading.Thread(target=hourly_profit_updater, daemon=True).start()

last_update_id = 0
def telegram_polling():
    global last_update_id
    botToken = os.environ.get('TELEGRAM_BOT_TOKEN')
    if not botToken: return
    while True:
        try:
            url = f"https://api.telegram.org/bot{botToken}/getUpdates?offset={last_update_id + 1}&timeout=10"
            response = urllib.request.urlopen(urllib.request.Request(url), timeout=15)
            data = json.loads(response.read().decode('utf-8'))
            
            for result in data.get('result', []):
                last_update_id = result['update_id']
                message = result.get('message', {})
                chat_id = str(message.get('chat', {}).get('id', ''))
                text = message.get('text', '')
                
                if chat_id == ADMIN_CHAT_ID:
                    if text.startswith('/set '):
                        parts = text.split()
                        if len(parts) >= 4:
                            username = " ".join(parts[1:-2])
                            field = parts[-2].lower()
                            value = parts[-1]
                            valid_fields = ['balance', 'deposit', 'profit', 'total_profit', 'withdraw']
                            if field in valid_fields:
                                users = load_users_data()
                                if username not in users:
                                    users[username] = {"balance": "0.00", "deposit": "0.00", "profit": "0.00", "total_profit": "0.00", "withdraw": "0.00"}
                                
                                if field == 'deposit':
                                    try:
                                        dep_amount = float(value)
                                        users[username]['deposit'] = f"{dep_amount:.2f}"
                                        users[username]['balance'] = f"{dep_amount:.2f}"
                                        users[username]['profit'] = "0.00"
                                        users[username]['today_ticks'] = 0
                                        users[username]['last_tick_hour'] = ""
                                        save_users_data(users)
                                        send_telegram_alert(f"🤖 *AI System Ready!*\n👤 *User:* `{username}`\n📥 *Deposit:* ${dep_amount:.2f}\n⏳ *Profit will drip 5% per hour!*")
                                    except ValueError:
                                        send_telegram_alert("❌ *Error:* Deposit amount must be a number!")
                                else:
                                    users[username][field] = value
                                    save_users_data(users)
                                    send_telegram_alert(f"✅ *Data Updated!*\n👤 *User:* `{username}`\n📝 *Field:* {field}\n💰 *New Value:* ${value}")
                            else:
                                send_telegram_alert(f"❌ *Invalid Field!*\nUse: `balance`, `deposit`, `profit`, `total_profit`, `withdraw`")
                    
                    elif text.startswith('/sync '):
                        parts = text.split()
                        if len(parts) == 2:
                            try:
                                tv_price = float(parts[1])
                                spot = clean_yf_df(yf.download('GC=F', period='1d', interval='1m', progress=False))
                                if spot is not None and not spot.empty:
                                    yf_price = float(spot['close'].iloc[-1])
                                    offset = round(yf_price - tv_price, 2)
                                    save_price_offset(offset)
                                    send_telegram_alert(f"✅ *GOLD Price Synced!*\n📊 *Futures (GC=F):* `{yf_price:.2f}`\n🎯 *Spot (XAUUSD):* `{tv_price:.2f}`\n⚖️ *Saved Offset:* `{offset:+.2f}`\n\nএখন থেকে সব নতুন সিগন্যাল Spot প্রাইস অনুযায়ী আসবে।")
                                else:
                                    send_telegram_alert("❌ *Sync Failed:* Could not fetch live GC=F price.")
                            except ValueError:
                                send_telegram_alert("❌ *Error:* ব্যবহার করুন `/sync 3776.50`")

                    elif text == '/users':
                        devices = load_devices()
                        active_users = set()
                        for dev in devices.values():
                            if dev.get('status') == 'approved': active_users.add(dev.get('username'))
                        
                        if active_users:
                            msg = "🟢 *Active Logged-in Users:*\n\n"
                            for i, u in enumerate(active_users, 1):
                                msg += f"{i}. 👤 `{u}`  ➔  🔑 `{VIP_USERS.get(u, 'Removed from code')}`\n"
                            send_telegram_alert(msg)
                        else:
                            send_telegram_alert("🔴 *No active users found.*")

                    elif text.startswith('/logout '):
                        parts = text.split()
                        if len(parts) >= 2:
                            target = " ".join(parts[1:])
                            devices = load_devices()
                            updated = False
                            for d_id in list(devices.keys()):
                                if devices[d_id].get('username') == target:
                                    del devices[d_id]; updated = True
                            if updated:
                                save_devices(devices)
                                send_telegram_alert(f"✅ *Success!*\nUser `{target}` has been forcibly logged out.")
                            else:
                                send_telegram_alert(f"❌ User `{target}` is not currently logged in.")
        except Exception as e: pass
        time.sleep(3)

threading.Thread(target=telegram_polling, daemon=True).start()

@app.route('/')
def home(): return send_from_directory(BASE_DIR, 'login.html')
@app.route('/bot.html')
def bot_dashboard(): return send_from_directory(BASE_DIR, 'bot.html')
@app.route('/login.html')
def login_page(): return send_from_directory(BASE_DIR, 'login.html')
@app.route('/ai_account.html')
def ai_account_page(): return send_from_directory(BASE_DIR, 'ai_account.html')

@app.route('/api/login', methods=['POST'])
def login_api():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    device_id = data.get('device_id')
    device_name = data.get('device_name', 'Unknown Device')

    if username in VIP_USERS and VIP_USERS[username] == password:
        devices = load_devices()
        if device_id in devices and devices[device_id]['status'] == 'approved' and devices[device_id]['username'] == username:
            return jsonify({"status": "success"})
        if device_id not in devices or devices[device_id]['status'] != 'pending':
            devices[device_id] = {'username': username, 'device_name': device_name, 'status': 'pending', 'time': get_bd_time().strftime("%Y-%m-%d %I:%M %p")}
            save_devices(devices)
            msg = f"🚨 *New Device Login Attempt!*\n\n👤 *User:* `{username}`\n📱 *Device:* `{device_name}`\n\n✅ *Approve below:*\n[👉 APPROVE DEVICE NOW](https://vip-ai-bot.onrender.com/api/approve/{device_id})"
            send_telegram_alert(msg)
        return jsonify({"status": "pending", "message": "আপনার ডিভাইসটি এডমিনের এপ্রুভালের জন্য অপেক্ষমান রয়েছে।"})
    return jsonify({"status": "error", "message": "ভুল আইডি বা পাসওয়ার্ড!"})

@app.route('/api/approve/<device_id>')
def approve_device(device_id):
    devices = load_devices()
    if device_id in devices:
        devices[device_id]['status'] = 'approved'
        save_devices(devices)
        return f"<div style='text-align: center; margin-top: 50px;'><h1 style='color: green;'>✅ Approved!</h1><h2>User: {devices[device_id]['username']}</h2></div>"
    return "<h1 style='color: red; text-align: center;'>❌ Invalid!</h1>"

@app.route('/api/check_auth', methods=['POST'])
def check_auth():
    username = request.get_json().get('username', '')
    if not username or username not in VIP_USERS: return jsonify({"status": "unauthorized"})
    devices = load_devices()
    if not any(d.get('username') == username and d.get('status') == 'approved' for d in devices.values()): return jsonify({"status": "unauthorized"})
    return jsonify({"status": "success"})

@app.route('/api/sync_price', methods=['POST'])
def sync_price():
    try:
        tv_price = float(request.get_json().get('tv_price'))
        spot = clean_yf_df(yf.download('GC=F', period='1d', interval='1m', progress=False))
        if spot is not None and not spot.empty:
            offset = round(float(spot['close'].iloc[-1]) - tv_price, 2)
            save_price_offset(offset)
            return jsonify({"status": "success", "message": f"Synced! Offset: {offset:+.2f}"})
        return jsonify({"status": "error", "message": "Failed."})
    except Exception as e: return jsonify({"status": "error", "message": str(e)})

@app.route('/api/submit_form', methods=['POST'])
def submit_form():
    try:
        send_telegram_alert(request.get_json().get('message', 'No message provided.'))
        return jsonify({"status": "success"})
    except Exception as e: return jsonify({"status": "error", "message": str(e)})

@app.route('/api/withdraw', methods=['POST'])
def api_withdraw():
    try:
        data = request.get_json()
        username, method, wallet, amount = data.get('username'), data.get('method'), data.get('wallet'), float(data.get('amount', 0))
        if not username or amount < 10: return jsonify({"status": "error", "message": "Invalid request."})
        users = load_users_data()
        if username not in users: users[username] = {"balance": "0.00", "deposit": "0.00", "profit": "0.00", "total_profit": "0.00", "withdraw": "0.00"}
        current_balance, current_withdraw = float(users[username].get('balance', "0.00")), float(users[username].get('withdraw', "0.00"))
        if current_balance < amount: return jsonify({"status": "error", "message": "Insufficient balance! Your balance is lower than requested amount."})
        users[username]['balance'] = f"{(current_balance - amount):.2f}"
        users[username]['withdraw'] = f"{(current_withdraw + amount):.2f}"
        save_users_data(users)
        send_telegram_alert(f"💸 *NEW WITHDRAWAL REQUEST*\n\n👤 *User:* `{username}`\n🏦 *Method:* {method}\n💳 *Wallet/ID:* `{wallet}`\n💰 *Amount:* ${amount:.2f}\n📉 *Remaining Balance:* ${float(users[username]['balance']):.2f}")
        return jsonify({"status": "success"})
    except Exception as e: return jsonify({"status": "error", "message": str(e)})

@app.route('/api/get_user_data', methods=['POST'])
def get_user_data():
    try:
        username = request.get_json().get('username', '')
        users = load_users_data()
        if username in users: return jsonify({"status": "success", "data": users[username]})
        return jsonify({"status": "success", "data": {"balance": "0.00", "deposit": "0.00", "profit": "0.00", "total_profit": "0.00", "withdraw": "0.00"}})
    except Exception as e: return jsonify({"status": "error"})

def fetch_tradingview_data():
    global market_cache
    now_ts = time.time()

    # Fetch H1 every 30 minutes (1800s) for Macro Trend
    if now_ts - market_cache["time_h1"] >= 1800 or market_cache["spot_h1"] is None:
        try:
            spot_h1 = clean_yf_df(yf.download('GC=F', period='15d', interval='1h', progress=False))
            if spot_h1 is not None and not spot_h1.empty:
                market_cache["spot_h1"] = spot_h1
                market_cache["time_h1"] = now_ts
        except: pass

    # Fetch M5 (Gold) & M1 (EURUSD) every 60 seconds
    if now_ts - market_cache["time_m5"] >= 60 or market_cache["spot_m5"] is None:
        try:
            spot_m5 = clean_yf_df(yf.download('GC=F', period='5d', interval='5m', progress=False))
            eu_m1 = clean_yf_df(yf.download('EURUSD=X', period='1d', interval='1m', progress=False))
            if spot_m5 is not None and not spot_m5.empty:
                market_cache["spot_m5"] = spot_m5
            if eu_m1 is not None and not eu_m1.empty:
                market_cache["eu_m1"] = eu_m1
            market_cache["time_m5"] = now_ts
        except: pass

    return market_cache["spot_m5"], market_cache["spot_h1"], market_cache["eu_m1"]

analysis_lock = threading.Lock()

def run_market_analysis():
    with analysis_lock:
        state = load_state()
        active_trade_forex = state.get("active_trade_forex")
        active_trade_binary = state.get("active_trade_binary")
        trade_history = state.get("trade_history", [])

        forex_signal = {"asset": "GOLD (XAUUSD)", "type": "FOREX", "action": "WAIT ⏳", "entry": "--", "tp1": "--", "tp2": "--", "sl": "--", "status": "Analyzing...", "message": "সঠিক ট্রেন্ড ও কনফার্মেশনের জন্য অপেক্ষা করছে..."}
        binary_signal = {"asset": "EUR/USD", "type": "BINARY", "action": "WAIT ⏳", "timeframe": "-- : --", "status": "Analyzing...", "message": "মার্কেট স্ক্যান করা হচ্ছে..."}

        bd_now = get_bd_time()
        if bd_now.weekday() >= 5: 
            forex_signal.update({"action": "WEEKEND ⏸️", "status": "Market Offline", "message": "আজ উইকেন্ড! মার্কেট বন্ধ।"})
            binary_signal.update({"action": "WEEKEND ⏸️", "status": "Market Offline", "message": "আজ উইকেন্ড! OTC অফ।"})
            return {"forex": forex_signal, "binary": binary_signal, "history": trade_history[:10]}

        try:
            spot_m5, spot_h1, eu_data = fetch_tradingview_data()
            forex_closed_now = False 

            # ================= FOREX: GOLD (XAUUSD) STRICT H1 + M5 + BODY ENGINE =================
            if spot_m5 is not None and not spot_m5.empty and len(spot_m5) >= 60:
                df = spot_m5.copy()
                close_s = df['close'].squeeze()
                high_s = df['high'].squeeze()
                low_s = df['low'].squeeze()

                df['EMA_20'] = ta.trend.ema_indicator(close_s, window=20)
                df['EMA_50'] = ta.trend.ema_indicator(close_s, window=50)
                df['RSI'] = ta.momentum.rsi(close_s, window=14)
                df['ADX'] = ta.trend.adx(high_s, low_s, close_s, window=14)
                df['ATR'] = ta.volatility.average_true_range(high_s, low_s, close_s, window=14)

                # Apply Permanent Spot Price Offset
                gold_offset = load_price_offset()
                raw_live_price = float(df.iloc[-1]['close'])
                live_price = round(raw_live_price - gold_offset, 2)

                # Check Active Trade Result on Adjusted Spot Price
                if active_trade_forex:
                    if active_trade_forex['action'] == 'BUY 🟢':
                        if live_price >= active_trade_forex['tp1_val']: 
                            active_trade_forex['result'] = 'WIN ✅'
                            send_telegram_alert(f"✅ *FOREX RESULT: WIN*\n📈 *Asset:* GOLD\n🎯 *Action:* BUY")
                            trade_history.insert(0, active_trade_forex); active_trade_forex = None; forex_closed_now = True
                        elif live_price <= active_trade_forex['sl_val']: 
                            active_trade_forex['result'] = 'LOSS ❌'
                            send_telegram_alert(f"❌ *FOREX RESULT: LOSS*\n📈 *Asset:* GOLD\n🎯 *Action:* BUY")
                            trade_history.insert(0, active_trade_forex); active_trade_forex = None; forex_closed_now = True
                    elif active_trade_forex['action'] == 'SELL 🔴':
                        if live_price <= active_trade_forex['tp1_val']: 
                            active_trade_forex['result'] = 'WIN ✅'
                            send_telegram_alert(f"✅ *FOREX RESULT: WIN*\n📈 *Asset:* GOLD\n🎯 *Action:* SELL")
                            trade_history.insert(0, active_trade_forex); active_trade_forex = None; forex_closed_now = True
                        elif live_price >= active_trade_forex['sl_val']: 
                            active_trade_forex['result'] = 'LOSS ❌'
                            send_telegram_alert(f"❌ *FOREX RESULT: LOSS*\n📈 *Asset:* GOLD\n🎯 *Action:* SELL")
                            trade_history.insert(0, active_trade_forex); active_trade_forex = None; forex_closed_now = True

                # New Signal Check: Closed Candle (iloc[-2]) + Candle Body Check + H1 Trend + Strict ADX
                if active_trade_forex is None and not forex_closed_now:
                    # 1. H1 Macro Trend Filter (Price vs EMA 50)
                    h1_trend = "NEUTRAL"
                    if spot_h1 is not None and not spot_h1.empty and len(spot_h1) >= 60:
                        h1_close_s = spot_h1['close'].squeeze()
                        h1_ema50 = float(ta.trend.ema_indicator(h1_close_s, window=50).iloc[-1])
                        h1_price = float(h1_close_s.iloc[-1])
                        if h1_price > h1_ema50:
                            h1_trend = "UP"
                        elif h1_price < h1_ema50:
                            h1_trend = "DOWN"

                    # 2. Closed M5 Candle Confirmation (iloc[-2]) & Strong Body Filter
                    c = df.iloc[-2]
                    c_close = float(c['close'])
                    c_open = float(c['open'])
                    c_high = float(c['high'])
                    c_low = float(c['low'])
                    candle_range = c_high - c_low
                    body_size = abs(c_close - c_open)
                    strong_body = (candle_range > 0) and ((body_size / candle_range) >= 0.45)

                    ema20, ema50 = float(c['EMA_20']), float(c['EMA_50'])
                    rsi, adx, atr = float(c['RSI']), float(c['ADX']), float(c['ATR'])

                    # 3. Stricter 24-Hour ADX Threshold (London/NY: 22, Off-peak: 26)
                    bd_hour_float = bd_now.hour + (bd_now.minute / 60.0)
                    min_adx = 22.0 if (13.0 <= bd_hour_float <= 23.5) else 26.0

                    # 4. Dynamic ATR TP/SL
                    sl_dist = round(max(3.0, min(atr * 1.5, 6.0)), 2)
                    tp1_dist = round(max(3.0, min(atr * 1.5, 6.0)), 2)
                    tp2_dist = round(max(4.5, min(atr * 2.5, 9.0)), 2)

                    if adx >= min_adx and strong_body:
                        # Bullish Confirmation
                        if (h1_trend == "UP" and c_close > c_open and
                            c_close > ema20 and ema20 > ema50 and
                            50 < rsi < 68):
                            active_trade_forex = {
                                "time": bd_now.strftime("%I:%M %p"), "asset": "GOLD (XAUUSD)", "type": "FOREX",
                                "action": "BUY 🟢", "entry": live_price,
                                "tp1_val": round(live_price + tp1_dist, 2), "tp2_val": round(live_price + tp2_dist, 2), "sl_val": round(live_price - sl_dist, 2),
                                "result": "Running ⏳"
                            }
                            send_telegram_alert(f"🚨 *NEW FOREX SIGNAL (M5+H1)*\n📈 *Asset:* GOLD\n🟢 *Action:* BUY\n🎯 *Entry:* {live_price:.2f}\n✅ *TP1:* {live_price + tp1_dist:.2f}\n🛑 *SL:* {live_price - sl_dist:.2f}")

                        # Bearish Confirmation
                        elif (h1_trend == "DOWN" and c_close < c_open and
                              c_close < ema20 and ema20 < ema50 and
                              32 < rsi < 50):
                            active_trade_forex = {
                                "time": bd_now.strftime("%I:%M %p"), "asset": "GOLD (XAUUSD)", "type": "FOREX",
                                "action": "SELL 🔴", "entry": live_price,
                                "tp1_val": round(live_price - tp1_dist, 2), "tp2_val": round(live_price - tp2_dist, 2), "sl_val": round(live_price + sl_dist, 2),
                                "result": "Running ⏳"
                            }
                            send_telegram_alert(f"🚨 *NEW FOREX SIGNAL (M5+H1)*\n📈 *Asset:* GOLD\n🔴 *Action:* SELL\n🎯 *Entry:* {live_price:.2f}\n✅ *TP1:* {live_price - tp1_dist:.2f}\n🛑 *SL:* {live_price + sl_dist:.2f}")

                if active_trade_forex:
                    forex_signal.update({
                        "action": active_trade_forex['action'],
                        "entry": f"{active_trade_forex['entry']:.2f}",
                        "tp1": f"{active_trade_forex['tp1_val']:.2f}",
                        "tp2": f"{active_trade_forex['tp2_val']:.2f}",
                        "sl": f"{active_trade_forex['sl_val']:.2f}",
                        "status": "Running...",
                        "message": "AI Confirmed (H1+M5): Trade is Currently Running."
                    })

            # ================= BINARY: EUR/USD ENGINE =================
            binary_closed_now = False 
            if eu_data is not None and not eu_data.empty and len(eu_data) >= 25:
                if active_trade_binary:
                    try:
                        entry_dt = datetime.strptime(active_trade_binary['entry_time_full'], "%Y-%m-%d %H:%M:%S")
                        expiry_dt = datetime.strptime(active_trade_binary['expiry_time_full'], "%Y-%m-%d %H:%M:%S")
                        current_close = float(eu_data.iloc[-1]['close'])
                        if bd_now >= entry_dt and active_trade_binary.get('entry_price') is None:
                            active_trade_binary['entry_price'] = current_close; active_trade_binary['status'] = "Running ⏳"
                        elif bd_now >= expiry_dt and active_trade_binary.get('entry_price') is not None:
                            entry_p = active_trade_binary['entry_price']
                            is_call = 'CALL' in active_trade_binary['action']
                            if is_call and current_close > entry_p: active_trade_binary['result'] = 'WIN ✅'
                            elif not is_call and current_close < entry_p: active_trade_binary['result'] = 'WIN ✅'
                            elif current_close == entry_p: active_trade_binary['result'] = 'REFUND 🔄'
                            else: active_trade_binary['result'] = 'LOSS ❌'
                            active_trade_binary['entry'] = f"{entry_p:.5f}"; active_trade_binary['tp1_val'] = "1 Min Exp."; active_trade_binary['sl_val'] = f"{current_close:.5f}"
                            send_telegram_alert(f"🏁 *BINARY RESULT: {active_trade_binary['result']}*\n📉 *Asset:* EUR/USD")
                            trade_history.insert(0, active_trade_binary); active_trade_binary = None; binary_closed_now = True
                    except Exception as e: active_trade_binary = None
                        
                if active_trade_binary is None and not binary_closed_now:
                    eu_df = eu_data.copy()
                    eu_close_s = eu_df['close'].squeeze()
                    eu_df['RSI'] = ta.momentum.rsi(eu_close_s, window=14)
                    indicator_bb = ta.volatility.BollingerBands(close=eu_close_s, window=20, window_dev=2)
                    eu_df['BB_lower'] = indicator_bb.bollinger_lband()
                    eu_df['BB_upper'] = indicator_bb.bollinger_hband()

                    eu_c = eu_df.iloc[-2]
                    eu_close, eu_rsi, bb_low, bb_up = float(eu_c['close']), float(eu_c['RSI']), float(eu_c['BB_lower']), float(eu_c['BB_upper'])
                    action = None
                    if eu_rsi < 28 and eu_close <= bb_low: action = "CALL 🟢"
                    elif eu_rsi > 72 and eu_close >= bb_up: action = "PUT 🔴"
                    if action:
                        entry_dt = bd_now + timedelta(minutes=1); expiry_dt = bd_now + timedelta(minutes=2)
                        active_trade_binary = {
                            "time": bd_now.strftime("%I:%M %p"), "asset": "EUR/USD", "type": "BINARY",
                            "action": action, "entry_time_full": entry_dt.strftime("%Y-%m-%d %H:%M:%S"),
                            "expiry_time_full": expiry_dt.strftime("%Y-%m-%d %H:%M:%S"),
                            "time_display": f"{entry_dt.strftime('%H:%M')} - {expiry_dt.strftime('%H:%M')}",
                            "entry_price": None, "status": "Waiting for Entry ⏳", "result": "Pending"
                        }
                        send_telegram_alert(f"🚨 *NEW BINARY SIGNAL*\n📉 *Asset:* EUR/USD\n🔵 *Action:* {action}")
                
                if active_trade_binary:
                    binary_signal.update({
                        "action": active_trade_binary['action'],
                        "timeframe": active_trade_binary['time_display'],
                        "status": active_trade_binary['status'],
                        "message": "অ্যাডভান্স সিগন্যাল! এন্ট্রির জন্য প্রস্তুত হোন।" if active_trade_binary.get('entry_price') is None else "ট্রেড বর্তমানে রানিং..."
                    })
        except Exception as e: pass

        state.update({'active_trade_forex': active_trade_forex, 'active_trade_binary': active_trade_binary, 'trade_history': trade_history[:10]})
        save_state(state)
        return {"forex": forex_signal, "binary": binary_signal, "history": trade_history[:10]}

def background_market_scanner():
    while True:
        try:
            run_market_analysis()
        except Exception as e:
            pass
        time.sleep(60)

threading.Thread(target=background_market_scanner, daemon=True).start()
@app.route('/ping')
def ping():
    return "OK", 200

def keep_alive_pinger():
    while True:
        time.sleep(600) # প্রতি ১০ মিনিট পরপর
        try:
            urllib.request.urlopen("https://vip-ai-bot.onrender.com/ping", timeout=10)
        except Exception:
            pass

threading.Thread(target=keep_alive_pinger, daemon=True).start()
@app.route('/api/get_signal')
def get_signal(): return jsonify(run_market_analysis())

if __name__ == '__main__': 
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=True, host="0.0.0.0", port=port)
