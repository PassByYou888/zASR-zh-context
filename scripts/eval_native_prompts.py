# -*- coding: utf-8 -*-
"""汇总原生上下文 A/B：仅后处理 / 仅原生 / 原生+后处理。

输入：
- manifest（含 audio_path/ref/prompt/hotwords）
- baseline 假设 JSON（无 prompt 的 ASR 输出）
- native 假设 JSON（带 prompt/hotwords 的 ASR 输出）
输出：
- JSON + Markdown 报告，包含四种条件的 CER、实体准确率、修复/误损、改动数与平均 ASR 耗时。
"""
from __future__ import annotations
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval_zh_context import norm_zh, edit_distance, entity_terms, entity_hits  # noqa: E402
from zasr_zh import process  # noqa: E402


def evaluate(manifest_items, hyps):
    ent_total = before_hits = 0
    ref_units = total_err = total_chars = 0
    changed_utts = 0
    changes = []
    per_item = []
    for it in manifest_items:
        ref = it["ref"]
        hyp = hyps[it["uid"]]["text"]
        terms = entity_terms(ref)
        ctx = {"hotwords": [], "context_text": ref, "previous_turns": [], "auto_extract": True}
        res = process(hyp, ctx, enable_context=True, enable_polish=False)
        after = res.final
        rn, hn, an = norm_zh(ref), norm_zh(hyp), norm_zh(after)
        ref_units += len(rn)
        total_err += edit_distance(rn, an)
        total_chars += len(hn)
        ent_total += len(terms)
        before_hits += entity_hits(hyp, terms)
        after_hits = entity_hits(after, terms)
        repaired = sum(1 for t in terms if t not in hyp and t in after)
        damaged = sum(1 for t in terms if t in hyp and t not in after)
        if after != hyp:
            changed_utts += 1
        for ch in res.context.get("changes", []):
            row = dict(ch)
            row.update({"uid": it["uid"], "ref": ref, "before_text": hyp, "after_text": after})
            changes.append(row)
        per_item.append({"uid": it["uid"], "hyp": hyp, "after": after, "repaired": repaired, "damaged": damaged,
                         "after_hits": after_hits, "entity_total": len(terms)})
    n = len(manifest_items)
    after_hits_total = sum(x["after_hits"] for x in per_item)
    repaired_total = sum(x["repaired"] for x in per_item)
    damaged_total = sum(x["damaged"] for x in per_item)
    cer = total_err / ref_units * 100 if ref_units else 0.0
    acc_before = before_hits / ent_total * 100 if ent_total else 0.0
    acc_after = after_hits_total / ent_total * 100 if ent_total else 0.0
    return {
        "n": n,
        "cer": round(cer, 2),
        "ref_units": ref_units,
        "entity_total": ent_total,
        "entity_hits_before": before_hits,
        "entity_hits_after": after_hits_total,
        "entity_acc_before": round(acc_before, 2),
        "entity_acc_after": round(acc_after, 2),
        "entity_repaired": repaired_total,
        "entity_damaged": damaged_total,
        "changed_utterances": changed_utts,
        "total_changes": len(changes),
        "changes": changes,
        "per_item": per_item,
    }


