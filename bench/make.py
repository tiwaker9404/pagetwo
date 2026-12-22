"""Make up client documents: a clean year for one household, then one planted problem at a time.

Every name, issuer and amount is invented. Real issuers' layouts differ from these.
"""
import random
from calendar import month_name, monthrange

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

FIRST = "Maya Owen Priya Luis Hannah Theo Grace Omar Elena Victor Nora Caleb".split()
LAST = "Whitlock Okafor Brandt Serrano Lindqvist Achebe Pruitt Yamada Corrigan Haddad".split()
BANKS = ["Harbor Bank", "Pinecrest Savings", "Tidewater Bank"]
BROKERS = ["Northgate Securities", "Copperline Brokerage", "Alder Street Investments"]
EMPLOYERS = ["Fernhill Clinics Inc", "Basalt Tooling LLC", "Quayside Foods Co"]
FUNDS = ["Marlow Street Partners LP", "Ridgeback Realty Fund LP", "Osprey Ventures II LP"]
TITLE = {"w2": "Wage and Tax Statement", "1099-int": "Interest Income", "1099-div": "Dividends and Distributions"}


class Paper:
    def __init__(self, path, pages, style, footer=True):
        self.c, self.pages, self.style, self.footer = Canvas(str(path), pagesize=letter), pages, style, footer
        self.y, self.n = 740, 1

    def line(self, text, size=10, bold=False, gap=8, x=54):
        self.c.setFont(("Times" if self.style == "letter" else "Helvetica") + ("-Bold" if bold else "-Roman" if self.style == "letter" else ""), size)
        self.c.drawString(x, self.y, text)
        self.y -= size + gap

    def fact(self, label, value):
        if self.style == "boxed":  # small label in a box, value under it
            self.c.setStrokeGray(0.6)
            self.c.rect(54, self.y - 26, 320, 36)
            self.line(label, 7, gap=5, x=60)
            self.line(value, 11, gap=14, x=60)
        else:
            self.line(f"{label}: {value}", 10.5)

    def turn(self, number):
        """Finish this page. `number` is what gets printed on it, which is wrong when a page was left out."""
        if self.footer:
            words = {"boxed": f"Page {number} of {self.pages}", "letter": f"{number} of {self.pages}", "compact": f"{number}/{self.pages}"}
            self.c.setFont("Helvetica", 8)
            self.c.drawString(500, 36, words[self.style])
        self.c.showPage()
        self.y = 740


def _name(name, style):
    first, last = name.split()
    return {"boxed": f"{first.upper()} J {last.upper()}", "letter": name, "compact": f"{last}, {first}"}[style]


def form(path, r, style, year=None, person=None, kind=None, skip=(), draft=False, corrected=False, statement=True, scan=False, show_year=True):
    """One tax form. The keyword arguments are the ways it can go wrong."""
    kind, year, person = kind or r["kind"], year or r["year"], person or r["person"]
    pages = {"w2": 1, "1099-int": 1, "1099-div": 1, "1099-brokerage": 5, "k1": 3, "brokerage-statement": 4}[kind]
    p = Paper(path, pages, style, footer=pages > 1)
    if scan:
        for _ in range(pages):
            p.c.setFillGray(0.8)
            p.c.rect(80, 120, 440, 560, fill=1)
            p.c.showPage()
        p.c.save()
        return
    for n in range(1, pages + 1):
        if n in skip:
            continue
        if n == 1:
            if draft:
                p.line("PRELIMINARY - final forms will follow", 9, True)
            if corrected:
                p.line("Amended K-1" if kind == "k1" else "CORRECTED", 9, True)
            if kind == "1099-brokerage":
                p.line(f"{year} Consolidated 1099" if show_year else "Consolidated 1099", 16, True)
            elif kind == "brokerage-statement":
                p.line("Brokerage Account Statement", 16, True)
                p.line(f"Statement period: December 1, {year} to December 31, {year}")
            elif kind == "k1":
                p.line("Schedule K-1 (Form 1065)", 16, True)
                p.line("Partner's Share of Income, Deductions, Credits, etc.", 9)
                if show_year:
                    p.line({"boxed": f"For calendar year {year}", "letter": f"Tax year {year}",
                            "compact": f"Tax year beginning 02/01/{year - 1}, ending 01/31/{year}"}[style])
            else:
                name = kind.upper().replace("W2", "W-2")
                p.line({"boxed": f"Form {name}", "letter": f"{year} Form {name}" if show_year else f"Form {name}", "compact": f"{name} {TITLE[kind]}"}[style], 16, True)
                p.line(TITLE[kind], 9)
                if show_year and style != "letter":
                    p.line(f"{'For calendar year' if style == 'boxed' else 'Tax year'} {year}")
            p.line("(Rev. January 2024)", 7)
            who = {"w2": ("Employer", "Employee"), "k1": ("Partnership", "Partner")}.get(kind, ("Payer", "Recipient"))
            if kind == "brokerage-statement":
                who = ("Issued by", "Account holder")
            suffix = "'s name" if style == "boxed" and kind != "brokerage-statement" else ""
            p.fact(who[0] + suffix, r["payer"])
            p.fact(who[1] + suffix, _name(person, style))
            for box, amount in r["boxes"]:
                p.line(f"{box}   ${amount:,.2f}")
            if kind == "k1":
                p.line("20  Other information   * See attached statement")
            p.line(f"Issued February 12, {year + 1}. This is important tax information.", 8)
        elif kind == "k1" and n == 3 and statement:
            p.line("Statement A - Qualified business income", 12, True)
            p.line("Section 199A income and wages by activity")
        elif kind == "k1" and n == 3:
            p.line("This page intentionally left blank")
        else:
            p.line(f"{r['payer']} - details", 12, True)
            for _ in range(9):
                p.line("Interest from this account may also be reported on your state return, see Form 1099-INT instructions.", 8)
        p.turn(n)
    p.c.save()


