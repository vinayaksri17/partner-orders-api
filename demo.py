"""Measure the webhook under load on this computer: 2,000 orders, 20% sent twice."""
import json
import os
import random
import sqlite3
import statistics
import tempfile
import time

from fastapi.testclient import TestClient

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "demo.db")
import app as service  # noqa: E402

con = sqlite3.connect(os.environ["DB_PATH"]); con.executescript(service.SCHEMA); con.execute("INSERT INTO partners VALUES ('eats', 'k', 'http://x')"); con.commit()
client = TestClient(service.app); random.seed(1)
refs = [f"Z{i}" for i in range(2000)]; send = refs + random.sample(refs, 400); random.shuffle(send); times = []
for ref in send:
    body, stamp = json.dumps({"order_id": ref, "kitchen": "Powai", "items": [{"name": "Dal", "qty": 1}]}).encode(), str(int(time.time()))
    t = time.perf_counter(); r = client.post("/webhooks/eats", content=body, headers={"X-Timestamp": stamp, "X-Signature": service.sign("k", stamp, body)}); times.append((time.perf_counter() - t) * 1000); assert r.status_code == 202
print(f"{len(send)} requests, {con.execute('SELECT count(*) FROM orders').fetchone()[0]} orders stored; median {statistics.median(times):.1f} ms, p95 {statistics.quantiles(times, n=20)[-1]:.1f} ms")
