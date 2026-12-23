# -*- coding: utf-8 -*-
"""串起“上下文纠错 → 确定性中文润色 → 可选 LLM 润色”的后处理流水线。"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import time
from typing import Callable, Optional

from .context import correct_text
from .polish import polish_text
from .llm_polish import polish_with_llm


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
    enable_llm_polish: bool
    llm_polish: dict
    elapsed_ms: float

    def to_dict(self) -> dict:
        return asdict(self)


def _collect_guard_terms(context_result: dict, context: dict | None) -> list[str]:
    terms = list(context_result.get("auto_terms") or [])
    for item in (context or {}).get("hotwords", []) or []:
        if isinstance(item, str):
            term = item.split("|", 1)[0].strip()
        elif isinstance(item, dict):
            term = str(item.get("term") or item.get("canonical") or "").strip()
        else:
            term = ""
        if term:
            terms.append(term)
    seen = set()
    out = []
    for t in terms:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def process(
    text: str,
    context: dict | None = None,
    enable_context: bool = True,
    enable_polish: bool = True,
    polish_options: dict | None = None,
    enable_llm_polish: bool = False,
    llm_config: dict | None = None,
    llm_runner: Optional[Callable] = None,
) -> ProcessResult:
    t0 = time.perf_counter()
    original = text or ""
    if enable_context:
        c = correct_text(original, context)
        after_context = c["text"]
    else:
        c = {"ok": True, "original": original, "text": original, "changed": False,
             "changes": [], "candidate_count": 0, "protected_spans": 0, "hotword_count": 0,
             "auto_terms": []}
        after_context = original

    if enable_polish:
        p = polish_text(after_context, polish_options)
        final = p["text"]
    else:
        p = {"ok": True, "original": after_context, "text": after_context, "changed": False,
             "changes": [], "options": polish_options or {}}
        final = after_context

    if enable_llm_polish:
        ref_parts = []
        if (context or {}).get("context_text"):
            ref_parts.append(str(context["context_text"]))
        prev = (context or {}).get("previous_turns") or []
        if isinstance(prev, str):
            prev = [prev]
        if prev:
            ref_parts.append("前几轮对话：" + " / ".join(str(x) for x in prev))
        llm = polish_with_llm(
            final,
            context_text="\n".join(ref_parts),
            terms=_collect_guard_terms(c, context),
            config=llm_config,
            runner=llm_runner,
        )
        llm["enabled"] = True
        if llm.get("ok") and llm.get("applied") and llm.get("text"):
            final = str(llm["text"])
    else:
        llm = {
            "enabled": False, "ok": True, "applied": False, "changed": False,
            "provider": "", "style": "", "original": final, "text": final,
            "error": "", "guard": {},
        }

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
        enable_llm_polish=bool(enable_llm_polish),
        llm_polish=llm,
        elapsed_ms=round((time.perf_counter() - t0) * 1000, 3),
    )