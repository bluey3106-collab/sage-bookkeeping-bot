# Brief for Claude in Chrome: read-only capture of the ICS bank feeds

You are helping Yashveer, a bookkeeper. He is logged in to **Sage Business Cloud Accounting** (app.sbc.sage.com) in this Chrome window with the business **In Car Services Limited (ICS)** open. You're working for another Claude session that is building his bookkeeping bot. It can't see Sage's bank feed screen, because the bank feed isn't in Sage's API. It needs (a) every line waiting on the feeds, written down exactly, and (b) a description of how the feed screen works, so it can later tell you which button to press for each line.

## Rules: read only, no exceptions
- **Look, scroll, search, filter, and open a line to view its details only.**
- **Never click** Match, Create, Transfer, Save, Post, Confirm, Reconcile, Allocate, Delete, Ignore, Hide, Refresh feed or anything else that processes or changes a line. Don't tick the select-all or bulk-action boxes.
- If opening a line shows an edit panel or form, read it, then close it with **Cancel / Close / X** without saving. If you're not sure a click is safe, don't click. Describe it instead.
- Don't log in or out. If Sage asks for a password or a text message code, **stop and ask Yashveer**.
- No full card or account numbers in the report. The last 4 digits are fine.

## Task 1: In Car Services 9771 (1220) bank feed
Banking → **In Car Services 9771** → the bank feed / transactions waiting to be processed (the "Draft" / to-process tab). Load **every** line: scroll to the bottom, and use "show more" or the next pages if there are any.

For **each** line, record:
| # | Date | Bank description (word for word, full text) | Money out | Money in | What Sage shows on the line (e.g. "Match found", a suggested contact/nominal, "Transfer", nothing) | Button(s) on the line (Create / Match / ...) |

Then pick **3 example lines** and open each to view its details, without saving:
1. a line showing **"Match found"**
2. a line with a **suggested contact/nominal** but no match
3. a line with **nothing suggested**

For each example, write down **every field** in the panel that opens (e.g. type: payment / receipt / transfer, contact, ledger/nominal, VAT rate, reference, the candidate invoice(s) for a match with their numbers, dates and amounts). Also note the exact names of the buttons and tabs, and how you'd get from the list to that panel. Close each panel without saving.

## Task 2: Capital on Tap (1260) bank feed
Same as Task 1: list every waiting line. Open one line as an example, if there is one.

## Task 3: how the feed screen works (for the bot's instructions later)
Describe briefly, in steps a person could follow:
- How to get from Sage's home page to each account's bank feed (menu names, tab names).
- The tabs on the feed screen (e.g. Draft / Completed) and what each holds.
- What the options are when you **Create** from a line: e.g. Payment, Receipt, Transfer, Supplier payment, Customer receipt. List the choices shown, but don't pick one and save.
- How **Match** shows candidates and how a person picks one.
- Anything else on the page that matters (balances shown, a "bank balance vs Sage balance" figure, last feed update time).

## What to send back
Save the report as **`bank-feed-capture.md`** (or put it in your final message):

```
# ICS bank feed capture - <date and time>

## 9771 - <n> lines waiting (bank balance £x, Sage balance £y, feed last updated ...)
(table of every line)

### Example lines opened
(3 examples, every field)

## Capital on Tap - <n> lines waiting
(table + example)

## How the feed screen works
(steps)

## Anything I couldn't do, and why
```

Copy every bank description **exactly** as Sage shows it, because the bot matches on that text. Screenshots of the list and each example panel help, if you can take them.
