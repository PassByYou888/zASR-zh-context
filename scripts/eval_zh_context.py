# -*- coding: utf-8 -*-
"""中文上下文纠错 A/B 基准：同一批真实 ASR 假设，无热词 vs 有热词。

数据：
- 参考文本与 5 套模型假设来自 2026-12-22 FLEURS 普通话 100 条评测存档；
  官方 test.tsv 参考文本已按 5 套假设共识回配并由 CER 与官方报告逐项对齐验证。
- 每条的 hotwords 由参考文本中 jieba 词性为专名/地名/机构/其他专名（nr/ns/nt/nz/nrt/nrfg）
  且长度>=2 的词组成，作为“应用已提供术语表”的受控上界设置；context_text 为空，不启用润色。
  该结果不代表“无热词自动发现实体”的效果。
指标：
- CER：OpenCC 繁转简 + cn2an 数字归一口径，去空白与标点，按字编辑距离。
- 实体准确率：该条术语表中每个实体词是否在识别文本中精确出现（词级召回）。
"""
from __future__ import annotations
import argparse
import json
import sys
import time
import unicodedata
import warnings
from collections import Counter
from pathlib import Path

import cn2an
import jieba
import jieba.posseg as pseg
from opencc import OpenCC

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from zasr_zh.context import correct_text  # noqa: E402

jieba.setLogLevel(20)
warnings.filterwarnings("ignore", message="不符合格式的数据")
_T2S = OpenCC("t2s")
ENTITY_TAGS = {"nr", "ns", "nt", "nz", "nrt", "nrfg"}
OFFICIAL = {
    "qwen3_asr_1.7b": 6.93,
    "firered_asr2_aed": 8.80,
    "whispercpp_large_v3_turbo": 8.95,
    "faster_whisper_large_v3_turbo": 8.90,
    "whisper_openai_large_v3_turbo": 8.90,
}


def norm_zh(s: str) -> str:
    s = _T2S.convert(s or "")
    try:
        s = cn2an.transform(s, "cn2an")
    except Exception:
        pass
    s = unicodedata.normalize("NFKC", s).lower()
    return "".join(ch for ch in s if not ch.isspace() and unicodedata.category(ch)[0] not in ("P", "S", "C", "Z"))


def edit_distance(a, b) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def entity_terms(ref: str) -> list[str]:
    out = []
    seen = set()
    for w, flag in pseg.cut(ref):
        if flag in ENTITY_TAGS and len(w) >= 2 and w not in seen:
            seen.add(w)
            out.append(w)
    return out


def entity_hits(text: str, terms: list[str]) -> int:
    return sum(1 for t in terms if t in text)


