# REVIQ – SaaS Revenue Reconciliation under Ind AS 115

REVIQ rebuilds a SaaS company's revenue from its contracts, then reconciles that against what was **billed**, what was **booked in the GL** and what sits in **deferred revenue**. It explains every rupee of difference and calculates the SaaS metrics a CFO reports on.

It is the third tool in a series with **GSTIQ** (GSTR-2B ITC reconciliation) and **TDSIQ** (TDS reconciliation). All three follow the same approach: deterministic Python for every number, an optional AI layer that only explains the results, and a Streamlit front end.

> Built on fictional data (Saffron Stack Technologies Pvt Ltd, FY 2026-27). No real company information is used.

---

## The problem

Subscription businesses bill quarterly or annually in advance, but revenue has to follow the **service period**. Month-end close teams typically reconcile this in spreadsheets, and the same errors recur:

- an annual invoice booked as revenue in the month it is raised
- implementation fees recognised upfront
- terminations not reflected
- mid-month starts not prorated
- bundle discounts not allocated
- usage booked when invoiced instead of when consumed
- invoices that are duplicated, missing, mispriced, or carry the wrong GST

REVIQ automates that review.

## What it does

| Step | Output |
|---|---|
| Load & validate the workbook | Data-quality report (missing columns, orphan IDs, bad dates, term/billing mismatches) |
| Contract engine | Effective dates, monthly fees, **relative-SSP allocation**, billing calendar per line |
| Revenue schedule | Daily proration over the service period; termination true-up; point-in-time training; usage as incurred |
| Billing reconciliation | Invoices vs contract billing events: missing, duplicate (with credit-note pairing), price, late, wrong period, after termination |
| GST check | Place of supply → CGST+SGST / IGST / export under LUT; wrong type or amount, grouped per invoice |
| Revenue reconciliation | GL vs expected by line and month, with **root-cause classification** |
| Deferred revenue walk | GL vs schedule each month-end, explained by opening, billing and revenue differences; unexplained must be nil |
| SaaS metrics | MRR/ARR bridge, customers, bookings, billings, gross margin, CAC, ARPA, LTV, LTV:CAC, payback, GRR, NRR, logo churn, RPO |
| Outputs | Exception register with severity, evidence and draft adjusting entries; 14-sheet Excel pack; Streamlit app |
| AI layer (optional) | CFO commentary, plain-English explanation of each exception, "Ask REVIQ" Q&A – using only computed results |

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest                             # 54 tests: answer key, random stress datasets, template
streamlit run app/streamlit_app.py
```

In the app, click **Use sample data** or upload your own workbook in the same layout. To turn on AI commentary, set `ANTHROPIC_API_KEY` as an environment variable or in `.streamlit/secrets.toml`. Without a key, everything else works unchanged.

From Python:

```python
from reviq.pipeline import run
from reviq.report.excel_pack import build_pack

