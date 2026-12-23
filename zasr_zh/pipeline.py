# -*- coding: utf-8 -*-
"""串起“上下文纠错 → 中文润色”的后处理流水线。"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import time

from .context import correct_text
from .polish import polish_text


@dataclass
class ProcessResult:
    ok: bool
    original: str
    context_text: str
    corrected: str
    final: str
    enable_context: bool
    enable_polish: bool
    context: dict
    polish: dict
    elapsed_ms: float

    def to_dict(self) -> dict:
        return asdict(self)


def process(
    text: str,
    context: dict | None = None,
    enable_context: bool = True,
    enable_polish: bool = True,
    polish_options: dict | None = None,
) -> ProcessResult:
    t0 = time.perf_counter()
    original = text or ""
    if enable_context:
        c = correct_text(original, context)
        after_context = c["text"]
    else:
        c = {"ok": True, "original": original, "text": original, "changed": False,
             "changes": [], "candidate_count": 0, "protected_spans": 0, "hotword_count": 0}
        after_context = original

    if enable_polish:
        p = polish_text(after_context, polish_options)
        final = p["text"]
    else:
        p = {"ok": True, "original": after_context, "text": after_context, "changed": False,
             "changes": [], "options": polish_options or {}}
        final = after_context

    return ProcessResult(
        ok=True,
        original=original,
        context_text=after_context,
        corrected=after_context,
        final=final,
        enable_context=bool(enable_context),
        enable_polish=bool(enable_polish),
        context=c,
        polish=p,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 3),
    )