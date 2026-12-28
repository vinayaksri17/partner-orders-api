"""Acceptance tests. Each one is named after the user story it checks in PRODUCT.md."""
import json
import sqlite3
import time

import httpx
import pytest
from fastapi.testclient import TestClient

import app as service

ORDER = {"order_id": "Z1", "kitchen": "Powai", "items": [{"name": "Dal", "qty": 2}]}


@pytest.fixture
def world(tmp_path, monkeypatch):
    path = str(tmp_path / "t.db"); monkeypatch.setenv("DB_PATH", path)
    con = sqlite3.connect(path); con.row_factory = sqlite3.Row; con.executescript(service.SCHEMA)
    con.execute("INSERT INTO partners VALUES ('eats', 'key1', 'https://partner.test/status')")
    service.add_user(con, "a@x.in", "Powai", "correct horse"); service.add_user(con, "b@x.in", "Andheri", "battery staple"); con.commit()
    return TestClient(service.app), con


def push(client, order=ORDER, secret="key1", age=0):
    body, stamp = json.dumps(order).encode(), str(int(time.time()) - age)
    return client.post("/webhooks/eats", content=body, headers={"X-Timestamp": stamp, "X-Signature": service.sign(secret, stamp, body)})


def login(client, email="a@x.in", password="correct horse"):
    r = client.post("/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {r.json().get('token')}"}, r.status_code


def test_story_1_signed_order_reaches_the_right_kitchen(world):
    client, _ = world
    assert push(client).status_code == 202
    assert [o["ref"] for o in client.get("/orders", headers=login(client)[0]).json()] == ["Z1"]
    assert client.get("/orders", headers=login(client, "b@x.in", "battery staple")[0]).json() == []


def test_story_2_duplicate_order_is_kept_once(world):
    client, con = world
    assert [push(client).json()["duplicate"] for _ in range(3)] == [False, True, True]
    assert con.execute("SELECT count(*) FROM orders").fetchone()[0] == 1


def test_story_3_forged_or_old_requests_are_refused(world):
    client, con = world
    assert push(client, secret="wrong").status_code == 401 and push(client, age=600).status_code == 401
    assert push(client, {"order_id": "Z2", "kitchen": "Powai", "items": []}).status_code == 422
    assert con.execute("SELECT count(*) FROM orders").fetchone()[0] == 0


def test_story_4_only_logged_in_staff_see_and_change_their_orders(world):
    client, _ = world; push(client)
    assert login(client, password="guess")[1] == 401 and login(client, "nobody@x.in")[1] == 401
    assert client.get("/orders", headers={"Authorization": "Bearer made-up"}).status_code == 401
    assert client.post("/orders/eats/Z1/accepted", headers=login(client, "b@x.in", "battery staple")[0]).status_code == 404


def test_story_5_steps_cannot_be_skipped(world):
    client, _ = world; push(client); h = login(client)[0]
    assert client.post("/orders/eats/Z1/picked_up", headers=h).status_code == 409
    assert [client.post(f"/orders/eats/Z1/{s}", headers=h).status_code for s in ("accepted", "ready", "picked_up")] == [200] * 3
    assert client.get("/orders", headers=h).json() == []


def test_story_6_failed_updates_retry_then_park(world):
    client, con = world; push(client); client.post("/orders/eats/Z1/accepted", headers=login(client)[0])
    down = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503))); now, seen = time.time() + 1, []
    for wait in (0, 60, 300, 1800):
        now += wait + 1; seen.append(service.send_updates(con, down, now))
    assert [s["retry"] for s in seen] == [1, 1, 1, 0] and seen[-1]["parked"] == 1


def test_story_6_update_arrives_signed_after_an_outage(world):
    client, con = world; push(client); client.post("/orders/eats/Z1/accepted", headers=login(client)[0]); got = []
    def partner(r):
        got.append(r); return httpx.Response(503 if len(got) == 1 else 200)
    http = httpx.Client(transport=httpx.MockTransport(partner)); now = time.time() + 1
    assert service.send_updates(con, http, now)["retry"] == 1 and service.send_updates(con, http, now + 61)["sent"] == 1
    r = got[-1]; assert r.headers["X-Signature"] == service.sign("key1", r.headers["X-Timestamp"], r.content)
