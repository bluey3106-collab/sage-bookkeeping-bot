"""Commands:  python -m bot <command>

  setup                 save the Sage app Client ID and Secret (Windows Credential Manager)
  setup-ai              save the Claude API key (Windows Credential Manager)
  login                 log in to Sage with the spare account (read-only)
  businesses            list every client business the account can see, with IDs
  accounts --client ics list a client's bank / credit card accounts
  snapshot --client ics read-only run: builds output/<client> review <date>.xlsx
  feed-capture --client ics  open the bot's Chrome; you go to the bank feed, it saves what's on screen (read-only)
  feed-api-check --client ics check whether Sage's API shows anything of the bank feed (read-only)
  feed-test --client ics --capture <file.md>  compare the bot's feed suggestions with lines already processed
  learn --client ics    read everything Sage holds about a client -> knowledge pack + readable workbook
"""
from __future__ import annotations

import argparse
import getpass
import os


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m bot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    sub.add_parser("setup-ai")
    lg = sub.add_parser("login")
    lg.add_argument("--full-access", action="store_true", help="allow posting (not yet)")
    sub.add_parser("businesses")
    for name in ("accounts", "snapshot", "learn", "feed-capture", "feed-api-check"):
        p = sub.add_parser(name)
        p.add_argument("--client", required=True)
    ft = sub.add_parser("feed-test")
    ft.add_argument("--client", required=True)
    ft.add_argument("--capture", required=True, help="bank-feed-capture.md from Claude in Chrome")
    args = ap.parse_args()

    from . import config

    if args.cmd == "setup":
        cid = input("Sage Client ID: ").strip()
        secret = getpass.getpass("Sage Client Secret (hidden as you paste): ").strip()
        config.save_secret("sage_client_id", cid)
        config.save_secret("sage_client_secret", secret)
        print("Saved to Windows Credential Manager.")

    elif args.cmd == "setup-ai":
        key = getpass.getpass("Claude API key (hidden as you paste - nothing will show): ").strip()
        if not key.startswith("sk-ant-"):
            raise SystemExit("That doesn't look like a Claude API key (they start with sk-ant-). Nothing saved.")
        config.save_secret("anthropic_api_key", key)
        print("Saved to Windows Credential Manager.")

    elif args.cmd == "login":
        from . import sage_auth
        tokens = sage_auth.login(full_access=args.full_access)
        print(f"Logged in to Sage ({tokens['scope_requested']}).")

    elif args.cmd == "businesses":
        from .sage_api import SageClient
        for b in SageClient().businesses():
            print(f"{b.get('id')}   {b.get('displayed_as') or b.get('name')}")

    elif args.cmd == "accounts":
        from .sage_api import SageClient
        from .snapshot import resolve_business
        rules = config.load_rules(args.client)
        api = SageClient()
        api.business_id = resolve_business(api, rules)
        for a in api.bank_accounts():
            kind = (a.get("bank_account_type") or {}).get("displayed_as", "")
            print(f"{a.get('displayed_as'):<40} {kind:<15} balance {a.get('balance')}")

    elif args.cmd == "learn":
        from . import learn
        jpath, xpath = learn.run(args.client)
        print(f"Knowledge pack saved: {jpath}")
        print(f"Readable copy: {xpath}")
        if os.name == "nt":
            os.startfile(xpath)

    elif args.cmd == "feed-capture":
        from . import feed_capture
        folder = feed_capture.run(args.client)
        if os.name == "nt":
            os.startfile(folder)

    elif args.cmd == "feed-api-check":
        from .sage_api import SageClient, SageError
        from .snapshot import resolve_business
        rules = config.load_rules(args.client)
        api = SageClient()
        api.business_id = resolve_business(api, rules)
        for path in ("bank_reconciliations", "bank_feeds", "bank_feed_transactions",
                     "unreconciled_bank_transactions", "bank_statement_transactions"):
            try:
                data = api.get(path, {"items_per_page": 5})
                items = data.get("$items", data if isinstance(data, list) else [])
                print(f"{path:<34} OK   - {data.get('$total', len(items))} item(s)")
                for it in items[:3]:
                    print("      ", {k: v for k, v in it.items() if k in ("date", "displayed_as", "reference", "amount", "status", "closing_balance")})
            except SageError as e:
                print(f"{path:<34} not available ({str(e)[:60]}...)")
        a = api.bank_accounts()[0] if api.bank_accounts() else {}
        feed_keys = [k for k in a if "feed" in k.lower() or "reconcil" in k.lower()]
        print("bank account fields about feeds/reconciliation:", feed_keys or "none")

    elif args.cmd == "feed-test":
        from pathlib import Path
        from . import feed_test
        out = feed_test.run(args.client, Path(args.capture.strip('"')))
        print(f"Test results saved: {out}")
        if os.name == "nt":
            os.startfile(out)

    elif args.cmd == "snapshot":
        from . import snapshot
        out = snapshot.run(args.client)
        print(f"Review sheet saved: {out}")
        if os.name == "nt":
            os.startfile(out)  # opens it in Excel


if __name__ == "__main__":
    main()
