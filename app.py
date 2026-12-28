#!/usr/bin/env python3
"""
Naturals Rewards — OTP login + Santa Catch auto-play (v4)
Changes from v3:
  - Fully auto: no per-round "another round?" prompt
  - Loops continuously until manual stop (Ctrl+C)
  - Optional max_rounds cap via constant
  - Auto-retry on transient failures
"""
import os
import requests, time, uuid, random, json, sys, base64
from pathlib import Path
import threading
from flask import Flask

from collections import deque
from flask import Flask, Response

LOGS = deque(maxlen=100)
_orig_print = print

def print(*args, **kwargs):
    LOGS.append(" ".join(str(a) for a in args))
    kwargs.setdefault("flush", True)
    _orig_print(*args, **kwargs)

BASE   = "https://api.famepilot.com/loyalty/public/"
DOMAIN = "rewards.naturalicecreams.in"
ORIGIN = "https://rewards.naturalicecreams.in"
STATE_FILE = Path.home() / ".naturals_rewards.json"

# ---- auto-play config ----
MAX_ROUNDS   = 0      # 0 = unlimited (stop manually with Ctrl+C)
ROUND_GAP    = 2.0    # seconds between rounds
RETRY_LIMIT  = 3      # retries per round on failure

# Known-good stat pack from real capture (server accepted this)
CAPTURE_STATS = {
    "score": 111, "scoops": 27, "golds": 3,
    "coal_hits": 0, "serves": 7, "top_streak": 6, "misses": 17,
}

# ---------- persistent state ----------
def load_state():
    if STATE_FILE.exists():
        try: return json.loads(STATE_FILE.read_text())
        except Exception: pass
    return {}

def save_state(s):
    STATE_FILE.write_text(json.dumps(s, indent=2))

STATE     = load_state()
DEVICE_ID = STATE.get("device_id") or str(uuid.uuid4())
STATE["device_id"] = DEVICE_ID
save_state(STATE)
TOKEN     = STATE.get("token")

def headers(auth=False):
    h = {"X-Loyalty-Domain": DOMAIN, "Content-Type": "application/json",
         "Origin": ORIGIN}
    if auth:
        h["Authorization"] = f"Bearer {TOKEN}"
        h["X-Device-Id"]   = DEVICE_ID
    return h

def api(method, path, auth=False, json_body=None):
    try:
        r = requests.request(method, BASE + path, headers=headers(auth),
                             json=json_body, timeout=15)
        data = r.json()
    except Exception as e:
        print(f"[!] {path}: {e}")
        return {"success": False, "code": "error", "message": str(e)}
    if not data.get("success", False):
        print(f"[!] {path} -> {data.get('code')} - {data.get('message')}")
        return data
    return data.get("data", data)

def home():
    return api("GET", "home/", auth=True)

# ---------- login ----------
def login_new():
    global TOKEN
    phone = input("Phone (10 digits): ").strip()
    r = api("POST", "otp/", json_body={"phone": phone})
    if not r or r.get("success") is False: return False
    print("[+] OTP sent on WhatsApp.")
    otp = input("Enter 4-digit OTP: ").strip()
    r = api("POST", "verify/", json_body={"phone": phone, "otp": otp, "consent": True})
    if not r or "token" not in r: return False
    TOKEN = r["token"]
    STATE["token"] = TOKEN
    STATE["phone"] = phone
    save_state(STATE)
    print(f"[+] logged in: +91...{phone[-4:]}")
    return True

def login_or_reuse():
    global TOKEN
    env_token = os.environ.get("TOKEN")
    if env_token:
        TOKEN = env_token.strip()
        h = api("GET", "home/", auth=True)
        if h and h.get("member"):
            print(f"[+] using env token: {h['member'].get('phone_masked')}")
            return True
        print("[!] env TOKEN is invalid or expired")
        return False

    s = load_state()
    if s.get("token"):
        TOKEN = s["token"]
        h = api("GET", "home/", auth=True)
        if h and h.get("member"):
            print(f"[+] reusing: {h['member'].get('phone_masked')}")
            return True
    print("[!] No valid token found (interactive login disabled on Render)")
    return False

