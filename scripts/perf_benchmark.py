#!/usr/bin/env python3
"""Mock-provider performance benchmark (no real API, no cost).

For each size: fresh SQLite DB -> import demo survey -> run task via API ->
poll to completion -> export XLSX/CSV. Reports wall time, throughput,
peak traced memory, process RSS peak, DB size, export times, failure rate.

Usage: .venv/bin/python scripts/perf_benchmark.py [--sizes 10,100,1000,10000]
       [--batch-size 100] [--concurrency 8] [--json-out perf.json]
All samples are synthetic (source=synthetic).
"""
from __future__ import annotations

import argparse
import json
import resource
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.app.main import create_app  # noqa: E402


def bench(size: int, batch_size: int, concurrency: int) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"sf-perf-{size}-") as tmp:
        tmp_path = Path(tmp)
        app = create_app(database_url=f"sqlite:///{tmp_path}/perf.db",
                         data_dir=tmp_path / "data")
        demo = (ROOT / "examples" / "demo_survey.json").read_text(encoding="utf-8")
        tracemalloc.start()
        rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        with TestClient(app) as client:
            survey = client.post("/api/v1/surveys/parse", json={
                "format": "json", "content": demo}).json()["data"]["survey"]
            task = client.post("/api/v1/tasks", json={
                "name": f"perf-{size}", "survey_id": survey["id"],
                "config": {"name": f"perf-{size}", "sample_count": size,
                           "batch_size": batch_size, "concurrency": concurrency,
                           "random_seed": 42}}).json()["data"]
            tid = task["id"]
            t0 = time.perf_counter()
            client.post(f"/api/v1/tasks/{tid}/start", json={})
            while True:
                state = client.get(f"/api/v1/tasks/{tid}").json()["data"]
                if state["status"] in ("completed", "failed", "cancelled"):
                    break
                time.sleep(0.02)
            run_s = time.perf_counter() - t0
            exports = {}
            for fmt in ("xlsx", "csv"):
                t0 = time.perf_counter()
                exp = client.post("/api/v1/exports", json={
                    "task_id": tid, "formats": [fmt]}).json()["data"]
                dl = client.get(f"/api/v1/exports/{exp['id']}/download")
                exports[fmt] = {"seconds": round(time.perf_counter() - t0, 3),
                                "bytes": len(dl.content)}
        _, traced_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        rss_peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        db_bytes = (tmp_path / "perf.db").stat().st_size
    completed, failed = state["completed"], state["failed"]
    return {
        "size": size, "status": state["status"], "completed": completed,
        "failed": failed,
        "failure_rate": round(failed / size, 6) if size else 0,
        "run_seconds": round(run_s, 3),
        "samples_per_second": round(completed / run_s, 1) if run_s else None,
        "traced_peak_mb": round(traced_peak / 1e6, 1),
        "rss_peak_mb": round(rss_peak / 1024, 1),  # ru_maxrss is KiB on Linux
        "rss_delta_mb": round(max(0, rss_peak - rss_before) / 1024, 1),
        "db_mb": round(db_bytes / 1e6, 2),
        "export_xlsx": exports["xlsx"], "export_csv": exports["csv"],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", default="10,100,1000,10000")
    ap.add_argument("--batch-size", type=int, default=100)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()
    rows = []
    for size in [int(s) for s in args.sizes.split(",") if s.strip()]:
        row = bench(size, args.batch_size, args.concurrency)
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False))
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = all(r["status"] == "completed" and r["completed"] == r["size"]
             for r in rows)
    print("PERF", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
