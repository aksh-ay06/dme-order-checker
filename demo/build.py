"""Builds demo/site from recorded held-out results. Run: python demo/build.py"""

import json
import shutil
from pathlib import Path

from order_check.evals import load
from order_check.llm import Reader
from order_check.rules import CHECKS, NOT_CHECKED, SOURCE_URL, evaluate, request_letter

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data/heldout", ROOT / "demo"
SAMPLES = json.loads((OUT / "samples.json").read_text(encoding="utf-8"))
NAMES = {"cgm": "Glucose monitor", "cpap": "CPAP", "oxygen": "Home oxygen"}


def main() -> None:
    reader = Reader(ROOT / "evals/cassettes/heldout.jsonl", "replay")
    rows = {r["id"]: r for r in load(DATA)}
    site = OUT / "site"
    shutil.rmtree(site, ignore_errors=True)
    (site / "pages").mkdir(parents=True)
    orders = []
    for s in SAMPLES:
        row = rows[s["id"]]
        pages = [(DATA / p).read_bytes() for p in row["pages"]]
        facts, rec = reader.facts(pages, "haiku")
        cost = rec["cost_usd"]
        if not any(f.status == "missing" for f in evaluate(facts)):
            facts, rec = reader.facts(pages, "sonnet")
            cost += rec["cost_usd"]
        found = evaluate(facts)
        for p in row["pages"]:
            shutil.copy(DATA / p, site / "pages" / p)
        items = []
        for f in found:
            c = CHECKS[f.check]
            quotes = [{"page": q.page, "text": q.text} for q in facts.quotes if q.topic in c.topics and 1 <= q.page <= len(pages)]
            items.append({"title": c.title, "rule": c.rule, "source": c.source, "url": SOURCE_URL.get(c.source or ""), "detail": f.detail,
                          "missing": f.status == "missing", "quotes": [q for k, q in enumerate(quotes) if q not in quotes[:k]][:3]})
        orders.append({"id": s["id"], "label": s["label"], "product": NAMES[row["product"]], "note": s.get("note"), "pages": row["pages"],
                       "items": items, "letter": request_letter(facts, found), "unchecked": NOT_CHECKED[row["product"]], "cost": round(cost, 4)})
    results = {r["strategy"]: {k: v for k, v in r.items() if k != "rows"} for r in json.loads((ROOT / "evals/heldout_results.json").read_text(encoding="utf-8"))}
    html = (OUT / "template.html").read_text(encoding="utf-8")
    payload = json.dumps({"orders": orders, "results": results}, ensure_ascii=False).replace("</", "<\\/")
    (site / "index.html").write_text(html.replace("/*DATA*/null", payload), encoding="utf-8")


if __name__ == "__main__":
    main()
