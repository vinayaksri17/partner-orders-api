"""Takes orders from delivery partners by signed webhook, shows them to kitchens behind a login, and sends status updates back with retries."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request

STEPS = {"received": {"accepted", "rejected"}, "accepted": {"ready"}, "ready": {"picked_up"}}
RETRY_WAIT = [0, 60, 300, 1800]  # seconds before each try; after the last one a person must look
SESSION_SECONDS = 8 * 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS partners (name TEXT PRIMARY KEY, secret TEXT NOT NULL, callback TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, kitchen TEXT NOT NULL, salt BLOB NOT NULL, hash BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, email TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS orders (partner TEXT, ref TEXT, kitchen TEXT NOT NULL, items TEXT NOT NULL, status TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY (partner, ref));
CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY, partner TEXT, ref TEXT, status TEXT, tries INTEGER DEFAULT 0, due REAL, state TEXT DEFAULT 'waiting', error TEXT);"""

app = FastAPI(title="Partner orders")


def db():
    con = sqlite3.connect(os.environ.get("DB_PATH", "orders.db"), check_same_thread=False); con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    try:
        yield con; con.commit()
    finally:
        con.close()


def sign(secret, stamp, body):
    return hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def add_user(con, email, kitchen, password):
    salt = secrets.token_bytes(16)
    con.execute("INSERT INTO users VALUES (?, ?, ?, ?)", (email, kitchen, salt, password_hash(password, salt)))


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/webhooks/{partner}", status_code=202)
async def receive(partner: str, request: Request, x_timestamp: str = Header(), x_signature: str = Header(), con=Depends(db)):
    p = con.execute("SELECT secret FROM partners WHERE name = ?", (partner,)).fetchone(); body = await request.body()
    fresh = x_timestamp.isdigit() and abs(time.time() - int(x_timestamp)) < 300
    if not p or not fresh or not hmac.compare_digest(sign(p["secret"], x_timestamp, body), x_signature):
        raise HTTPException(401, "Unknown partner, old request or wrong signature")
    try:
        o = json.loads(body); ref, kitchen, items = str(o["order_id"]), str(o["kitchen"]), o["items"]
        assert ref and items and all(int(i["qty"]) > 0 and i["name"] for i in items)
    except (ValueError, KeyError, TypeError, AssertionError):
        raise HTTPException(422, "Send order_id, kitchen and at least one item with name and qty")
    # a partner may send the same order twice; keep the first and say so
    new = con.execute("INSERT OR IGNORE INTO orders VALUES (?, ?, ?, ?, 'received', ?)", (partner, ref, kitchen, json.dumps(items), time.time())).rowcount
    return {"order_id": ref, "duplicate": not new}


@app.post("/login")
def login(form: dict, con=Depends(db)):
    u = con.execute("SELECT * FROM users WHERE email = ?", (str(form.get("email")),)).fetchone()
    salt, want = (u["salt"], u["hash"]) if u else (b"0" * 16, b"")  # hash either way, so timing does not reveal who has an account
    if not hmac.compare_digest(password_hash(str(form.get("password")), salt), want) or not u:
        raise HTTPException(401, "Wrong email or password")
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO sessions VALUES (?, ?, ?)", (hashlib.sha256(token.encode()).hexdigest(), u["email"], time.time() + SESSION_SECONDS))
    return {"token": token}


def kitchen_of(authorization: str = Header(), con=Depends(db)):
    token = hashlib.sha256(authorization.removeprefix("Bearer ").encode()).hexdigest()
    row = con.execute("SELECT u.kitchen FROM sessions s JOIN users u USING (email) WHERE token_hash = ? AND expires > ?", (token, time.time())).fetchone()
    if not row: raise HTTPException(401, "Log in again")
    return row["kitchen"]


@app.get("/orders")
def orders(kitchen=Depends(kitchen_of), con=Depends(db)):
    rows = con.execute("SELECT * FROM orders WHERE kitchen = ? AND status NOT IN ('picked_up', 'rejected') ORDER BY created", (kitchen,))
    return [dict(r) | {"items": json.loads(r["items"])} for r in rows]


@app.post("/orders/{partner}/{ref}/{status}")
def move(partner: str, ref: str, status: str, kitchen=Depends(kitchen_of), con=Depends(db)):
    o = con.execute("SELECT status FROM orders WHERE partner = ? AND ref = ? AND kitchen = ?", (partner, ref, kitchen)).fetchone()
    if not o: raise HTTPException(404, "No such order in your kitchen")
    if status not in STEPS.get(o["status"], ()): raise HTTPException(409, f"An order that is {o['status']} cannot become {status}")
    con.execute("UPDATE orders SET status = ? WHERE partner = ? AND ref = ?", (status, partner, ref))
    con.execute("INSERT INTO outbox (partner, ref, status, due) VALUES (?, ?, ?, ?)", (partner, ref, status, time.time()))
    return {"order_id": ref, "status": status}


def send_updates(con, client, now=None):
    """Send due status updates. A failed one waits longer each time, then is parked for a person."""
    now = now or time.time(); done = {"sent": 0, "retry": 0, "parked": 0}
    for u in con.execute("SELECT o.*, p.secret, p.callback FROM outbox o JOIN partners p ON p.name = o.partner WHERE state = 'waiting' AND due <= ? ORDER BY id", (now,)).fetchall():
        body, stamp = json.dumps({"order_id": u["ref"], "status": u["status"], "update_id": u["id"]}).encode(), str(int(now))
        try:
            client.post(u["callback"], content=body, headers={"X-Timestamp": stamp, "X-Signature": sign(u["secret"], stamp, body)}, timeout=5).raise_for_status()
            con.execute("UPDATE outbox SET state = 'sent', tries = tries + 1 WHERE id = ?", (u["id"],)); done["sent"] += 1
        except httpx.HTTPError as e:
            tries = u["tries"] + 1; parked = tries >= len(RETRY_WAIT)
            con.execute("UPDATE outbox SET tries = ?, due = ?, state = ?, error = ? WHERE id = ?", (tries, now + (0 if parked else RETRY_WAIT[tries]), "parked" if parked else "waiting", str(e)[:200], u["id"]))
            done["parked" if parked else "retry"] += 1
    con.commit(); return done