# ---------- stats ----------
def gen_stats():
    """
    Mirror the successful capture ratios:
      scoops~27 | golds~3 | serves~7 | coal=0 | misses~17 | streak~6
      base = 103, combo = +8, score = 111
    """
    for _ in range(40):
        scoops     = random.randint(24, 29)
        golds      = random.randint(2, 4)
        serves     = random.randint(6, 8)
        coal       = 0                      # forced → integer base
        top_streak = random.randint(5, 7)
        misses     = random.randint(15, 19)

        base  = scoops*1 + golds*2 + serves*10          # no coal → integer
        combo = (top_streak // 4) * 8                    # capture: 6//4*8 = 8
        score = base + combo

        if 100 <= score <= 120:
            return {"score": score, "scoops": scoops, "golds": golds,
                    "coal_hits": coal, "serves": serves,
                    "top_streak": top_streak, "misses": misses}
    return dict(CAPTURE_STATS)

def peek_session(s):
    try:
        raw = s.split(".")[0]
        pad = "=" * (-len(raw) % 4)
        blob = base64.urlsafe_b64decode(raw + pad)
        return json.loads(blob)
    except Exception:
        return None

# ---------- one round ----------
def play_round_once(round_no):
    start = api("POST", "games/santa-catch/start/", auth=True)
    if not start or "session" not in start:
        return None
    session = start["session"]
    seconds = int(start.get("seconds", 30))
    print(f"\n--- ROUND {round_no} | {seconds}s ---")

    dec = peek_session(session)
    if dec:
        print(f"  [session keys] {list(dec.keys())}")

    stats = gen_stats()
    base  = stats["scoops"] + stats["golds"]*2 + stats["serves"]*10
    combo = (stats["top_streak"] // 4) * 8
    print(f"  plan: scoops={stats['scoops']} golds={stats['golds']} "
          f"serves={stats['serves']} coal={stats['coal_hits']} "
          f"misses={stats['misses']} streak={stats['top_streak']}")
    print(f"  calc: base={base} + combo={combo} = {stats['score']}")

    # live per-second feed
    for i in range(seconds):
        ev = random.choices(
            ["scoop", "gold", "serve", "coal", "miss"],
            weights=[50, 8, 13, 2, 27]
        )[0]
        print(f"  [{i+1:02d}s] {ev}")
        time.sleep(1)

    # grace buffer — server ties session to start_time
    pad = random.uniform(3.5, 5.0)
    print(f"  [..] grace {pad:.1f}s")
    time.sleep(pad)

    payload = {**stats, "session": session, "device_id": DEVICE_ID}
    print(f"  [>>] submitting score={stats['score']}")
    result = api("POST", "games/santa-catch/play/", auth=True, json_body=payload)

    if result and result.get("code") == "too_fast":
        print("  [!] too_fast - +5s, retry same session")
        time.sleep(5)
        result = api("POST", "games/santa-catch/play/", auth=True, json_body=payload)

    if result and result.get("code") == "score_implausible":
        print("  [!] implausible - retry with exact capture stats")
        payload = {**CAPTURE_STATS, "session": session, "device_id": DEVICE_ID}
        result  = api("POST", "games/santa-catch/play/", auth=True, json_body=payload)

    if not result or result.get("code"):
        print(f"  [!] failed")
        return None

    print(f"  [OK] server_score={result.get('score')} "
          f"+{result.get('points')}pts entry={result.get('entry_id')}")
    return {
        "round": round_no,
        "submitted": payload["score"],
        "server_score": result.get("score"),
        "points_earned": result.get("points"),
        "entry_id": result.get("entry_id"),
    }

def play_round(round_no):
    """Wraps play_round_once with retries on transient failure."""
    for attempt in range(1, RETRY_LIMIT + 1):
        r = play_round_once(round_no)
        if r:
            return r
        if attempt < RETRY_LIMIT:
            print(f"  [retry {attempt}/{RETRY_LIMIT-1}] round {round_no} in 3s")
            time.sleep(3)
    print(f"  [!!] round {round_no} failed after {RETRY_LIMIT} attempts")
    return None

def print_summary(scores):
    print("\n" + "=" * 60)
    print("  SCORE HISTORY")
    print("=" * 60)
    ts = tp = 0
    for s in scores:
        if not s: continue
        ts += s["server_score"] or 0
        tp += s["points_earned"] or 0
        print(f"  r{s['round']:>2} | sub {s['submitted']:>4} "
              f"| srv {s['server_score']:>6} "
              f"| +{s['points_earned']}pts "
              f"| entry {s['entry_id']}")
    print("-" * 60)
    print(f"  ROUNDS : {len([s for s in scores if s])}")
    print(f"  SCORE  : {ts}")
    print(f"  POINTS : {tp}")
    print("=" * 60)
    h = home()
    if h:
        m, p = h.get("member", {}), h.get("points", {})
        print(f"[dashboard] {m.get('phone_masked')} "
              f"| {p.get('balance')}pts (Rs {p.get('value_rupees')})")

def main():
    if not login_or_reuse():
        sys.exit(1)
    print("\n[i] AUTO-PLAY started — press Ctrl+C to stop manually")
    scores, rn = [], 1
    try:
        while True:
            if MAX_ROUNDS and rn > MAX_ROUNDS:
                print(f"\n[i] reached MAX_ROUNDS={MAX_ROUNDS}")
                break
            scores.append(play_round(rn))
            rn += 1
            time.sleep(ROUND_GAP)
    except KeyboardInterrupt:
        print("\n[i] manual stop (Ctrl+C)")
    print_summary(scores)

app = Flask(__name__)

@app.route("/")
def index():
    body = "\n".join(LOGS) or "Running (waiting for first log)..."
    return Response(body, mimetype="text/plain")

@app.route("/healthz")
def healthz():
    return "OK", 200

_started = False

_started = False
_lock = threading.Lock()

def run_main():
    print("[i] worker thread started")
    try:
        main()
    except SystemExit as e:
        print(f"[!] worker exited: {e}")
    except Exception as e:
        print(f"[!] worker crashed: {e}")

def ensure_worker():
    global _started
    with _lock:
        if not _started:
            _started = True
            threading.Thread(target=run_main, daemon=True).start()

@app.before_request
def _boot():
    ensure_worker()
