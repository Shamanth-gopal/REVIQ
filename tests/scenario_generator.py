"""Independent random scenario generator for stress-testing REVIQ.

Builds a fresh fictional SaaS dataset (FY 2027-28), computes the truth with its own
implementation of the accounting rules (no REVIQ code imported), plants a chosen set of
errors on separate lines, and writes the workbook in REVIQ's input format.
"""
from __future__ import annotations

import datetime as dt
import random
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd
from dateutil.relativedelta import relativedelta as rdl

D = dt.date
REC, OTR, PIT, USG = "Ratable – recurring", "Ratable – one-time fee", "Point in time", "Usage – as incurred"
FY_START, FY_END, OPEN = D(2027, 4, 1), D(2028, 3, 31), D(2027, 3, 31)
HOME = "Karnataka"
INTERVAL = {"Annual": 12, "Quarterly": 3, "Monthly": 1}


def edate(d, n): return d + rdl(months=n)
def eom(d): return d.replace(day=1) + rdl(months=1) - timedelta(1)
def ddm(a, b): r = rdl(b, a); return r.years * 12 + r.months
def r0(x): return float(Decimal(str(x)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
def r2(x): return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


MONTH_ENDS = [eom(edate(FY_START, i)) for i in range(12)]
ALL_ENDS = [OPEN] + MONTH_ENDS
STATES = ["Karnataka", "Maharashtra", "Tamil Nadu", "Delhi", "Gujarat", "Telangana", "Kerala", "West Bengal"]
EXPORTS = ["USA", "UAE", "Singapore", "United Kingdom", "Germany"]
WORDS = ["Amber", "Banyan", "Cedar", "Delta", "Ember", "Falcon", "Granite", "Harbor", "Iris", "Juniper", "Kestrel",
         "Lotus", "Maple", "Nimbus", "Onyx", "Pine", "Quill", "Raven", "Sable", "Teak", "Umber", "Vega", "Willow",
         "Xenon", "Yarrow", "Zephyr", "Arjun", "Bodhi", "Chandra", "Durga", "Ganga", "Indra", "Kaveri", "Meru"]
SUFFIX = ["Logistics", "Facilities", "Power", "Retail", "Foods", "Telecom", "Infra", "Pharma", "Motors", "Textiles"]


class Scenario:
    def __init__(self, seed: int, n_customers: int = 30, plant: tuple[str, ...] = ()):
        self.rnd = random.Random(seed)
        self.seed = seed
        self.n = n_customers
        self.plant_rules = plant
        self.planted: list[tuple[str, str]] = []   # (rule, line label as REVIQ reports it)
        self._build()

    # ------------------------------------------------------------------ data
    def _build(self):
        R = self.rnd
        self.customers, self.contracts, self.lines, self.usage = [], [], [], []
        names = R.sample([f"{w} {s}" for w in WORDS for s in SUFFIX], self.n)
        n_term = 0
        for i in range(self.n):
            cid = f"C{i + 1:03d}"
            export = R.random() < 0.2
            country = R.choice(EXPORTS) if export else "India"
            state = "" if export else R.choice(STATES)
            self.customers.append([cid, names[i] + (" Inc" if export else " Pvt Ltd"), country, state or None,
                                   R.choice(["SMB", "Mid-market", "Enterprise"]), R.choice(["Inbound", "Outbound", "Partner"]), None])
            # first contract
            start = D(R.choice([2025, 2026, 2026, 2027, 2027]), R.randint(1, 12), R.choice([1, 1, 1, 5, 10, 15, 20]))
            if start > D(2028, 2, 1):
                start = D(2028, 2, 1)
            k = 0
            while start <= FY_END and k < 3:
                k += 1
                kid = f"{cid}-K{k}"
                term = R.choice([12, 12, 12, 24, 36])
                freq = R.choice(["Annual", "Quarterly", "Monthly"])
                end = edate(start, term) - timedelta(1)
                basis = "Relative SSP" if R.random() < 0.1 else "Line price"
                tdate = None
                if n_term < 3 and freq == "Monthly" and start.day == 1 and R.random() < 0.3:
                    cand = eom(edate(FY_START, R.randint(2, 9)))
                    if start < cand < end:
                        tdate = cand
                        n_term += 1
                ctype = "New" if k == 1 else "Renewal"
                signed = start - timedelta(R.randint(5, 30))
                self.contracts.append([kid, cid, ctype, f"{cid}-K{k - 1}" if k > 1 else None, signed, start, end, term, freq,
                                       "In advance", basis, "Terminated" if tdate else "Active", tdate,
                                       "Fees payable to termination date" if tdate else None, None])
                seats = R.randint(10, 150)
                lp = R.choice([900, 1200, 1500])
                disc = R.choice([0, 0, .05, .1, .15])
                n = 1
                self._line(kid, cid, n, "SKU-CORE", REC, seats, lp, disc, None, None, start, end); n += 1
                if R.random() < 0.2:
                    self._line(kid, cid, n, "SKU-SUP", REC, 1, R.choice([5000, 8000, 10000]), 0, None, None, start, end); n += 1
                if k == 1 and (R.random() < 0.5 or basis == "Relative SSP"):
                    fee = R.choice([40000, 75000, 120000, 200000])
                    self._line(kid, cid, n, "SKU-IMPL", OTR, 1, None, 0, 0 if basis == "Relative SSP" else fee, fee * 1.25,
                               start, end); n += 1
                if k == 1 and (R.random() < 0.25 or basis == "Relative SSP"):
                    fee = R.choice([20000, 30000, 50000])
                    self._line(kid, cid, n, "SKU-TRN", PIT, 1, None, 0, 0 if basis == "Relative SSP" else fee, fee, start, end,
                               delivery=start + timedelta(R.randint(7, 40))); n += 1
                if R.random() < 0.2:
                    lid = self._line(kid, cid, n, "SKU-API", USG, 1, None, 0, None, None, start, end,
                                     incl=R.choice([100000, 250000, 500000]), rate=R.choice([200, 300, 500])); n += 1
                    m = edate(start.replace(day=1), 1)
                    last = min(eom(end), FY_END)
                    if tdate:
                        last = min(last, tdate)
                    while m <= last:
                        ln = self.lines[-1]
                        actual = int(ln["incl"] * R.uniform(0.7, 1.6) / 1000) * 1000
                        self.usage.append(dict(month=m, line=lid, cust=cid, incl=ln["incl"], actual=actual, rate=ln["rate"]))
                        m = edate(m, 1)
                if tdate or R.random() < 0.25:     # churn
                    break
                start = end + timedelta(1)
        self._derive()

    def _line(self, kid, cid, n, sku, pat, qty, lp, disc, fee1, ssp, S, E, delivery=None, incl=None, rate=None):
        lid = f"{kid}-{n:02d}"
        self.lines.append(dict(id=lid, con=kid, cust=cid, sku=sku, pat=pat, qty=qty, lp=lp, disc=disc, fee1=fee1,
                               ssp=ssp, S=S, E=E, deliv=delivery, incl=incl, rate=rate))
        return lid

    def _derive(self):
        con = {c[0]: c for c in self.contracts}
        for ln in self.lines:
            c = con[ln["con"]]
            ln["G"] = min(ln["E"], c[12]) if c[12] else ln["E"]
            ln["F"] = INTERVAL[c[8]]
            ln["basis"] = c[10]
            if ln["pat"] == REC:
                ln["fee"] = r2(ln["qty"] * ln["lp"] * (1 - ln["disc"]))
                ln["H0"] = ddm(ln["S"], ln["E"] + timedelta(1))
                ln["H"] = ddm(ln["S"], ln["G"] + timedelta(1))
                ln["J0"], ln["J"] = ln["fee"] * ln["H0"], ln["fee"] * ln["H"]
                if ln["ssp"] is None:
                    ln["ssp"] = ln["lp"] * ln["qty"] * ln["H0"]
            else:
                ln["fee"], ln["H0"], ln["H"] = 0.0, 0, 0
                ln["J0"] = ln["J"] = 0.0 if ln["pat"] == USG else float(ln["fee1"])
                if ln["ssp"] is None:
                    ln["ssp"] = 0.0
        for ln in self.lines:
            sib = [x for x in self.lines if x["con"] == ln["con"] and x["pat"] != USG]
            if ln["pat"] == USG:
                ln["O0"] = ln["O"] = 0.0
            elif ln["basis"] == "Relative SSP":
                ln["O0"] = ln["O"] = sum(x["J0"] for x in sib) * ln["ssp"] / sum(x["ssp"] for x in sib)
            else:
                ln["O0"], ln["O"] = ln["J0"], ln["J"]
            ln["R"] = ln["H"] // ln["F"] if ln["pat"] == REC else 0
            ln["Sper"] = ln["fee"] * ln["F"]
        for u in self.usage:
            u["amt"] = max(0, u["actual"] - u["incl"]) / 1000 * u["rate"]
        self.L = {x["id"]: x for x in self.lines}
        self.exp_rev = {x["id"]: self._monthly(self.cum_rev, x) for x in self.lines}
        self.exp_bill = {x["id"]: self._monthly(self.cum_bill, x) for x in self.lines}

    # ------------------------------------------------------------------ truth
    def cum_rev(self, ln, X):
        if ln["pat"] == USG:
            return sum(u["amt"] for u in self.usage if u["line"] == ln["id"] and u["month"] <= X)
        if ln["pat"] == PIT:
            return ln["O"] if ln["deliv"] and X >= ln["deliv"] else 0.0
        if X < ln["S"]:
            return 0.0
        if X >= ln["G"]:
            return ln["O"]
        return ln["O0"] * ((min(X, ln["E"]) - ln["S"]).days + 1) / ((ln["E"] - ln["S"]).days + 1)

    def cum_bill(self, ln, X):
        if ln["pat"] == USG:
            return sum(u["amt"] for u in self.usage if u["line"] == ln["id"] and edate(u["month"], 1).replace(day=5) <= X)
        if ln["pat"] == REC:
            if X < ln["S"]:
                return 0.0
            return min(ln["R"], ddm(ln["S"], min(X, ln["G"])) // ln["F"] + 1) * ln["Sper"]
        return ln["J"] if X >= ln["S"] else 0.0

    def _monthly(self, fn, ln):
        v = [fn(ln, X) for X in ALL_ENDS]
        return [v[i + 1] - v[i] for i in range(12)]

    # ------------------------------------------------------------------ books (correct) + planted errors
    def tax_type(self, cid):
        c = next(x for x in self.customers if x[0] == cid)
        if c[2] != "India":
            return "Export – LUT (nil)"
        return "CGST+SGST" if c[3] == HOME else "IGST"

    def books(self):
        R = self.rnd
        inv = []
        for ln in self.lines:
            if ln["pat"] == REC:
                for k in range(ln["R"]):
                    d = edate(ln["S"], k * ln["F"])
                    if FY_START <= d <= FY_END:
                        inv.append(dict(date=d, doc="Tax invoice", line=ln["id"], frm=d,
                                        to=min(edate(ln["S"], (k + 1) * ln["F"]) - timedelta(1), ln["G"]), amt=ln["Sper"]))
            elif ln["pat"] in (OTR, PIT):
                if FY_START <= ln["S"] <= FY_END and ln["J"] > 0:
                    inv.append(dict(date=ln["S"], doc="Tax invoice", line=ln["id"], frm=ln["S"],
                                    to=ln["deliv"] if ln["pat"] == PIT else ln["E"], amt=ln["J"]))
            else:
                for u in self.usage:
                    if u["line"] == ln["id"] and u["amt"] > 0:
                        d = edate(u["month"], 1).replace(day=5)
                        if FY_START <= d <= FY_END:
                            inv.append(dict(date=d, doc="Tax invoice", line=ln["id"], frm=u["month"], to=eom(u["month"]), amt=u["amt"]))
        for x in inv:
            x["tax"] = self.tax_type(self.L[x["line"]]["cust"])
            x["rate"] = 0.18
        gl = {k: [r0(v) for v in vals] for k, vals in self.exp_rev.items()}
        open_exp = {x["id"]: self.cum_bill(x, OPEN) - self.cum_rev(x, OPEN) for x in self.lines}
        open_gl = {k: r0(v) for k, v in open_exp.items() if abs(v) > 0.004}
        extra_gl = []
        used = set()
        self.skipped = []

        def pick(cond):
            cands = [x for x in self.lines if x["id"] not in used and x["con"] not in {self.L[u]["con"] for u in used} and cond(x)]
            if not cands:
                return None
            x = R.choice(cands)
            used.add(x["id"])
            return x

        def fy_invoices(lid, docs=("Tax invoice",)):
            return [x for x in inv if x["line"] == lid and x["doc"] in docs]

        for rule in self.plant_rules:
            ok = True
            if rule == "BILL_MISSING":
                x = pick(lambda l: l["pat"] == REC and fy_invoices(l["id"]))
                ok = bool(x)
                if ok:
                    inv.remove(R.choice(fy_invoices(x["id"])))
            elif rule == "BILL_DUPLICATE":
                x = pick(lambda l: l["pat"] == REC and fy_invoices(l["id"]))
                ok = bool(x)
                if ok:
                    d = dict(R.choice(fy_invoices(x["id"]))); d["dup"] = True; inv.append(d)
            elif rule == "BILL_PRICE":
                x = pick(lambda l: l["pat"] == REC and fy_invoices(l["id"]))
                ok = bool(x)
                if ok:
                    R.choice(fy_invoices(x["id"]))["amt"] *= 1.10
            elif rule == "BILL_LATE":
                x = pick(lambda l: l["pat"] == REC and [i for i in fy_invoices(l["id"]) if i["date"] <= D(2028, 2, 15)])
                ok = bool(x)
                if ok:
                    i = R.choice([i for i in fy_invoices(x["id"]) if i["date"] <= D(2028, 2, 15)]); i["date"] += timedelta(20)
            elif rule == "BILL_AFTER_TERMINATION":
                x = pick(lambda l: l["pat"] == REC and l["G"] < l["E"] and l["G"] < D(2028, 2, 1))
                ok = bool(x)
                if ok:
                    d = x["G"] + timedelta(1)
                    inv.append(dict(date=d, doc="Tax invoice", line=x["id"], frm=d, to=eom(d), amt=x["fee"],
                                    tax=self.tax_type(x["cust"]), rate=0.18))
            elif rule == "GST_TYPE":
                x = pick(lambda l: self.tax_type(l["cust"]).startswith("Export") and fy_invoices(l["id"]))
                ok = bool(x)
                if ok:
                    R.choice(fy_invoices(x["id"]))["tax"] = "IGST"
            elif rule == "GST_AMOUNT":
                x = pick(lambda l: self.tax_type(l["cust"]) == "IGST" and fy_invoices(l["id"]))
                ok = bool(x)
                if ok:
                    R.choice(fy_invoices(x["id"]))["rate"] = 0.12
            elif rule == "REV_INVOICE_BASIS":
                x = pick(lambda l: l["pat"] == REC and l["F"] == 12 and l["basis"] == "Line price" and l["G"] == l["E"]
                         and any(FY_START <= i["date"] <= D(2027, 12, 31) for i in fy_invoices(l["id"])))
                ok = bool(x)
                if ok:
                    i = next(i for i in fy_invoices(x["id"]) if i["date"] <= D(2027, 12, 31))
                    m = MONTH_ENDS.index(eom(i["date"]))
                    gl[x["id"]] = [gl[x["id"]][j] if j < m else 0.0 for j in range(12)]
                    gl[x["id"]][m] = i["amt"]
            elif rule == "REV_UPFRONT_ONE_TIME":
                x = pick(lambda l: l["pat"] == OTR and l["basis"] == "Line price" and l["G"] == l["E"]
                         and FY_START <= l["S"] <= D(2027, 12, 1))
                ok = bool(x)
                if ok:
                    m = MONTH_ENDS.index(eom(x["S"]))
                    gl[x["id"]] = [0.0] * 12; gl[x["id"]][m] = x["J"]
            elif rule == "REV_MISSED_PERIOD":
                x = pick(lambda l: l["pat"] == REC and l["basis"] == "Line price" and l["G"] == l["E"]
                         and any(self.exp_rev[l["id"]][j] > 100 and self.exp_rev[l["id"]][j + 1] > 100 for j in range(11)))
                ok = bool(x)
                if ok:
                    j = next(j for j in range(11) if self.exp_rev[x["id"]][j] > 100 and self.exp_rev[x["id"]][j + 1] > 100)
                    gl[x["id"]][j + 1] = r0(self.exp_rev[x["id"]][j] + self.exp_rev[x["id"]][j + 1]); gl[x["id"]][j] = 0.0
            elif rule == "REV_PRORATION":
                x = pick(lambda l: l["pat"] == REC and l["basis"] == "Line price" and l["S"].day != 1 and l["F"] != 1
                         and FY_START <= l["S"] <= FY_END and l["G"] == l["E"])
                ok = bool(x)
                if ok:
                    gl[x["id"]][MONTH_ENDS.index(eom(x["S"]))] = x["fee"]
            elif rule == "REV_MISPOSTING":
                a = pick(lambda l: l["pat"] == REC and l["basis"] == "Line price" and min(self.exp_rev[l["id"]]) > 100)
                b = pick(lambda l: l["pat"] == REC and l["basis"] == "Line price" and min(self.exp_rev[l["id"]]) > 100) if a else None
                ok = bool(a and b)
                if ok:
                    m = R.randint(0, 11)
                    gl[a["id"]][m] = r0(self.exp_rev[a["id"]][m]) + r0(self.exp_rev[b["id"]][m]); gl[b["id"]][m] = 0.0
                    self.planted.append((rule, f"{a['id']} / {b['id']}"))
                    continue
            elif rule == "REV_CUTOFF_USAGE":
                x = pick(lambda l: l["pat"] == USG and any(self.exp_rev[l["id"]][j] > 100 for j in range(11)))
                ok = bool(x)
                if ok:
                    j = next(j for j in range(11) if self.exp_rev[x["id"]][j] > 100)
                    gl[x["id"]][j + 1] = r0(self.exp_rev[x["id"]][j] + self.exp_rev[x["id"]][j + 1]); gl[x["id"]][j] = 0.0
            elif rule == "OPEN_BALANCE":
                x = pick(lambda l: l["id"] in open_gl and abs(open_gl[l["id"]]) > 1000)
                ok = bool(x)
                if ok:
                    open_gl[x["id"]] += 15000.0
            elif rule == "REV_UNMAPPED":
                extra_gl.append(dict(period=MONTH_ENDS[4], line="XX-UNKNOWN-01", amt=25000.0, cust="C999", con="XX-UNKNOWN"))
                self.planted.append((rule, "XX-UNKNOWN-01"))
                continue
            if not ok:
                self.skipped.append(rule)
                continue
            label = x["id"]
            if rule == "GST_TYPE" or rule == "GST_AMOUNT":
                label = ("INV", x["id"])           # resolved after numbering
            self.planted.append((rule, label))

        # numbering + GST amounts
        inv.sort(key=lambda x: (x["date"], x["line"], x.get("dup", False)))
        for n, x in enumerate(inv, start=1):
            x["no"] = f"T/{n:05d}"
            a, t, rate = x["amt"], x["tax"], x["rate"]
            x["cgst"] = r2(a * rate / 2) if t == "CGST+SGST" else 0.0
            x["sgst"] = x["cgst"]
            x["igst"] = r2(a * rate) if t == "IGST" else 0.0
        self.planted = [(r, l if not isinstance(l, tuple) else l[1]) for r, l in self.planted]
        self.inv, self.gl, self.extra_gl, self.open_gl = inv, gl, extra_gl, open_gl

    # ------------------------------------------------------------------ workbook
    def write(self, path, header_variants=False, drop_optional=False):
        self.books()
        H = (lambda a, b: b) if header_variants else (lambda a, b: a)
        sheets = {}
        sheets["Company_Settings"] = pd.DataFrame(
            [["Company name", f"Stress Test Co {self.seed} (fictional)"], ["Registered state (GST)", HOME],
             ["FY start", FY_START], ["FY end", FY_END], ["Opening balance date", OPEN], ["Functional currency", "INR"]],
            columns=["Parameter", "Value"])
        sheets["Customers"] = pd.DataFrame(self.customers, columns=["Customer ID", "Customer name", "Country", "State (India only)",
                                                                     "Segment", "Acquisition channel", "Customer since"])
        sheets["Contracts"] = pd.DataFrame(self.contracts, columns=[
            "Contract ID", "Customer ID", "Contract type", "Parent contract ID", "Order signed date", "Contract start",
            "Contract end", "Term (months)", "Billing frequency", "Billing timing", "Allocation basis", "Contract status",
            "Termination effective date", "Termination terms", "Notes"])
        sheets["Contract_Lines"] = pd.DataFrame([[l["id"], l["con"], l["cust"], l["sku"], l["sku"].title(), l["pat"], l["qty"], l["lp"],
                                                  l["disc"], l["fee1"] if l["pat"] in (OTR, PIT) else None,
                                                  l["ssp"] if l["pat"] != USG else None, l["S"], l["E"], l["deliv"], l["incl"], l["rate"]]
                                                 for l in self.lines], columns=[
            "Line ID", "Contract ID", "Customer ID", "SKU", "Product / service", "Revenue pattern", "Quantity",
            "List price per unit per month", "Discount %", "One-time fee (invoiced)", "Standalone selling price (total)",
            "Service start", "Service end", "Delivery date", "Included units per month", "Overage rate per 1,000 units"])
        if not (drop_optional and not self.usage):
            sheets["Usage"] = pd.DataFrame([[u["month"], u["line"], u["cust"], u["incl"], u["actual"], u["rate"]] for u in self.usage],
                                           columns=["Usage month", "Line ID", "Customer ID", "Included units", "Actual units",
                                                    "Overage rate per 1,000 units"])
        sheets["Invoices"] = pd.DataFrame([[x["no"], x["date"], x["doc"], self.L[x["line"]]["cust"], self.L[x["line"]]["con"], x["line"],
                                            self.L[x["line"]]["sku"], x["frm"], x["to"], x["amt"], x["tax"], x["cgst"], x["sgst"],
                                            x["igst"], r2(x["amt"] + x["cgst"] + x["sgst"] + x["igst"])] for x in self.inv],
                                          columns=[H("Invoice no.", "INVOICE NUMBER"), H("Invoice date", "invoice date"),
                                                   "Document type", "Customer ID", "Contract ID", "Line ID", "SKU",
                                                   H("Service period from", "Service  period  from"), "Service period to",
                                                   "Taxable value", "Tax type", "CGST", "SGST", "IGST", "Invoice total"])
        gl_rows = []
        for i, m in enumerate(MONTH_ENDS):
            for l in self.lines:
                a = self.gl[l["id"]][i]
                if abs(a) > 1e-4:
                    gl_rows.append([m, f"J{i}", l["cust"], l["con"], l["id"], "4100", "Revenue", a, ""])
        for e in self.extra_gl:
            gl_rows.append([e["period"], "JX", e["cust"], e["con"], e["line"], "4100", "Revenue", e["amt"], "manual"])
        sheets["GL_Revenue"] = pd.DataFrame(gl_rows, columns=["Posting period", "JE reference", "Customer ID", "Contract ID", "Line ID",
                                                              "GL code", "GL account", "Amount (INR, credit)", "Narration"])
        sheets["Opening_Balances"] = pd.DataFrame([[k, self.L[k]["con"], self.L[k]["cust"], v] for k, v in self.open_gl.items()],
                                                  columns=["Line ID", "Contract ID", "Customer ID",
                                                           "Deferred revenue / (unbilled revenue) per GL at 31-Mar-2027"])
        bal = sum(self.open_gl.values())
        tb = []
        for i, m in enumerate(MONTH_ENDS):
            billed = sum(x["amt"] for x in self.inv if m.replace(day=1) <= x["date"] <= m)
            rev = sum(v[i] for v in self.gl.values()) + sum(e["amt"] for e in self.extra_gl if e["period"] == m)
            bal += billed - rev
            tb.append([m, rev, r2(bal)])
        sheets["GL_Trial_Balance"] = pd.DataFrame(tb, columns=["Month-end", "Revenue per GL (month)",
                                                               "Deferred revenue net of unbilled – closing per GL"])
        if not drop_optional:
            sheets["Opex"] = pd.DataFrame([[m.replace(day=1), self.rnd.randint(500, 900) * 1000, self.rnd.randint(200, 400) * 1000]
                                           for m in MONTH_ENDS], columns=["Month", "Sales & marketing spend",
                                                                          "Cost of revenue (hosting, support, third-party)"])
        with pd.ExcelWriter(path) as xw:
            for name, df in sheets.items():
                df.to_excel(xw, sheet_name=name, index=False)
        return path
