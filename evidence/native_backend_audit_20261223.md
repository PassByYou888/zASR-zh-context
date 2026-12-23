# zASR 原生上下文接口审计（2026-12-23）

核验方式：对每个后端实际安装的 Python 包或可执行文件读取函数签名、`--help` 或源码；以下均为真实探测结果，不是按项目文档推测。

## 后端能力核验

- **Qwen3-ASR**：`qwen_asr.Qwen3ASRModel.transcribe(audio, context='', language=None, return_time_stamps=False)`；`context` 进入 system message。支持 `context` 字符串；worker 把写死的 `context=""` 改为接收服务层 `context`。
- **faster-whisper 1.2.1**：`WhisperModel.transcribe(..., initial_prompt=None, ..., hotwords=None)`；支持 `initial_prompt` 与 `hotwords`；worker 接收 `context` / `hotwords` 并透传。
- **whisper.cpp 1.9.x**：`whisper-cli --help` 有 `--prompt PROMPT`（初始提示，最多约 n_text_ctx/2 token）与 `--carry-initial-prompt`；worker 在命令中追加 `--prompt`。
- **FireRedASR2-AED**：上游 `fireredasr2/models/fireredasr_aed.py` 的 `transcribe(self, padded_input, input_lengths, ...)` 无 prompt / context 入参；只走后处理兜底。
- **sherpa-onnx SenseVoice 1.12.40**：`OfflineRecognizer.from_sense_voice(...)` 仅构造 `greedy_search`，签名无 hotwords；未暴露热词或上下文偏置；只走后处理兜底。
- **Vosk small cn**：`vosk.KaldiRecognizer.SetGrammar(grammar)`，无热词偏置 API；grammar 会限制整句词表；只走后处理兜底，不用 grammar 强制热词。

## 服务协议与代码改动

- 统一可选字段：请求 JSON 增加 `context`（字符串，≤2000 字）与 `hotwords`（字符串或字符串列表，≤500 字）。不传时行为与原版本完全一致。
- `zASR-Qwen3-ASR/src/zasr/workers/qwen3_asr.py`：`model.transcribe(..., context=str(q.get("context") or "").strip()[:2000])`。
- `zASR-Qwen3-ASR/src/zasr/engine.py`：从请求读取 `context` / `prompt` 并传入 worker；返回 `requested_context`、`requested_context_chars`。
- `zASR-Whisper/src/zasr/workers/whisper.py`：`model.transcribe(..., initial_prompt=context or None, hotwords=hotwords or None)`。
- `zASR-Whisper/src/zasr/engine.py`：读取 `context` 与 `hotwords`（列表自动用顿号拼接）并传入 worker。
- `zASR-WhisperCPP/src/zasr/workers/whisper_cpp.py`：有提示词时在 `whisper-cli` 命令追加 `["--prompt", prompt]`，`prompt = context or hotwords`。
- `zASR-WhisperCPP/src/zasr/engine.py`：读取 `context` 与 `hotwords` 并传入 worker。
- 所有上述 Python 文件已通过 `python -m py_compile`。

## 提示词构造与安全边界

`zasr_zh/native.py` 提供 `BACKEND_CAPABILITIES` 与 `build_native_prompt(context, backend, max_chars=240)`：

- 只把规范热词与从参考文本或前几轮对话自动提取的专名拼成短词表，不把整篇原始参考文本放入 system prompt 或 initial prompt；
- 自动剥离换行、制表符、`<>{}`、反引号、竖线、冒号、分号、引号等可能破坏提示词结构的字符；拒绝长度不在 2–20 的碎片；
- 按 `max_chars` 预算裁剪，避免 Whisper 的 224 token 上下文被词表占满；
- 不支持的三个后端明确返回 `supported=False` 与原因，不做假接入。

## 真实音频 A/B 结果（FLEURS 中文验证集 20 条，CPU）

- faster-whisper `hotwords`：CER 16.85→14.73%，实体 80.52→97.40%；仅后处理 15.84% / 89.61%；原生+后处理 14.23% / 100.0%。
- faster-whisper `initial_prompt`：CER 16.85→14.53%，实体 97.40%；原生+后处理 14.33% / 100.0%。
- Qwen3-ASR `context`：CER 16.45→15.34%，实体 87.01→97.40%；仅后处理 16.25% / 89.61%；原生+后处理 15.34% / 97.40%。
- whisper.cpp `--prompt`：CER 与实体净变化 0（个别专名变好，但混入繁体字与间隔号抵消）；仅后处理与原生+后处理均 16.04% / 88.31%。
- 详见 `evidence/native_eval_20261223_*.md` 与对应 JSON。Qwen3-ASR 的 Python API 语言名必须传 `Chinese`，传 `zh` 会触发 `Unsupported language: Zh`；服务层 worker 已用映射表转换，不受影响。

## 局限

- 本轮实测时 CUDA 初始化报 `CUDA error: integrity checks failed`，原生 A/B 因此改用 CPU；样本与结果见 `evidence/native_eval_20261223_*.md`，不代表 GPU 全量性能。
- 原生提示只影响声学与语言解码阶段的用词倾向，仍不能修正多字、少字、语序；确定性后处理继续作为兜底，并做“仅后处理 / 仅原生 / 原生+后处理”对比。