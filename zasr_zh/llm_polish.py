# -*- coding: utf-8 -*-
"""可选 LLM 润色层：把确定性润色后的文本交给本地/自建 LLM 做最后一遍顺句。

设计原则：
- 默认关闭，只有显式开启才调用 LLM；不开启时行为与离线版本完全一致。
- 首选后端是 LingoFuse-pasAgent-v3 的 asr_polish.py（通过 LingoFuse 调 llm_service / llm_proxy）。
- 也支持任意 OpenAI 兼容 /v1/chat/completions 端点（LM Studio、Ollama、vLLM 等）。
- 所有 LLM 输出都要过“防编造护栏”：数字、专有名词、长度比例、相似度、拒答/元话语检查；
  护栏不通过时不采用 LLM 结果，自动保留确定性润色结果，并在结果中写明原因。
"""
from __future__ import annotations

import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional

DEFAULT_STYLE = "dictation"
STYLE_HINTS = {
    "dictation": "忠实听写整理：做最小必要修整，保持原意与语气。",
    "meeting": "会议记录：在忠实原意的前提下整理成清晰的会议书面表达，保留所有事实、数字与人名。",
    "note": "精简笔记：在不丢失关键信息的前提下让句子更紧凑清晰。",
}

SYSTEM_PROMPT = """你是一个严谨的中文语音听写润色器。你的唯一任务是把用户提供的识别文本整理成通顺、准确、忠实原意的中文书面文本。

必须遵守：
1. 只做润色：修正语序和断句、补全标点、删除残留口语赘词，让表达更自然。
2. 禁止添加原文中不存在的事实、人名、地名、机构名、数字、日期、单位、评价或结论；禁止编造和扩写。不得合并、拆分或改变原句之间的逻辑关系和主语归属，不得把另起话题的分句并入前一句。
3. 不改变原文的人称、语气和核心意思，不要把口语强行改成公文、新闻稿或营销文案。
4. 严格保留所有专有名词、英文缩写、数字、金额、时间和单位；保留原文已有的阿拉伯数字、金额、时间和百分比写法，不要改回中文数字；如果提供了参考上下文，按参考上下文统一专名写法。
5. 只输出润色后的正文，不要输出解释、标题、列表符号、引号包裹、思维过程或 Markdown 代码块。
6. 如果原文已经通顺，可以只做最小必要修整或原样输出。
7. 尽量保持原文逗号/句号分隔的分句顺序与边界，只做局部通顺化，不要跨分句搬移信息或合并多个分句。"""

_REFUSAL_PATTERNS = [
    "抱歉",
    "作为ai",
    "作为人工智能",
    "我无法",
    "无法完成",
    "以下是润色",
    "润色后如下",
    "修改后如下",
    "希望以上",
]
_PREFIXES = ("润色后：", "润色后:", "整理后：", "整理后:", "正文：", "正文:", "润色结果：", "润色结果:")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?%?")


def default_llm_config() -> Dict[str, Any]:
    return {
        "provider": os.environ.get("ZASR_LLM_PROVIDER", "pasagent").strip().lower() or "pasagent",
        "endpoint": os.environ.get("ZASR_LLM_ENDPOINT", "").strip(),
        "server_app": os.environ.get("ZASR_LLM_SERVER_APP", "LLM_Service").strip() or "LLM_Service",
        "model": os.environ.get("ZASR_LLM_MODEL", "").strip(),
        "api_key": os.environ.get("ZASR_LLM_API_KEY", "").strip(),
        "pasagent_root": os.environ.get("ZASR_PASAGENT_ROOT", "").strip(),
        "pasagent_script": os.environ.get("ZASR_PASAGENT_POLISH_SCRIPT", "").strip(),
        "style": os.environ.get("ZASR_LLM_STYLE", DEFAULT_STYLE).strip() or DEFAULT_STYLE,
        "timeout": float(os.environ.get("ZASR_LLM_TIMEOUT", "180")),
        "max_tokens": int(os.environ.get("ZASR_LLM_MAX_TOKENS", "512")),
        "temperature": float(os.environ.get("ZASR_LLM_TEMPERATURE", "0.2")),
    }


