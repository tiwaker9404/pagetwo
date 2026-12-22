"""Make the example folder, check it, and build the demo page.   python -m demo.build page.html

Needs pdftoppm and pdftotext (poppler), and Pillow.
"""
import base64
import json
import re
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageFilter
from reportlab.pdfgen.canvas import Canvas

from bench import make
from pagetwo.ask import email
from pagetwo.check import Request, check
from pagetwo.read import read

ROOT = Path(__file__).parent.parent
FOLDER = ROOT / "examples" / "whitlock"
MAYA, OWEN = "Maya Whitlock", "Owen Whitlock"


def row(kind, payer, person, boxes, **more):
    return dict(kind=kind, payer=payer, person=person, year=2026, boxes=boxes, **more)


ROWS = [
    # request, file name, layout, what went wrong, the words on the page that show it
    (row("w2", "Fernhill Clinics Inc", MAYA, [("1  Wages, tips", 88410.22), ("2  Federal income tax withheld", 11206.40)]), "maya w2.pdf", "boxed", {}, ["2026", "FERNHILL|Fernhill Clinics Inc", "MAYA J WHITLOCK"]),
    (row("w2", "Basalt Tooling LLC", OWEN, [("1  Wages, tips", 71950.00), ("2  Federal income tax withheld", 8377.15)]), "W2 Basalt.pdf", "letter", {}, ["2026", "Basalt Tooling LLC", "Owen Whitlock"]),
    (row("1099-int", "Harbor Bank", MAYA, [("1  Interest income", 412.08)]), "harbor 1099.pdf", "compact", dict(year=2025), ["Tax year 2025"]),
    (row("1099-brokerage", "Northgate Securities", MAYA, [("1a  Total ordinary dividends", 2380.11), ("1d  Proceeds", 41877.60)]), "Northgate tax doc.pdf", "boxed", dict(skip=(4,)), []),
    (row("k1", "Marlow Street Partners LP", MAYA, [("1  Ordinary business income", 18240.00), ("2  Net rental income", -3105.00)]), "K1 marlow FINAL.pdf", "letter", dict(statement=False), ["See attached statement"]),
    (row("1099-div", "Copperline Brokerage", OWEN, [("1a  Total ordinary dividends", 960.44)]), "IMG_4471.pdf", "letter", dict(photo=True), []),
    (row("bank-statement", "Harbor Bank", MAYA, [], account="4417"), "harbor {:02}.pdf", "boxed", {}, []),
]


def photo(path):
    """Turn a clean page into a badly lit phone photo, so there's no text to read."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", "60", "-png", "-singlefile", path, f"{tmp}/p"], check=True)
        page = Image.open(f"{tmp}/p.png").convert("RGB")
        desk = Image.new("RGB", (page.width + 90, page.height + 90), (92, 84, 78))
        desk.paste(page.point(lambda v: int(v * 0.8)), (45, 45))
        desk = desk.rotate(-7, resample=Image.BICUBIC, fillcolor=(92, 84, 78)).filter(ImageFilter.GaussianBlur(1.6))
        desk.save(f"{tmp}/photo.jpg", quality=70)
        c = Canvas(str(path), pagesize=make.letter, invariant=True)
        c.drawImage(f"{tmp}/photo.jpg", 0, 0, *make.letter)
        c.save()


def write_folder():
    FOLDER.mkdir(parents=True, exist_ok=True)
    for old in FOLDER.glob("*.pdf"):
        old.unlink()
    balance = 6204.18
    for r, name, style, how, _ in ROWS:
        if r["kind"] == "bank-statement":
            for m in range(1, 13):
                closing = round(balance + [311.4, -920.15, 48.2][m % 3], 2)
                if m != 8:
                    make.statement(FOLDER / name.format(m), r, style, m, balance, closing)
                balance = closing
            continue
        how = dict(how)
        snap = how.pop("photo", False)
        make.form(FOLDER / name, r, style, **how)
        if snap:
            photo(FOLDER / name)
    asked = [{k: v for k, v in r.items() if k != "boxes"} for r, *_ in ROWS]
    (FOLDER / "requests.json").write_text(json.dumps({"client": MAYA, "household": [OWEN], "requests": asked}, indent=2) + "\n")


def picture(pdf, page, width, crop=1.0):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-f", str(page), "-singlefile", "-png", "-scale-to-x", str(width), "-scale-to-y", "-1", pdf, f"{tmp}/p"], check=True)
        image = Image.open(f"{tmp}/p.png").convert("RGB")
    image = image.crop((0, 0, image.width, int(image.height * crop)))
    out = BytesIO()
    image.save(out, "WEBP", quality=80)
    return "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode()


def marks(pdf, phrases, crop):
    """Where those words sit on the first page, as percentages of the picture."""
    html = subprocess.run(["pdftotext", "-bbox", "-l", "1", pdf, "-"], check=True, capture_output=True, text=True).stdout
    words = [(*map(float, m[:4]), m[4]) for m in re.findall(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', html)]
    out = []
    for phrase in phrases:
        want = phrase.split("|")[-1].split()
        for i in range(len(words) - len(want) + 1):
            run = words[i : i + len(want)]
            if [w[4] for w in run] == want:
                x, y, x2, y2 = run[0][0], min(w[1] for w in run), run[-1][2], max(w[3] for w in run)
                out.append([round(v, 2) for v in (x / 6.12, y / 7.92 / crop, (x2 - x) / 6.12, (y2 - y) / 7.92 / crop)])
                break
        else:
            raise ValueError(f"{phrase!r} isn't on {pdf.name}")
    return out


def main(out):
    write_folder()
    asked = json.loads((FOLDER / "requests.json").read_text())
    requests = [Request(**r) for r in asked["requests"]]
    docs = [read(f, {r.payer for r in requests}, {MAYA, OWEN}) for f in sorted(FOLDER.glob("*.pdf"))]
    results, _ = check(requests, docs)
    items, crop = [], 0.44
    for (r, name, _, how, phrases), result in zip(ROWS, results):
        bank = r["kind"] == "bank-statement"
        pdf = FOLDER / (name.format(9) if bank else name)
        kept = [n for n in range(1, 6) if n not in how.get("skip", ())] if r["kind"] == "1099-brokerage" else []
        items.append({
            "title": f"{result.request.title}", "who": r["person"].split()[0], "file": "11 files, January to December" if bank else name,
            "verdict": result.verdict, "reasons": result.reasons, "image": picture(pdf, 1, 900, crop), "marks": marks(pdf, phrases, crop),
            "pages": [[n, n in kept] for n in range(1, 6)] if kept else [],
            "months": [m != 8 for m in range(1, 13)] if bank else [],
        })
        print(result.verdict, "|", result.request.title, "|", result.reasons)
    page = (ROOT / "demo/page.html").read_text()
    page = page.replace("/*ITEMS*/[]", json.dumps(items)).replace("/*EMAIL*/''", json.dumps(email(MAYA, results)))
    Path(out).write_text(page)


if __name__ == "__main__":
    main(sys.argv[1])
