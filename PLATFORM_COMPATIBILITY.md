# Platform Compatibility

zASR-zh-context is a pure Python post-processing layer. It does not include model weights, compiled binaries, or GPU kernels.

## Tested environment

- Windows x64 with Python 3.10 and newer syntax compatibility; the reference test run used Python 3.14.
- CPU-only execution: context correction, deterministic polishing, evaluation scripts, and the local Web demo all run without CUDA.
- Web demo uses only the Python standard library for the HTTP server and serves static HTML, CSS, and JavaScript files locally.

## Dependencies

- Core Chinese processing: `pypinyin`, `jieba`, `cn2an`, `opencc-python-reimplemented` (see `requirements-zh.txt`).
- Optional native backend evaluation: each ASR backend keeps its own Python environment and model weights. The evaluation runner invokes those environments externally and does not bundle them.
- Optional native backend audio evaluation uses `scipy` when reading 16 kHz float32 WAV files in the external faster-whisper environment.

## Not yet verified

- Linux and macOS were not executed in this release; the Python code uses portable standard-library paths, but this is not a runtime guarantee.
- Delphi is not applicable; this is a Python package and local web tool, not a Pascal client library.
- GPU execution was not available during the native-context A/B run because CUDA initialization failed in that session; CPU results are reported as CPU results only.
- Spontaneous conversational speech, noisy near-field audio, multi-speaker meetings, and code-switched Chinese-English datasets are not yet covered.

## Interfaces

- Python package: `import zasr_zh` and call `process(text, context, enable_context=True, enable_polish=True)`.
- Command line: `python -X utf8 -m zasr_zh --text "..." --hotwords "..."`.
- Local Web demo: `python -X utf8 demo/app.py --port 8765`.
- Backend native prompt helper: `zasr_zh.native.build_native_prompt(context, backend)`.