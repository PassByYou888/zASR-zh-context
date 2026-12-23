# -*- coding: utf-8 -*-
"""zASR 中文听写工作台：本地离线 Web 演示（标准库 HTTP Server）。"""
from __future__ import annotations
import argparse
import json
import mimetypes
import sys
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from zasr_zh import process  # noqa: E402
from zasr_zh.llm_polish import default_llm_config, STYLE_HINTS, _find_pasagent_script  # noqa: E402

DEMO_DIR = ROOT / "demo"
DEMO_LLM_CONFIG = default_llm_config()

EXAMPLES = [
    {
        "id": "real_asr",
        "label": "真实 ASR 样例",
        "description": "FLEURS 普通话测试集第 91 条，WhisperCPP 原始识别；不填热词，仅凭参考文本自动提取专名完成纠错",
        "text": (
            "现任议员阿根廷第一夫人克里斯蒂娜·菲尔兰德斯·德·克克纳\n"
            "昨晚在距离布以诺斯埃里斯50公里30英里的拉普拉塔市宣布了其总统竞选资格"
        ),
        "hotwords": "",
        "context_text": "主题：阿根廷总统选举。涉及人物：克里斯蒂娜·费尔南德斯·德·柯克纳。涉及地名：布宜诺斯艾利斯、拉普拉塔市。",
        "previous_turns": "",
    },
    {
        "id": "meeting",
        "label": "会议口语样例",
        "description": "模拟会议口语：不填热词，参考文本与前一轮对话自动提取智谱清言、通义听悟、飞书妙记、豆包办公并纠错",
        "text": "嗯，那个，我们下周要接入制谱清盐和通易听物，再对比飞书庙记，豆包办公这条线由项目组负责，预算五万元，周三下午三点半开会",
        "hotwords": "",
        "context_text": "项目：智谱清言接入与通义听悟对比，飞书妙记整理会议，豆包办公负责会议纪要。",
        "previous_turns": "上周已确认：先完成智谱清言和通义听悟的接口评估。",
    },
]


class Handler(BaseHTTPRequestHandler):
    server_version = "zASR-zh-context-demo/0.3"

    def log_message(self, fmt, *args):
        # 只记录请求行、状态码，不记录正文、热词或上下文。
        sys.stderr.write("[http] " + (fmt % args) + "\n")
        sys.stderr.flush()

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            cfg = DEMO_LLM_CONFIG
            return self._json({
                "ok": True,
                "service": "zASR-zh-context",
                "mode": "offline+optional-llm",
                "llm_polish": {
                    "enabled_default": False,
                    "provider": cfg.get("provider"),
                    "endpoint": cfg.get("endpoint") or ("ipc:llm_service" if cfg.get("provider") == "pasagent" else "http://127.0.0.1:1234/v1"),
                    "server_app": cfg.get("server_app"),
                    "style": cfg.get("style"),
                    "pasagent_script_found": bool(_find_pasagent_script(cfg)),
                },
            })
        if path == "/api/examples":
            return self._json({"ok": True, "examples": EXAMPLES})
        if path in ("/", "/index.html"):
            path = "/index.html"
        elif path == "/app.css":
            pass
        elif path == "/app.js":
            pass
        else:
            return self._json({"ok": False, "error": "not_found"}, 404)
        file_path = DEMO_DIR / path.lstrip("/")
        if not file_path.exists() or not file_path.is_file():
            return self._json({"ok": False, "error": "not_found"}, 404)
        ctype = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        return self._send(200, file_path.read_bytes(), ctype)

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/api/process":
            return self._json({"ok": False, "error": "not_found"}, 404)
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > 200_000:
                return self._json({"ok": False, "error": "请求体为空或超过 200KB 限制"}, 400)
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            text = str(data.get("text") or "")
            if len(text) > 20000:
                return self._json({"ok": False, "error": "文本超过 20000 字限制"}, 400)
            hotwords = data.get("hotwords") or []
            if isinstance(hotwords, str):
                hotwords = [x.strip() for x in hotwords.splitlines() if x.strip()]
            context_text = str(data.get("context_text") or "")
            prev = data.get("previous_turns") or []
            if isinstance(prev, str):
                prev = [x.strip() for x in prev.splitlines() if x.strip()]
            enable_context = bool(data.get("enable_context", True))
            enable_polish = bool(data.get("enable_polish", True))
            enable_llm_polish = bool(data.get("enable_llm_polish", False))
            auto_extract = bool(data.get("auto_extract", True))
            llm_style = str(data.get("llm_style") or "").strip()
            llm_cfg = dict(DEMO_LLM_CONFIG)
            if llm_style in STYLE_HINTS:
                llm_cfg["style"] = llm_style
            po = data.get("polish_options") or {}
            res = process(
                text,
                {
                    "hotwords": hotwords,
                    "context_text": context_text,
                    "previous_turns": prev,
                    "auto_extract": auto_extract,
                },
                enable_context=enable_context,
                enable_polish=enable_polish,
                enable_llm_polish=enable_llm_polish,
                llm_config=llm_cfg if enable_llm_polish else None,
                polish_options={
                    "normalize_numbers": bool(po.get("normalize_numbers", True)),
                    "remove_fillers": bool(po.get("remove_fillers", True)),
                    "fix_punctuation": bool(po.get("fix_punctuation", True)),
                    "add_clause_breaks": bool(po.get("add_clause_breaks", True)),
                    "terminal_punctuation": bool(po.get("terminal_punctuation", True)),
                },
            )
            return self._json(res.to_dict())
        except Exception as e:
            return self._json({"ok": False, "error": f"处理失败：{type(e).__name__}: {e}"}, 400)


def main():
    ap = argparse.ArgumentParser(description="zASR 中文听写工作台（本地离线 Web Demo）")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true", help="启动后自动打开默认浏览器")
    ap.add_argument("--llm-provider", choices=["pasagent", "openai"], help="可选 LLM 润色后端（默认 pasagent）")
    ap.add_argument("--llm-endpoint", help="pasAgent 端点或 OpenAI 兼容地址")
    ap.add_argument("--llm-server-app", help="pasAgent v3 服务应用名")
    ap.add_argument("--llm-model", help="OpenAI 兼容接口模型名")
    ap.add_argument("--llm-style", choices=sorted(STYLE_HINTS), help="默认 LLM 润色风格")
    ap.add_argument("--pasagent-root", help="LingoFuse-pasAgent-v3 仓库根目录")
    ap.add_argument("--llm-timeout", type=float, help="LLM 润色超时秒数")
    args = ap.parse_args()
    global DEMO_LLM_CONFIG
    if args.llm_provider:
        DEMO_LLM_CONFIG["provider"] = args.llm_provider
    if args.llm_endpoint:
        DEMO_LLM_CONFIG["endpoint"] = args.llm_endpoint
    if args.llm_server_app:
        DEMO_LLM_CONFIG["server_app"] = args.llm_server_app
    if args.llm_model:
        DEMO_LLM_CONFIG["model"] = args.llm_model
    if args.llm_style:
        DEMO_LLM_CONFIG["style"] = args.llm_style
    if args.pasagent_root:
        DEMO_LLM_CONFIG["pasagent_root"] = args.pasagent_root
    if args.llm_timeout:
        DEMO_LLM_CONFIG["timeout"] = args.llm_timeout
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}"
    print(f"zASR 中文听写工作台已启动：{url}")
    if args.open:
        import threading
        import webbrowser
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()