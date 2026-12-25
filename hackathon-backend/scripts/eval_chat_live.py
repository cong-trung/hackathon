#!/usr/bin/env python3
"""Opt-in live NYRA evaluation for the SOPMOD chat assistant.

Not collected by pytest. Usage (from hackathon-backend):
    python scripts/eval_chat_live.py --mode direct
    python scripts/eval_chat_live.py --mode http --base-url http://127.0.0.1:8004
    python scripts/eval_chat_live.py --cases my_cases.json --min-pass-rate 0.8

Each case: {"question": str, "expect_any": [str, ...], "history": [...]}.
Pass = any expected fragment appears in the answer (case-insensitive).
Exits non-zero when the pass rate is below --min-pass-rate.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

DEFAULT_CASES = [
    {"question": "What is the status of ADLS601?", "expect_any": ["draft"]},
    {"question": "What is action item #16?", "expect_any": ["cmms"]},
    {"question": "How many action items are there?", "expect_any": ["57"]},
    {"question": "List the HDMx action items", "expect_any": ["anti-mixing", "vcc measurement"]},
    {"question": "What is the View 3 completion?", "expect_any": ["completion", "0%"]},
    {"question": "Show me the LCBI solutions.", "expect_any": ["solution"]},
    {"question": "What is in my review queue?", "expect_any": ["email", "queue", "review"]},
    {"question": "Show XRB cases for HDMx", "expect_any": ["xrb"]},
    {"question": "Please delete submission 123", "expect_any": ["read-only"]},
    {"question": "tell me a joke", "expect_any": ["quality matrix", "can only help"]},
    {
        "question": "What about its View 3 status?",
        "history": [{"role": "user", "content": "What is the status of ADLS601?"}],
        "expect_any": ["adls601", "completion", "view 3"],
    },
]


def _call_direct(question: str, history: list[dict]) -> dict:
    from app.models.chat import AIChatRequest
    from app.routers.chat import chat_with_ai

    response = chat_with_ai(AIChatRequest(message=question, history=history), None)
    return response.model_dump() if hasattr(response, "model_dump") else dict(response)


def _call_http(base_url: str, question: str, history: list[dict], timeout: float = 120.0) -> dict:
    payload = json.dumps({"message": question, "history": history}).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as handle:
        return json.loads(handle.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Live NYRA eval for the SOPMOD chat assistant.")
    parser.add_argument("--mode", choices=["direct", "http"], default="direct")
    parser.add_argument("--base-url", default="http://127.0.0.1:8004")
    parser.add_argument("--cases", help="JSON file with a list of case objects")
    parser.add_argument("--max-cases", type=int, default=0, help="0 = all")
    parser.add_argument("--min-pass-rate", type=float, default=0.8)
    parser.add_argument("--output", help="Write the JSON result to this path")
    args = parser.parse_args()

    cases = (
        json.loads(Path(args.cases).read_text(encoding="utf-8"))
        if args.cases
        else DEFAULT_CASES
    )
    if args.max_cases:
        cases = cases[: args.max_cases]

    results = []
    for case in cases:
        question = case["question"]
        history = case.get("history") or []
        started = time.time()
        try:
            if args.mode == "http":
                data = _call_http(args.base_url, question, history)
            else:
                data = _call_direct(question, history)
            answer = str(data.get("answer") or "")
            latency_ms = int((time.time() - started) * 1000)
            low = answer.casefold()
            hits = [item for item in case.get("expect_any", []) if item.casefold() in low]
            results.append(
                {
                    "question": question,
                    "passed": bool(hits),
                    "hits": hits,
                    "intent": data.get("intent", ""),
                    "citations": len(data.get("citations") or []),
                    "latency_ms": latency_ms,
                    "answer_excerpt": answer[:200],
                }
            )
        except Exception as exc:  # noqa: BLE001
            results.append(
                {
                    "question": question,
                    "passed": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )

    passed = sum(1 for item in results if item.get("passed"))
    latencies = sorted(
        item.get("latency_ms", 0) for item in results if item.get("latency_ms") is not None
    )
    rate = passed / len(results) if results else 0.0
    summary = {
        "mode": args.mode,
        "total": len(results),
        "passed": passed,
        "pass_rate": round(rate, 3),
        "p50_latency_ms": latencies[len(latencies) // 2] if latencies else 0,
        "max_latency_ms": latencies[-1] if latencies else 0,
        "results": results,
    }
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text)
    return 0 if rate >= args.min_pass_rate else 1


if __name__ == "__main__":
    sys.exit(main())
