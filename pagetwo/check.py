"""Decide, for each thing on the request list, whether what the client sent settles it."""
import re
from calendar import month_name
from dataclasses import dataclass, field

from .read import NAMES, Doc

READY, ASK, PERSON, WAITING = "ready", "ask the client", "a person should look", "nothing yet"


@dataclass
class Request:
    kind: str
    payer: str
    person: str
    year: int
    account: str | None = None

    @property
    def title(self):
        end = f" ending {self.account}" if self.account else ""
        return f"{self.payer} {NAMES[self.kind]}{'s' if self.kind == 'bank-statement' else ''}{end}"


@dataclass
class Result:
    request: Request
    verdict: str
    reasons: list[str] = field(default_factory=list)  # what to tell the client, or the person looking
    files: list[str] = field(default_factory=list)


def _issuer(name):
    words = re.sub(r"[^a-z0-9& ]", "", (name or "").lower()).split()
    return " ".join(w for w in words if w not in {"inc", "llc", "lp", "llp", "na", "co", "corp", "the"})


def _is_person(asked, shown):
    """First and last name must both be there. Order, case and middle names don't matter."""
    words = re.sub(r"[^a-z ]", " ", shown.lower()).split()
    parts = asked.lower().split()
    return parts[0] in words and parts[-1] in words


def _unknown(doc: Doc, needs):
    missing = [label for attribute, label in needs if getattr(doc, attribute) is None]
    return doc.unsure + ([f"it doesn't clearly show {' or '.join(missing)}"] if missing and not doc.unsure else [])


def _problems(request: Request, doc: Doc):
    """Things that are plainly wrong, so the client can be asked for them."""
    out = []
    if doc.kind and doc.kind != request.kind:
        return [f"it's a {NAMES[doc.kind]}, not the {NAMES[request.kind]}"]
    if doc.person and not _is_person(request.person, doc.person):
        out.append(f"it's in the name of {doc.person}, not {request.person}")
    if doc.year and doc.year != request.year:
        out.append(f"it's for {doc.year}, not {request.year}")
    if doc.missing_pages:
        pages = ", ".join(map(str, doc.missing_pages))
        out.append(f"page{'s' * (len(doc.missing_pages) > 1)} {pages} of {doc.page_total} missing")
    if doc.draft:
        out.append("it's marked as a draft, not the final version")
    if doc.points_to_statement and not doc.has_statement and not doc.missing_pages:
        out.append("it says to see an attached statement, and the statement isn't there")
    return out


def _single(request, docs):
    judged = []
    for doc in docs:
        problems = _problems(request, doc)
        needs = [("kind", "what it is"), ("person", "whose it is"), ("year", "which year it's for")]
        if request.kind == "1099-brokerage":  # always several pages, so the page count has to be there
            needs.append(("page_total", "how many pages it has"))
        judged.append((doc, problems, _unknown(doc, needs)))
    good = [d for d, problems, unknown in judged if not problems and not unknown]
    corrected = [d for d in good if d.corrected]
    if len(corrected) == 1:
        note = ["use the corrected one"] if len(good) > 1 else []
        return Result(request, READY, note, [corrected[0].file])
    if len(good) == 1:
        # A corrected copy that can't be used still means the good one is out of date.
        if any(d.corrected for d, problems, _ in judged if d is not good[0] and d.year in (None, request.year)):
            return Result(request, PERSON, ["there's also a corrected copy that can't be used yet"], [d.file for d in docs])
        return Result(request, READY, [], [good[0].file])
    if good:
        return Result(request, PERSON, [f"there are {len(good)} usable copies, and they may differ"], [d.file for d in good])
    unsure = [(d, u) for d, problems, u in judged if u]
    if unsure:
        return Result(request, PERSON, [f"{d.file}: {reason}" for d, u in unsure for reason in u], [d.file for d in docs])
    return Result(request, ASK, [p for _, problems, _ in judged for p in problems], [d.file for d in docs])


def _statements(request, docs):
    """A year of statements is complete when every month is there and each one starts where the last one ended."""
    ask, look, months = [], [], {}
    for doc in docs:
        unknown = _unknown(doc, [("person", "whose it is"), ("start", "the dates it covers"),
                                 ("opening", "the opening balance"), ("closing", "the closing balance")])
        if unknown:
            look += [f"{doc.file}: {reason}" for reason in unknown]
            continue
        problems = [p for p in _problems(request, doc) if not p.startswith("it's for")]
        name = f"{month_name[doc.end.month]} {doc.end.year}"
        if problems:
            ask += [f"{name}: {p}" for p in problems]
        if doc.end.year == request.year:
            months.setdefault(doc.end.month, []).append(doc)
    absent = [m for m in range(1, 13) if m not in months]
    if absent and not look:
        ask.append("nothing for " + ", ".join(month_name[m] for m in absent))
    for m, copies in months.items():
        if len({(d.opening, d.closing) for d in copies}) > 1:
            look.append(f"two different statements for {month_name[m]}")
    for m in range(1, 12):
        if m in months and m + 1 in months:
            a, b = months[m][0], months[m + 1][0]
            if abs(a.closing - b.opening) > 0.005:
                look.append(f"{month_name[m]} ends at ${a.closing:,.2f} but {month_name[m + 1]} starts at ${b.opening:,.2f}")
    files = [d.file for d in docs]
    if look:
        return Result(request, PERSON, look + ask, files)
    return Result(request, ASK if ask else READY, ask, files)


def check(requests: list[Request], docs: list[Doc]):
    """Returns a result for each request, and the files that fit none of them."""
    given = {i: [] for i in range(len(requests))}
    loose = []
    for doc in docs:
        same = [i for i, r in enumerate(requests) if doc.payer and _issuer(r.payer) == _issuer(doc.payer)]
        if doc.account:
            same = [i for i in same if requests[i].account in (None, doc.account)]
        kind = [i for i in same if requests[i].kind == doc.kind] or same
        # Two people can have the same form from the same employer.
        best = [i for i in kind if doc.person and _is_person(requests[i].person, doc.person)] or kind
        if best and (len(best) == 1 or len({requests[i].kind for i in best}) > 1 and doc.kind):
            given[best[0]].append(doc)
        else:
            loose.append(doc)
    results = []
    for i, request in enumerate(requests):
        if not given[i]:
            maybe = [d for d in loose if d.kind == request.kind or not d.kind or not d.payer]
            if maybe:  # don't ask the client for something that may already be in the folder
                names = ", ".join(d.file for d in maybe)
                results.append(Result(request, PERSON, [f"nothing clearly matches, but this might be it: {names}"], []))
            else:
                results.append(Result(request, WAITING))
        else:
            judge = _statements if request.kind == "bank-statement" else _single
            results.append(judge(request, given[i]))
    return results, loose