def statement(path, r, style, month, opening, closing, skip=(), year=None):
    year = year or r["year"]
    p = Paper(path, 3, style)
    for n in (1, 2, 3):
        if n in skip:
            continue
        if n == 1:
            last = monthrange(year, month)[1]
            period = f"{month:02}/01/{year} - {month:02}/{last}/{year}" if style == "compact" else f"{month_name[month]} 1, {year} to {month_name[month]} {last}, {year}"
            p.line("Checking Account Statement", 16, True)
            p.line(f"Statement period: {period}")
            p.fact("Bank", r["payer"])
            p.fact("Account holder", _name(r["person"], style))
            p.line(f"Account number: xxxx{r['account']}")
            p.line(f"{'Beginning' if style == 'letter' else 'Opening'} balance   ${opening:,.2f}")
            p.line(f"{'Ending' if style == 'letter' else 'Closing'} balance   ${closing:,.2f}")
        else:
            p.line("Transactions", 12, True)
            for d in range(8):
                p.line(f"{month:02}/{3 * d + n:02}  Card purchase  ${17.25 + d:,.2f}", 9)
        p.turn(n)
    p.c.save()


def household(rng):
    person, partner = rng.sample(FIRST, 2)
    last = rng.choice(LAST)
    person, partner = f"{person} {last}", f"{partner} {last}"
    bank, broker = rng.choice(BANKS), rng.choice(BROKERS)

    def ask(kind, payer, boxes, **more):
        return dict(kind=kind, payer=payer, person=person, year=2026, boxes=[(b, round(rng.uniform(200, 90000), 2)) for b in boxes], **more)

    return person, partner, [
        ask("w2", rng.choice(EMPLOYERS), ["1  Wages, tips", "2  Federal income tax withheld"]),
        ask("1099-int", bank, ["1  Interest income"]),
        ask("1099-brokerage", broker, ["1a  Total ordinary dividends", "1d  Proceeds"]),
        ask("k1", rng.choice(FUNDS), ["1  Ordinary business income", "2  Net rental income"]),
        ask("bank-statement", bank, [], account=str(rng.randint(1000, 9999))),
    ]


FORM_FAULTS = {
    "wrong year": dict(year=2025),
    "wrong person": None,  # filled in with the partner's name
    "page left out": None,  # a random page
    "draft copy": dict(draft=True),
    "statement not attached": dict(statement=False),
    "wrong document": dict(kind="brokerage-statement"),
    "picture, no text": dict(scan=True),
    "no year shown": dict(show_year=False),
}
STATEMENT_FAULTS = ["month missing", "page left out", "same month twice", "balances don't carry"]


def faults_for(kind):
    if kind == "bank-statement":
        return STATEMENT_FAULTS
    out = ["wrong year", "wrong person", "picture, no text", "no year shown"]
    if kind in ("k1", "1099-brokerage"):
        out += ["page left out", "draft copy"]
    if kind == "k1":
        out.append("statement not attached")
    if kind == "1099-brokerage":
        out.append("wrong document")
    return out


def write(folder, r, partner, style, rng, fault=None, form=form, statement=statement):
    """Write the files for one request, with at most one thing wrong."""
    stem = r["kind"]
    if r["kind"] != "bank-statement":
        how = dict(FORM_FAULTS.get(fault) or {})
        if fault == "wrong person":
            how = dict(person=partner)
        if fault == "page left out":
            how = dict(skip=(rng.randint(2, 3 if r["kind"] == "k1" else 5),))
        form(folder / f"{stem}.pdf", r, style, **how)
        return
    balance, bad = round(rng.uniform(2000, 30000), 2), rng.randint(2, 11)
    for m in range(1, 13):
        closing = round(balance + rng.uniform(-1500, 1500), 2)
        opening = balance + 240 if fault == "balances don't carry" and m == bad else balance
        if not (fault in ("month missing", "same month twice") and m == bad):
            statement(folder / f"{stem}-{m:02}.pdf", r, style, m, opening, closing, skip=(2,) if fault == "page left out" and m == bad else ())
        if fault == "same month twice" and m == bad - 1:
            statement(folder / f"{stem}-{m + 1:02}.pdf", r, style, m, opening, closing)
        balance = closing


STYLES = ("boxed", "letter", "compact")


def rng_for(*parts):
    return random.Random("|".join(map(str, parts)))