def raw_metrics(items, hyps, raw_hits):
    total_err = ref_units = 0
    for it in items:
        rn = norm_zh(it["ref"])
        hn = norm_zh(hyps[it["uid"]]["text"])
        ref_units += len(rn)
        total_err += edit_distance(rn, hn)
    ent_total = sum(len(entity_terms(it["ref"])) for it in items)
    return {
        "n": len(items),
        "cer": round(total_err / ref_units * 100, 2) if ref_units else 0.0,
        "ref_units": ref_units,
        "entity_total": ent_total,
        "entity_hits": raw_hits,
        "entity_acc": round(raw_hits / ent_total * 100, 2) if ent_total else 0.0,
        "avg_elapsed_s": round(sum(float(v.get("elapsed_s", 0.0)) for v in hyps.values()) / len(hyps), 2) if hyps else 0.0,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="后端名，如 faster_whisper / qwen3_asr / whisper_cpp")
    ap.add_argument("--manifest", default="data/fleurs/cmn_hans_cn/native_eval_subset.json")
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--native", required=True)
    ap.add_argument("--native-mode", default="native_hotwords")
    ap.add_argument("--out-prefix", default="evidence/native_eval_20261223")
    args = ap.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    items_all = manifest["items"]
    base = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    nat = json.loads(Path(args.native).read_text(encoding="utf-8"))
    # 仅保留两边都成功的条目
    items = [it for it in items_all if it["uid"] in base["rows"] and it["uid"] in nat["rows"]]
    base_rows = {it["uid"]: base["rows"][it["uid"]] for it in items}
    nat_rows = {it["uid"]: nat["rows"][it["uid"]] for it in items}

    # baseline / native raw entity hits
    base_hits = sum(entity_hits(base_rows[it["uid"]]["text"], entity_terms(it["ref"])) for it in items)
    nat_hits = sum(entity_hits(nat_rows[it["uid"]]["text"], entity_terms(it["ref"])) for it in items)
    raw_base = raw_metrics(items, base_rows, base_hits)
    raw_nat = raw_metrics(items, nat_rows, nat_hits)

    eval_base_post = evaluate(items, base_rows)
    eval_nat_post = evaluate(items, nat_rows)

    report = {
        "date": "2026-12-23",
        "backend": args.name,
        "native_mode": args.native_mode,
        "dataset": "FLEURS cmn_hans_cn dev 抽样（仅保留含>=2个自动提取专名的样本）",
        "n": len(items),
        "conditions": {
            "asr_baseline": raw_base,
            "asr_native": raw_nat,
            "post_only": eval_base_post,
            "native_plus_post": eval_nat_post,
        },
        "summary": {
            "cer_asr_baseline": raw_base["cer"],
            "cer_asr_native": raw_nat["cer"],
            "cer_delta_native_pp": round(raw_nat["cer"] - raw_base["cer"], 2),
            "entity_acc_asr_baseline": raw_base["entity_acc"],
            "entity_acc_asr_native": raw_nat["entity_acc"],
            "entity_acc_delta_native_pp": round(raw_nat["entity_acc"] - raw_base["entity_acc"], 2),
            "cer_post_only": eval_base_post["cer"],
            "cer_native_plus_post": eval_nat_post["cer"],
            "entity_acc_post_only": eval_base_post["entity_acc_after"],
            "entity_acc_native_plus_post": eval_nat_post["entity_acc_after"],
            "post_entity_repaired_from_baseline": eval_base_post["entity_repaired"],
            "post_entity_damaged_from_baseline": eval_base_post["entity_damaged"],
            "post_entity_repaired_from_native": eval_nat_post["entity_repaired"],
            "post_entity_damaged_from_native": eval_nat_post["entity_damaged"],
        },
        "detail": {"asr_baseline": base_rows, "asr_native": nat_rows,
                   "post_only": eval_base_post, "native_plus_post": eval_nat_post},
    }
    # 不把重复的 per_item 大数组放进两个位置太多次，报告保留即可
    prefix = Path(args.out_prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    json_path = Path(str(prefix) + f"_{args.name}.json")
    md_path = Path(str(prefix) + f"_{args.name}.md")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    s = report["summary"]
    lines = [
        f"# 原生上下文 A/B：{args.name}（2026-12-23）",
        "",
        f"- 样本：FLEURS 中文验证集真实音频抽样 {len(items)} 条（每条含至少 2 个可自动提取专名）。",
        f"- 原生模式：`{args.native_mode}`；原生提示词来自参考文本自动提取的专名列表。",
        "- 指标：CER 与实体准确率同 `eval_zh_context.py` 口径；后处理只用上下文纠错、不开润色。",
        "",
        f"- ASR 基线（无提示）：CER {s['cer_asr_baseline']}%，实体准确率 {s['entity_acc_asr_baseline']}%。",
        f"- ASR 原生提示（{args.native_mode}）：CER {s['cer_asr_native']}%，实体准确率 {s['entity_acc_asr_native']}%。",
        f"- 仅后处理（基线输出→纠错）：CER {s['cer_post_only']}%，实体准确率 {s['entity_acc_post_only']}%；实体修复 {s['post_entity_repaired_from_baseline']}，实体误损 {s['post_entity_damaged_from_baseline']}，改动句数 {eval_base_post['changed_utterances']}，改动处数 {eval_base_post['total_changes']}。",
        f"- 原生提示 + 后处理：CER {s['cer_native_plus_post']}%，实体准确率 {s['entity_acc_native_plus_post']}%；实体修复 {s['post_entity_repaired_from_native']}，实体误损 {s['post_entity_damaged_from_native']}，改动句数 {eval_nat_post['changed_utterances']}，改动处数 {eval_nat_post['total_changes']}。",
        "",
        f"- 原生提示相对基线 CER 变化：{s['cer_delta_native_pp']:+.2f} 个百分点；实体准确率变化：{s['entity_acc_delta_native_pp']:+.2f} 个百分点。",
        f"- ASR 平均耗时：基线 {raw_base['avg_elapsed_s']} s/条，原生 {raw_nat['avg_elapsed_s']} s/条。",
    ]
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"saved {json_path} / {md_path}")


if __name__ == "__main__":
    main()