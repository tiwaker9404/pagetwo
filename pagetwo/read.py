"""Read the few facts that decide whether a document is usable.

Every fact is either read from the page or left as None. Nothing is guessed: a None sends the document to a person.

Layouts differ, so it leans on what the firm already knows: it looks for the issuers on the request list and the
people in the household, rather than for one particular label.
"""
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from pypdf import PdfReader

NAMES = {
    "w2": "W-2",
    "1099-int": "1099-INT",
    "1099-div": "1099-DIV",
    "1099-brokerage": "consolidated 1099",
    "k1": "Schedule K-1",
    "bank-statement": "bank statement",
    "brokerage-statement": "brokerage account statement",
}

# A title counts only when it starts its line, so "see Form 1099-INT" in the small print doesn't.
TITLES = [
    ("1099-brokerage", r"^(?:\d{4} )?(?:consolidated|composite) (?:form )?1099|^(?:\d{4} )?1099 consolidated|^tax reporting statement"),
    ("k1", r"^(?:\d{4} )?schedule k-1"),
    ("w2", r"^(?:\d{4} )?(?:form )?w-2\b"),
    ("1099-int", r"^(?:\d{4} )?(?:form )?1099-int\b"),
    ("1099-div", r"^(?:\d{4} )?(?:form )?1099-div\b"),
    ("brokerage-statement", r"^(?:brokerage|investment) (?:account )?statement"),
    ("bank-statement", r"^(?:(?:business |personal )?(?:checking|savings|bank)) (?:account )?statement"),
]

PAYER = r"payer(?:'s name)?|employer(?:'s name)?|partnership(?:'s name)?|issued by|bank"
PERSON = r"recipient(?:'s name)?|employee(?:'s name)?|partner(?:'s name)?|account (?:holder|owner)|prepared for"
# "Harbor Bank Securities" is not "Harbor Bank".
OTHER_COMPANY = r"securities|bank|trust|capital|investments?|insurance|advisors?|brokerage|charitable|funds?|partners|ii+|iv|v"
CODES = {"w2": r"w-2", "1099-int": r"1099-int", "1099-div": r"1099-div", "k1": r"(?:schedule )?k-1"}
DATE = r"([A-Z][a-z]+ \d{1,2}, \d{4}|\d{1,2}/\d{1,2}/\d{4})"
MONEY = r"(-?\$?-?[\d,]+\.\d\d)"


@dataclass
class Doc:
    file: str
    pages_in_file: int = 0
    kind: str | None = None
    year: int | None = None
    payer: str | None = None
    person: str | None = None
    account: str | None = None
    start: date | None = None
    end: date | None = None
    opening: float | None = None
    closing: float | None = None
    page_total: int | None = None
    missing_pages: list[int] = field(default_factory=list)
    draft: bool = False
    corrected: bool = False
    points_to_statement: bool = False  # "see attached statement"
    has_statement: bool = False
    unsure: list[str] = field(default_factory=list)


