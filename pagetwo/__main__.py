"""python -m pagetwo requests.json folder/"""
import json
import sys
from pathlib import Path

from .ask import email
from .check import Request, check
from .read import read


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    asked = json.loads(Path(sys.argv[1]).read_text())
    files = sorted(Path(sys.argv[2]).glob("*.pdf"))
    results, loose = check([Request(**r) for r in asked["requests"]], [read(f) for f in files])
    for r in results:
        print(f"{r.verdict:<22}{r.request.title}")
        for reason in r.reasons:
            print(f"{'':<24}{reason}")
    for doc in loose:
        print(f"{'not on the list':<22}{doc.file}{': ' + '; '.join(doc.unsure) if doc.unsure else ''}")
    if text := email(asked["client"], results):
        print(f"\nDraft email (not sent)\n\n{text}")


if __name__ == "__main__":
    main()
