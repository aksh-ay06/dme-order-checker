"""Claude calls on page images, with recorded responses so results can be re-scored without a key."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .facts import Facts
from .rules import BY_PRODUCT, CHECKS

ROOT = Path(__file__).resolve().parents[2]
PRICES = {"claude-opus-5-5": (4.00, 20.00, 0.20), "claude-sonnet-5-5": (2.00, 10.00, 0.10), "claude-haiku-5-5": (0.10, 0.50, 0.01)}
MODELS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}
CheckId = Literal["patient_id", "order_date", "item", "practitioner_id", "signature", "same_patient", "cgm_diabetes", "cgm_need",
                  "cgm_visit", "cpap_eval", "cpap_study", "oxy_test", "oxy_tester"]


class Verdict(BaseModel):
    failing_checks: list[CheckId]


def judge_prompt() -> str:
    blocks = []
    for product, ids in BY_PRODUCT.items():
        blocks.append(f"{product}:\n" + "\n".join(f"- {i}: {CHECKS[i].rule}" for i in ids))
    return (ROOT / "prompts/judge_v1.md").read_text(encoding="utf-8").format(checks="\n\n".join(blocks))


def read_prompt() -> str:
    return (ROOT / "prompts/read_v1.md").read_text(encoding="utf-8")


class Reader:
    def __init__(self, cassette: Path | None = None, mode: str = "auto"):
        self.cassette, self.mode, self.lock, self._client = cassette, mode, threading.Lock(), None
        self.records = {}
        if cassette and cassette.exists():
            self.records = {r["key"]: r for r in map(json.loads, cassette.read_text(encoding="utf-8").splitlines())}

    def client(self):
        with self.lock:
            if self._client is None:
                import anthropic
                self._client = anthropic.Anthropic(max_retries=5)
            return self._client

    def facts(self, pages: list[bytes], model: str, effort: str = "low") -> tuple[Facts, dict]:
        rec = self._call(pages, model, effort, read_prompt(), Facts)
        return Facts.model_validate(rec["data"]), rec

    def verdict(self, pages: list[bytes], model: str, effort: str = "low") -> tuple[set[str], dict]:
        rec = self._call(pages, model, effort, judge_prompt(), Verdict)
        return set(rec["data"]["failing_checks"]), rec

    def _call(self, pages: list[bytes], model: str, effort: str, system: str, schema: type[BaseModel]) -> dict:
        blob = json.dumps([MODELS[model], effort, system, json.dumps(schema.model_json_schema(), sort_keys=True)]).encode()
        key = hashlib.sha256(blob + b"".join(hashlib.sha256(p).digest() for p in pages)).hexdigest()[:32]
        if key in self.records:
            return self.records[key]
        if self.mode == "replay":
            raise RuntimeError(f"no recording for {key}")
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(p).decode()}}
                   for p in pages]
        t0 = time.perf_counter()
        r = self.client().beta.messages.parse(
            model=MODELS[model], max_tokens=8000, output_format=schema, output_config={"effort": effort},
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": content + [{"type": "text", "text": "Read this packet."}]}])
        if r.parsed_output is None:
            raise RuntimeError(f"no output: {r.stop_reason}")
        u, (pi, po, pc) = r.usage, PRICES[MODELS[model]]
        cost = (u.input_tokens * pi + (u.cache_creation_input_tokens or 0) * pi * 1.25 + (u.cache_read_input_tokens or 0) * pc
                + u.output_tokens * po) / 1e6
        rec = {"key": key, "model": MODELS[model], "effort": effort, "schema": schema.__name__, "data": r.parsed_output.model_dump(),
               "cost_usd": cost, "seconds": round(time.perf_counter() - t0, 2)}
        with self.lock:
            self.records[key] = rec
            if self.cassette:
                self.cassette.parent.mkdir(parents=True, exist_ok=True)
                with open(self.cassette, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec) + "\n")
        return rec
