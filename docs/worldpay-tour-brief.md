# Brief: read-only tour of In Car Services' Worldpay account

## Who this is for
You are Claude in Chrome, working in Yashveer's browser. Yashveer is a bookkeeper at Smart Accountants. He is building a bookkeeping bot for his client **In Car Services Limited (ICS)**, and the bot needs to understand how ICS's Worldpay card takings and charges work so it can record them correctly in Sage.

Yashveer logs in to Worldpay himself before you start. **Never ask for, type or store a password.**

## Strict rules: this is a READ-ONLY tour
- **Look, read and download reports only.** Do not change any setting, profile, bank detail, user, or notification.
- **Never** click anything that issues a refund, cancels a transaction, raises or responds to a chargeback/dispute, orders equipment, changes a plan or pricing, or sends a message to Worldpay.
- Do not submit any form, except filters/date pickers on report screens that only change what is displayed.
- If a button's effect is unclear, **don't click it**. Note it in the report instead.
- Card numbers must stay masked. Never write a full card number, cardholder name, address or phone number into your report.
- If Worldpay asks for a security code or re-login, stop and ask Yashveer to do it.
- Stay inside the Worldpay site. Don't follow links to other websites.

## What to find out
Answer each question with what you actually saw on screen, and say **where** you saw it (menu path). If you can't find something, say "not found" and where you looked. Don't guess.

### A. Charges and VAT (most important)
1. Find the **monthly invoices / statements of charges** for the last 3 months.
2. For each charge type on them (e.g. transaction/service charges, scheme fees, authorisation fees, terminal rental, PCI compliance fee, minimum monthly service charge, chargeback fees), list:
   - the charge name exactly as Worldpay writes it
   - the amount each month
   - its **VAT treatment as shown on the invoice** (exempt, 20%, zero-rated, outside scope), plus the VAT amount if shown
3. Is Worldpay's **VAT registration number** printed on the invoices? (Yes/no only; don't copy it.)
4. **How are the charges collected?** Are they deducted from the daily payouts (net settlement), or taken as a separate monthly direct debit from the bank? Quote the wording that tells you.

### B. Payouts to the bank (settlements)
5. How often does Worldpay pay ICS's takings into the bank (daily, weekdays only, other)? How many days after the sale (e.g. next working day)?
6. Does one payout equal one day's card takings, or are days combined (e.g. Fri+Sat+Sun paid on Monday)?
7. What **reference or description** appears for a payout (the text that would show on the bank statement), if Worldpay shows it?
8. Are refunds and chargebacks taken off the payouts, or collected separately?
9. Are there different card types settled separately (e.g. Amex paid separately from Visa/Mastercard)?

### C. Transaction detail (for matching customer receipts)
10. Is there a report listing **individual card transactions** for a day or a payout (date, time, amount, card type, masked card number, auth code)? What is it called and where is it?
11. Can it be **downloaded** as CSV/Excel? Which formats are offered?
12. How many **terminals / outlets / merchant IDs** does ICS have? Is there any online payment (pay-by-link, virtual terminal, e-commerce) as well as the card machine?

## What to download (into Yashveer's Downloads folder)
- The **last 3 monthly invoices / statements of charges** (PDF).
- **One recent payout's transaction detail** for a normal weekday, as CSV or Excel if offered, otherwise PDF.
- Nothing else.

## What to give back
Write your findings as a markdown report in your reply, with this layout:

```
# Worldpay tour - In Car Services - <date>

## A. Charges and VAT
(table: charge name | month 1 | month 2 | month 3 | VAT treatment | where seen)
Collection method: ...

## B. Payouts
...

## C. Transaction detail
...

## Files downloaded
(list of file names)

## Things I didn't click or couldn't find
...
```

Yashveer will save your report as `worldpay-tour-report.md`, zip it with the downloaded files, and send it back.