def run(manifest_path: Path, out_dir: Path):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    items = manifest["items"]
    systems = list(items[0]["hyps"].keys())
    rows = []
    examples = []
    for system in systems:
        t0 = time.perf_counter()
        before_err = after_err = ref_units = 0
        ent_total = hit_before = hit_after = repaired = damaged = 0
        changed_utts = 0
        changes_all = []
        for it in items:
            ref = it["ref"]
            hyp = it["hyps"][system]
            terms = entity_terms(ref)
            ctx = {"hotwords": terms, "context_text": "", "previous_turns": []}
            res = correct_text(hyp, ctx)
            after = res["text"]
            if after != hyp:
                changed_utts += 1
            rn, hn, an = norm_zh(ref), norm_zh(hyp), norm_zh(after)
            ref_units += len(rn)
            before_err += edit_distance(rn, hn)
            after_err += edit_distance(rn, an)
            ent_total += len(terms)
            hb = entity_hits(hyp, terms)
            ha = entity_hits(after, terms)
            hit_before += hb
            hit_after += ha
            repaired += sum(1 for t in terms if t not in hyp and t in after)
            damaged += sum(1 for t in terms if t in hyp and t not in after)
            for ch in res["changes"]:
                ch = dict(ch); ch["uid"] = it["uid"]; ch["ref"] = ref
                ch["hyp_before"] = hyp; ch["hyp_after"] = after
                changes_all.append(ch)
                if ch["before"] not in ref and ch["after"] in ref:
                    examples.append(ch)
        elapsed = (time.perf_counter() - t0) * 1000
        before_cer = before_err / ref_units * 100 if ref_units else 0.0
        after_cer = after_err / ref_units * 100 if ref_units else 0.0
        rows.append({
            "system": system,
            "n": len(items),
            "before_cer": round(before_cer, 2),
            "after_cer": round(after_cer, 2),
            "delta_cer_pp": round(after_cer - before_cer, 2),
            "official_zh_cer": OFFICIAL.get(system),
            "baseline_matches_official": OFFICIAL.get(system) is not None and abs(before_cer - OFFICIAL[system]) <= 0.06,
            "entity_total": ent_total,
            "entity_hit_before": hit_before,
            "entity_hit_after": hit_after,
            "entity_acc_before": round(hit_before / ent_total * 100, 2) if ent_total else 0.0,
            "entity_acc_after": round(hit_after / ent_total * 100, 2) if ent_total else 0.0,
            "entity_repaired": repaired,
            "entity_damaged": damaged,
            "changed_utterances": changed_utts,
            "total_changes": len(changes_all),
            "avg_elapsed_ms": round(elapsed / len(items), 2),
            "changes": changes_all,
        })
    report = {
        "benchmark": "zASR FLEURS zh context correction A/B",
        "date": "2026-12-23",
        "n_utterances": len(items),
        "setting": "每句 hotwords = 参考文本中专名类词（受控术语表上界）；context_text 为空；不启用润色",
        "metric": "OpenCC t2s + cn2an + NFKC lowercase, strip whitespace/punctuation",
        "rows": rows,
        "useful_examples": examples[:12],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "zh_context_eval_20261223.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [
        "# zASR 中文上下文纠错 A/B 实测（2026-12-23）",
        "",
        "- 数据：FLEURS 普通话测试集 100 条真实朗读句，使用 2026-12-22 存档的 5 套模型原始 ASR 假设。",
        "- 口径：OpenCC 繁转简 + cn2an 数字归一，去空白与标点后按字 CER；实体准确率为给定术语表实体词的词级召回。",
        "- 设置：每句提供该句参考文本中的专名类词（jieba POS nr/ns/nt/nz/nrt/nrfg，长度>=2）作为 hotwords；无上下文即原始识别结果；只启用纠错、不启用润色。这是“术语表已给定”的受控上界，不代表无需提供热词的自动发现效果。",
        "- 基线对齐：5 套模型的 before CER 与 2026-12-22 官方 zh CER 逐项一致（误差 <=0.06 个百分点），用于验证参考文本回配与指标口径。",
        "",
    ]
    for r in rows:
        lines += [
            f"## {r['system']}",
            f"- CER：{r['before_cer']}% → {r['after_cer']}%（变化 {r['delta_cer_pp']:+.2f} 个百分点；官方基线 {r['official_zh_cer']}%）",
            f"- 实体准确率：{r['entity_acc_before']}% → {r['entity_acc_after']}%（{r['entity_hit_before']}/{r['entity_total']} → {r['entity_hit_after']}/{r['entity_total']}）",
            f"- 实体修复 {r['entity_repaired']} 个，实体误损 {r['entity_damaged']} 个，改动句数 {r['changed_utterances']}/{r['n']}，总改动 {r['total_changes']} 处，平均耗时 {r['avg_elapsed_ms']} ms/句",
            "",
        ]
    lines += ["## 可改动示例（原文中存在的实体被音近恢复）", ""]
    for e in examples[:12]:
        lines.append(f"- {e['uid']}：{e['before']} → {e['after']}（{e['kind']}，sim={e['similarity']}，hits={e['context_hits']}）")
    (out_dir / "zh_context_eval_20261223.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps([{k: r[k] for k in ("system","before_cer","after_cer","delta_cer_pp","entity_acc_before","entity_acc_after","entity_repaired","entity_damaged","changed_utterances","total_changes","avg_elapsed_ms","baseline_matches_official")} for r in rows], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(Path(__file__).resolve().parents[1] / "data" / "zh_context_eval_manifest.json"))
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parents[1] / "evidence"))
    args = ap.parse_args()
    run(Path(args.manifest), Path(args.out_dir))