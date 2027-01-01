#!/usr/bin/env python3
"""Acceptance checks A/C/D against a running backend (Mock, no API key).

Usage: start backend on 127.0.0.1:8000, then
  python scripts/acceptance_check.py [--base http://127.0.0.1:8000/api/v1]
Prints PASS/FAIL per scenario with evidence. Synthetic data only.
"""
import argparse
import io
import json
import pathlib
import sys
import time

import httpx

ROOT = pathlib.Path(__file__).resolve().parent.parent


def data(resp):
    resp.raise_for_status()
    body = resp.json()
    return body.get("data", body)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000/api/v1")
    args = ap.parse_args()
    c = httpx.Client(timeout=120, trust_env=False)
    B = args.base
    results = {}

    # --- A: mock model + example survey + 100 samples + stats + Excel ---
    demo = json.loads((ROOT / "examples/demo_survey.json").read_text(encoding="utf-8"))
    survey = data(c.post(f"{B}/surveys/parse",
                         json={"format": "json",
                               "content": json.dumps(demo, ensure_ascii=False)}))["survey"]
    task = data(c.post(f"{B}/tasks", json={
        "name": "验收A-Mock100", "survey_id": survey["id"],
        "config": {"name": "验收A-Mock100", "sample_count": 100, "batch_size": 20,
                   "concurrency": 4, "random_seed": 42,
                   "statistics": {"descriptive": True, "cronbach_alpha": True,
                                  "kmo": True, "bartlett": True, "efa": True},
                   "output_formats": ["xlsx", "csv", "json"]}}))
    tid = task["id"]
    est = data(c.post(f"{B}/tasks/{tid}/estimate", json={}))
    data(c.post(f"{B}/tasks/{tid}/start", json={}))
    deadline = time.time() + 180
    status = ""
    while time.time() < deadline:
        t = data(c.get(f"{B}/tasks/{tid}"))
        status = t["status"]
        if status in ("completed", "failed", "cancelled"):
            break
        time.sleep(1)
    samples = data(c.get(f"{B}/tasks/{tid}/samples", params={"page_size": 5}))
    rel = data(c.post(f"{B}/analysis/reliability", json={"task_id": tid}))
    exp = data(c.post(f"{B}/exports", json={"task_id": tid, "formats": ["xlsx"]}))
    dl = c.get(f"{B}/exports/{exp['id']}/download")
    dl.raise_for_status()
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(dl.content), read_only=True)
    results["A"] = {
        "status": status, "completed": t.get("completed"), "total": t.get("total"),
        "samples_total": samples.get("total"), "estimate_cost_usd": est.get("estimated_cost_usd"),
        "alpha": rel.get("cronbach_alpha") or rel.get("alpha"),
        "xlsx_sheets": wb.sheetnames, "xlsx_bytes": len(dl.content),
        "pass": status == "completed" and t.get("completed") == 100
                and len(wb.sheetnames) >= 8,
    }

    # --- C: natural language -> structured config ---
    nl = data(c.post(f"{B}/rules/parse", json={
        "text": "生成 500 条用于测试的合成问卷样本，主观题使用中文，每条回答不超过 100 字，"
                "覆盖所有跳题分支，完成后按维度分析信度，同时导出 Excel 和 JSON。"}))
    cfg = nl.get("config", {})
    results["C"] = {"config": {k: cfg.get(k) for k in
                               ("sample_count", "language", "subjective_max_length",
                                "output_formats")},
                    "statistics": cfg.get("statistics"),
                    "pass": cfg.get("sample_count") == 500
                            and cfg.get("subjective_max_length") == 100}

    # --- D: upload existing Excel data -> reliability with reverse scoring ---
    import openpyxl
    wb2 = openpyxl.Workbook()
    ws = wb2.active
    ws.append(["Q1", "Q2", "Q3", "Q4"])
    import random
    rng = random.Random(7)
    for _ in range(60):
        base = rng.randint(1, 5)
        ws.append([base, max(1, min(5, base + rng.choice([-1, 0, 0, 1]))),
                   6 - base, max(1, min(5, base + rng.choice([0, 0, 1])))])
    buf = io.BytesIO()
    wb2.save(buf)
    ds = data(c.post(f"{B}/datasets/import",
                     files={"file": ("existing.xlsx", buf.getvalue(),
                                     "application/vnd.openxmlformats-officedocument"
                                     ".spreadsheetml.sheet")}))
    ds_id = ds.get("id") or ds.get("dataset", {}).get("id")
    rel2 = data(c.post(f"{B}/analysis/reliability", json={
        "dataset_id": ds_id, "question_ids": ["Q1", "Q2", "Q3", "Q4"],
        "reverse_ids": ["Q3"], "scale_min": 1, "scale_max": 5}))
    corr = data(c.post(f"{B}/analysis/correlation", json={
        "dataset_id": ds_id, "question_ids": ["Q1", "Q2", "Q3", "Q4"]}))
    results["D"] = {"dataset_id": ds_id,
                    "alpha_reverse_scored": rel2.get("cronbach_alpha") or rel2.get("alpha"),
                    "correlation_keys": list(corr)[:6],
                    "pass": ds_id is not None
                            and (rel2.get("cronbach_alpha") or rel2.get("alpha")) is not None}

    print(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    ok = all(v.get("pass") for v in results.values())
    print("ACCEPTANCE A/C/D:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