def _date(text):
    for form in ("%B %d, %Y", "%b %d, %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, form).date()
        except ValueError:
            pass
    return None


def _money(text):
    return float(text.replace("$", "").replace(",", ""))


def _one(values, what, doc):
    """The single value everything agrees on. If the page disagrees with itself, say so and keep None."""
    distinct = {str(v).lower(): v for v in values if v is not None}
    if len(distinct) > 1:
        doc.unsure.append(f"it shows more than one {what}: {', '.join(str(v) for v in distinct.values())}")
    return next(iter(distinct.values())) if len(distinct) == 1 else None


def _labelled(lines, label):
    """The text beside a label ("Payer: X") or on the line under it."""
    found = []
    for i, line in enumerate(lines):
        if m := re.match(rf"(?:{label})\s*:\s*(.+)$", line, re.I):
            found.append(m[1])
        elif re.fullmatch(rf"(?:{label}):?", line, re.I) and i + 1 < len(lines):
            found.append(lines[i + 1])
    return found


def issuer(name):
    words = re.sub(r"[^a-z0-9& ]", "", (name or "").lower()).split()
    return " ".join(w for w in words if w not in {"inc", "llc", "lp", "llp", "na", "co", "corp", "the"})


def is_person(asked, shown):
    """First and last name must both be there. Order, case and middle names don't matter."""
    words = re.sub(r"[^a-z ]", " ", shown.lower()).split()
    parts = asked.lower().split()
    return parts[0] in words and parts[-1] in words


def _known_issuer(lines, issuers):
    found = []
    for line in lines:
        hits = [n for n in issuers if re.search(rf"\b{re.escape(issuer(n))}\b(?! (?:{OTHER_COMPANY})\b)", issuer(line))]
        found += [n for n in hits if not any(n != m and issuer(n) in issuer(m) for m in hits)]
    return found


def _known_people(lines, people):
    """One line can name two people, on a joint account. Different names on different lines is a question."""
    return {" and ".join(who) for line in lines if (who := [p for p in people if is_person(p, line)])}


def _kind(lines, doc):
    kinds = {k for line in lines for k, pattern in TITLES if re.search(pattern, line, re.I)}
    if not kinds:  # no title we know, so look for a form's code or the word "statement" in the first few lines
        top = [x for x in lines[:4] if not re.search(r"\bsee\b", x, re.I)]
        kinds = {k for x in top for k, code in CODES.items() if re.search(rf"\b{code}\b", x, re.I)}
        if any(re.search(r"\bconsolidated\b.*\b1099\b", x, re.I) for x in top):
            kinds = {"1099-brokerage"}
        if not kinds and any(re.search(r"\b(?:checking|savings)\b", x, re.I) for x in top):
            kinds = {"bank-statement"}
    if "1099-brokerage" in kinds:  # it contains the other 1099s
        kinds -= {"1099-int", "1099-div"}
    return _one([NAMES[k] for k in kinds], "kind of document", doc) and next(iter(kinds))


def _period(lines, doc):
    found = set()
    for line in lines:
        if m := re.search(rf"\bperiod:? {DATE} (?:to|through|-) {DATE}", line, re.I):
            found.add((_date(m[1]), _date(m[2])))
        elif m := re.match(rf"([A-Z][a-z]+ \d{{1,2}}) (?:to|through|-) {DATE}$", line):
            end = _date(m[2])
            found.add((_date(f"{m[1]}, {end.year}") if end else None, end))
        elif m := re.search(r"\bstatement for ([A-Z][a-z]+) (20\d\d)$", line, re.I):
            if start := _date(f"{m[1]} 1, {m[2]}"):
                found.add((start, start.replace(day=monthrange(start.year, start.month)[1])))
    if len(found) > 1:
        doc.unsure.append("it shows more than one statement period")
    elif found:
        doc.start, doc.end = found.pop()
        doc.year = doc.end.year if doc.end else None


def _balances(lines, doc):
    for name, words in (("opening", "opening|beginning|starting|previous"), ("closing", "closing|ending|new")):
        amounts = [_money(m[1]) for x in lines if (m := re.match(rf"(?:{words}) balance\b.*?{MONEY}$", x, re.I))]
        for x in lines:  # "Balance on October 1", "Balance on October 31"
            if m := re.match(rf"balance on ([a-z]+ \d{{1,2}})\b.*?{MONEY}$", x, re.I):
                day = int(m[1].split()[1])
                if (day == 1) == (name == "opening"):
                    amounts.append(_money(m[2]))
        setattr(doc, name, _one(amounts, f"{name} balance", doc))


def _pages(texts, doc):
    seen, totals = set(), set()
    for text in texts:
        # Even without a total, "Page 2" followed by "Page 4" shows a gap.
        seen |= {int(n) for n in re.findall(r"^(?:page|pg\.?) (\d+)$", text, re.M | re.I)}
        for a, b in re.findall(r"\b(?:page|pg\.?) (\d+)(?: of |/)(\d+)\b", text, re.I) + re.findall(
            r"^(\d+) ?(?:of|/) ?(\d+)$", text, re.M | re.I
        ):
            seen.add(int(a))
            totals.add(int(b))
    doc.page_total = _one(totals, "page count", doc)
    if seen and (doc.page_total or not totals):
        doc.missing_pages = [n for n in range(1, (doc.page_total or max(seen)) + 1) if n not in seen]


def _year(lines, doc):
    years = []
    for line in lines:
        if re.search(r"\brev\b", line, re.I):  # the form's own revision date
            continue
        if labelled := re.findall(r"\b(?:tax|calendar) year:? (20\d\d)\b", line, re.I):
            years.append(max(map(int, labelled)))  # two on one line are columns: this year beside last year
        elif m := re.match(r"(?:year:? )?(20\d\d)$", line, re.I):
            years.append(int(m[1]))
        elif m := re.match(r"(20\d\d) (?:form|schedule|consolidated|composite|1099|w-2)", line, re.I):
            years.append(int(m[1]))
        elif m := re.match(r"(?:form |schedule )?(?:w-2|1099-\w+|k-1)\b.*\b(20\d\d)$", line, re.I):
            years.append(int(m[1]))
        elif m := re.search(rf"\bending {DATE}", line, re.I):  # a partnership year counts in the year it ends
            years.append(_date(m[1]).year if _date(m[1]) else None)
    doc.year = _one(years, "tax year", doc)


def read_text(name: str, texts: list[str], issuers=(), people=()) -> Doc:
    doc = Doc(file=name, pages_in_file=len(texts))
    texts = ["\n".join(re.sub(r"\s+", " ", x).strip() for x in t.splitlines() if x.strip()) for t in texts]
    if not any(texts):
        doc.unsure.append("it's a picture with no text to read")
        return doc
    if not all(texts):
        doc.unsure.append("some pages are pictures with no text to read")
    lines = [line for t in texts for line in t.splitlines()]

    first = texts[0].splitlines()
    doc.kind = _kind(lines, doc)
    doc.payer = _one(_labelled(lines, PAYER) or _known_issuer(first, issuers), "issuer", doc)
    doc.person = _one(_labelled(lines, PERSON) or _known_people(first, people), "name", doc)
    _pages(texts, doc)

    if doc.kind and doc.kind.endswith("statement"):
        _period(lines, doc)
        _balances(lines, doc)
    else:
        _year(lines, doc)
    accounts = [m[1] for x in lines if (m := re.search(r"\b(?:account|acct)(?: number| no\.?|#| ending in)?:? ?[x*.\d-]*?(\d{4})$", x, re.I))]
    doc.account = _one(accounts, "account number", doc)

    head = "\n".join(first[:12])
    doc.draft = bool(re.search(r"\b(?:preliminary|draft|not final|subject to change)\b", head, re.I))
    doc.corrected = bool(re.search(r"^(?:corrected|amended)\b", head, re.I | re.M))
    doc.points_to_statement = bool(re.search(r"\bsee (?:attached |supplemental )?(?:statement|stmt)\b|\bSTMT$", texts[0], re.I | re.M))
    doc.has_statement = any(re.match(r"(?:supplemental |attached )?(?:statement|information)\b", t, re.I) for t in texts[1:])
    return doc


def read(path, issuers=(), people=()) -> Doc:
    path = Path(path)
    try:
        return read_text(path.name, [page.extract_text() or "" for page in PdfReader(path).pages], issuers, people)
    except Exception as error:  # damaged or locked files are common in a client folder
        return Doc(file=path.name, unsure=[f"it won't open ({type(error).__name__})"])
