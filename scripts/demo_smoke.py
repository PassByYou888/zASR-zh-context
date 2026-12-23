# -*- coding: utf-8 -*-
"""对本地 Web Demo 做接口冒烟，并把真实返回写入 evidence/demo_webui_run.json。"""
from __future__ import annotations
import argparse
import json
import urllib.request
from pathlib import Path


def _get_json(url: str):
    with urllib.request.urlopen(url, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def _post_json(url: str, payload: dict):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    args = ap.parse_args()
    root = Path(__file__).resolve().parents[1]
    health = _get_json(f"{args.base}/api/health")
    examples = _get_json(f"{args.base}/api/examples")["examples"]
    runs = []
    for e in examples:
        payload = {
            "text": e["text"],
            "hotwords": e["hotwords"],
            "context_text": e["context_text"],
            "previous_turns": e.get("previous_turns") or [],
            "auto_extract": True,
            "enable_context": True,
            "enable_polish": True,
            "polish_options": {
                "normalize_numbers": True,
                "remove_fillers": True,
                "fix_punctuation": True,
                "add_clause_breaks": True,
                "terminal_punctuation": True,
            },
        }
        res = _post_json(f"{args.base}/api/process", payload)
        runs.append({
            "id": e["id"],
            "label": e["label"],
            "description": e["description"],
            "request": {"text": e["text"], "hotwords": e["hotwords"], "context_text": e["context_text"], "auto_extract": True},
            "response": res,
        })
        print(f"{e['id']}: ok={res['ok']} changes={len(res['context']['changes'])} polish_stages={len(res['polish']['changes'])}")
        print(res["final"])
    report = {"date": "2026-12-23", "service": health["service"], "mode": health["mode"], "url": args.base, "runs": runs}
    out = root / "evidence" / "demo_webui_run.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"saved: {out}")


if __name__ == "__main__":
    main()