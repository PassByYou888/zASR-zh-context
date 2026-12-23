# -*- coding: utf-8 -*-
"""长文本 / 多热词压测：验证上下文纠错在长会议记录与千级热词下的耗时和正确性。"""
from __future__ import annotations
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_zh_context import entity_terms  # noqa: E402
from zasr_zh.context import correct_text  # noqa: E402
from zasr_zh.pipeline import process  # noqa: E402

BASE_SENT = "嗯，那个，我们下周要接入制谱清盐和通易听物，再对比飞书庙记，豆包办公这条线由项目组负责，预算五万元，周三下午三点半开会。"
BASE_HOTWORDS = ["智谱清言", "通义听悟", "飞书妙记", "豆包办公"]


def _make_terms(n: int, dataset_terms: list[str]) -> list[str]:
    terms = list(BASE_HOTWORDS)
    for t in dataset_terms:
        if t not in terms:
            terms.append(t)
        if len(terms) >= n:
            return terms[:n]
    # 不足时用数据集专名里的汉字组合生成确定性合成专名（仅压测用）
    chars = []
    for t in dataset_terms:
        for ch in t:
            if ch not in chars:
                chars.append(ch)
    i = 0
    while len(terms) < n:
        a = chars[(i * 7) % len(chars)]
        b = chars[(i * 13 + 3) % len(chars)]
        c = chars[(i * 17 + 5) % len(chars)]
        w = a + b + c
        if len(set(w)) >= 2 and w not in terms:
            terms.append(w)
        i += 1
        if i > n * 50:
            break
    return terms[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "evidence" / "zh_context_stress_20261223.json"))
    ap.add_argument("--runs", type=int, default=5)
    args = ap.parse_args()
    manifest = json.loads((ROOT / "data" / "zh_context_eval_manifest.json").read_text(encoding="utf-8"))
    dataset_terms = []
    for it in manifest["items"]:
        for t in entity_terms(it["ref"]):
            if t not in dataset_terms:
                dataset_terms.append(t)

    cases = []
    for target_chars in (1000, 5000, 10000, 20000):
        reps = max(1, target_chars // len(BASE_SENT))
        text = BASE_SENT * reps
        for n_terms in (20, 100, 300):
            terms = _make_terms(n_terms, dataset_terms)
            ctx = {"hotwords": terms, "context_text": "", "auto_extract": False}
            # 正确性冒烟（应修 3 * reps 处）
            check = correct_text(text, ctx)
            expected = 3 * reps
            # 预热 + 计时
            correct_text(text, ctx)
            times = []
            for _ in range(args.runs):
                t0 = time.perf_counter()
                correct_text(text, ctx)
                times.append((time.perf_counter() - t0) * 1000)
            times_sorted = sorted(times)
            p50 = statistics.median(times_sorted)
            p95 = times_sorted[min(len(times_sorted) - 1, int(round(0.95 * (len(times_sorted) - 1))))]
            # 润色流水线端到端计时（一次）
            t0 = time.perf_counter()
            res = process(text, ctx)
            e2e = (time.perf_counter() - t0) * 1000
            cases.append({
                "chars": len(text),
                "repeats": reps,
                "hotwords": len(terms),
                "runs": args.runs,
                "p50_ms": round(p50, 2),
                "p95_ms": round(p95, 2),
                "max_ms": round(max(times), 2),
                "pipeline_ms": round(e2e, 2),
                "changes": len(check["changes"]),
                "expected_changes": expected,
                "all_expected_fixed": len(check["changes"]) == expected,
                "final_has_expected_terms": all(x in res.final for x in ("智谱清言", "通义听悟", "飞书妙记")),
            })
            print(json.dumps(cases[-1], ensure_ascii=False))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "date": "2026-12-23",
        "note": "合成重复会议文本压测；含 100 次/段重复错词，验证改动数量与耗时。",
        "cases": cases,
    }, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()