from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .evals import score, table
from .llm import ROOT, Reader
from .packets import write
from .rules import CHECKS, NOT_CHECKED, evaluate, request_letter


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="order-check")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="draw a synthetic set")
    g.add_argument("--set", required=True, choices=["dev", "heldout"])
    g.add_argument("--count", type=int, default=60)
    g.add_argument("--seed", type=int, default=1)
    e = sub.add_parser("eval", help="score strategies")
    e.add_argument("--set", required=True)
    e.add_argument("--strategy", nargs="+", default=["read-haiku"])
    e.add_argument("--limit", type=int)
    e.add_argument("--mode", default="auto", choices=["auto", "replay"])
    r = sub.add_parser("run", help="check one order from page images")
    r.add_argument("pages", nargs="+", type=Path)
    r.add_argument("--model", default="haiku", choices=["haiku", "sonnet", "opus"])
    a = ap.parse_args()

    if a.cmd == "generate":
        write(a.set, a.count, a.seed, ROOT / "data" / a.set)
    elif a.cmd == "eval":
        reader = Reader(ROOT / f"evals/cassettes/{a.set}.jsonl", a.mode)
        results = [score(ROOT / "data" / a.set, reader, s, a.limit) for s in a.strategy]
        for res in results:
            for row in res["rows"]:
                if row["missed"] or row["extra"]:
                    print(res["strategy"], row["id"], "missed", row["missed"], "extra", row["extra"], row["notes"])
        print(table(results))
        if not a.limit:
            (ROOT / f"evals/{a.set}_results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    else:
        facts, rec = Reader().facts([p.read_bytes() for p in a.pages], a.model)
        found = evaluate(facts)
        if not found:
            sys.exit("This order is not for a glucose monitor, CPAP or oxygen.")
        for x in found:
            print(f"[{'ok' if x.status == 'ok' else 'MISSING'}] {CHECKS[x.check].title}: {x.detail}")
        print("\nNot checked: " + "; ".join(NOT_CHECKED[facts.product]))
        if letter := request_letter(facts, found):
            print("\n" + letter)
        print(f"\n${rec['cost_usd']:.4f}, {rec['seconds']}s")


if __name__ == "__main__":
    main()
