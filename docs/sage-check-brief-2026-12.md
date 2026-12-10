# Brief for Claude in Chrome: read-only check of In Car Services in Sage

You are helping Yashveer, a bookkeeper. He is already logged in to **Sage Business Cloud Accounting** in this Chrome window and has opened the business **In Car Services Limited (ICS)**. You are working for another Claude session that builds his bookkeeping bot. That session needs facts from Sage that it can't see through the API.

## Rules: read only, no exceptions
- **Look, search, filter, open and scroll only.** Never click Save, Post, Create, Match, Reconcile, Allocate, Delete, Void, Archive, Edit, Submit, Approve, Publish or anything else that changes data.
- Never change settings, never connect or disconnect bank feeds, never refresh or re-import the bank feed.
- If a page opens in edit mode, leave it with **Cancel** or **Back** and don't save.
- Don't log in or out. If Sage asks for a password or a text message code, **stop and ask Yashveer** to enter it.
- If you're unsure whether a click changes something, don't click. Note it in the report instead.
- Don't copy full card numbers, bank account numbers or passwords into the report. The last 4 digits are fine.

## Task 1: regular payments missing from Sage since October
These payments used to go out of **In Car Services 9771 (1220)** every month but have no entry in Sage after the "Last in Sage" date:

| Payee | Usual amount | Usual day | Last in Sage | Look for |
|---|---|---|---|---|
| Smart Accountants | £474.00 | 1st | 1 Oct 2026 | Nov, Dec 2026 |
| BT | £183.35 | 20th | 30 Sep 2026 | Oct, Nov 2026 |
| Verisure | £53.05 | 1st | 1 Oct 2026 | Nov, Dec 2026 |
| Waste Managed | £72.00 | 8th | 8 Oct 2026 | Nov, Dec 2026 |
| Pressable | £19.36 | 27th | 28 Oct 2026 | Nov 2026 |

For each one, check in this order and stop when you find it:
1. **Bank feed waiting to be processed:** Banking → In Car Services 9771 → the bank feed / "To Process" (unprocessed) transactions. Search or scroll for the payee name or amount. Amounts may vary slightly (BT varies).
2. **Posted under another name or account:** Banking → 9771 → processed transactions (and Capital on Tap (1260)), searching by amount around the usual date. Note the contact and nominal it went to.
3. **Posted as a supplier invoice/payment:** Contacts → search the payee → open the contact → look at its activity from Oct 2026 onwards.
4. If it's nowhere, write "Not in Sage or on the feed". It may be cancelled, or the feed may be missing lines.

## Task 2: Jivaji Auto Factors Ltd (about £144 a month on the 1st)
It's mostly coded to Consultancy & Professional Fees (7620), but sometimes to Computer & Software (7550) or Cost of Sales - Goods (5000).
1. Contacts → **Jivaji Auto Factors Ltd** → activity. List the last 6 transactions (date, type, amount, nominal, reference/description).
2. Open 2 or 3 of the £144 invoices or payments. If there's an attached invoice (AutoEntry image or PDF), read it and write down **what it's for**: e.g. software, a diagnostic subscription, a rental or parts. Quote the wording on the invoice.

## Task 3: the £600 Worldpay chargeback (29 Sep 2026)
On 29 Sep 2026 a debit **"WORLDPAY BF2019…" £600.00** left 9771. It was posted as a **bank transfer from 9771 to Credit Card Control Worldpay (1230)**.
1. Find that transfer (Banking → 9771, or Banking → Credit Card Control Worldpay (1230), around 29 Sep 2026) and note its exact reference.
2. In **Credit Card Control Worldpay (1230)**, check whether anything has since cleared the £600: e.g. an entry of £600 out, a journal, or a refund. Note what you find.
3. Note the current balance shown for 1230 on the Banking page.

## What to send back
Write the report as a Markdown file named `sage-check-report.md` (or put it in your final message) in this layout, and stick to what you actually saw:

```
# Sage check report - ICS - <date>

## Task 1 - missing regular payments
| Payee | Month | Found? (feed waiting / posted elsewhere / not found) | Where + date + amount | Contact & nominal used (if posted) | Bank text on the feed |

## Task 2 - Jivaji Auto Factors
- Last 6 transactions: (table)
- What the £144 is for: (quote the invoice wording)

## Task 3 - chargeback
- Transfer found: date, reference, amount, from/to
- Anything clearing it in 1230 since:
- 1230 balance today:

## Anything else odd I noticed (optional, read only)

## Anything I couldn't check, and why
```

Include screenshots where they help, especially of any unprocessed bank feed lines.
