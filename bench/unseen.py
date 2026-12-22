"""Three layouts written after the reader was finished, closer to how payroll firms, brokers and banks word things.

python -m bench.unseen: what happens when the reader meets wording it has never seen?
It recognised none of them at first, so the reader was changed. bench/second.py is the fresh test since then.
The number that matters is how often a bad document is called ready.
"""
import json
import tempfile
from calendar import month_name, monthrange
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from bench import make
from bench.run import HOUSEHOLDS, requests
from pagetwo.check import check
from pagetwo.read import read

STYLES = ("payroll", "broker", "portal")


def _lines(path, pages, foot, skip=()):
    c = make.Canvas(str(path), pagesize=make.letter)
    for n, lines in enumerate(pages, 1):
        if n in skip:
            continue
        y = 740
        for text in lines:
            c.setFont("Helvetica", 10)
            c.drawString(54, y, text)
            y -= 16
        if foot and len(pages) > 1:
            c.drawString(480, 30, foot.format(n=n, of=len(pages)))
        c.showPage()
    c.save()


def form(path, r, style, year=None, person=None, kind=None, skip=(), draft=False, corrected=False, statement=True, scan=False, show_year=True):
    if scan:
        return make.form(path, r, "boxed", scan=True)
    kind, year, person = kind or r["kind"], year or r["year"], person or r["person"]
    first, last = person.split()
    boxes = [f"{b}  {a:,.2f}" for b, a in r["boxes"]]
    code = kind.upper().replace("W2", "W-2")
    if style == "payroll":
        titles = {"w2": f"{year if show_year else ''} W-2 and Earnings Summary", "1099-brokerage": "Your Consolidated Form 1099", "k1": "Partner's Schedule K-1", "brokerage-statement": "Account Summary"}
        top = [titles.get(kind, f"Form {code} Copy B")]
        if show_year and kind != "w2":
            top += [f"For Tax Year Ending December 31, {year}"]
        top += ["c Employer's name, address, and ZIP code", r["payer"], "e Employee's first name and initial   Last name", f"{first} J   {last}"] if kind == "w2" else [
            "Payer's name, street address, city", r["payer"], "Recipient's name and address", f"{first} {last}"]
        foot = "Pg {n}/{of}"
    elif style == "broker":
        top = [{"1099-brokerage": "Year-End Tax Package", "brokerage-statement": "Client Statement", "k1": "Form 1065 Schedule K-1"}.get(kind, f"Substitute Form {code}")]
        top += ([f"{year}"] if show_year else []) + [f"{r['payer']}   {first.upper()} {last.upper()} & FAMILY JT TEN"]
        foot = "Page {n}"
    else:
        top = [f"{r['payer']} online documents", f"Document type: {code} for {first} {last}"] + ([f"Year: {year}"] if show_year else [])
        foot = "{n} / {of}"
    if draft:
        top.insert(0, "Information is subject to change. A final version will be mailed in March.")
    pages = [top + boxes]
    if kind == "k1":
        pages[0].append("20 STMT")
        pages += [["Partner's instructions"], ["Supplemental information", "Section 199A"] if statement else ["Notes"]]
    elif kind in ("1099-brokerage", "brokerage-statement"):
        pages += [["Realized gains and losses", "Proceeds  Cost basis"] for _ in range(4)]
    _lines(path, pages, foot, skip)


def statement(path, r, style, month, opening, closing, skip=(), year=None):
    year, name = year or r["year"], month_name[month]
    last = monthrange(year, month)[1]
    top = {
        "payroll": ["Your Everyday Checking", f"{name} 1 - {name} {last}, {year}", r["payer"], r["person"], f"Account ending in {r['account']}",
                    f"Balance on {name} 1   {opening:,.2f}", f"Balance on {name} {last}   {closing:,.2f}"],
        "broker": [r["payer"], f"Statement Date {month:02}/{last}/{year}", r["person"].upper(), f"Acct# {r['account']}", f"Starting balance ${opening:,.2f}", f"Ending balance ${closing:,.2f}"],
        "portal": [f"Checking statement for {name} {year}", f"Bank: {r['payer']}", f"Account holder: {r['person']}", f"Account: ...{r['account']}",
                   f"Opening balance {opening:,.2f}", f"Closing balance {closing:,.2f}"],
    }[style]
    _lines(path, [top, ["Transactions"], ["Daily balances"]], {"payroll": "Pg {n}/{of}", "broker": "Page {n}", "portal": "{n} / {of}"}[style], skip)


def one(job):
    style, seed, kind, fault, form, statement = job
    rng = make.rng_for(style, seed)
    client, partner, rows = make.household(rng)
    with tempfile.TemporaryDirectory() as tmp:
        for r in rows:
            if kind in (None, r["kind"]):
                make.write(Path(tmp), r, partner, style, rng, fault, form=form, statement=statement)
        results, _ = check(requests(rows), [read(f, {r["payer"] for r in rows}, {client, partner}) for f in sorted(Path(tmp).glob("*.pdf"))])
    return [(style, r.request.kind, fault, r.verdict, r.reasons) for r in results if kind in (None, r.request.kind)]


def report(styles, form, statement, save_as):
    kinds = ["w2", "1099-int", "1099-brokerage", "k1", "bank-statement"]
    jobs = [(s, h, None, None, form, statement) for s in styles for h in range(HOUSEHOLDS)]
    jobs += [(s, h, k, f, form, statement) for s in styles for h in range(HOUSEHOLDS) for k in kinds for f in make.faults_for(k)]
    with ProcessPoolExecutor() as pool:
        rows = [row for part in pool.map(one, jobs, chunksize=8) for row in part]
    table = {}
    for _, _, fault, verdict, _ in rows:
        table.setdefault(fault or "nothing wrong", Counter())[verdict] += 1
    for fault, counts in table.items():
        print(f"{fault:<26}{dict(counts)}")
    bad = [r for r in rows if r[2] and r[3] == "ready"]
    print("bad documents called ready:", len(bad), "of", sum(1 for r in rows if r[2]))
    for r in sorted({r[:4] for r in bad}):
        print("  ", r)
    good_asked = [r for r in rows if not r[2] and r[3] == "ask the client"]
    print("good documents the client was asked for again:", len(good_asked))
    for r in sorted({r[:2] for r in good_asked}):
        print("  ", r)
    Path(__file__).with_name(save_as).write_text(json.dumps(table, indent=1))


if __name__ == "__main__":
    report(STYLES, form, statement, "unseen.json")
