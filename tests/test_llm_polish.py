# -*- coding: utf-8 -*-
"""可选 LLM 润色层测试：护栏、回退、provider 与流水线集成。"""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from zasr_zh import process
from zasr_zh.llm_polish import (
    clean_llm_output,
    guard_llm_output,
    polish_with_llm,
    _find_pasagent_script,
    _run_openai_llm,
)


class GuardTests(unittest.TestCase):
    def test_accepts_faithful_polish(self):
        original = "我们下周要接入智谱清言和通义听悟，预算50000元，周三下午3点半开会。"
        candidate = "我们下周将接入智谱清言和通义听悟，预算为50000元，周三下午3点半召开会议。"
        g = guard_llm_output(original, candidate, ["智谱清言", "通义听悟"])
        self.assertTrue(g["ok"], g)

    def test_rejects_missing_number(self):
        g = guard_llm_output("预算50000元，周三下午3点半开会。", "预算五万元，周三下午三点半开会。")
        self.assertFalse(g["ok"])
        self.assertIn("missing_numbers", g["reason"])

    def test_rejects_missing_term(self):
        g = guard_llm_output("我们要接入智谱清言。", "我们要接入一个智能助手。", ["智谱清言"])
        self.assertFalse(g["ok"])
        self.assertIn("missing_terms", g["reason"])

    def test_rejects_refusal_or_meta(self):
        g = guard_llm_output("测试文本。", "抱歉，我无法润色这段文字。")
        self.assertFalse(g["ok"])
        self.assertIn("meta_or_refusal", g["reason"])

    def test_rejects_too_long_hallucination(self):
        g = guard_llm_output("明天三点开会。", "明天三点开会在会议室举行，届时请所有项目成员携带笔记本参加并提前准备汇报材料。")
        self.assertFalse(g["ok"])
        self.assertIn("too_long", g["reason"])

    def test_rejects_low_similarity(self):
        g = guard_llm_output("我们下周要接入智谱清言和通义听悟并对比飞书妙记。", "团队计划评估多种智能办公工具以提升整体协作效率。")
        self.assertFalse(g["ok"])
        self.assertTrue(g["reason"].startswith("low_similarity") or g["reason"].startswith("too_short"))

    def test_clean_output_strips_think_and_prefix(self):
        self.assertEqual(clean_llm_output("<think>x</think>润色后： 你好，世界。"), "你好，世界。")
        self.assertEqual(clean_llm_output("```text\n你好。\n```"), "你好。")


class PolishWithLLMTests(unittest.TestCase):
    def test_runner_success_applies(self):
        def runner(text, context, cfg):
            return {"ok": True, "text": "我们下周将接入智谱清言，预算为50000元。", "model": "fake", "provider": "fake"}

        res = polish_with_llm("我们下周要接入智谱清言，预算50000元。", runner=runner, terms=["智谱清言"])
        self.assertTrue(res["ok"])
        self.assertTrue(res["applied"])
        self.assertEqual(res["text"], "我们下周将接入智谱清言，预算为50000元。")

    def test_runner_failure_falls_back(self):
        def runner(text, context, cfg):
            return {"ok": False, "text": "", "error": "service down"}

        res = polish_with_llm("原文。", runner=runner)
        self.assertFalse(res["ok"])
        self.assertFalse(res["applied"])
        self.assertEqual(res["text"], "原文。")
        self.assertIn("service down", res["error"])

    def test_guard_failure_falls_back(self):
        def runner(text, context, cfg):
            return {"ok": True, "text": "完全无关的一句话。"}

        res = polish_with_llm("我们下周要接入智谱清言，预算50000元。", terms=["智谱清言"], runner=runner)
        self.assertFalse(res["ok"])
        self.assertFalse(res["applied"])
        self.assertEqual(res["text"], "我们下周要接入智谱清言，预算50000元。")
        self.assertIn("护栏未通过", res["error"])

    def test_unknown_provider(self):
        res = polish_with_llm("原文。", config={"provider": "unknown"})
        self.assertFalse(res["ok"])
        self.assertIn("不支持", res["error"])

    def test_pipeline_default_disabled_and_enabled_with_runner(self):
        base = process("嗯，那个，预算五万元，周三下午三点半开会")
        self.assertFalse(base.enable_llm_polish)
        self.assertFalse(base.llm_polish["enabled"])
        self.assertEqual(base.final, "预算50000元，周三下午3点半开会。")

        def runner(text, context, cfg):
            self.assertEqual(text, "预算50000元，周三下午3点半开会。")
            self.assertIn("会议背景", context)
            return {"ok": True, "text": "预算为50000元，周三下午3点半召开会议。", "model": "fake"}

        res = process(
            "嗯，那个，预算五万元，周三下午三点半开会",
            {"context_text": "会议背景：预算讨论"},
            enable_llm_polish=True,
            llm_config={"provider": "pasagent", "style": "meeting"},
            llm_runner=runner,
        )
        self.assertTrue(res.llm_polish["enabled"])
        self.assertTrue(res.llm_polish["ok"])
        self.assertTrue(res.llm_polish["applied"])
        self.assertEqual(res.final, "预算为50000元，周三下午3点半召开会议。")

    def test_pipeline_llm_failure_keeps_deterministic(self):
        def runner(text, context, cfg):
            raise RuntimeError("boom")

        res = process("预算五万元", enable_llm_polish=True, llm_runner=runner)
        self.assertFalse(res.llm_polish["ok"])
        self.assertIn("boom", res.llm_polish["error"])
        self.assertEqual(res.final, "预算50000元。")


class ProviderHelperTests(unittest.TestCase):
    def test_find_pasagent_script_from_root(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            script = root / "src" / "asr_polish.py"
            script.parent.mkdir()
            script.write_text("# test\n", encoding="utf-8")
            found = _find_pasagent_script({"pasagent_root": str(root)})
            self.assertEqual(found.resolve(), script.resolve())

    def test_openai_compatible_call(self):
        seen = {}

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                seen["path"] = self.path
                seen["auth"] = self.headers.get("Authorization")
                seen["body"] = json.loads(self.rfile.read(n).decode("utf-8"))
                out = json.dumps({
                    "model": "mock-model",
                    "choices": [{"message": {"content": "预算为50000元。"}, "finish_reason": "stop"}],
                }, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        srv = HTTPServer(("127.0.0.1", 0), H)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            port = srv.server_address[1]
            cfg = {
                "provider": "openai",
                "endpoint": f"http://127.0.0.1:{port}/v1",
                "model": "mock-model",
                "api_key": "k",
                "style": "dictation",
                "timeout": 10,
                "temperature": 0.2,
                "max_tokens": 64,
            }
            res = _run_openai_llm("预算50000元。", "", cfg)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["text"], "预算为50000元。")
            self.assertEqual(seen["path"], "/v1/chat/completions")
            self.assertEqual(seen["auth"], "Bearer k")
            self.assertEqual(seen["body"]["model"], "mock-model")
            self.assertEqual(seen["body"]["messages"][0]["role"], "system")
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()