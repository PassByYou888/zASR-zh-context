# -*- coding: utf-8 -*-
"""源包：zASR 中文识别深化（可参照上下文纠错 + 中文润色）。"""
from .pipeline import process, ProcessResult
from .context import ContextPack, ContextTerm, correct_text
from .native import BACKEND_CAPABILITIES, build_native_prompt

__all__ = ["process", "ProcessResult", "ContextPack", "ContextTerm", "correct_text",
           "BACKEND_CAPABILITIES", "build_native_prompt"]
__version__ = "0.2.0"