def _merged_config(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    merged = default_llm_config()
    if config:
        for k, v in config.items():
            if v is not None and v != "":
                merged[k] = v
    merged["provider"] = str(merged.get("provider", "pasagent")).strip().lower()
    if not merged.get("endpoint"):
        merged["endpoint"] = "ipc:llm_service" if merged["provider"] == "pasagent" else "http://127.0.0.1:1234/v1"
    merged["style"] = str(merged.get("style") or DEFAULT_STYLE).strip().lower()
    if merged["style"] not in STYLE_HINTS:
        merged["style"] = DEFAULT_STYLE
    try:
        merged["timeout"] = max(1.0, float(merged.get("timeout", 180)))
    except (TypeError, ValueError):
        merged["timeout"] = 180.0
    return merged


def build_llm_prompt(text: str, context_text: str = "", style: str = DEFAULT_STYLE) -> str:
    style_line = STYLE_HINTS.get(style, STYLE_HINTS[DEFAULT_STYLE])
    parts = ["【润色风格】" + style_line, "", "【待润色文本（已完成确定性纠错与规范化）】", text]
    if context_text and context_text.strip():
        parts += ["", "【参考上下文（只用于统一专名与理解话题，不得从中编造原文没有的事实）】", context_text.strip()[:1500]]
    parts += ["", "请只输出润色后的正文："]
    return "\n".join(parts)


def clean_llm_output(raw: str) -> str:
    s = (raw or "").strip()
    # 去掉部分推理模型可能输出的思考段
    s = re.sub(r"<think>.*?</think>", "", s, flags=re.S | re.I).strip()
    if s.startswith("```"):
        lines = s.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        s = "\n".join(lines).strip()
    for prefix in _PREFIXES:
        if s.startswith(prefix):
            s = s[len(prefix):].strip()
    return s


def _find_pasagent_script(cfg: Dict[str, Any]) -> Optional[Path]:
    candidates = []
    if cfg.get("pasagent_script"):
        candidates.append(Path(str(cfg["pasagent_script"])))
    if cfg.get("pasagent_root"):
        root = Path(str(cfg["pasagent_root"]))
        candidates += [root / "src" / "asr_polish.py", root / "asr_polish.py"]
    # 允许 zASR-zh-context 与 LingoFuse-pasAgent-v3 同级放置，自动发现
    for base in (Path.cwd(), Path(__file__).resolve().parent.parent):
        candidates.append(base.parent / "LingoFuse-pasAgent-v3" / "src" / "asr_polish.py")
        candidates.append(base / "LingoFuse-pasAgent-v3" / "src" / "asr_polish.py")
    seen = set()
    for c in candidates:
        try:
            key = str(c.resolve())
        except OSError:
            key = str(c)
        if key in seen:
            continue
        seen.add(key)
        if c.is_file():
            return c
    return None


def _run_pasagent_llm(text: str, context_text: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
    script = _find_pasagent_script(cfg)
    if not script:
        return {
            "ok": False,
            "text": "",
            "error": "未找到 pasAgent v3 的 src/asr_polish.py；请设置 --pasagent-root 或环境变量 ZASR_PASAGENT_ROOT",
        }
    tmp_in = None
    tmp_out = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as f:
            f.write(text)
            tmp_in = f.name
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as f:
            tmp_out = f.name
        cmd = [
            sys.executable,
            "-X",
            "utf8",
            str(script),
            "--file",
            tmp_in,
            "--style",
            cfg["style"],
            "--endpoint",
            str(cfg["endpoint"]),
            "--server-app",
            str(cfg["server_app"]),
            "--timeout",
            str(int(cfg["timeout"] * 1000)),
            "--result-file",
            tmp_out,
        ]
        if context_text and context_text.strip():
            cmd += ["--context", context_text.strip()[:1500]]
        proc = subprocess.run(
            cmd,
            cwd=str(script.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=cfg["timeout"] + 15,
        )
        payload = {}
        try:
            payload = json.loads(Path(tmp_out).read_text(encoding="utf-8"))
        except Exception:
            payload = {}
        if proc.returncode != 0 or not payload.get("ok"):
            err = payload.get("error") or (proc.stderr or proc.stdout or "").strip()[-400:]
            return {"ok": False, "text": "", "error": f"pasAgent 润色失败：{err}", "raw": payload}
        return {
            "ok": True,
            "text": str(payload.get("text") or ""),
            "error": "",
            "provider": "pasagent",
            "model": "pasagent-v3",
            "elapsed_ms": payload.get("elapsed_ms"),
            "finish_reason": payload.get("finish_reason", ""),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": "", "error": f"pasAgent 润色超时（{cfg['timeout']} 秒）"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "text": "", "error": f"pasAgent 调用异常：{type(exc).__name__}: {exc}"}
    finally:
        for name in (tmp_in, tmp_out):
            if name:
                try:
                    Path(name).unlink(missing_ok=True)
                except OSError:
                    pass


def _run_openai_llm(text: str, context_text: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
    base = str(cfg["endpoint"]).rstrip("/")
    url = base if base.endswith("/chat/completions") else base + "/chat/completions"
    if not cfg.get("model"):
        return {"ok": False, "text": "", "error": "OpenAI 兼容润色需要指定 --llm-model（或 ZASR_LLM_MODEL）"}
    body = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_llm_prompt(text, context_text, cfg["style"])},
        ],
        "temperature": float(cfg.get("temperature", 0.2)),
        "max_tokens": int(cfg.get("max_tokens", 512)),
        "stream": False,
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = "Bearer " + str(cfg["api_key"])
    req = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=cfg["timeout"]) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        choices = data.get("choices") or []
        if not choices:
            return {"ok": False, "text": "", "error": "OpenAI 兼容接口未返回 choices"}
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, list):  # 某些兼容接口返回分段内容
            content = "".join(str(x.get("text", "")) if isinstance(x, dict) else str(x) for x in content)
        return {
            "ok": True,
            "text": str(content or ""),
            "error": "",
            "provider": "openai",
            "model": str(data.get("model") or cfg.get("model") or ""),
            "finish_reason": choices[0].get("finish_reason", ""),
            "usage": data.get("usage") or {},
        }
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        return {"ok": False, "text": "", "error": f"OpenAI 兼容接口 HTTP {exc.code}：{detail}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "text": "", "error": f"OpenAI 兼容接口调用异常：{type(exc).__name__}: {exc}"}


def guard_llm_output(original: str, candidate: str, terms: Optional[list[str]] = None) -> Dict[str, Any]:
    """防编造护栏：不通过时调用方必须丢弃 candidate，保留确定性结果。"""
    orig = (original or "").strip()
    cand = (candidate or "").strip()
    if not cand:
        return {"ok": False, "reason": "empty_output"}
    low = cand.lower()
    for pat in _REFUSAL_PATTERNS:
        if pat in low:
            return {"ok": False, "reason": f"meta_or_refusal:{pat}"}
    if cand.startswith("```") or "<think>" in low:
        return {"ok": False, "reason": "format_or_thinking_residue"}

    orig_nums = _NUM_RE.findall(orig)
    cand_nums = _NUM_RE.findall(cand)
    missing_nums = [n for n in orig_nums if n not in cand_nums]
    if missing_nums:
        return {"ok": False, "reason": "missing_numbers:" + ",".join(missing_nums[:5])}

    missing_terms = []
    for term in terms or []:
        t = str(term).strip()
        if len(t) >= 2 and t in orig and t not in cand:
            missing_terms.append(t)
    if missing_terms:
        return {"ok": False, "reason": "missing_terms:" + ",".join(missing_terms[:5])}

    o_len = len(re.sub(r"\s+", "", orig))
    c_len = len(re.sub(r"\s+", "", cand))
    if o_len >= 8:
        min_len = max(4, int(o_len * 0.55))
        max_len = int(o_len * 1.5) + 8
    else:
        min_len = max(1, o_len - 1)
        max_len = max(18, o_len * 2 + 8)
    if c_len < min_len:
        return {"ok": False, "reason": f"too_short:{c_len}/{o_len}"}
    if c_len > max_len:
        return {"ok": False, "reason": f"too_long:{c_len}/{o_len}"}

    ratio = 1.0
    if o_len:
        ratio = difflib.SequenceMatcher(None, orig, cand).ratio()
        if o_len >= 12 and ratio < 0.60:
            return {"ok": False, "reason": f"low_similarity:{ratio:.2f}"}
    return {"ok": True, "reason": "", "similarity": round(ratio, 3), "orig_chars": o_len, "candidate_chars": c_len}


def polish_with_llm(
    text: str,
    context_text: str = "",
    terms: Optional[list[str]] = None,
    config: Optional[Dict[str, Any]] = None,
    runner: Optional[Callable[[str, str, Dict[str, Any]], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """对 text 做可选的 LLM 润色；失败或护栏拦截时返回 applied=False，text 保持原文。"""
    t0 = time.perf_counter()
    cfg = _merged_config(config)
    original = (text or "").strip()
    base: Dict[str, Any] = {
        "ok": False,
        "applied": False,
        "changed": False,
        "provider": cfg["provider"],
        "style": cfg["style"],
        "original": original,
        "text": original,
        "error": "",
        "guard": {},
    }
    if not original:
        base["error"] = "empty_text"
        return base
    try:
        if runner is not None:
            raw_res = runner(original, context_text, cfg)
        elif cfg["provider"] == "pasagent":
            raw_res = _run_pasagent_llm(original, context_text, cfg)
        elif cfg["provider"] in ("openai", "http"):
            raw_res = _run_openai_llm(original, context_text, cfg)
        else:
            raw_res = {"ok": False, "text": "", "error": f"不支持的 LLM 润色后端：{cfg['provider']}"}
    except Exception as exc:  # noqa: BLE001
        raw_res = {"ok": False, "text": "", "error": f"LLM 润色异常：{type(exc).__name__}: {exc}"}

    if not raw_res or not raw_res.get("ok"):
        base["error"] = str((raw_res or {}).get("error") or "llm_call_failed")
        base["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        return base

    candidate = clean_llm_output(str(raw_res.get("text") or ""))
    guard = guard_llm_output(original, candidate, terms)
    base["guard"] = guard
    base["model"] = raw_res.get("model", "")
    base["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    if not guard.get("ok"):
        base["error"] = "护栏未通过：" + str(guard.get("reason"))
        return base
    base.update({
        "ok": True,
        "applied": candidate != original,
        "changed": candidate != original,
        "text": candidate,
    })
    return base