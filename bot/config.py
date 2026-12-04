"""Paths, secrets and client rules.

Secrets (Sage app secret, later the Claude API key) are kept in the operating
system's password store (Windows Credential Manager) via
the `keyring` library. They are never written to files in this folder.
"""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"        # tokens, browser profile - git-ignored
OUTPUT_DIR = ROOT / "output"    # review sheets - git-ignored
RULES_DIR = ROOT / "rules"

KEYRING_SERVICE = "sage-bookkeeping-bot"


def _keyring():
    import keyring  # imported lazily so tests don't need it
    return keyring


def save_secret(name: str, value: str) -> None:
    _keyring().set_password(KEYRING_SERVICE, name, value)


def get_secret(name: str) -> str | None:
    return _keyring().get_password(KEYRING_SERVICE, name)


def sage_app_credentials() -> tuple[str, str]:
    cid, secret = get_secret("sage_client_id"), get_secret("sage_client_secret")
    if not cid or not secret:
        raise RuntimeError("Sage app details not saved yet. Run:  python -m bot setup")
    return cid, secret


def load_rules(client: str) -> dict:
    path = RULES_DIR / f"{client.lower()}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"No rules file for '{client}' (expected {path})")
    return yaml.safe_load(path.read_text(encoding="utf-8"))
