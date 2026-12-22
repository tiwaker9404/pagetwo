# pagetwo: received isn't the same as usable

A client uploads a file, someone ticks "received", and weeks later the preparer finds it's last year's form, or that
page two never came. [CPA Practice Advisor](https://www.cpapracticeadvisor.com/2026/12/13/the-weeks-between-intake-and-review-are-where-tax-season-is-lost/195988/)
describes exactly this, and says to check each document when it arrives.

pagetwo opens every file in a client's folder, compares it with the request list, and gives each request one answer:

- **ready**: right form, right year, right person, every page there
- **ask the client**: something is plainly wrong, and it says what
- **a person should look**: it can't tell
- **nothing yet**: no file for it

Then it drafts one email asking for everything that's wrong or missing. It never sends anything.

## Quick start

```bash
pip install pypdf
python -m pagetwo examples/whitlock/requests.json examples/whitlock
```

## What it checks

- The form, tax year, issuer and person. A partnership year counts in the year it ends.
- Page numbers, so a gap shows up even when the file opens fine.
- A Schedule K-1 that says "see attached statement" when no statement is attached.
- Drafts, and corrected copies that replace an earlier one.
- Bank statements: all twelve months, each one starting at the balance the last one ended on.

If a file can't be read, it stops the email from asking for a document that may already be in the folder.

## How it did

Each test folder has one planted problem, or none. All the documents are made up.

| Layouts | Good items marked ready | Bad items marked ready |
|---|---|---|
| The three it was built on (`bench.run`) | 180 of 180 | 0 of 936 |
| Three new ones (`bench.second`) | 60 of 180, the rest went to a person | 0 of 936 |

The first version recognised none of the layouts in `bench/unseen.py`. It now looks for the issuers and people the firm
already has on file, rather than for particular labels. Those layouts shaped the change, so `bench/second.py` is the
fairer test. One later fix, for two tax years printed side by side, didn't change its results.

## Limits

- It has never seen a real client's documents. The same person wrote the documents and the checks.
- It reads text with rules, so most new layouts go to a person. An AI model could do the reading instead, with these
  checks kept as they are and every fact quoted from the page.
- It doesn't read photos or scans. It hands them to a person.
- A missing last page can't be seen when the pages don't say how many there are.

## Run the tests

```bash
pip install pypdf reportlab pytest
python -m pytest
python -m bench.run
python -m bench.second
```

The demo page also needs Pillow and poppler: `python -m demo.build page.html`.
