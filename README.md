# DME order checker

**[Open the demo](https://aksh-ay06.github.io/dme-order-checker/)**

Reads a faxed medical equipment order and the records sent with it, checks them against Medicare's
rules, and lists what is missing, with a draft request to the practitioner. It covers glucose
monitors, CPAP and home oxygen.

All patients, practitioners and orders are invented. This is a demo, not billing advice.

## Results

60 held-out orders, scored once after the design was frozen. They use a form layout, note wording and
fax damage not used in development.

| Strategy | Gaps found | False alarms | Orders fully right | Incomplete orders cleared | Complete orders held | Cost per order |
|---|---|---|---|---|---|---|
| **Read, confirm, then rules** (used) | **56/56** | **3** | **57/60** | **0/34** | 2/26 | $0.009 |
| Haiku 5.5 reads, rules decide | 53/56 | 3 | 56/60 | 1/34 | 2/26 | $0.001 |
| Haiku 5.5 decides directly | 55/56 | 5 | 54/60 | 1/34 | 1/26 | $0.001 |
| Sonnet 5.5 decides directly | 55/56 | 10 | 49/60 | 0/34 | 3/26 | $0.012 |

All 3 false alarms have one cause: the note says "seen in the office" and the small model leaves the
visit type as "not stated", so the CPAP evaluation check fails. It is not fixed here, because fixing it
after seeing these orders would make the score meaningless.

## How it works

1. **Read.** Claude Haiku 5.5 reads the page images and copies out facts, with quotes. It is not asked
   whether the order is covered.
2. **Decide.** Plain code in `rules.py` applies the rules, so each finding traces to one policy.
3. **Confirm.** If nothing is missing, Claude Sonnet 5.5 reads the pages again. The order is cleared only
   if that reading also finds no gaps. This was added after one bad read cleared an incomplete
   development order.

## Rules covered

| Policy | What is checked |
|---|---|
| [A55426](https://www.cms.gov/medicare-coverage-database/view/article.aspx?articleid=55426) | Written order: patient, date, item, practitioner, signature |
| [L33822](https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=33822) | Glucose monitor: diabetes, insulin or problematic lows, visit within 6 months |
| [L33718](https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=33718) | CPAP: in-person evaluation before the sleep test, qualifying result |
| [L33797](https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=33797) | Oxygen: qualifying test, not done by the supplier |

Read on 2026-12-24. A proposed change to L33822 is open for comment and is not applied.

## Run it

```bash
uv sync --extra llm
uv run order-check eval --set heldout --mode replay --strategy confirm-sonnet judge-sonnet   # no key needed
uv run python demo/build.py                       # writes demo/site
uv run order-check run page1.png page2.png        # needs Anthropic access
```

`run` makes a single read without the confirming one. Do not send it real patient records unless your
Anthropic account is covered for that. `generate` needs Windows fonts; the generated sets are included.

## Limits

- The same person wrote the development and held-out orders. Real faxes will be harder.
- Three products and the checks above, not every Medicare requirement. Each result lists what was not checked.
- No handling of real handwriting beyond signatures, multi-order faxes, or other payers' rules.