res = run("sample_data/REVIQ_Sample_Input_FY27.xlsx")
print(res.exceptions)                      # exception register
open("pack.xlsx", "wb").write(build_pack(res))
```

## Results on the sample data

| | Expected (contracts) | Per books | Difference |
|---|---|---|---|
| FY revenue | ₹1,01,21,604 | ₹1,04,74,012 | ₹3,52,408 |
| FY billing (net of GST) | ₹1,19,42,780 | ₹1,19,11,580 | (₹31,200) |
| Deferred revenue (net), 31-Mar-27 | ₹30,53,078 | ₹26,93,470 | (₹3,59,608) – fully explained |

REVIQ raises **21 exceptions plus 2 information items**: 7 High, 11 Medium and 3 Low severity. These are exactly the errors planted in the test data, with no false positives. ARR grows from ₹51.7 L to ₹1.06 Cr, with NRR of 98.3%, GRR of 84.8% and RPO of ₹70.6 L.

## Accounting policy implemented

- **Subscriptions and premium support** are stand-ready obligations, recognised daily over the service period (dates inclusive).
- **Implementation** is not distinct from the subscription (Ind AS 115.27–30), so it is recognised over the line's service period. On termination, the unrecognised non-refundable balance is released.
- **Training** is distinct and recognised on the delivery date.
- **Usage overage** is variable consideration recognised in the month of usage and invoiced on the 5th of the following month.
- **Allocation**: discounts stay on the line they were given on (115.82). Contracts flagged `Relative SSP` have their total invoiced price re-allocated across non-usage lines on relative SSP (115.76).
- **Termination** is prospective. Revenue runs at the original daily rate until the termination date, then cumulative revenue is trued up to the fees due.
- **Billing** is in advance at the start of each billing period, and one-time fees are invoiced at contract start. Whole months follow Excel `DATEDIF(start, end+1, "m")`.
- **Deferred revenue** = cumulative billing − cumulative revenue, per line. A positive balance is a contract liability and a negative one is unbilled revenue (a contract asset). Balance-sheet presentation nets these per contract (115.105).
- **RPO** = allocated price not yet recognised, excluding usage, split into within and beyond 12 months (115.120).
- **GST** for a company registered in Karnataka: CGST+SGST for intra-state supplies, IGST for inter-state, and nil for exports under LUT.

## Exception rules

`OPEN_BALANCE` · `BILL_MISSING` · `BILL_DUPLICATE` · `BILL_PRICE` · `BILL_LATE` · `BILL_PERIOD_MISMATCH` · `BILL_AFTER_TERMINATION` · `BILL_UNEXPECTED` · `BILL_CREDIT_NOTE` · `GST_TYPE` · `GST_AMOUNT` · `REV_INVOICE_BASIS` · `REV_UPFRONT_ONE_TIME` · `REV_AFTER_TERMINATION` · `REV_MISSED_PERIOD` · `REV_PRORATION` · `REV_ALLOCATION` · `REV_MISPOSTING` · `REV_CUTOFF_USAGE` · `REV_UNMAPPED` · `REV_OTHER` · `DEF_DIFFERENCE` · `DEF_UNEXPLAINED` · `USAGE_UNBILLED` (information)

Differences below the threshold in `config.yaml` (default ₹10) are treated as rounding. Severity depends on the size of the impact, on whether the item is timing-only, and on the area: GST and unexplained deferred revenue differences are always High.

## Using your own data

1. Download **`templates/REVIQ_Input_Template.xlsx`**, or click *Download blank input template* in the app.
2. Read the **Guide** sheet. It lists every sheet and column, says which are required, and gives the allowed values and an example for each.
3. Fill in `Company_Settings` (your GST state and the period to reconcile), then `Customers`, `Contracts`, `Contract_Lines`, `Invoices` and `GL_Revenue`. `Opening_Balances` and `GL_Trial_Balance` are recommended; `Usage` and `Opex` are optional.
4. Upload the file in the app. Missing columns, unknown IDs, duplicate keys and bad dates are reported before anything is reconciled.

The template has dropdowns for coded values (revenue pattern, billing frequency, allocation basis, tax type, Indian state), date and number checks, and a note on every header. `sample_data/REVIQ_Sample_Input_FY27.xlsx` is a fully filled-in example.

## Input workbook format

One sheet per source, with headers in row 1: `Company_Settings`, `Customers`, `Contracts`, `Contract_Lines`, `Usage`, `Invoices`, `GL_Revenue`, `Opening_Balances`, `GL_Trial_Balance`, `Opex`. Header matching ignores case, spacing and dash style, and extra columns are ignored. Column names and aliases are defined in `reviq/io/schemas.py`. To regenerate the template after changing the schema, run `python -m reviq.io.template`.

## Testing

`tests/fixtures/REVIQ_Expected_Results_FY27.xlsx` is a formula-driven answer key, built independently of the engine. The tests check that:

- the engine matches it line by line and month by month, to within ₹1, for revenue, cumulative revenue, billing, invoiced amounts, GL revenue, deferred revenue, allocations and RPO
- the deferred revenue walk ties in every month
- the KPIs agree with the answer key
- every planted error is found, and nothing else is flagged
- edge cases behave correctly: leap-year terms, mid-month starts, termination true-up, usage cut-off, multi-year annual billing and waived bundle items

The answer key is never read at runtime.

`tests/scenario_generator.py` adds stress testing. It generates random fictional companies with 30 customers, about 90 lines, renewals, terminations, bundles and usage, then plants up to 15 types of error on separate lines. REVIQ must reproduce the generator's own independently calculated schedules exactly and find precisely the planted errors. The tests also cover an error-free dataset (no exceptions), renamed column headers with missing optional sheets, and a broken file with orphan and duplicate IDs (rejected with clear messages). The same checks passed on 20 further random datasets before release.

## Project structure

```
reviq/
  io/        loader.py, schemas.py          – read + validate
  engine/    lines.py, schedules.py, dates.py – contract engine and schedules
  recon/     billing_recon.py, revenue_recon.py, deferred_recon.py, exceptions.py
  metrics/   saas.py                          – MRR bridge, retention, unit economics
  report/    excel_pack.py, formatting.py     – Excel pack, Indian number format
  ai/        commentary.py                    – optional Anthropic layer
  pipeline.py                                 – run() → Results
app/streamlit_app.py
config.yaml
```

## Deploy (Streamlit Community Cloud)

Push the repository to GitHub, create a new app pointing at `app/streamlit_app.py`, and optionally add `ANTHROPIC_API_KEY` under *Secrets*. `requirements.txt` is included.

## Limitations

- REVIQ is a portfolio demonstration, not a close control. Review all outputs before relying on them.
- It is single-currency (INR). It does not yet model forex on export receivables, TDS on collections, receivables ageing, or capitalised contract costs (115.91).
- Contract modifications other than termination (for example, mid-term price changes on the same line) should be entered as new lines.

---

Built by **Shamanth Gopal**, Chartered Accountant · [LinkedIn](https://www.linkedin.com/in/shamanth-gopal)
