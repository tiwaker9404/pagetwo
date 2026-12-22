"""Draft one email that asks for everything at once. Nothing is ever sent."""
from .check import ASK, WAITING


def _need(result):
    if result.verdict == WAITING:
        return f"{result.request.title} for {result.request.year}: we don't have this yet."
    return f"{result.request.title} for {result.request.year}: we got {'some' if result.request.kind == 'bank-statement' else 'a file'}, but {'; '.join(result.reasons)}."


def email(client: str, results) -> str:
    open_items = [r for r in results if r.verdict in (ASK, WAITING)]
    if not open_items:
        return ""
    items = "\n".join(f"{n}. {_need(r)}" for n, r in enumerate(open_items, 1))
    done = sum(r.verdict == "ready" for r in results)
    thanks = f"Thanks for what you've sent so far. {done} of {len(results)} items are done." if done else "Thanks for getting started."
    count = "one more thing" if len(open_items) == 1 else f"{len(open_items)} more things"
    return f"Hi {client.split()[0]},\n\n{thanks} We need {count}:\n\n{items}\n\nThank you!"
