# ai-report-verifier

A Python tool that makes a short sales report from a CSV file and then checks every number in the report against the data.

I made it because an AI model that writes a report can sometimes put in a number that is not in the data. So the numbers are calculated by normal code first, and the text is checked against them after.

## How it works

1. `compute.py` reads the CSV and calculates the numbers: total revenue, orders, units, average order value, revenue by region and product, refunds, and the change from one month to the next.
2. `llm.py` writes the report text. By default it uses a fixed template, so no API key is needed. If you set an OpenAI key it can use an OpenAI-compatible model instead.
3. `verify.py` finds every number in the text and compares it with the calculated ones.

The check looks for three things:

- a number in the text that does not match any calculated number (allowed difference is 0.5%, counts must match exactly)
- a required number that is missing from the report, like the refund total
- a sentence that says revenue went up when the data says it went down, or the opposite

If the check fails, the report is not saved as a normal report. The draft is saved next to the output file with `.rejected` in the name (for example `report.rejected.md`) and the program exits with status 1. Use `--on-mismatch flag` to save it anyway.

## Run it

You need Python 3.10 or newer. There is nothing to install.

```
python3 -m report_verifier run --data data/regional_sales_2026.csv --out reports/sample_report.md --verification reports/sample_verification.json
```

On the sample data it prints `Verification PASSED: 16/16 numbers matched a computed figure.`

Check a report that already exists:

```
python3 -m report_verifier verify --data data/regional_sales_2026.csv --report reports/sample_report.md
```

Print the calculated numbers as JSON:

```
python3 -m report_verifier metrics --data data/regional_sales_2026.csv
```

## See it fail

`examples/tampered_report.md` is the sample report with one revenue number changed, the trend direction flipped to "decrease", and the refunds section removed. Run:

```
python3 -m report_verifier verify --data data/regional_sales_2026.csv --report examples/tampered_report.md
```

It prints `Verification FAILED: 13/14 numbers matched a computed figure.` and lists the wrong number, the missing refund numbers and the direction mistake.

## Using a real model

```
export OPENAI_API_KEY=your-key
python3 -m report_verifier run --data data/regional_sales_2026.csv --provider openai --model gpt-4o-mini --out reports/llm_report.md
```

The model gets the numbers and is told not to add its own. Its text goes through the same check. I did not test this part with a real key, only the template writer is covered by the tests.

## Data

The CSV needs these columns: `order_id`, `order_date` (YYYY-MM-DD), `region`, `product`, `units`, `unit_price_usd`, `refunded` (1, true or yes for a refunded order).

Refunded orders are left out of revenue, orders and units, and counted on their own. `data/regional_sales_2026.csv` is made-up data with 46 orders over two months. It is not real sales.

## Tests

```
python3 -m unittest discover -s tests -v
```

There are 21 tests.

## Limits

- The check only proves that a number exists in the data. It cannot tell if the sentence around the number makes sense, or if the right number is used for the wrong thing.
- The up/down check is based on keywords and only looks at the sentence with the change number.
- It only works for this one kind of CSV (orders with units, price, region and product).

## Files

```
report_verifier/
  compute.py    calculates the numbers
  llm.py        template writer and OpenAI writer
  generate.py   runs everything and saves the files
  verify.py     finds numbers in the text and checks them
  cli.py        command line options
data/           sample CSV
reports/        sample report and its verification file
examples/       the tampered report
tests/          unit tests
```
