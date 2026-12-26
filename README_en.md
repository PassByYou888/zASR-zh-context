# zASR Chinese Dictation Workbench (zASR-zh-context)

> **Z-series open-source navigation**: this project is part of the Z-series open-source ecosystem. Project entry [zpascal.net/capabilities.html?cat=voice](https://zpascal.net/capabilities.html?cat=voice) · Capability and download overview [zpascal.net](https://zpascal.net/) · Desktop workbench [Z-Studio](https://zpascal.net/zstudio.html) · GitHub [@PassByYou888](https://github.com/PassByYou888) · Feedback [Issues](https://github.com/PassByYou888/zASR-zh-context/issues)

> Chinese version: [README.md](README.md) | English version: [README_en.md](README_en.md)

A Mandarin speech-transcription post-processor for Chinese users: take the raw Chinese text from any zASR backend, use **hotword lists, aliases, reference text and previous turns** to correct homophone and proper-noun errors, then apply **deterministic Chinese polishing**. When more natural written expression is needed, an **optional LLM smart polish** can be switched on explicitly, talking directly to the local LLM service of **LingoFuse-pasAgent-v3**.

It solves two real problems:

- Existing zASR backends, model cards and demos are mostly in English, and Chinese users find it hard to use an English UI and English technical notes directly. This project ships a Chinese UI, Chinese examples and Chinese documentation by default.
- Mandarin homophones, retroflex/flat and front/back nasal confusions, and person/product/place names are easily recognized as common words; the recognized text also often lacks punctuation, is full of spoken fillers and writes amounts and times inconsistently. Acoustic models alone cannot fix this reliably.

This project is an **independent post-processing layer**: it is not tied to any one ASR engine and does not touch the acoustic weights of the recognition model; it can sit directly behind the Chinese output of Qwen3-ASR, FireRedASR2, Whisper, faster-whisper, whisper.cpp, Vosk, sherpa-onnx and others.

## UI preview

Real desktop ASR sample: FLEURS Mandarin item 91. The raw WhisperCPP output misrecognized "费尔南德斯、柯克纳、布宜诺斯艾利斯" as homophone typos; after correction all three are restored.

![Real desktop sample](screenshots/webui_desktop.png)

Meeting speech sample: with aliases, filler removal and number/time normalization enabled, three product names are restored, `五万元 → 50000元` and `三点半 → 3点半`, and sentence-final punctuation is added.

![Meeting speech sample](screenshots/webui_meeting.png)

Full-page mobile screenshot at 500px width:

![Mobile UI](screenshots/webui_mobile.png)

## Core capabilities

**1. Context-aware correction**

- One hotword per line; `canonical|alias1,alias2` is supported, e.g. `智谱清言|制谱清盐`, `飞书妙记|飞书庙记`.
- Pure-Chinese hotwords use fuzzy pinyin matching: tones are ignored and common Mandarin confusions such as `zh/z`, `ch/c`, `sh/s`, `n/l`, `an/ang`, `en/eng`, `in/ing`, `ong/on` are merged.
- By default only **same-length, syllable-by-syllable near-homophone** replacements are made — no insertions, no deletions, no free rewriting of sentences.
- Entity spans that are already in canonical form are protected and will not be wrongly changed by shorter hotwords.
- When multiple candidates overlap, weighted interval dynamic programming picks the highest-scoring non-overlapping set of replacements; every change is audited (original, replaced, type, similarity, context hit count).
- English canonical names get case normalization (e.g. `deepseek → DeepSeek`); aliases can be replaced directly with the canonical name.
- `context_text` (reference text, terminology notes) and `previous_turns` (earlier dialogue) automatically extract proper nouns as low-weight reference hotwords (jieba proper nouns + phrases inside Chinese quotes/book-title marks + enumerations after labels such as "people/products/projects/places/terms involved"); explicitly supplied hotwords always take priority.
- Auto-extraction is constrained by the current topic: only put the background of the current meeting/project/contact in; tested on 137 proper nouns across the whole corpus as a topic-free global glossary, it mis-changed ordinary words like 魅力、三十、上去, so accumulating a global glossary is not recommended.

**2. Deterministic Chinese polishing**

- Spoken-filler removal: "嗯、呃、那个，、就是说，" at sentence start or after a pause; real words such as "额头上" or "那个项目" are not wrongly removed.
- Normalization of numbers, amounts, times and percentages: `五万元 → 50000元`, `下午三点半 → 下午3点半`, `十点十五分 → 10点15分`, `百分之三十 → 30%`; a standalone "一点" or "我有一点不舒服" stays unchanged.
- Punctuation repair: newlines become sentence boundaries, English commas/colons become full-width in Chinese context, duplicate punctuation is removed, sentence-final punctuation is added, and sentences are split at connectives such as "然后/另外/接下来/所以/但是/而且/最后".
- Every polishing stage can be turned off individually and returns a before/after comparison per stage; by default this is not an LLM rewriter and it never fabricates content.

**3. Optional LLM smart polish (connects to LingoFuse-pasAgent-v3)**

- Off by default; only an explicit switch (CLI `--llm-polish`, web toggle, or Python `enable_llm_polish=True`) calls the LLM — without it the behaviour is identical to the offline version.
- The preferred backend is `src/asr_polish.py` of `LingoFuse-pasAgent-v3`: zASR hands the deterministically polished text to the running `llm_service` / `llm_proxy` / `llm_proxy_tool` over LingoFuse and takes only the final body text, ignoring the model's thinking section.
- Any OpenAI-compatible `/v1/chat/completions` endpoint (LM Studio, Ollama, vLLM, etc.) is also supported, for easy model swapping.
- All LLM output passes anti-fabrication guardrails: numbers/amounts/times must be kept, context proper nouns must not be lost, length ratio and similarity must stay sane, refusals/meta-talk/thinking leftovers are dropped; if a guardrail fails or the service is unavailable, the deterministic result is kept automatically and the reason is written in the `llm_polish` field.
- Three prompt styles are supported: `dictation` (faithful tidying, default), `meeting` (meeting minutes) and `note` (condensed notes); for production use, manual review of the final text is still recommended.

**4. Local, offline, privacy first**

- The web service listens only on the loopback address; text, hotwords and context are processed in memory only — no logs and no network upload.
- Service logs record only the request line and status code, never the body, hotwords or context.
- The default mode needs no online API; when LLM polish is explicitly enabled, the text is sent only to the local or self-hosted LLM service you configured.

## Quick start

Requirements: Python 3.10 or later. Install dependencies the first time:

```powershell
python -m pip install -r requirements-zh.txt
```

### Option 1: double-click to start (recommended for IDE users)

On Windows, double-click `start_demo.cmd` in the project root; the script checks Python, starts the local service and opens the browser automatically. Default address:

```text
http://127.0.0.1:8765
```

### Option 2: start the Web Demo from the command line

```powershell
python -X utf8 demo/app.py --port 8765 --open
```

Drop `--open` if you do not want the browser to open automatically. If the port is taken, choose another one, e.g. `--port 8766`.

Once the page is open:

1. Click "真实 ASR 样例" (real ASR sample) or "会议口语样例" (meeting speech sample) in the top-right corner; the page fills in text, hotwords and reference text automatically and processes them immediately.
2. Or paste your own recognized text; in "热词 / 人名 / 产品名 / 项目名" enter one word per line, and use `canonical|common misspelling` to specify aliases.
3. "参考文本 / 前几轮对话" (reference text / previous turns) is optional: write the current project background, contacts, meeting topic and so on to raise the weight of related hotwords.
4. The hotword box may stay empty — just put project background or lists of people/product names into "参考文本 / 前几轮对话" and the program extracts reference terms automatically; you can also type hotwords or `canonical|common misspelling` aliases by hand.
5. Five basic toggles control context correction, automatic reference-term extraction, Chinese polishing, number/time normalization and filler removal; "LLM 智能润色（Pascal Agent v3）" is off by default — tick it and choose a polish style when needed.
6. The right side shows the final text, context correction details, per-stage comparison and the hotwords used this run; auto-extracted terms are marked "· 自动", and "复制结果" copies the final text in one click.

### Option 3: single-shot command line

```powershell
python -X utf8 -m zasr_zh `
  --text "嗯，那个，我们下周要接入制谱清盐和通易听物，预算五万元，周三下午三点半开会" `
  --hotwords "智谱清言|制谱清盐" "通义听悟|通易听物" `
  --context "项目：智谱清言接入与通义听悟对比"
```

Output:

```text
原始文本： 嗯，那个，我们下周要接入制谱清盐和通易听物，预算五万元，周三下午三点半开会
纠错后：   嗯，那个，我们下周要接入智谱清言和通义听悟，预算五万元，周三下午三点半开会
润色后：   我们下周要接入智谱清言和通义听悟，预算50000元，周三下午3点半开会。
上下文改动：
  1. 制谱清盐 → 智谱清言  [alias / sim=1.0 / hits=1]
  2. 通易听物 → 通义听悟  [alias / sim=1.0 / hits=1]
润色阶段： remove_fillers、normalize_numbers、fix_punctuation
```

Other options: `--file` reads a UTF-8 text file, `--hotword-file` takes one hotword per line, `--previous-talk` supplies previous turns, `--no-auto-context` disables automatic proper-noun extraction from reference text / previous turns, `--no-context` disables correction, `--no-polish` disables polishing, `--no-numbers` skips number normalization, `--no-fillers` skips filler removal, `--json` outputs the full structured result (where `context.auto_terms` lists the reference terms auto-extracted in this run).

### Option 4: enable optional LLM polish (connects to Pascal Agent v3)

First start the LLM service of `LingoFuse-pasAgent-v3` (for example the local GGUF model via `llm_service.py`, or `llm_proxy.py` forwarding to LM Studio):

```powershell
python -X utf8 <LingoFuse-pasAgent-v3>\src\llm_service.py `
  --model-path <local model.gguf> --endpoint ipc:llm_service --app-name LLM_Service
```

Then explicitly turn on LLM polish in zASR (without `--llm-polish` it still uses the offline deterministic mode):

```powershell
python -X utf8 -m zasr_zh `
  --text "嗯，那个，我们下周接入制谱清盐和通易听物，预算五万元，周三下午三点半开会" `
  --context "项目：智谱清言接入与通义听悟对比，飞书妙记整理会议。" `
  --llm-polish --llm-provider pasagent `
  --pasagent-root <LingoFuse-pasAgent-v3 root> --llm-style dictation
```

- Web workbench: start with `--pasagent-root <LingoFuse-pasAgent-v3 root>` and tick "LLM 智能润色（Pascal Agent v3）" on the page; `--llm-endpoint`, `--llm-server-app` and `--llm-style` can override the defaults.
- OpenAI-compatible endpoint: `--llm-provider openai --llm-endpoint http://127.0.0.1:1234/v1 --llm-model <model name>`; put the key in the `ZASR_LLM_API_KEY` environment variable, not in shell history.
- Environment variables: `ZASR_LLM_PROVIDER`, `ZASR_LLM_ENDPOINT`, `ZASR_LLM_SERVER_APP`, `ZASR_LLM_MODEL`, `ZASR_LLM_STYLE`, `ZASR_PASAGENT_ROOT`, `ZASR_LLM_TIMEOUT`, `ZASR_LLM_API_KEY`.
- Dedicated notes: `docs/LLM润色与PascalAgentV3对接.md`.

### Option 5: use as a Python library

```python
from zasr_zh import process

res = process(
    "嗯，那个，我们下周接入制谱清盐，预算五万元，周三下午三点半开会",
    {
        "hotwords": ["智谱清言|制谱清盐", "通义听悟"],
        "context_text": "项目：智谱清言接入与通义听悟对比",
        "previous_turns": [],
    },
)
print(res.final)
print(res.context["changes"])
print(res.polish["changes"])
print(res.llm_polish)   # enabled=False by default; pass enable_llm_polish=True and llm_config when needed
```

## Chinese context correction A/B measurements

Data: raw ASR hypotheses from 5 model suites on 100 real read-speech utterances of the FLEURS Mandarin test set; the official reference text was re-aligned by consensus of the 5 hypotheses and re-checked item by item against the official zh CER of 2026-12-22 (the before CER of all 5 suites is within 0.06 percentage points of the official report).

Method: OpenCC traditional-to-simplified + cn2an number normalization + NFKC lowercase, then character edit distance after removing whitespace and punctuation for CER; entity accuracy is word-level recall computed from whether the entity terms in that sentence's glossary appear exactly. Context mode enables correction only, not polishing.

**This is a controlled upper bound where the application already supplies a glossary/hotwords**: each sentence's hotwords are the words in its reference text whose jieba POS is a proper-noun class (`nr/ns/nt/nz/nrt/nrfg`) and whose length is at least 2. It shows "how many homophone errors post-processing can recover when the hotwords are right", not "how well entities are discovered automatically with no hotwords at all".

- `qwen3_asr_1.7b`: CER 6.93% → 6.76% (-0.17 pt); entity accuracy 91.88% → 95.62%; 6 fixed, 0 damaged; 5 sentences, 6 spans changed; about 19 ms/sentence.
- `firered_asr2_aed`: CER 8.80% → 8.48% (-0.32 pt); entity accuracy 84.38% → 90.62%; 10 fixed, 0 damaged; 8 sentences, 10 spans changed; about 4.6 ms/sentence.
- `whispercpp_large_v3_turbo`: CER 8.95% → 8.28% (-0.67 pt); entity accuracy 78.75% → 91.88%; 21 fixed, 0 damaged; 17 sentences, 21 spans changed; about 5.0 ms/sentence.
- `faster_whisper_large_v3_turbo`: CER 8.90% → 8.25% (-0.65 pt); entity accuracy 80.62% → 92.50%; 19 fixed, 0 damaged; 16 sentences, 19 spans changed; about 4.2 ms/sentence.
- `whisper_openai_large_v3_turbo`: CER 8.90% → 8.25% (-0.65 pt); entity accuracy 80.62% → 92.50%; 19 fixed, 0 damaged; 16 sentences, 19 spans changed; about 4.9 ms/sentence.

Conclusion: all 5 suites drop in CER, rise in entity accuracy and have zero entity damage; the change costs about 4–20 ms/sentence, negligible next to ASR inference (seconds to tens of seconds) and it does not change RTF. The English Whisper-family models gain more (entity accuracy +12 to +13 points) because they make more proper-noun errors.

Full data: `evidence/zh_context_eval_20261223.md` and `evidence/zh_context_eval_20261223.json`; reproduce with:

```powershell
python -X utf8 scripts/eval_zh_context.py --out-dir evidence
```

The evaluation manifest is `data/zh_context_eval_manifest.json` (100 reference texts and 5 model hypotheses, no audio; the FLEURS dataset is CC-BY 4.0, cite Google FLEURS when using it).

### No hotwords: automatic extraction from reference text vs a global glossary

- `context_auto`: hotword box left empty, each sentence gets only its reference text and proper nouns are extracted automatically. The CER, entity accuracy, fixed/damaged counts and change counts of all 5 suites are identical to the "manual glossary" run above; the automatic proper nouns cover 99.38% of the reference-text proper nouns, average time 4.6–6.3 ms/sentence.
- `global_glossary` counter-example: use the 137 proper nouns shared across the whole corpus as hotwords at once, with no current-topic reference text. Ordinary words get mis-changed (`魅力→美丽`, `不胜→布什`, `上去→山区`, `三十→三世` etc.), Qwen CER 6.93→7.83 (+0.90 pt) and FireRed 8.80→9.72 (+0.92 pt) get worse. Conclusion: give reference text for the current topic and extract automatically; do not build a topic-free global glossary.

Full data: `evidence/zh_context_auto_eval_20261223.md`; reproduce:

```powershell
python -X utf8 scripts/eval_context_modes.py --out-dir evidence
```

### Long-text and many-hotword stress test

Repeating a meeting sentence to 19,980 characters with 300 hotwords: after optimization correction takes p50 50 ms / p95 75 ms, the whole pipeline about 95 ms, all expected changes are hit with no misses. Before optimization the same scale took about 1,885 ms — a 30–38x speed-up. Data in `evidence/zh_context_stress_20261223.json`; reproduce:

```powershell
python -X utf8 scripts/stress_zh_context.py --out evidence/zh_context_stress_20261223.json
```

## Real Web Demo verification

- Visited `http://127.0.0.1:8765` with the embedded browser, clicked both samples and read the page state; both samples leave the hotword box empty and rely entirely on automatic extraction from the reference text.
- Real ASR sample: auto-extracted `阿根廷、克里斯蒂娜、费尔南德斯、柯克纳、布宜诺斯艾利斯、拉普拉塔、拉普拉塔市`; 3 corrections (`菲尔兰德斯→费尔南德斯`, `克克纳→柯克纳`, `布以诺斯埃里斯→布宜诺斯艾利斯`), polishing adds sentence-final punctuation; the final result matches the reference text.
- Meeting speech sample: auto-extracted `智谱清言、通义听悟、飞书妙记、豆包办公`; 3 corrections (`制谱清盐→智谱清言`, `通易听物→通义听悟`, `飞书庙记→飞书妙记`), polishing removes fillers, normalizes numbers/time and punctuation; final text: `我们下周要接入智谱清言和通义听悟，再对比飞书妙记，豆包办公这条线由项目组负责，预算50000元，周三下午3点半开会。`
- The real API responses are saved in `evidence/demo_webui_run.json`, the service request log in `evidence/demo_server.log` (all 200, no 404), and the screenshots in `screenshots/webui_desktop.png`, `webui_meeting.png`, `webui_mobile.png`.

## Tests

```powershell
python -X utf8 -m unittest discover -s tests -v
```

All 37 tests currently pass, covering: fuzzy-pinyin merging, entity homophones, alias-free correction, alias and canonical-name protection, no insertion/deletion by default, English case, filler-removal boundaries, not removing "额头上", numbers/time, toggles off, newline sentence boundaries, the end-to-end pipeline, automatic reference-term extraction and disabling it, native prompt construction / length limits / unsupported flags / structure-character stripping for each backend; plus the new LLM polish guardrails (numbers/proper nouns/length/similarity/refusal), successful application, fallback on failure, unknown provider, pipeline default-off/on, OpenAI-compatible calls and pasAgent script location tests.

## Directory layout

```text
zASR-zh-context/
  start_demo.cmd                  Windows double-click start script
  requirements-zh.txt             Python dependencies
  zasr_zh/                        core Python package
    pinyin_fuzzy.py               toneless pinyin + Mandarin fuzzy-sound merging
    context.py                    hotword/alias/reference-text auto-extraction and interval DP
    polish.py                     deterministic Chinese polishing
    llm_polish.py                 optional LLM polish, pasAgent/OpenAI adapters and anti-fabrication guardrails
    native.py                     native prompt construction and capability matrix per backend
    pipeline.py                   correction -> deterministic polish -> optional LLM polish pipeline
    cli.py                        command-line entry
  demo/
    app.py                        local offline HTTP service (standard library only)
    index.html / app.css / app.js Chinese web UI
  scripts/eval_zh_context.py      100-item Chinese A/B evaluation (manual glossary upper bound)
  scripts/eval_context_modes.py   auto extraction from reference text vs global-glossary counter-example
  scripts/stress_zh_context.py    long-text + many-hotword stress test
  scripts/make_native_eval_manifest.py  build the native evaluation manifest from the FLEURS Chinese validation set
  scripts/native_asr_runner.py    run native prompt / no-prompt recognition with each backend environment
  scripts/eval_native_prompts.py  native / post-process / combined A/B summary
  data/zh_context_eval_manifest.json  evaluation manifest
  tests/test_zasr_zh.py           core unit tests
  tests/test_llm_polish.py        LLM polish and guardrail tests
  evidence/                       evaluation reports, native A/B, stress test, web API responses, service log
  screenshots/                    real desktop, meeting and mobile screenshots
  docs/                           Chinese user guide, research and design notes, LLM polish and Pascal Agent v3 integration guide
```

## Known limits and next steps

- **Delivered so far**: cross-backend Chinese post-processing correction and basic polishing, automatic proper-noun extraction from reference text (on by default), 100-item FLEURS real Mandarin read-speech A/B, the auto-extraction vs global-glossary counter-example, long-text stress test, native `context` / `hotwords` pass-through at the service layer for Qwen3-ASR / faster-whisper / whisper.cpp, the Chinese Web Demo (desktop/mobile), Chinese documentation and 37 tests; the stage-4 optional LLM polish is integrated with `LingoFuse-pasAgent-v3` and verified against a real local model (off by default, guarded fallback).
- **Context scope**: auto-extraction only covers jieba proper nouns, phrases inside Chinese quotation/book-title marks and labeled enumerations; it does not read long unrelated documents, do vector retrieval or use semantic models. Measurements show a topic-free global glossary mis-changes ordinary words, so supply reference text for the current topic or manual hotwords.
- **Correction scope**: only same-length near-homophone spans are changed; multi-character, missing-character, word-order and whole-sentence rewrites are not handled by default — a conservative strategy chosen for zero damage.
- **Evaluation scope**: the 100 Chinese post-processing items come from FLEURS read speech; stage three took 20 of the 409 real audio items in the FLEURS Chinese validation set that contain at least 2 auto-extracted proper nouns and completed a CPU native-context A/B: faster-whisper `hotwords` CER 16.85→14.73%, entities 80.52→97.40%; `initial_prompt` CER 16.85→14.53%; Qwen3-ASR `context` CER 16.45→15.34%, entities 87.01→97.40%; whisper.cpp `--prompt` roughly flat in net CER/entities (some proper nouns improved but traditional characters and interpuncts crept in); adding post-processing on top gives faster-whisper CER 14.23% and entities 100%. Data in `evidence/native_eval_20261223_{faster_whisper_hotwords,faster_whisper_prompt,qwen3_asr_prompt,whisper_cpp_prompt}.{json,md}`. This round CUDA initialisation on the local machine failed with `integrity checks failed`, so only CPU was used; spontaneous speech, near-field noise and multi-speaker meetings still need coverage.
- **Backend-native context**: verified against real interfaces and integrated for Qwen3-ASR, faster-whisper and whisper.cpp; FireRedASR2-AED and sherpa-onnx SenseVoice do not support native prompt/hotword, and Vosk only has a grammar that restricts the whole sentence's word list — these three keep using post-processing as the fallback. The current native A/B was run through each backend's official Python API / `whisper-cli`; the service-layer worker pass-through change passed `py_compile`, and full service integration tests await GPU recovery.
- **Polish scope**: by default this is explainable rule-based polishing; optional LLM polish can be enabled explicitly (`LingoFuse-pasAgent-v3` or an OpenAI-compatible endpoint). LLM results must pass number, proper-noun, length-ratio and similarity guardrails; small 4B-class models may still change the logical relations between clauses, so for production use a stronger model plus manual review is recommended, and the deterministic mode remains the default.
- **Promoting the Chinese-default experience**: this project is already Chinese-first; the English demos/docs of the earlier 7 zASR open-source repositories have not yet been switched to Chinese-default or bilingual entry points in bulk.

See `docs/研究与设计说明.md` for the research trade-offs, algorithm details, failure cases and staged roadmap; see `docs/中文使用指南.md` for step-by-step operation for users who do not read English.

## License and third-party notices

This project's own code and documentation use the Apache License 2.0, full text in `LICENSE`. Dependency components and the FLEURS data source are listed in `THIRD_PARTY_NOTICES.md`; this repository contains no ASR model weights — download models yourself under the license of the backend you use. Platform support boundaries are in `PLATFORM_COMPATIBILITY.md`.

## Licensing and legal risk self-assessment checklist

> This checklist is an engineering self-assessment. It is not legal advice and does not warrant clean title; read the root `LICENSE`, `THIRD_PARTY_NOTICES.md` and `LICENSES/` before use or distribution.

- **Root license**: Apache-2.0 (see the root `LICENSE`); third-party components retain their own licenses.
- **Source redistribution**: keep the root `LICENSE`, copyright notices, source-file headers and third-party license notices; when modifying third-party files, keep the original notices and state the changes.
- **Binary and model distribution**: ship this repository's license and third-party notices with the package; if Release assets contain third-party libraries or models, attach their full license texts and attribution as required upstream.
- **Commercial / closed-source distribution**: check the attribution, source-code availability, patent and redistribution obligations of the root license and every third-party license.
- **Patents and standards**: where codecs, algorithms, models or industry standards are involved, the repository license grants no patent license; perform your own FTO / patent assessment before commercial distribution.
- **No warranty**: the software is provided "as is", without warranties of merchantability, fitness for a particular purpose or non-infringement; use at your own risk.
- **Conclusion**: if you cannot accept any residual risk above, replace the relevant components, obtain a license, or stop using or distributing the project.

<!-- ZMODELS:START -->
## Available Models (ModelScope PassByYou888)

The local models used by this project are hosted by [PassByYou888](https://www.modelscope.cn/organization/PassByYou888) on ModelScope (20 applicable models). See [MODELS.md](MODELS.md) for each model's role in this project, upstream origin, license and download command. Web archive: [zpascal.net/models.html](https://zpascal.net/models.html).

Applicable models: `qwen3-4b-instruct-2507-gguf`, `campplus-3dspeaker-16k`, `qwen3-8b-gguf`, `frcrn-ans-cirm-16k`, `emotion2vec-plus-large`, `zipformer-audio-tagging`, `moss-tts-nano-100m`, `vibevoice-1.5b`, `moss-ttsd-v0.5`, `dolphin-cn-dialect-base`, `dolphin-small`, `tele-speech-asr1.0-base`, `seaco-paraformer-large`, `belle-whisper-large-v3-turbo-zh-ct2`, `glm-asr-nano-2512`, `dolphin-cn-dialect-small`, `chinese-wav2vec2-base`, `speech-eres2netv2-sv-zh-cn-16k`, `speech-campplus-speaker-diarization-common`, `tele-speech-asr1.0-large-kespeech`
<!-- ZMODELS:END -->
