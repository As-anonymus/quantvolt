"""Groww account access through the official REST API (groww.in/trade-api/docs/curl).

Read-only by design: funds, positions, holdings and orders. Order placement is Phase 5 and does not exist here.
"""
import hashlib
import time
from datetime import datetime

import httpx
import pyotp

BASE = "https://api.groww.in"


class GrowwError(RuntimeError):
    pass


class GrowwClient:
    def __init__(self, api_key: str, secret: str = "", totp_secret: str = ""):
        self._key, self._secret, self._totp = api_key, secret, totp_secret
        self._token, self._expires = "", 0.0
        self._http = httpx.AsyncClient(base_url=BASE, timeout=15, headers={"Accept": "application/json", "X-API-VERSION": "1.0"})

    async def close(self):
        await self._http.aclose()

    async def _call(self, method: str, path: str, **kw) -> dict:
        try:
            r = await self._http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise GrowwError(f"Groww is not reachable ({type(e).__name__})") from None
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code >= 400 or body.get("status") == "FAILURE":
            err = body.get("error") or {}
            hint = {401: "session expired or not approved today", 403: "access forbidden", 429: "rate limit reached"}.get(r.status_code, "")
            raise GrowwError(err.get("message") or f"Groww returned HTTP {r.status_code} {hint}".strip())
        return body

    async def _auth(self) -> dict:
        if not self._token or time.time() > self._expires:
            if self._totp:
                body = {"key_type": "totp", "totp": pyotp.TOTP(self._totp).now()}
            else:
                stamp = str(int(time.time()))
                body = {"key_type": "approval", "timestamp": stamp, "checksum": hashlib.sha256((self._secret + stamp).encode()).hexdigest()}
            out = await self._call("POST", "/v1/token/api/access", json=body, headers={"Authorization": f"Bearer {self._key}"})
            out = out.get("payload", out)
            if not out.get("token"):
                raise GrowwError("Groww did not return an access token")
            self._token = out["token"]
            limit = time.time() + 3600  # refresh hourly even if the documented expiry is later
            try:
                self._expires = min(limit, datetime.fromisoformat(out["expiry"]).timestamp())
            except (KeyError, ValueError):
                self._expires = limit
        return {"Authorization": f"Bearer {self._token}"}

    async def _get(self, path: str, **params) -> dict:
        return (await self._call("GET", path, params=params, headers=await self._auth())).get("payload") or {}

    async def funds(self) -> dict:
        p = await self._get("/v1/margins/detail/user")
        return {"cash": p.get("clear_cash"), "margin_used": p.get("net_margin_used"),
                "intraday_available": (p.get("equity_margin_details") or {}).get("mis_balance_available")}

    async def positions(self) -> list[dict]:
        return [{"symbol": p["trading_symbol"], "qty": p["quantity"], "avg_price": p.get("net_price"), "product": p.get("product"),
                 "realised": p.get("realised_pnl")} for p in (await self._get("/v1/positions/user", segment="CASH")).get("positions") or []]

    async def holdings(self) -> list[dict]:
        return [{"symbol": h["trading_symbol"], "qty": h["quantity"], "avg_price": h.get("average_price")}
                for h in (await self._get("/v1/holdings/user")).get("holdings") or []]

    async def orders(self) -> list[dict]:
        return (await self._get("/v1/order/list", segment="CASH", page=0, page_size=25)).get("order_list") or []
