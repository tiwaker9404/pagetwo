"""Three more layouts, written after the reader was changed to handle the ones in unseen.py, and run once.

python -m bench.second
"""
from calendar import month_name, monthrange

from bench import make
from bench.unseen import _lines, report

STYLES = ("letterhead", "compare", "terse")


def form(path, r, style, year=None, person=None, kind=None, skip=(), draft=False, corrected=False, statement=True, scan=False, show_year=True):
    if scan:
        return make.form(path, r, "boxed", scan=True)
    kind, year, person = kind or r["kind"], year or r["year"], person or r["person"]
    first, last = person.split()
    boxes = [f"{b}  {a:,.2f}" for b, a in r["boxes"]]
    code = kind.upper().replace("W2", "W-2").replace("K1", "K-1")
    long = {"1099-brokerage": "Consolidated 1099", "brokerage-statement": "December account statement", "k1": "Schedule K-1"}.get(kind, f"Form {code}")
    if style == "letterhead":  # a cover letter, with everything in sentences
        when = f"{year} " if show_year else ""
        top = [r["payer"], f"Mailed January 30, {year + 1}", f"Dear {first} {last},", f"Enclosed is your {when}{long}. Please keep it with your tax records."]
        foot = "- {n} -"
        wait = "These figures are estimates. Please wait for your final form before filing."
    elif style == "compare":  # last year's figures beside this year's
        top = [f"{long}", f"{r['payer'].upper()}, MEMBER SIPC", f"{last.upper()} {first.upper()} J"]
        top += [f"Box   Tax year {year}   Tax year {year - 1}"] if show_year else ["Box   This year   Last year"]
        foot = "Page {n} of {of}"
        wait = "PRELIMINARY COPY"
    else:
        top = [f"{r['payer']} | {long}{f' | {year}' if show_year else ''}", f"{first} {last} | Copy B"]
        foot = "p. {n} of {of}"
        wait = "Draft for review"
    pages = [([wait] if draft and style != "letterhead" else []) + top + ([wait] if draft and style == "letterhead" else []) + boxes]
    if kind == "k1":
        pages[0].append("Box 20: details on attached schedule" if style == "letterhead" else "20 * See attached statement")
        pages += [["Instructions for partners"], ["Attached schedule: Section 199A" if style == "letterhead" else "Statement 1: Section 199A"] if statement else ["Privacy notice"]]
    elif kind in ("1099-brokerage", "brokerage-statement"):
        pages += [["Sales detail"] for _ in range(4)]
    _lines(path, pages, foot, skip)


def statement(path, r, style, month, opening, closing, skip=(), year=None):
    year, name = year or r["year"], month_name[month]
    last = monthrange(year, month)[1]
    first, surname = r["person"].split()
    top = {
        "letterhead": [r["payer"], f"Dear {first} {surname},", f"Here is your checking account summary for {name} {year}.", f"Account ending in {r['account']}",
                       f"You started the month with ${opening:,.2f}", f"You ended the month with ${closing:,.2f}"],
        "compare": ["CHECKING", f"{r['payer'].upper()}, MEMBER FDIC", f"{surname.upper()} {first.upper()} J", f"Account number {r['account']}", f"Statement period {name} 1, {year} - {name} {last}, {year}",
                    f"Previous balance ${opening:,.2f}", f"New balance ${closing:,.2f}"],
        "terse": [f"{r['payer']} | Checking | {name[:3]} {year}", f"{r['person']} | {r['account']}", f"Open {opening:,.2f} | Close {closing:,.2f}"],
    }[style]
    _lines(path, [top, ["Activity"], ["Fees"]], {"letterhead": "- {n} -", "compare": "Page {n} of {of}", "terse": "p. {n} of {of}"}[style], skip)


if __name__ == "__main__":
    report(STYLES, form, statement, "second.json")
