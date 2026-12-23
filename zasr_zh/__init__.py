# -*- coding: utf-8 -*-
"""源包：zASR 中文识别深化（可参照上下文纠错 + 中文润色 + 可选 LLM 润色）。"""
from .pipeline import process, ProcessResult
from .context import ContextPack, ContextTerm, correct_text
from .native import BACKEND_CAPABILITIES, build_native_prompt
from .llm_polish import polish_with_llm, guard_llm_output, default_llm_config

__all__ = ["process", "ProcessResult", "ContextPack", "ContextTerm", "correct_text",
           "BACKEND_CAPABILITIES", "build_native_prompt",
           "polish_with_llm", "guard_llm_output", "default_llm_config"]
__version__ = "0.3.0"