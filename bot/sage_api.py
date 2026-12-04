"""Talks to the Sage Business Cloud Accounting API (v3.1).

Safety: the client is READ-ONLY unless created with allow_writes=True.
Any attempt to post, change or delete while read-only raises an error before
anything is sent to Sage.
"""
from __future__ import annotations

import time
from typing import Iterator

import requests

from . import sage_auth

BASE_URL = "https://api.accounting.sage.com/v3.1"


class SageError(RuntimeError):
    pass


class ReadOnlyError(SageError):
    pass


class SageClient:
    def __init__(self, business_id: str | None = None, allow_writes: bool = False,
                 token_provider=sage_auth.access_token, session: requests.Session | None = None):
        self.business_id = business_id
        self.allow_writes = allow_writes
        self._token = token_provider
        self._http = session or requests.Session()

    # ---- low level -------------------------------------------------------
    def _request(self, method: str, url: str, params: dict | None = None, json: dict | None = None) -> dict:
        if method != "GET" and not self.allow_writes:
            raise ReadOnlyError(f"Blocked {method} {url}: the bot is in read-only mode.")
        if not url.startswith("http"):
            url = BASE_URL + "/" + url.lstrip("/")
        for attempt in range(5):
            headers = {"Authorization": f"Bearer {self._token()}", "Accept": "application/json"}
            if self.business_id:
                headers["X-Business"] = self.business_id
            resp = self._http.request(method, url, params=params, json=json, headers=headers, timeout=60)
            if resp.status_code == 429 or resp.status_code >= 500:
                # Sage is busy or having a moment - wait and try again
                time.sleep(int(resp.headers.get("Retry-After", 2 ** attempt * 2)))
                continue
            if resp.status_code >= 400:
                raise SageError(f"Sage said {resp.status_code} for {method} {url}: {resp.text[:400]}")
            return resp.json() if resp.content else {}
        raise SageError(f"Sage kept refusing {method} {url} after 5 tries")

    def get(self, path: str, params: dict | None = None) -> dict:
        return self._request("GET", path, params=params)

    def get_all(self, path: str, params: dict | None = None, show_progress: bool = False) -> Iterator[dict]:
        """Every item from a list endpoint, following Sage's page links."""
        params = {"items_per_page": 200, **(params or {})}
        data = self.get(path, params)
        count = 0
        while True:
            items = data.get("$items", [])
            count += len(items)
            if show_progress:
                total = data.get("$total")
                print(f"\r    {path.replace('_', ' ')}: {count}" + (f" of {total}" if total else ""), end="", flush=True)
            yield from items
            nxt = data.get("$next")
            if not nxt:
                if show_progress:
                    print()
                return
            data = self.get(nxt if nxt.startswith("http") else BASE_URL + nxt)

    # ---- businesses & set-up --------------------------------------------
    def businesses(self) -> list[dict]:
        """All client businesses the logged-in account can see."""
        return list(self.get_all("businesses"))

    def bank_accounts(self) -> list[dict]:
        return list(self.get_all("bank_accounts", {"attributes": "all"}))

    def ledger_accounts(self) -> list[dict]:
        return list(self.get_all("ledger_accounts", {"attributes": "displayed_as,nominal_code,ledger_account_type"}))

    # ---- transactions ----------------------------------------------------
    def _dated(self, path: str, from_date: str, to_date: str) -> list[dict]:
        return list(self.get_all(path, {"attributes": "all", "from_date": from_date, "to_date": to_date},
                                 show_progress=True))

    def purchase_invoices(self, from_date, to_date):
        return self._dated("purchase_invoices", from_date, to_date)

    def purchase_credit_notes(self, from_date, to_date):
        return self._dated("purchase_credit_notes", from_date, to_date)

    def sales_invoices(self, from_date, to_date):
        return self._dated("sales_invoices", from_date, to_date)

    def sales_credit_notes(self, from_date, to_date):
        return self._dated("sales_credit_notes", from_date, to_date)

    def other_payments(self, from_date, to_date):
        """Bank payments/receipts not against an invoice (OTHER_PAYMENT / OTHER_RECEIPT)."""
        return self._dated("other_payments", from_date, to_date)

    def contact_payments(self, from_date, to_date):
        """Customer receipts and supplier payments (incl. payments on account)."""
        return self._dated("contact_payments", from_date, to_date)

    def bank_transfers(self, from_date, to_date):
        return self._dated("bank_transfers", from_date, to_date)
