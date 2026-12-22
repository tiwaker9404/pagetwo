"""python -m bench.run: clean folders, then the same folders with one planted problem each."""
import json
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from bench import make
from pagetwo.check import Request, check
from pagetwo.read import read

HOUSEHOLDS = 12


def requests(rows):
    return [Request(**{k: v for k, v in r.items() if k != "boxes"}) for r in rows]


def one(job):
    style, seed, kind, fault = job
    rng = make.rng_for(style, seed)
    client, partner, rows = make.household(rng)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for r in rows:
            if r["kind"] == kind or kind is None:
                make.write(folder, r, partner, style, rng, fault)
        results, _ = check(requests(rows), [read(f, {r["payer"] for r in rows}, {client, partner}) for f in sorted(folder.glob("*.pdf"))])
    return [(style, r.request.kind, fault, r.verdict, r.reasons) for r in results if kind in (None, r.request.kind)]


def jobs(styles=make.STYLES):
    out = [(s, h, None, None) for s in styles for h in range(HOUSEHOLDS)]
    kinds = ["w2", "1099-int", "1099-brokerage", "k1", "bank-statement"]
    return out + [(s, h, k, f) for s in styles for h in range(HOUSEHOLDS) for k in kinds for f in make.faults_for(k)]


def main():
    with ProcessPoolExecutor() as pool:
        rows = [row for part in pool.map(one, jobs(), chunksize=8) for row in part]
    clean = [r for r in rows if r[2] is None]
    print("clean:", len(clean), Counter(r[3] for r in clean))
    table = {}
    for _, _, fault, verdict, _ in rows:
        table.setdefault(fault or "nothing wrong", Counter())[verdict] += 1
    for fault, counts in table.items():
        print(f"{fault:<26}{dict(counts)}")
    for r in [r for r in rows if (r[2] is None) != (r[3] == "ready")][:12]:
        print("UNEXPECTED", r)
    Path(__file__).with_name("results.json").write_text(json.dumps(table, indent=1))


if __name__ == "__main__":
    main()
