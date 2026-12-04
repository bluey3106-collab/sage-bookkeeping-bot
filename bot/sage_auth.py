"""Sage Business Cloud Accounting login (OAuth2).

How it works:
- `python -m bot login` opens your browser on Sage's login page.
- You sign in with the spare account and click Allow.
- Sage sends a one-time code back to a tiny web server this script runs on
  your own computer (http://localhost:8765/callback), and the script swaps it
  for tokens.
- Tokens are saved in data/sage_tokens.json (never committed to git).
  The access token lasts 5 minutes and is refreshed automatically; the refresh
  token lasts about 31 days and is renewed every time it is used, so as long as
  the bot runs at least once a month you won't need to log in again.

Scope: by default we ask Sage for READ-ONLY access. Run
`python -m bot login --full-access` only when we're ready to post.
"""
from __future__ import annotations

import http.server
import json
import secrets
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

from . import config

AUTH_URL = "https://www.sageone.com/oauth2/auth/central"
TOKEN_URL = "https://oauth.accounting.sage.com/token"
REDIRECT_PORT = 8765
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}/callback"
TOKEN_FILE = config.DATA_DIR / "sage_tokens.json"


class AuthError(RuntimeError):
    pass


def _save(tokens: dict) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    now = time.time()
    tokens["access_expires_at"] = now + int(tokens.get("expires_in", 300)) - 30
    tokens["refresh_expires_at"] = now + int(tokens.get("refresh_token_expires_in", 2678400))
    TOKEN_FILE.write_text(json.dumps(tokens, indent=2))


def load_tokens() -> dict:
    if not TOKEN_FILE.exists():
        raise AuthError("Not logged in to Sage yet. Run:  python -m bot login")
    return json.loads(TOKEN_FILE.read_text())


def login(full_access: bool = False) -> dict:
    client_id, client_secret = config.sage_app_credentials()
    state = secrets.token_urlsafe(16)
    params = {
        "filter": "apiv3.1",
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": "full_access" if full_access else "readonly",
        "state": state,
    }
    result: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result["code"] = (q.get("code") or [None])[0]
            result["state"] = (q.get("state") or [None])[0]
            result["error"] = (q.get("error") or [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Sage login received - you can close this tab." if result["code"] else "Sage login failed - check the terminal."
            self.wfile.write(f"<html><body style='font-family:sans-serif'><h2>{msg}</h2></body></html>".encode())

        def log_message(self, *args):  # keep the terminal quiet
            pass

    server = http.server.HTTPServer(("localhost", REDIRECT_PORT), Handler)
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    url = AUTH_URL + "?" + urllib.parse.urlencode(params)
    print("Opening Sage login in your browser. If it doesn't open, paste this link:\n" + url)
    webbrowser.open(url)
    t.join(timeout=300)
    server.server_close()

    if not result.get("code"):
        raise AuthError(f"No code came back from Sage (error: {result.get('error')}). Try again.")
    if result.get("state") != state:
        raise AuthError("Login state didn't match - possible stale browser tab. Try again.")

    resp = requests.post(TOKEN_URL, data={
        "client_id": client_id,
        "client_secret": client_secret,
        "code": result["code"],
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
    }, timeout=30)
    if resp.status_code != 200:
        raise AuthError(f"Sage refused the token swap ({resp.status_code}): {resp.text[:300]}")
    tokens = resp.json()
    tokens["scope_requested"] = params["scope"]
    _save(tokens)
    return tokens


def access_token() -> str:
    """Return a valid access token, refreshing it if it has expired."""
    tokens = load_tokens()
    if time.time() < tokens.get("access_expires_at", 0):
        return tokens["access_token"]
    if time.time() > tokens.get("refresh_expires_at", 0):
        raise AuthError("Sage login has expired (over 31 days unused). Run:  python -m bot login")
    client_id, client_secret = config.sage_app_credentials()
    resp = requests.post(TOKEN_URL, data={
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": tokens["refresh_token"],
        "grant_type": "refresh_token",
    }, timeout=30)
    if resp.status_code != 200:
        raise AuthError(f"Couldn't refresh the Sage login ({resp.status_code}). Run:  python -m bot login")
    new = resp.json()
    new["scope_requested"] = tokens.get("scope_requested", "readonly")
    _save(new)
    return new["access_token"]
