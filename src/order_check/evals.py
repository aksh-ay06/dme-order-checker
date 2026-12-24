"""Score strategies against injected gaps. The number that matters most is orders wrongly cleared."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .llm import Reader
from .rules import missing


def load(folder: Path) -> list[dict]:
    return [json.loads(x) for x in (folder / "labels.jsonl").read_text(encoding="utf-8").splitlines()]


def predict(reader: Reader, pages: list[bytes], strategy: str) -> tuple[set[str], float, float]:
    kind, model = strategy.split("-")
    if kind == "judge":
        got, rec = reader.verdict(pages, model)
    else:
        facts, rec = reader.facts(pages, model)
        got = missing(facts)
    return got, rec["cost_usd"], rec["seconds"]


def confirmed(reader: Reader, pages: list[bytes], model: str) -> tuple[set[str], float, float]:
    """The cheap model reads every order. An order is cleared only if a stronger model's reading also finds no gaps."""
    got, cost, secs = predict(reader, pages, "read-haiku")
    if got:
        return got, cost, secs
    again, cost2, secs2 = predict(reader, pages, f"read-{model}")
    return again, cost + cost2, secs + secs2


def score(folder: Path, reader: Reader, strategy: str, limit: int | None = None, workers: int = 8) -> dict:
    rows = load(folder)[:limit]

    def one(row: dict) -> dict:
        pages = [(folder / p).read_bytes() for p in row["pages"]]
        kind, model = strategy.split("-")
        got, cost, secs = confirmed(reader, pages, model) if kind == "confirm" else predict(reader, pages, strategy)
        want = set(row["gaps"])
        return {"id": row["id"], "want": sorted(want), "got": sorted(got), "missed": sorted(want - got), "extra": sorted(got - want),
                "notes": row["notes"], "cost": cost, "seconds": secs}

    with ThreadPoolExecutor(workers) as pool:
        out = list(pool.map(one, rows))
    want = sum(len(r["want"]) for r in out)
    hit = want - sum(len(r["missed"]) for r in out)
    extra = sum(len(r["extra"]) for r in out)
    bad = [r for r in out if r["want"]]
    good = [r for r in out if not r["want"]]
    return {"strategy": strategy, "orders": len(out), "gaps": want, "gaps_found": hit, "false_alarms": extra,
            "exact_orders": sum(not r["missed"] and not r["extra"] for r in out),
            "incomplete_orders": len(bad), "wrongly_cleared": sum(not r["got"] for r in bad),
            "complete_orders": len(good), "wrongly_held": sum(bool(r["got"]) for r in good),
            "cost_per_order": sum(r["cost"] for r in out) / len(out),
            "median_seconds": sorted(r["seconds"] for r in out)[len(out) // 2], "rows": out}


def table(results: list[dict]) -> str:
    head = "| Strategy | Gaps found | False alarms | Orders fully right | Incomplete orders cleared | Complete orders held | Cost per order | Median time |\n|---|---|---|---|---|---|---|---|"
    return "\n".join([head] + [
        f"| {r['strategy']} | {r['gaps_found']}/{r['gaps']} | {r['false_alarms']} | {r['exact_orders']}/{r['orders']} | "
        f"{r['wrongly_cleared']}/{r['incomplete_orders']} | {r['wrongly_held']}/{r['complete_orders']} | ${r['cost_per_order']:.4f} | "
        f"{r['median_seconds']:.1f}s |" for r in results])
