# -*- coding: utf-8 -*-
"""第二阶段评测：非逐句 oracle 的两种上下文模式。

模式 A（context_auto）：用户只粘贴参考文本，不填热词；系统自动从参考文本提取专名。
模式 B（global_glossary）：给一份全语料共享术语表（含其他句子的干扰词），不按句给热词。

两者仍使用 100 条 FLEURS 普通话真实假设，与第一阶段 oracle 热词上界对比，
用于衡量“用户只给上下文/只给一份术语表”时的真实收益与误伤。
"""
from __future__ import annotations
import argparse
import json
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_zh_context import OFFICIAL, edit_distance, entity_hits, entity_terms, norm_zh  # noqa: E402
from zasr_zh.context import correct_text, extract_context_terms  # noqa: E402

warnings.filterwarnings("ignore", message="不符合格式的数据")


def eval_setting(items, systems, mode, global_terms=None):
    rows = []
    for system in systems:
        t0 = time.perf_counter()
        before_err = after_err = ref_units = 0
        ent_total = hit_before = hit_after = repaired = damaged = 0
        changed_utts = 0
        total_changes = 0
        auto_total = 0
        covered_total = 0
        for it in items:
            ref = it["ref"]
            hyp = it["hyps"][system]
            terms = entity_terms(ref)
            if mode == "context_auto":
                ctx = {"hotwords": [], "context_text": ref, "auto_extract": True}
                res = correct_text(hyp, ctx)
                extracted = res.get("auto_terms") or []
                auto_total += len(extracted)
                covered_total += sum(1 for t in terms if any(t in a or a in t for a in extracted))
            elif mode == "global_glossary":
                res = correct_text(hyp, {"hotwords": global_terms, "context_text": "", "auto_extract": False})
            else:
                raise ValueError(mode)
            after = res["text"]
            if after != hyp:
                changed_utts += 1
            total_changes += len(res["changes"])
            rn, hn, an = norm_zh(ref), norm_zh(hyp), norm_zh(after)
            ref_units += len(rn)
            before_err += edit_distance(rn, hn)
            after_err += edit_distance(rn, an)
            ent_total += len(terms)
            hb, ha = entity_hits(hyp, terms), entity_hits(after, terms)
            hit_before += hb
            hit_after += ha
            repaired += sum(1 for t in terms if t not in hyp and t in after)
            damaged += sum(1 for t in terms if t in hyp and t not in after)
        elapsed = (time.perf_counter() - t0) * 1000
        before_cer = before_err / ref_units * 100 if ref_units else 0.0
        after_cer = after_err / ref_units * 100 if ref_units else 0.0
        rows.append({
            "mode": mode,
            "system": system,
            "n": len(items),
            "before_cer": round(before_cer, 2),
            "after_cer": round(after_cer, 2),
            "delta_cer_pp": round(after_cer - before_cer, 2),
            "official_zh_cer": OFFICIAL.get(system),
            "baseline_matches_official": OFFICIAL.get(system) is not None and abs(before_cer - OFFICIAL[system]) <= 0.06,
            "entity_total": ent_total,
            "entity_acc_before": round(hit_before / ent_total * 100, 2) if ent_total else 0.0,
            "entity_acc_after": round(hit_after / ent_total * 100, 2) if ent_total else 0.0,
            "entity_repaired": repaired,
            "entity_damaged": damaged,
            "changed_utterances": changed_utts,
            "total_changes": total_changes,
            "avg_elapsed_ms": round(elapsed / len(items), 2),
            "auto_terms_total": auto_total,
            "auto_entity_coverage": round(covered_total / ent_total * 100, 2) if ent_total and mode == "context_auto" else None,
            "glossary_size": len(global_terms) if mode == "global_glossary" else None,
        })
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(ROOT / "data" / "zh_context_eval_manifest.json"))
    ap.add_argument("--out-dir", default=str(ROOT / "evidence"))
    args = ap.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    items = manifest["items"]
    systems = list(items[0]["hyps"].keys())

    global_terms = []
    seen = set()
    for it in items:
        for t in entity_terms(it["ref"]):
            if t not in seen:
                seen.add(t)
                global_terms.append(t)

    # 预热 jieba，避免首次加载时间污染 context_auto 的首条计时
    extract_context_terms("预热：智谱清言接入与通义听悟对比。")

    rows = []
    rows += eval_setting(items, systems, "context_auto")
    rows += eval_setting(items, systems, "global_glossary", global_terms=global_terms)

    report = {
        "benchmark": "zASR FLEURS zh context modes (auto-context / global-glossary)",
        "date": "2026-12-23",
        "n_utterances": len(items),
        "settings": {
            "context_auto": "hotwords 为空；context_text = 该句参考文本；auto_extract=True；不启用润色",
            "global_glossary": f"hotwords = 全语料 100 句共享专名术语表（含跨句干扰词，{len(global_terms)} 个）；context_text 为空；auto_extract=False；不启用润色",
        },
        "metric": "OpenCC t2s + cn2an + NFKC lowercase, strip whitespace/punctuation",
        "glossary_terms": global_terms,
        "rows": rows,
    }
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "zh_context_auto_eval_20261223.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [
        "# zASR 中文上下文模式评测（2026-12-23）",
        "",
        "- 数据：FLEURS 普通话 100 条真实假设，5 套模型；指标口径与第一阶段 A/B 完全相同。",
        "- 模式 A（context_auto）：用户只给参考文本、不填热词，系统自动从参考文本提取专名。",
        f"- 模式 B（global_glossary）：用户给一份全语料共享术语表（{len(global_terms)} 个专名，含其他句子的干扰词），不按句给热词。",
        "- 两者都不启用润色；仅纠错。",
        "",
    ]
    for mode, title in (("context_auto", "模式 A：只给参考文本（自动提取专名）"), ("global_glossary", "模式 B：共享术语表（含跨句干扰词）")):
        lines += [f"## {title}", ""]
        for r in [x for x in rows if x["mode"] == mode]:
            extra = ""
            if mode == "context_auto":
                extra = f"；自动提取词 {r['auto_terms_total']} 个，实体覆盖 {r['auto_entity_coverage']}%"
            else:
                extra = f"；术语表 {r['glossary_size']} 词"
            lines.append(
                f"- {r['system']}：CER {r['before_cer']}% → {r['after_cer']}%（{r['delta_cer_pp']:+.2f}pp）；"
                f"实体 {r['entity_acc_before']}% → {r['entity_acc_after']}%；修复 {r['entity_repaired']}、误损 {r['entity_damaged']}；"
                f"改动 {r['changed_utterances']} 句 {r['total_changes']} 处；平均 {r['avg_elapsed_ms']} ms/句{extra}"
            )
        lines.append("")
    (out / "zh_context_auto_eval_20261223.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for r in rows:
        print(json.dumps({k: r[k] for k in ("mode", "system", "before_cer", "after_cer", "delta_cer_pp", "entity_acc_before", "entity_acc_after", "entity_repaired", "entity_damaged", "total_changes", "avg_elapsed_ms", "auto_terms_total", "auto_entity_coverage", "glossary_size")}, ensure_ascii=False))


if __name__ == "__main__":
    main()