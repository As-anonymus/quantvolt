import pytest
from fastapi.testclient import TestClient

from qt.api import app, login_hits

H = {"X-QT": "1"}
CRED = {"username": "tester", "password": "a-long-test-password"}


@pytest.fixture
def anon():
    login_hits.clear()
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(anon):
    assert anon.post("/api/auth/setup", json=CRED, headers=H).status_code == 200
    return anon


def test_everything_needs_a_login(anon):
    for path in ("/api/state", "/api/settings", "/api/trades", "/api/groww/account"):
        assert anon.get(path).status_code == 401


def test_setup_works_only_once(client):
    assert client.post("/api/auth/setup", json={**CRED, "username": "intruder"}, headers=H).status_code == 409


def test_cross_site_writes_are_rejected(client):
    assert client.post("/api/kill", json={"reason": "x"}).status_code == 403


def test_repeated_bad_logins_are_throttled(client):
    codes = [client.post("/api/auth/login", json={**CRED, "password": "nope-nope-nope"}, headers=H).status_code for _ in range(7)]
    assert codes[0] == 401 and codes[-1] == 429


def test_live_mode_cannot_be_enabled(client):
    r = client.post("/api/mode", json={"mode": "LIVE"}, headers=H)
    assert r.status_code == 403 and "not built" in r.json()["detail"]


def test_paper_mode_needs_a_live_quote_source(client):
    r = client.post("/api/mode", json={"mode": "PAPER"}, headers=H)
    assert r.status_code == 409 and "Analytics Token" in r.json()["detail"]


def test_kill_switch_needs_typed_confirmation_to_resume(client):
    assert client.post("/api/kill", json={"reason": "test"}, headers=H).status_code == 200
    assert client.get("/api/state").json()["killed"] is True
    assert client.post("/api/resume", json={"confirm": "yes"}, headers=H).status_code == 422
    assert client.post("/api/resume", json={"confirm": "RESUME"}, headers=H).status_code == 200
    assert client.get("/api/state").json()["killed"] is False


def test_limits_are_validated_and_audited(client):
    lim = client.get("/api/settings").json()["limits"]
    assert client.put("/api/limits", json={**lim, "max_risk_per_trade_pct": 90}, headers=H).status_code == 422
    assert client.put("/api/limits", json={**lim, "capital": 25000}, headers=H).status_code == 200
    assert client.get("/api/settings").json()["limits"]["capital"] == 25000
    assert "limits.update" in [a["action"] for a in client.get("/api/audit").json()]


def test_saved_credentials_are_never_returned(client):
    client.put("/api/credentials/upstox", json={"token": "SENSITIVE-TOKEN-123"}, headers=H)
    for path in ("/api/settings", "/api/state", "/api/audit"):
        assert "SENSITIVE" not in client.get(path).text


def test_sessions_end_on_logout(client):
    client.post("/api/auth/logout", headers=H)
    assert client.get("/api/state").status_code == 401


def test_unknown_strategy_parameters_are_rejected(client):
    assert client.put("/api/strategies/momentum", json={"enabled": True, "params": {"bogus": 1}}, headers=H).status_code == 422
    assert client.put("/api/strategies/momentum", json={"enabled": True, "params": {"min_score": 0.7}}, headers=H).status_code == 200
