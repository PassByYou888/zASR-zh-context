# -*- coding: utf-8 -*-
r"""原生上下文 A/B 的 ASR 运行器（用各后端自己的 Python 环境执行，只依赖标准库 + 后端包）。

用法示例：
  venv-gpu-base\python.exe scripts\native_asr_runner.py --backend faster_whisper \
      --manifest data/fleurs/cmn_hans_cn/native_eval_subset.json --mode native_hotwords --out evidence/native_fw_hot.json
支持 backend: faster_whisper / qwen3_asr / whisper_cpp
支持 mode: baseline / native_hotwords / native_prompt
"""
from __future__ import annotations
import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


def _load_wav_16k(path: str):
    """用 scipy 读取 FLEURS 的 float32/PCM16 WAV 成 float32 numpy 数组，绕开 PyAV 版本兼容问题。"""
    import numpy as np
    from scipy.io import wavfile
    sr, data = wavfile.read(path)
    if sr != 16000:
        raise ValueError(f"expected 16k wav: {path} got {sr}")
    if data.ndim > 1:
        data = data[:, 0]
    if data.dtype.kind == "i":
        return data.astype("float32") / 32768.0
    return data.astype("float32")


def run_faster_whisper(args, items):
    from faster_whisper import WhisperModel
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type,
                         cpu_threads=args.threads, num_workers=1)
    out = {}
    for idx, it in enumerate(items, 1):
        t0 = time.perf_counter()
        kwargs = dict(language="zh", task="transcribe", beam_size=5, vad_filter=False,
                      condition_on_previous_text=False)
        if args.mode == "native_hotwords":
            kwargs["hotwords"] = it["hotwords"]
        elif args.mode == "native_prompt":
            kwargs["initial_prompt"] = it["prompt"]
        audio = _load_wav_16k(it["audio_path"])
        segments, info = model.transcribe(audio, **kwargs)
        text = "".join(seg.text for seg in segments).strip()
        out[it["uid"]] = {"text": text, "elapsed_s": round(time.perf_counter() - t0, 3)}
        if idx % 10 == 0 or idx == len(items):
            print(f"[faster_whisper {args.mode}] {idx}/{len(items)} {out[it['uid']]['elapsed_s']}s", flush=True)
    return out


def run_qwen3_asr(args, items):
    import torch
    from qwen_asr import Qwen3ASRModel
    dtype = torch.bfloat16 if args.device.startswith("cuda") else torch.float32
    model = Qwen3ASRModel.from_pretrained(
        args.model, dtype=dtype, device_map="cuda:0" if args.device.startswith("cuda") else "cpu",
        low_cpu_mem_usage=True, max_inference_batch_size=1, max_new_tokens=512,
    )
    out = {}
    for idx, it in enumerate(items, 1):
        t0 = time.perf_counter()
        ctx = it.get("qwen_prompt") or it["prompt"] if args.mode != "baseline" else ""
        results = model.transcribe(audio=it["audio_path"], language="Chinese", context=ctx, return_time_stamps=False)
        text = str(getattr(results[0], "text", "") or "").strip() if results else ""
        out[it["uid"]] = {"text": text, "elapsed_s": round(time.perf_counter() - t0, 3)}
        if idx % 10 == 0 or idx == len(items):
            print(f"[qwen3_asr {args.mode}] {idx}/{len(items)} {out[it['uid']]['elapsed_s']}s", flush=True)
    return out


def run_whisper_cpp(args, items):
    out = {}
    for idx, it in enumerate(items, 1):
        t0 = time.perf_counter()
        tmp_dir = tempfile.mkdtemp(prefix="native_wcpp_")
        out_prefix = os.path.join(tmp_dir, "result")
        cmd = [args.exe, "-m", args.model, "-f", it["audio_path"], "-l", "zh",
               "-t", str(args.threads), "-bs", "5", "-bo", "5", "-ojf", "-of", out_prefix, "-np", "-nt"]
        if args.mode != "baseline":
            cmd.extend(["--prompt", it["prompt"]])
        cp = subprocess.run(cmd, cwd=os.path.dirname(args.exe), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
        text = ""
        json_path = out_prefix + ".json"
        if cp.returncode == 0 and os.path.isfile(json_path):
            data = json.loads(Path(json_path).read_text(encoding="utf-8"))
            text = "".join(str(x.get("text") or "") for x in (data.get("transcription") or [])).strip()
        else:
            print(f"[whisper_cpp] error rc={cp.returncode} {cp.stderr.decode('utf-8','replace')[-300:]}", flush=True)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        out[it["uid"]] = {"text": text, "elapsed_s": round(time.perf_counter() - t0, 3)}
        if idx % 10 == 0 or idx == len(items):
            print(f"[whisper_cpp {args.mode}] {idx}/{len(items)} {out[it['uid']]['elapsed_s']}s", flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", required=True, choices=["faster_whisper", "qwen3_asr", "whisper_cpp"])
    ap.add_argument("--manifest", default="data/fleurs/cmn_hans_cn/native_eval_subset.json")
    ap.add_argument("--mode", default="baseline", choices=["baseline", "native_hotwords", "native_prompt"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--compute-type", default="float16")
    ap.add_argument("--exe", default="")
    ap.add_argument("--threads", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    items = manifest["items"]
    if args.limit and args.limit > 0:
        items = items[:args.limit]
    if args.backend == "faster_whisper":
        result = run_faster_whisper(args, items)
    elif args.backend == "qwen3_asr":
        result = run_qwen3_asr(args, items)
    else:
        result = run_whisper_cpp(args, items)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps({"backend": args.backend, "mode": args.mode, "device": args.device,
                                          "n": len(items), "rows": result}, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()