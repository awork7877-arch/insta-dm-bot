import os, json, time, hmac, hashlib, threading
import requests
from flask import Flask, request, abort

# ================= SETTINGS (apne hisaab se badlo) =================
API_VERSION = os.getenv("IG_API_VERSION", "v26.0")
BASE = os.getenv("IG_GRAPH_BASE", f"https://graph.facebook.com/{API_VERSION}")  # aapka token graph.facebook.com par test pass hua
IG_ID = os.getenv("INSTAGRAM_ACCOUNT_ID", "")  # optional: Instagram account ID (agar me/messages kaam na kare to ye daalo)
SEND_PATH = f"{IG_ID}/messages" if IG_ID else "me/messages"
ENABLE_REFRESH = os.getenv("IG_ENABLE_REFRESH", "0") == "1"  # never-expire token ho to 0 rehne do

APP_SECRET   = os.environ["bb89a37154c25e5de1f6e0ed5d3da663"]
VERIFY_TOKEN = os.environ["dmlink2026xyz"]
START_TOKEN  = os.environ["EAAXxQZBZAtKrQBS8aH6ZBb1tmDjHUj4dtvj5OS4XyOZBwCYAP6Qc5uWKDIGagYJJHUg2ZCyNZBvzyqz7hOOjD8hPM237SMB2FMEI8iJIZBZA6TgLZBTngZBkFaYhXj2XUPH6mah5UprV8MWoLFwwHmhEsyZA3ZB1jSHoq2FqrP0M2gtgEfoKS3UTuw2lZCkQlxoqM3qoXzmf7S9AU27I8oK3NnZCIZAPHefLHinr0PZBfDHbYjvYLgq9ZBfkWdjsZBqgZDZD
]   # aapka never-expire token (sirf Render ke Environment Variables mein)

# Comment mein ye keyword aaye to DM mein ye message jaye
KEYWORD_REPLIES = {
    "link":  "Namaste! Ye raha mera blog link: https://yourblog.com",
    "price": "Details yahan dekho: https://yourblog.com/price",
}
PUBLIC_REPLY = "DM check karo, link bhej diya hai!"   # khali "" rakho to public reply nahi jayega

# Koi bhi DM kare to ye auto-reply jaye
DM_AUTO_REPLY = "Message ke liye shukriya! Hum jaldi reply karenge. Blog: https://yourblog.com"
# ===================================================================

TOKEN_FILE = "token.json"
app = Flask(__name__)
lock = threading.Lock()
seen = set()          # duplicate webhook se bachne ke liye

# ---------------- Token handling ----------------
def load_token():
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE) as f:
            return json.load(f)
    data = {"token": START_TOKEN, "refreshed_at": time.time()}
    save_token(data)
    return data

def save_token(data):
    with open(TOKEN_FILE, "w") as f:
        json.dump(data, f)

def get_token():
    if not ENABLE_REFRESH:
        return START_TOKEN
    with lock:
        return load_token()["token"]

def refresh_loop():
    """Har din check karta hai; 30 din purana ho to token refresh karta hai."""
    while True:
        try:
            with lock:
                data = load_token()
                age_days = (time.time() - data["refreshed_at"]) / 86400
                if age_days >= 30:
                    r = requests.get(
                        "https://graph.instagram.com/refresh_access_token",
                        params={"grant_type": "ig_refresh_token",
                                "access_token": data["token"]},
                        timeout=20)
                    j = r.json()
                    if "access_token" in j:
                        save_token({"token": j["access_token"],
                                    "refreshed_at": time.time()})
                        print("Token refresh ho gaya")
                    else:
                        print("Token refresh FAIL:", j)
        except Exception as e:
            print("refresh error:", e)
        time.sleep(86400)

# ---------------- Instagram API calls ----------------
def send_dm(recipient, text):
    """recipient = {"id": IGSID}  ya  {"comment_id": "..."} (private reply)"""
    r = requests.post(
        f"{BASE}/{SEND_PATH}",
        params={"access_token": get_token()},
        json={"recipient": recipient, "message": {"text": text}},
        timeout=20)
    print("send_dm:", r.status_code, r.text)

def reply_to_comment(comment_id, text):
    r = requests.post(
        f"{BASE}/{comment_id}/replies",
        params={"access_token": get_token()},
        data={"message": text}, timeout=20)
    print("reply_comment:", r.status_code, r.text)

# ---------------- Webhook ----------------
@app.get("/webhook")
def verify():
    if (request.args.get("hub.mode") == "subscribe"
            and request.args.get("hub.verify_token") == VERIFY_TOKEN):
        return request.args.get("hub.challenge", ""), 200
    abort(403)

def valid_signature(raw, header):
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.split("=", 1)[1])

@app.post("/webhook")
def webhook():
    raw = request.get_data()
    if not valid_signature(raw, request.headers.get("X-Hub-Signature-256")):
        abort(403)
    payload = request.get_json(silent=True) or {}
    threading.Thread(target=handle, args=(payload,), daemon=True).start()
    return "ok", 200

def handle(payload):
    for entry in payload.get("entry", []):
        my_id = entry.get("id")

        # ---- 1) DM aaya ----
        for m in entry.get("messaging", []):
            msg = m.get("message", {})
            sender = m.get("sender", {}).get("id")
            if not sender or sender == my_id or msg.get("is_echo"):
                continue
            mid = msg.get("mid")
            if mid in seen:
                continue
            seen.add(mid)
            if msg.get("text"):
                send_dm({"id": sender}, DM_AUTO_REPLY)

        # ---- 2) Comment aaya ----
        for ch in entry.get("changes", []):
            if ch.get("field") != "comments":
                continue
            v = ch.get("value", {})
            cid = v.get("id")
            text = (v.get("text") or "").lower()
            if v.get("from", {}).get("id") == my_id or cid in seen:
                continue
            for kw, dm_text in KEYWORD_REPLIES.items():
                if kw in text:
                    seen.add(cid)
                    send_dm({"comment_id": cid}, dm_text)   # private reply
                    if PUBLIC_REPLY:
                        reply_to_comment(cid, PUBLIC_REPLY)
                    break

@app.get("/")
def home():
    return "Bot chal raha hai", 200

if ENABLE_REFRESH:
    threading.Thread(target=refresh_loop, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)))
