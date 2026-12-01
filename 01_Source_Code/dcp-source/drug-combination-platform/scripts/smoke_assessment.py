#!/usr/bin/env python3
"""Run one assessment end to end against a running API and print a digest.

Usage:
    python scripts/smoke_assessment.py                      # warfarin + ibuprofen
    python scripts/smoke_assessment.py metformin sitagliptin
    API_BASE=http://localhost:8000 python scripts/smoke_assessment.py

Exits non-zero if the assessment fails, which makes it usable as a deployment
check. It asserts the platform's invariants on the real response: every finding
cites evidence, and no pair-level risk score appears anywhere.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("API_BASE", "http://127.0.0.1:8000").rstrip("/") + "/api/v1"
FORBIDDEN = (
    "combined_toxicity",
    "combination_score",
    "overall_risk_score",
    "pair_risk_score",
    "interaction_score",
)


def call(path: str, payload: dict | None = None) -> dict | str:
    url = f"{BASE}{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST" if data else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = response.read().decode()
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code} on {path}: {exc.read().decode()[:400]}", file=sys.stderr)
        raise SystemExit(2) from exc
    except urllib.error.URLError as exc:
        print(f"Could not reach {url}: {exc.reason}", file=sys.stderr)
        print("Is the backend running?  uvicorn app.main:app --port 8000", file=sys.stderr)
        raise SystemExit(2) from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return body


def main() -> int:
    a = sys.argv[1] if len(sys.argv) > 1 else "warfarin"
    b = sys.argv[2] if len(sys.argv) > 2 else "ibuprofen"

    health = call("/health")
    print(f"health: {health['status']}  backends: "
          f"{ {k: v.get('backend', v.get('status')) for k, v in health['checks'].items()} }")

    started = call(
        "/analysis/start",
        {"ingredient_a": a, "ingredient_b": b, "dosage_form": "immediate-release tablet"},
    )
    analysis_id = started["analysis_id"]
    print(f"started {analysis_id}: {a} + {b}")

    deadline = time.time() + 300
    status: dict = {}
    while time.time() < deadline:
        status = call(f"/analysis/{analysis_id}")
        if status["status"] in {"completed", "failed"}:
            break
        print(f"  {status['progress_percent']:3d}%  {status.get('current_stage') or ''}")
        time.sleep(2)

    if status.get("status") != "completed":
        print(f"FAILED: {status.get('error_code')} {status.get('error_message')}", file=sys.stderr)
        return 1

    result = call(f"/analysis/{analysis_id}/result")
    graph = call(f"/analysis/{analysis_id}/graph")
    evidence = call(f"/analysis/{analysis_id}/evidence")

    summary = result["assessment"]["summary"]
    print(f"\noutcome: {summary['label']}")
    for line in summary["rationale"]:
        print(f"  - {line}")

    print("\ndimensions:")
    for dim in result["assessment"]["dimensions"]:
        print(f"  {dim['label']:42s} {dim['status']:24s} {dim['governing_grade_display']}")

    print(f"\nevidence: {evidence['total']} records "
          f"({sum(1 for i in evidence['items'] if i['about_combination'])} combination-specific)")
    print(f"graph: {graph['statistics']['n_nodes']} nodes, {graph['statistics']['n_edges']} edges")
    print("sources:")
    for entry in result["source_statuses"]:
        print(f"  {entry['source']:14s} {entry['status']:18s} {entry['records_returned']} records")

    # Invariants, checked on the real payload.
    serialised = json.dumps(result).lower()
    for token in FORBIDDEN:
        assert token not in serialised, f"forbidden pair-level score present: {token}"
    for name, module in result["modules"].items():
        known = {e["id"] for e in module["evidence"]}
        for finding in module["findings"]:
            assert finding["evidence_ids"], f"{name}:{finding['id']} cites no evidence"
            assert set(finding["evidence_ids"]) <= known, f"{name}:{finding['id']}"
    print("\ninvariants hold: every finding cites evidence; no pair-level score present.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
