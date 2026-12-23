# -*- coding: utf-8 -*-
"""从 FLEURS 中文验证集生成原生上下文评测清单（真实音频 + 参考文本 + 原生提示词）。"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from zasr_zh.context import extract_context_terms  # noqa: E402
from zasr_zh.native import build_native_prompt  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tsv", default="data/fleurs/cmn_hans_cn/dev.tsv")
    ap.add_argument("--audio-dir", default="data/fleurs/cmn_hans_cn/dev_audio/dev")
    ap.add_argument("--out", default="data/fleurs/cmn_hans_cn/native_eval_subset.json")
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--min-terms", type=int, default=2)
    args = ap.parse_args()

    rows = []
    with open(args.tsv, encoding="utf-8") as fh:
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 3:
                rows.append((parts[0], parts[1], parts[2]))

    items = []
    for uid, wav, ref in rows:
        terms = extract_context_terms(ref)
        if len(terms) < args.min_terms:
            continue
        audio = Path(args.audio_dir) / wav
        if not audio.is_file():
            continue
        ctx = {"hotwords": [], "context_text": ref, "previous_turns": [], "auto_extract": True}
        p = build_native_prompt(ctx, backend="faster_whisper")
        pq = build_native_prompt(ctx, backend="qwen3_asr")
        items.append({
            "uid": Path(wav).stem,
            "sentence_id": uid,
            "wav": wav,
            "audio_path": str(audio),
            "ref": ref,
            "auto_terms": terms,
            "prompt": p["prompt"],
            "qwen_prompt": pq["prompt"],
            "hotwords": p["hotwords"],
            "prompt_terms": p["terms"],
        })

    # 按整个验证集均匀抽样，避免前 50 条都落在同一句的多个朗读者上。
    if len(items) > args.limit:
        step = len(items) / float(args.limit)
        items = [items[int(i * step)] for i in range(args.limit)]

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"date": "2026-12-23", "source": "FLEURS cmn_hans_cn dev", "items": items},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"items={len(items)} -> {out}")
    for it in items[:3]:
        print(it["uid"], it["ref"][:30], "|", it["prompt"])


if __name__ == "__main__":
    main()