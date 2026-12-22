import tempfile
from pathlib import Path

import pytest

from bench import make
from bench.run import requests
from pagetwo.ask import email
from pagetwo.check import ASK, PERSON, READY, WAITING, Request, check
from pagetwo.read import read, read_text

PEOPLE = {"Maya Whitlock", "Owen Whitlock"}
K1 = Request("k1", "Marlow Street Partners LP", "Maya Whitlock", 2026)
INT = Request("1099-int", "Harbor Bank", "Maya Whitlock", 2026)


def doc(name, *pages, issuers=("Harbor Bank", "Marlow Street Partners LP")):
    return read_text(name, list(pages), issuers, PEOPLE)


def form(year=2026, who="Maya J Whitlock", bank="Harbor Bank, N.A.", extra=""):
    return f"{extra}\nForm 1099-INT\nTax year {year}\nPayer: {bank}\nRecipient: {who}\n1 Interest income $12.00"


def judge(request, *docs):
    results, loose = check([request], list(docs))
    return results[0], loose


def test_a_good_form_is_ready():
    assert judge(INT, doc("a.pdf", form()))[0].verdict == READY


@pytest.mark.parametrize("text, reason", [
    (form(year=2025), "it's for 2025, not 2026"),
    (form(who="OWEN WHITLOCK"), "it's in the name of OWEN WHITLOCK, not Maya Whitlock"),
    (form(extra="DRAFT"), "it's marked as a draft, not the final version"),
])
def test_what_the_client_is_told(text, reason):
    result, _ = judge(INT, doc("a.pdf", text))
    assert (result.verdict, result.reasons) == (ASK, [reason])


def test_names_can_be_last_name_first():
    assert judge(INT, doc("a.pdf", form(who="WHITLOCK, MAYA")))[0].verdict == READY


def test_a_mention_in_the_small_print_is_not_a_title():
    d = doc("a.pdf", form() + "\nFor dividends see Form 1099-DIV. (Rev. January 2024)")
    assert (d.kind, d.year) == ("1099-int", 2026)


def test_two_different_years_go_to_a_person():
    assert judge(INT, doc("a.pdf", form() + "\nCalendar year 2025"))[0].verdict == PERSON


@pytest.mark.parametrize("columns", ["Tax year 2026 Tax year 2025", "Tax year 2025 Tax year 2026"])
def test_last_years_column_is_not_the_year(columns):
    assert doc("a.pdf", form().replace("Tax year 2026", columns)).year == 2026


def test_a_similar_company_is_not_the_same_company():
    d = doc("a.pdf", "Form 1099-INT\nTax year 2026\nHARBOR BANK SECURITIES\nMAYA WHITLOCK")
    assert d.payer is None


def test_an_unreadable_file_stops_us_asking_again():
    result, loose = judge(INT, doc("scan.pdf", ""))
    assert result.verdict == PERSON and "scan.pdf" in result.reasons[0] and len(loose) == 1


def test_an_empty_folder_is_waiting():
    assert judge(INT)[0].verdict == WAITING


def test_a_corrected_form_replaces_the_original():
    result, _ = judge(INT, doc("old.pdf", form()), doc("new.pdf", form(extra="CORRECTED")))
    assert (result.verdict, result.files) == (READY, ["new.pdf"])


def test_a_corrected_form_that_cannot_be_used_blocks_the_original():
    draft = doc("new.pdf", form(extra="CORRECTED\nDRAFT"))
    assert judge(INT, doc("old.pdf", form()), draft)[0].verdict == PERSON


def test_a_k1_needs_the_statement_it_points_to():
    face = "Schedule K-1 (Form 1065)\nTax year beginning 02/01/2025, ending 01/31/2026\nMarlow Street Partners LP\nMaya Whitlock\n20 See attached statement\nPage 1 of 2"
    assert judge(K1, doc("k.pdf", face, "Statement A\nPage 2 of 2"))[0].verdict == READY
    assert judge(K1, doc("k.pdf", face, "Privacy notice\nPage 2 of 2"))[0].verdict == ASK
    assert judge(K1, doc("k.pdf", face))[0].reasons == ["page 2 of 2 is missing"]


def year_of_statements(**change):
    request = Request("bank-statement", "Harbor Bank", "Maya Whitlock", 2026, "4417")
    docs = []
    for m in range(1, 13):
        start, end = make.monthrange(2026, m)[1], None
        opening, closing = change.get(f"open{m}", m * 100), (m + 1) * 100
        docs.append(doc(f"{m:02}.pdf", f"Checking Statement\nStatement period: {m:02}/01/2026 - {m:02}/{start}/2026\nBank: Harbor Bank\n"
                        f"Account holder: Maya Whitlock\nAccount number: x4417\nOpening balance ${opening:.2f}\nClosing balance ${closing:.2f}"))
    return request, docs


def test_a_full_year_of_statements():
    request, docs = year_of_statements()
    assert judge(request, *docs)[0].verdict == READY
    result, _ = judge(request, *docs[:4], *docs[5:])
    assert (result.verdict, result.reasons) == (ASK, ["May is missing"])


def test_balances_have_to_carry_over():
    request, docs = year_of_statements(open6=640)
    result, _ = judge(request, *docs)
    assert result.verdict == PERSON and result.reasons == ["May ends at $600.00 but June starts at $640.00"]


def test_the_email_asks_once_for_everything_and_leaves_out_what_a_person_must_check():
    results, _ = check([INT, K1], [doc("a.pdf", form(year=2025))])
    text = email("Maya Whitlock", results)
    assert "2 more things" in text and "it's for 2025, not 2026" in text and "we don't have this yet" in text
    results, _ = check([INT], [doc("scan.pdf", "")])
    assert email("Maya Whitlock", results) == ""


def test_real_pdf_files_including_a_damaged_one():
    rng = make.rng_for("test")
    client, partner, rows = make.household(rng)
    with tempfile.TemporaryDirectory() as tmp:
        for r in rows:
            make.write(Path(tmp), r, partner, "boxed", rng, "page left out" if r["kind"] == "k1" else None)
        (Path(tmp) / "broken.pdf").write_bytes(b"not a pdf")
        docs = [read(f, {r["payer"] for r in rows}, {client, partner}) for f in sorted(Path(tmp).glob("*.pdf"))]
        results, loose = check(requests(rows), docs)
    assert {r.request.kind: r.verdict for r in results} == {
        "w2": READY, "1099-int": READY, "1099-brokerage": READY, "k1": ASK, "bank-statement": READY}
    assert loose[0].unsure[0].startswith("it won't open")
