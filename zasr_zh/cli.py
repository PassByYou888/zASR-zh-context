# -*- coding: utf-8 -*-
"""命令行入口：把 ASR 文本 + 热词/参考上下文做纠错与润色。

示例：
  python -m zasr_zh --text "嗯那个，我们下周接入制谱清盐，预算五万元，周三下午三点开会" \
    --hotwords "智谱清言|制谱清盐" "通义听悟" --context "项目：智谱清言接入，通义听悟对比"
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

from .pipeline import process


def _read_text(value: str | None) -> str:
    if not value:
        return ""
    p = Path(value)
    if p.exists() and p.is_file():
        return p.read_text(encoding="utf-8")
    return value


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m zasr_zh", description="zASR 中文上下文纠错与润色（离线）")
    ap.add_argument("--text", "-t", help="待处理 ASR 文本；也可用 --file 或 stdin")
    ap.add_argument("--file", "-f", help="从 UTF-8 文本文件读取 ASR 文本")
    ap.add_argument("--hotwords", "-w", nargs="*", default=[], help="热词列表；支持 '规范名|别名1,别名2'")
    ap.add_argument("--hotword-file", help="每行一个热词的 UTF-8 文件")
    ap.add_argument("--context", "-c", help="参考文本/领域资料，也可是文件路径")
    ap.add_argument("--previous-talk", nargs="*", default=[], help="前几轮对话文本")
    ap.add_argument("--no-context", action="store_true", help="关闭上下文纠错")
    ap.add_argument("--no-auto-context", action="store_true", help="不从参考文本/前几轮对话自动提取专名热词")
    ap.add_argument("--no-polish", action="store_true", help="关闭中文润色")
    ap.add_argument("--no-numbers", action="store_true", help="润色时不规范数字/时间")
    ap.add_argument("--no-fillers", action="store_true", help="润色时不去口语赘词")
    ap.add_argument("--llm-polish", action="store_true", help="在确定性润色后再启用可选 LLM 润色（默认关闭）")
    ap.add_argument("--llm-provider", choices=["pasagent", "openai"], help="LLM 后端：pasagent（默认）或 openai 兼容接口")
    ap.add_argument("--llm-endpoint", help="pasAgent 的 LingoFuse 端点（默认 ipc:llm_service）或 OpenAI 兼容地址（默认 http://127.0.0.1:1234/v1）")
    ap.add_argument("--llm-server-app", help="pasAgent v3 服务应用名（默认 LLM_Service）")
    ap.add_argument("--llm-model", help="OpenAI 兼容接口的模型名（pasAgent 后端无需填写）")
    ap.add_argument("--llm-style", choices=["dictation", "meeting", "note"], help="LLM 润色风格（默认 dictation）")
    ap.add_argument("--pasagent-root", help="LingoFuse-pasAgent-v3 仓库根目录（用于自动定位 src/asr_polish.py）")
    ap.add_argument("--llm-timeout", type=float, help="LLM 润色超时秒数（默认 180）")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    args = ap.parse_args(argv)

    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    elif args.text is not None:
        text = args.text
    elif not sys.stdin.isatty():
        text = sys.stdin.read()
    else:
        ap.error("请通过 --text、--file 或 stdin 提供 ASR 文本")

    hotwords = list(args.hotwords)
    if args.hotword_file:
        hotwords += [x.strip() for x in Path(args.hotword_file).read_text(encoding="utf-8").splitlines() if x.strip()]
    context = {
        "hotwords": hotwords,
        "context_text": _read_text(args.context),
        "previous_turns": args.previous_talk,
        "auto_extract": not args.no_auto_context,
    }
    llm_config = {}
    if args.llm_provider:
        llm_config["provider"] = args.llm_provider
    if args.llm_endpoint:
        llm_config["endpoint"] = args.llm_endpoint
    if args.llm_server_app:
        llm_config["server_app"] = args.llm_server_app
    if args.llm_model:
        llm_config["model"] = args.llm_model
    if args.llm_style:
        llm_config["style"] = args.llm_style
    if args.pasagent_root:
        llm_config["pasagent_root"] = args.pasagent_root
    if args.llm_timeout:
        llm_config["timeout"] = args.llm_timeout
    result = process(
        text, context,
        enable_context=not args.no_context,
        enable_polish=not args.no_polish,
        polish_options={"normalize_numbers": not args.no_numbers, "remove_fillers": not args.no_fillers},
        enable_llm_polish=args.llm_polish,
        llm_config=llm_config or None,
    )
    out = result.to_dict()
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print("原始文本：", out["original"])
        print("纠错后：  ", out["corrected"])
        print("润色后：  ", out["final"])
        if out["context"].get("auto_terms"):
            print("从参考文本自动提取：", "、".join(out["context"]["auto_terms"]))
        if out["context"]["changes"]:
            print("上下文改动：")
            for i, ch in enumerate(out["context"]["changes"], 1):
                print(f"  {i}. {ch['before']} → {ch['after']}  [{ch['kind']} / sim={ch['similarity']} / hits={ch['context_hits']}]")
        if out["polish"]["changes"]:
            print("润色阶段：", "、".join(x["stage"] for x in out["polish"]["changes"]))
        llm = out.get("llm_polish") or {}
        if llm.get("enabled"):
            if llm.get("ok") and llm.get("applied"):
                print(f"LLM 润色：已应用（{llm.get('provider')} / {llm.get('style')} / {llm.get('elapsed_ms')} ms）")
            elif llm.get("ok"):
                print(f"LLM 润色：已启用，模型未改动（{llm.get('provider')} / {llm.get('style')}）")
            else:
                print(f"LLM 润色：未生效，已保留确定性结果（{llm.get('error')}）")
        print(f"耗时：{out['elapsed_ms']} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())