# ai-report-verifier

A small Python tool that turns a sales CSV into a written report, then checks every
number in that report against the figures computed from the data. Numbers that do not
match are flagged, and by default the report is blocked instead of published.

It exists because an LLM writing a report will occasionally produce a figure that was
never in the data. Computing the figures separately and verifying the prose against
them catches that before a reader does.

## How it works

```
CSV  ->  compute.py  ->  metrics (the only source of figures)
                            |
                            v
                         llm.py  ->  report text
                            |
                            v
                       verify.py  ->  pass, or a list of findings
```

1. `compute.py` reads the CSV and calculates the metrics: total revenue, completed
   orders, units sold, average order value, revenue by region and product, the
   leading region and product, refunds, and month-over-month revenue change.
2. `llm.py` writes the narrative. The default writer is a deterministic template
   that needs no API key. An OpenAI-compatible writer is available when a key is set.
3. `verify.py` extracts every number from the narrative and matches it against the
   computed metrics, then reports what it found.

### What the verification layer checks

- **Unsupported numbers.** Every number in the text must match a computed figure
  within 0.5% (counts must match exactly). Anything else is reported with the
  surrounding text.
- **Missing figures.** Each required metric has to appear in the report, so the tool
  also catches a report that quietly leaves out the refund total.
- **Direction.** If the computed month-over-month change is negative, a sentence that
  says revenue increased is flagged, and the reverse.

Dates and month labels (`2026-11`) are not treated as claims, and neither are list
markers (`1.`), so formatting does not produce false positives.

The report is written only when verification passes. On a failure the draft is saved
as `report.rejected.md` and the command exits with status 1, so it can sit in a script
or a CI job. `--on-mismatch flag` writes the report anyway.

## Quick start

Python 3.10 or newer. No third-party packages.

```bash
python3 -m report_verifier run \
  --data data/regional_sales_2026.csv \
  --out reports/sample_report.md \
  --verification reports/sample_verification.json
```

Output on the sample data:

```
writer: offline-template
Verification PASSED: 16/16 numbers matched a computed figure.
No unsupported numbers, missing figures or direction mismatches.
report: reports/sample_report.md
verification: reports/sample_verification.json
```

Check a report that already exists:

```bash
python3 -m report_verifier verify --data data/regional_sales_2026.csv --report reports/sample_report.md
```

Print the computed metrics as JSON:

```bash
python3 -m report_verifier metrics --data data/regional_sales_2026.csv
```

### Seeing it fail

`examples/tampered_report.md` is the sample report with one figure changed, the trend
direction flipped, and the refunds section removed:

```
$ python3 -m report_verifier verify --data data/regional_sales_2026.csv \
    --report examples/tampered_report.md
Verification FAILED: 13/14 numbers matched a computed figure.
- [unsupported_number] $2,486.00 does not match any computed figure
  context: ...Completed orders brought in $2,486.00 of revenue across 38 orders...
- [missing_metric] required figure not mentioned: Total revenue ($2,286.00)
- [missing_metric] required figure not mentioned: Refunded revenue ($412.50)
- [missing_metric] required figure not mentioned: Refunded orders (8)
- [direction_mismatch] prose says revenue fell but the computed change is 46.6%
  context: ...Revenue in 2026-11 was $1,359.00, a decrease of 46.6% on $927.00 in 2026-10....
```

Exit status is 1.

## Using a real LLM

```bash
export OPENAI_API_KEY=...
python3 -m report_verifier run --data data/regional_sales_2026.csv \
  --provider openai --model gpt-4o-mini --out reports/llm_report.md
```

`OPENAI_MODEL` and `OPENAI_BASE_URL` are also read from the environment, so any
OpenAI-compatible endpoint works. The model is given the metrics and told not to
calculate or add figures; its output goes through exactly the same verification as the
offline writer. If it invents a number, the run fails and the draft is written as
`reports/llm_report.rejected.md`.

The offline writer is the one covered by the committed tests and the one that produced
`reports/sample_report.md`. The remote writer's request and response handling is not
exercised by the test suite, because that would need a key and network access.

## Data format

A CSV with these columns:

| column | meaning |
| --- | --- |
| `order_id` | order identifier, used to count orders |
| `order_date` | `YYYY-MM-DD` |
| `region` | sales region |
| `product` | product name |
| `units` | positive integer |
| `unit_price_usd` | number, list price per unit |
| `refunded` | `1`/`true`/`yes` for a refunded order |

Refunded orders are excluded from revenue, order count and units, and reported
separately. `data/regional_sales_2026.csv` is a synthetic sample of 46 orders across
two months, used to exercise the tool. It is not real sales data.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

21 tests cover the metric calculations, CSV validation, number extraction, the
tolerance boundary, missing-figure and direction checks, and the block/flag behaviour.

## Layout

```
report_verifier/
  compute.py    metric calculation and CSV loading
  llm.py        offline template writer and OpenAI-compatible writer
  generate.py   pipeline and output writing
  verify.py     number extraction and verification
  cli.py        command line interface
data/           sample dataset
reports/        generated sample report and its verification JSON
examples/       a tampered report used to demonstrate a failure
tests/          unittest suite
```

## Limitations

- Verification is mechanical. It proves that every number in the text exists in the
  computed metrics; it cannot judge whether the sentences around those numbers make
  sense, and it cannot catch a claim that cites the right figure for the wrong thing.
- A figure repeated in the wrong place still passes, because matching is per number
  rather than per claim.
- The direction check is keyword-based and only looks at sentences containing the
  growth figure.
- Tolerance is fixed at 0.5% for money and percentages, exact for counts.
- One dataset shape only: orders with units, price, region and product. Adding another
  report type means adding metrics in `compute.py` and a writer in `llm.py`.
