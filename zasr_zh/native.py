# -*- coding: utf-8 -*-
"""把上下文整理成各 ASR 后端的原生提示词（阶段三）。

原则：
- 只把“规范专名 + 从参考文本自动提取的专名”拼成短词表，不把整篇原始参考文本塞进 prompt，
  避免无关内容或指令性文本被模型当成任务指令。
- 每个后端按已核验的真实接口给出可用字段；不支持的返回 supported=False，由后处理兜底。
- 长度有上限：Whisper 的 prompt 上下文只有 224 token，中文按 2 字左右一个词估算，留足余量。
"""
from __future__ import annotations
import re

from .context import ContextPack

# 2026-12-23 在已安装版本上实际核验：
# - qwen-asr (Qwen3ASRModel.transcribe): context 参数进入 system message
# - faster-whisper 1.2.1 (WhisperModel.transcribe): initial_prompt / hotwords
# - whisper.cpp 1.9.6-dev whisper-cli: --prompt / --carry-initial-prompt
# - FireRedASR2-AED upstream transcribe(padded_input, input_lengths, ...): 无 prompt/context 参数
# - sherpa-onnx 1.12.40 OfflineRecognizer.from_sense_voice: 只有 greedy_search，未暴露热词接口
# - vosk-api KaldiRecognizer: 只有 SetGrammar，做开放听写热词偏置会限制整句词表，不适用
BACKEND_CAPABILITIES = {
    "qwen3_asr": {
        "supported": True,
        "params": ["context"],
        "mode": "system_prompt",
        "note": "Qwen3-ASR 原生 context，作为 system message 传入；只放短专名提示。",
    },
    "faster_whisper": {
        "supported": True,
        "params": ["hotwords", "initial_prompt"],
        "mode": "hotwords",
        "note": "faster-whisper 1.2.1 支持 hotwords / initial_prompt，均进入上一段提示 token。",
    },
    "whisper_cpp": {
        "supported": True,
        "params": ["--prompt"],
        "mode": "initial_prompt",
        "note": "whisper-cli 通过 --prompt 传入初始提示。",
    },
    "firered_asr2": {
        "supported": False,
        "params": [],
        "mode": "none",
        "note": "FireRedASR2-AED 为编码器-解码器结构，upstream transcribe 无 prompt/context 入参。",
    },
    "sherpa_sensevoice": {
        "supported": False,
        "params": [],
        "mode": "none",
        "note": "sherpa-onnx 1.12.40 的 SenseVoice 仅 greedy_search，未暴露热词/上下文偏置。",
    },
    "vosk": {
        "supported": False,
        "params": [],
        "mode": "grammar_limited",
        "note": "Vosk KaldiRecognizer 只有 SetGrammar，会限制整句输出词表，不适合开放听写热词偏置。",
    },
}

_TERM_BAD_RE = re.compile(r"[\r\n\t<>{}`|:：;；\"'“”‘’]+")


def _clean_term(term: str) -> str:
    term = _TERM_BAD_RE.sub("", str(term or "")).strip()
    return term if 2 <= len(term) <= 20 else ""


def native_terms(context: dict | None, max_terms: int = 30) -> tuple[list[str], list[str]]:
    """返回 (全部规范词, 自动提取词)，去重保序，剥离可能干扰 prompt 结构的字符。"""
    pack = ContextPack.from_mapping(context)
    terms, _auto = pack.effective_terms()
    out: list[str] = []
    seen: set[str] = set()
    for t in terms:
        w = _clean_term(getattr(t, "term", ""))
        if w and w not in seen:
            seen.add(w)
            out.append(w)
        if len(out) >= max_terms:
            break
    auto = [w for w in out if w in set(_clean_term(x) for x in _auto)]
    return out, auto


def build_native_prompt(
    context: dict | None,
    backend: str = "generic",
    max_chars: int = 240,
) -> dict:
    """为指定后端生成原生提示词载荷。

    返回 dict：
      supported: 该后端是否支持原生提示
      backend / mode
      terms: 实际放入提示词的名词列表
      prompt: 通用提示词文本（Qwen system / whisper.cpp --prompt）
      hotwords: 逗号分隔热词（faster-whisper hotwords 字段）
    """
    backend = str(backend or "generic").lower()
    cap = BACKEND_CAPABILITIES.get(backend)
    names, auto = native_terms(context)
    base = {"backend": backend, "supported": bool(cap["supported"]) if cap else True,
            "mode": cap["mode"] if cap else "prompt", "terms": [], "auto_terms": auto,
            "prompt": "", "hotwords": ""}
    if cap is not None and not cap["supported"]:
        base["note"] = cap["note"]
        return base
    if not names:
        return base

    # 按长度预算收词：先拼正文，超了就尾部少放几个，至少保留 1 个。
    kept: list[str] = []
    for name in names:
        candidate = kept + [name]
        joined = "、".join(candidate)
        if backend == "faster_whisper":
            text = "专有名词：" + joined + "。"
        elif backend == "qwen3_asr":
            text = "请准确转写普通话音频，并优先按以下专有名词的规范写法输出：" + joined + "。"
        else:
            text = "专有名词：" + joined + "。"
        if len(text) > max_chars and kept:
            break
        kept = candidate
    joined = "、".join(kept)
    if backend == "faster_whisper":
        prompt = "专有名词：" + joined + "。"
        hotwords = "、".join(kept)
    elif backend == "qwen3_asr":
        prompt = "请准确转写普通话音频，并优先按以下专有名词的规范写法输出：" + joined + "。"
        hotwords = "、".join(kept)
    else:
        prompt = "专有名词：" + joined + "。"
        hotwords = "、".join(kept)
    base.update({"terms": kept, "prompt": prompt, "hotwords": hotwords,
                 "auto_terms": [x for x in auto if x in set(kept)]})
    if cap:
        base["note"] = cap["note"]
    return base