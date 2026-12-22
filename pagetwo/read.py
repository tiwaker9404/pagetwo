"""Read the few facts that decide whether a document is usable.

Every fact is either read from the page or left as None. Nothing is guessed: a None sends the document to a person.
"""
import re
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


def _pages(texts, doc):
    seen, totals = set(), set()
    for text in texts:
        for a, b in re.findall(r"\bpage (\d+) of (\d+)\b", text, re.I) + re.findall(
            r"^(\d+) ?(?:of|/) ?(\d+)$", text, re.M | re.I
        ):
            seen.add(int(a))
            totals.add(int(b))
    doc.page_total = _one(totals, "page count", doc)
    if doc.page_total:
        doc.missing_pages = [n for n in range(1, doc.page_total + 1) if n not in seen]


def _year(lines, doc):
    years = []
    for line in lines:
        if re.search(r"\brev\b", line, re.I):  # the form's own revision date
            continue
        if m := re.search(r"\b(?:tax|calendar) year:? (20\d\d)\b", line, re.I):
            years.append(int(m[1]))
        elif m := re.match(r"(20\d\d) (?:form|schedule|consolidated|composite|1099|w-2)", line, re.I):
            years.append(int(m[1]))
        elif m := re.match(r"(?:form |schedule )?(?:w-2|1099-\w+|k-1)\b.*\b(20\d\d)$", line, re.I):
            years.append(int(m[1]))
        elif m := re.search(rf"\bending {DATE}", line):  # a partnership year counts in the year it ends
            years.append(_date(m[1]).year if _date(m[1]) else None)
    doc.year = _one(years, "tax year", doc)


def read_text(name: str, texts: list[str]) -> Doc:
    doc = Doc(file=name, pages_in_file=len(texts))
    texts = ["\n".join(re.sub(r"\s+", " ", x).strip() for x in t.splitlines() if x.strip()) for t in texts]
    if not any(texts):
        doc.unsure.append("it's a picture with no text to read")
        return doc
    if not all(texts):
        doc.unsure.append("some pages are pictures with no text to read")
    lines = [line for t in texts for line in t.splitlines()]

    kinds = {k for line in lines for k, pattern in TITLES if re.search(pattern, line, re.I)}
    if "1099-brokerage" in kinds:  # it contains the other 1099s
        kinds -= {"1099-int", "1099-div"}
    doc.kind = _one([NAMES[k] for k in kinds], "kind of document", doc) and next(iter(kinds))
    doc.payer = _one(_labelled(lines, PAYER), "issuer", doc)
    doc.person = _one(_labelled(lines, PERSON), "name", doc)
    _pages(texts, doc)

    if doc.kind and doc.kind.endswith("statement"):
        periods = [
            (_date(m[1]), _date(m[2]))
            for line in lines
            if (m := re.search(rf"\bperiod:? {DATE} (?:to|through|-) {DATE}", line, re.I))
        ]
        if len(set(periods)) == 1:
            doc.start, doc.end = periods[0]
            doc.year = doc.end.year if doc.end else None
        elif periods:
            doc.unsure.append("it shows more than one statement period")
        for name_, words in (("opening", "opening|beginning|previous"), ("closing", "closing|ending|new")):
            amounts = [_money(m[1]) for x in lines if (m := re.match(rf"(?:{words}) balance\b.*?{MONEY}$", x, re.I))]
            setattr(doc, name_, _one(amounts, f"{name_} balance", doc))
    else:
        _year(lines, doc)
    accounts = [m[1] for x in lines if (m := re.search(r"\baccount(?: number| no\.?)?:? [x*.\d-]*?(\d{4})$", x, re.I))]
    doc.account = _one(accounts, "account number", doc)

    head = "\n".join(texts[0].splitlines()[:12])
    doc.draft = bool(re.search(r"\b(?:preliminary|draft|not final)\b", head, re.I))
    doc.corrected = bool(re.search(r"^(?:corrected|amended)\b", head, re.I | re.M))
    doc.points_to_statement = bool(re.search(r"\bsee (?:attached |supplemental )?(?:statement|stmt)\b", texts[0], re.I))
    doc.has_statement = any(re.match(r"(?:supplemental |attached )?statement\b", t, re.I) for t in texts[1:])
    return doc


def read(path) -> Doc:
    path = Path(path)
    try:
        return read_text(path.name, [page.extract_text() or "" for page in PdfReader(path).pages])
    except Exception as error:  # damaged or locked files are common in a client folder
        return Doc(file=path.name, unsure=[f"it won't open ({type(error).__name__})"])
