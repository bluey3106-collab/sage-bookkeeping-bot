# Sage Bookkeeping Bot

Daily bookkeeping assistant for Sage Business Cloud Accounting. Starts with In Car Services (ICS).

**Current stage: read-only.** It reads Sage and builds a review sheet. It cannot post anything:
Sage login is requested read-only, and the code blocks any posting before it reaches Sage.

## What it does now
- Reads ICS's last 12 months of coding and learns how each payee is normally coded.
- Finds payments on account and unallocated credit notes and suggests which invoices they clear.
- Lists unpaid invoices and credits.
- Builds `output\ICS review <date>.xlsx` with a Decision column (Approve / Change / Skip).

## Coming next
Bank feed screens (HSBC + cards), AutoEntry checks, email queries with draft replies, MFS import,
then posting of approved lines.

## One-off setup (Windows)

### 1. Install Python
Download Python 3.12 or later from python.org. On the first installer screen tick **"Add python.exe to PATH"**.

### 2. Get the bot
Download this repo (green **Code** button → Download ZIP) and unzip it to e.g. `C:\SageBot`.

### 3. Install its libraries
Open **PowerShell** in that folder (Shift + right-click in the folder → Open PowerShell window here):

```
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

If PowerShell refuses to run `activate`, run this once and try again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

### 4. Register the bot with Sage (free)
1. Go to https://developer.sage.com and sign in (any Sage ID is fine).
2. Create an app for **Sage Accounting**. Name: `ICS Bookkeeping Bot`.
3. Callback URL: `http://localhost:8765/callback` (must be exactly this).
4. Copy the **Client ID** and **Client Secret**.

```
python -m bot setup
```
Paste them in. They're stored in Windows Credential Manager, not in any file.

### 5. Log in to Sage
```
python -m bot login
```
Your browser opens. Sign in with the **spare Sage account** and click Allow.

### 6. Point it at ICS
```
python -m bot businesses
```
Copy the ID next to In Car Services into `rules\ics.yaml` (`sage_business_id`). Then:
```
python -m bot accounts --client ics
```
and fill in the bank / credit card names in `rules\ics.yaml`, marking which have a live feed.
Also fill in `locked_up_to` with the end date of the last filed VAT return.

## Daily use
Each time you open PowerShell in the folder, run `.venv\Scripts\activate` first.
```
python -m bot snapshot --client ics
```
The review sheet opens in Excel.

## Safety
- Read-only until we deliberately switch it over.
- Never posts on or before `locked_up_to`.
- Bank-feed accounts are only ever worked on the bank feed screen, never by creating payments
  through the API (that would duplicate when the feed line arrives).
- `data\` (logins) and `output\` (client data) are never committed to git.
