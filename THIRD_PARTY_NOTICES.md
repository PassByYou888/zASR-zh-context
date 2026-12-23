# Third-Party Notices

zASR-zh-context original code, documentation, and evaluation scripts are released under the Apache License 2.0 (see `LICENSE`). The project uses or references the following third-party components and data. Third-party components remain under their own licenses.

## Python dependencies

### pypinyin

- Copyright: pypinyin authors
- License: MIT
- Upstream: https://github.com/mozillazg/python-pinyin
- Usage: tone-free pinyin and Mandarin fuzzy-phonetic normalization.

### jieba

- Copyright: jieba authors
- License: MIT
- Upstream: https://github.com/fxsjy/jieba
- Usage: Chinese word segmentation and proper-noun candidate extraction from reference text.

### cn2an

- Copyright: cn2an authors
- License: MIT
- Upstream: https://github.com/AterCen/cn2an
- Usage: Chinese number normalization in deterministic polishing.

### opencc-python-reimplemented

- Copyright: OpenCC and opencc-python-reimplemented authors
- License: Apache-2.0
- Upstream: https://github.com/yichen0831/opencc-python
- Usage: Traditional-to-Simplified Chinese normalization in evaluation metrics.

## Evaluation data

### FLEURS (`google/fleurs`, `cmn_hans_cn`)

- Source: https://huggingface.co/datasets/google/fleurs
- License: CC-BY-4.0
- Usage: 100 Mandarin utterance ASR hypotheses and reference texts in `data/zh_context_eval_manifest.json`, plus optional native-context audio evaluation scripts.
- Notes: Audio files are not redistributed in this repository. Users who download FLEURS audio must follow the upstream CC-BY-4.0 terms and attribution requirements.

## Referenced ASR systems

This project is an independent post-processing layer and does not redistribute model weights. The following systems are supported or referenced through public APIs and command-line interfaces:

- Qwen3-ASR: https://github.com/QwenLM/Qwen3-ASR (Apache-2.0 model weights; refer to upstream terms)
- faster-whisper: https://github.com/SYSTRAN/faster-whisper (MIT)
- whisper.cpp: https://github.com/ggml-org/whisper.cpp (MIT)
- FireRedASR2: https://github.com/FireRedTeam/FireRedASR2 (refer to upstream license)
- sherpa-onnx: https://github.com/k2-fsa/sherpa-onnx (Apache-2.0)
- Vosk: https://github.com/alphacep/vosk-api (Apache-2.0)