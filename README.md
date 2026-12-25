# zASR 中文听写工作台（zASR-zh-context）

> **Z 系开源项目导航**：本项目属于 Z 系开源生态。项目入口 [zpascal.net/capabilities.html?cat=voice](https://zpascal.net/capabilities.html?cat=voice) · 能力与下载总览 [zpascal.net](https://zpascal.net/) · 桌面工作台 [Z-Studio](https://zpascal.net/zstudio.html) · 开源主页 [GitHub @PassByYou888](https://github.com/PassByYou888) · 问题反馈 [Issues](https://github.com/PassByYou888/zASR-zh-context/issues)


面向中国用户的普通话语音转写后处理工具：把任意 zASR 后端输出的原始中文识别文本，结合**热词表、别名、参考文本和前几轮对话**纠正同音字与专有名词错误，再做**确定性的中文润色**；需要更自然的书面表达时，可显式开启**可选 LLM 智能润色**，直接对接 **LingoFuse-pasAgent-v3** 的本地 LLM 服务。

它解决两个现实问题：

- 现有 zASR 后端、模型卡与 Demo 多为英文，中国用户拿到英文界面和技术说明很难直接用；本项目默认中文界面、中文示例、中文文档。
- 普通话同音字、平翘舌、前后鼻音、人名/产品名/地名极易被识别成常见字；识别文本又常缺少标点、口语赘词多、金额和时间写法混乱。仅靠声学模型很难稳定解决。

本项目是**独立的后处理层**，不绑定某一个 ASR 引擎，也不改动识别模型的声学权重，可直接接在 Qwen3-ASR、FireRedASR2、Whisper、faster-whisper、whisper.cpp、Vosk、sherpa-onnx 等任意中文识别结果之后。

## 界面预览

桌面端真实 ASR 样例：FLEURS 普通话第 91 条，WhisperCPP 原始结果把“费尔南德斯、柯克纳、布宜诺斯艾利斯”识别成同音错字，纠错后三处全部恢复。

![桌面端真实样例](screenshots/webui_desktop.png)

会议口语样例：开启别名、去赘词与数字时间规范后，三处产品名恢复，`五万元 → 50000元`、`三点半 → 3点半`，并补齐句末标点。

![会议口语样例](screenshots/webui_meeting.png)

手机端 500px 宽度全页截图：

![手机端界面](screenshots/webui_mobile.png)

## 核心能力

**1. 可参照上下文纠错**

- 热词一行一个，支持 `规范名|别名1,别名2`，例如 `智谱清言|制谱清盐`、`飞书妙记|飞书庙记`。
- 纯中文热词走拼音模糊匹配：忽略声调，归并 `zh/z`、`ch/c`、`sh/s`、`n/l`、`an/ang`、`en/eng`、`in/ing`、`ong/on` 等常见普通话模糊音。
- 默认只做**同长度、逐音节近音相等**的替换，不插字、不删字、不自由改写句子。
- 已经是规范写法的实体片段受保护，不会被其他更短的热词误改。
- 多个候选重叠时用加权区间动态规划选出总分最高且互不重叠的一组替换，改动全部留审计记录（原文、替换后、类型、相似度、上下文命中数）。
- 英文规范名做大小写归一（如 `deepseek → DeepSeek`）；别名支持直接替换为规范名。
- `context_text`（参考文本、术语说明）与 `previous_turns`（前几轮对话）默认会自动提取专名作为低权重参考热词（jieba 专名 + 中文引号/书名号内短语 + “涉及人物/产品/项目/地名/术语”等标签后的枚举）；显式填写的热词始终优先。
- 自动提取受当前话题约束：只建议放当前会议/项目/联系人的背景；实测把全语料 137 个专名做成无话题的全局词表，会把“魅力、三十、上去”等普通词误改，因此不建议累积全局大词表。

**2. 确定性中文润色**

- 去口语赘词：句首/停顿后的“嗯、呃、那个，、就是说，”等；不误删“额头上”“那个项目”等实词。
- 数字、金额、时间、百分比规范化：`五万元 → 50000元`、`下午三点半 → 下午3点半`、`十点十五分 → 10点15分`、`百分之三十 → 30%`；单独“一点”和“我有一点不舒服”保持不变。
- 标点修复：换行转句界、英文逗号/冒号在中文语境转全角、去除重复标点、补句末标点、按“然后/另外/接下来/所以/但是/而且/最后”等连接词断句。
- 所有润色阶段可单独关闭，并返回每个阶段的前后对照；默认不是大模型改写器，不编造内容。

**3. 可选 LLM 智能润色（对接 LingoFuse-pasAgent-v3）**

- 默认关闭；只有显式开启（CLI `--llm-polish`、Web 开关或 Python `enable_llm_polish=True`）才调用 LLM，不开启时与离线版本完全一致。
- 首选后端是 `LingoFuse-pasAgent-v3` 的 `src/asr_polish.py`：zASR 把确定性润色后的文本通过 LingoFuse 交给正在运行的 `llm_service` / `llm_proxy` / `llm_proxy_tool`，只取最终正文，忽略模型的思考段。
- 也支持任意 OpenAI 兼容 `/v1/chat/completions` 端点（LM Studio、Ollama、vLLM 等），便于替换模型。
- 所有 LLM 输出都过防编造护栏：数字/金额/时间必须保留、上下文专名不能丢、长度比例与相似度不能异常、拒答/元话语/思维残留直接丢弃；护栏不通过或服务不可用时自动保留确定性结果，并在 `llm_polish` 字段写明原因。
- 支持 `dictation`（忠实整理，默认）、`meeting`（会议记录）、`note`（精简笔记）三种提示风格；正式使用仍建议人工复核最终文本。

**4. 本地离线、隐私优先**

- Web 服务只监听本机回环地址，文本、热词、上下文只在内存中处理，不写日志、不上传网络。
- 服务日志只记录请求行与状态码，不记录正文、热词或上下文。
- 默认模式不依赖任何在线 API；显式开启 LLM 润色时，文本只发送给你配置的本地或自建 LLM 服务。

## 快速开始

环境要求：Python 3.10 及以上。首次安装依赖：

```powershell
python -m pip install -r requirements-zh.txt
```

### 方式一：双击启动（IDE 用户推荐）

Windows 直接双击项目根目录的 `start_demo.cmd`，脚本会检查 Python、启动本地服务并自动打开浏览器。默认地址：

```text
http://127.0.0.1:8765
```

### 方式二：命令行启动 Web Demo

```powershell
python -X utf8 demo/app.py --port 8765 --open
```

不想要自动打开浏览器就去掉 `--open`。端口被占用时换一个端口，例如 `--port 8766`。

打开页面后：

1. 点击右上角“真实 ASR 样例”或“会议口语样例”，页面会自动填入文本、热词和参考文本并立即处理。
2. 也可以粘贴自己的识别文本；在“热词 / 人名 / 产品名 / 项目名”里一行填一个词，可用 `规范名|常见误写` 指定别名。
3. “参考文本 / 前几轮对话”选填，写当前项目背景、联系人、会议主题等，会提高相关热词的权重。
4. 热词框可以留空，只在“参考文本 / 前几轮对话”里写项目背景或人名、产品名清单，程序会自动提取参考词；也可以手动填写热词或 `规范名|常见误写` 别名。
5. 五个基础开关分别控制上下文纠错、自动提取参考词、中文润色、数字/时间规范、去口语赘词；“LLM 智能润色（Pascal Agent v3）”默认关闭，需要时再勾选并选择润色风格。
6. 右侧查看最终文本、上下文纠错明细、阶段对照和本次使用的热词；自动提取的词会标“· 自动”，“复制结果”可一键复制最终文本。

### 方式三：命令行单次处理

```powershell
python -X utf8 -m zasr_zh `
  --text "嗯，那个，我们下周要接入制谱清盐和通易听物，预算五万元，周三下午三点半开会" `
  --hotwords "智谱清言|制谱清盐" "通义听悟|通易听物" `
  --context "项目：智谱清言接入与通义听悟对比"
```

输出：

```text
原始文本： 嗯，那个，我们下周要接入制谱清盐和通易听物，预算五万元，周三下午三点半开会
纠错后：   嗯，那个，我们下周要接入智谱清言和通义听悟，预算五万元，周三下午三点半开会
润色后：   我们下周要接入智谱清言和通义听悟，预算50000元，周三下午3点半开会。
上下文改动：
  1. 制谱清盐 → 智谱清言  [alias / sim=1.0 / hits=1]
  2. 通易听物 → 通义听悟  [alias / sim=1.0 / hits=1]
润色阶段： remove_fillers、normalize_numbers、fix_punctuation
```

其他参数：`--file` 读取 UTF-8 文本文件，`--hotword-file` 每行一个热词，`--previous-talk` 前几轮对话，`--no-auto-context` 关闭从参考文本/前几轮对话自动提取专名，`--no-context` 关闭纠错，`--no-polish` 关闭润色，`--no-numbers` 不规范数字，`--no-fillers` 不去赘词，`--json` 输出完整结构化结果（其中 `context.auto_terms` 是本次自动提取到的参考词）。

### 方式四：启用可选 LLM 润色（对接 Pascal Agent v3）

先启动 `LingoFuse-pasAgent-v3` 的 LLM 服务（例如本地 GGUF 模型 `llm_service.py`，或转发到 LM Studio 的 `llm_proxy.py`）：

```powershell
python -X utf8 <LingoFuse-pasAgent-v3>\src\llm_service.py `
  --model-path <本地模型.gguf> --endpoint ipc:llm_service --app-name LLM_Service
```

再在 zASR 中显式开启 LLM 润色（不传 `--llm-polish` 时仍走离线确定性模式）：

```powershell
python -X utf8 -m zasr_zh `
  --text "嗯，那个，我们下周接入制谱清盐和通易听物，预算五万元，周三下午三点半开会" `
  --context "项目：智谱清言接入与通义听悟对比，飞书妙记整理会议。" `
  --llm-polish --llm-provider pasagent `
  --pasagent-root <LingoFuse-pasAgent-v3 根目录> --llm-style dictation
```

- Web 工作台：启动时加 `--pasagent-root <LingoFuse-pasAgent-v3 根目录>`，在页面勾选“LLM 智能润色（Pascal Agent v3）”即可；也可用 `--llm-endpoint`、`--llm-server-app`、`--llm-style` 覆盖默认值。
- OpenAI 兼容端点：`--llm-provider openai --llm-endpoint http://127.0.0.1:1234/v1 --llm-model <模型名>`；密钥用环境变量 `ZASR_LLM_API_KEY`，不要写进命令行历史。
- 环境变量：`ZASR_LLM_PROVIDER`、`ZASR_LLM_ENDPOINT`、`ZASR_LLM_SERVER_APP`、`ZASR_LLM_MODEL`、`ZASR_LLM_STYLE`、`ZASR_PASAGENT_ROOT`、`ZASR_LLM_TIMEOUT`、`ZASR_LLM_API_KEY`。
- 专用说明见 `docs/LLM润色与PascalAgentV3对接.md`。

### 方式五：作为 Python 库调用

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
print(res.llm_polish)   # 默认 enabled=False；需要时传 enable_llm_polish=True 与 llm_config
```

## 中文上下文纠错 A/B 实测

数据：FLEURS 普通话测试集 100 条真实朗读音频的 5 套模型原始 ASR 假设；官方参考文本已按 5 套假设共识回配，并用 2026-12-22 官方 zh CER 逐项复核（5 套模型 before CER 与官方报告误差不超过 0.06 个百分点）。

口径：OpenCC 繁转简 + cn2an 数字归一 + NFKC 小写，去空白与标点后按字编辑距离算 CER；实体准确率按该句术语表中的实体词是否精确出现计算词级召回。上下文只启用纠错、不启用润色。

**这是“应用已经提供术语表/热词”的受控上界**：每句热词取该句参考文本中 jieba 词性为专名类（`nr/ns/nt/nz/nrt/nrfg`）且长度不少于 2 的词。它说明“热词给得对时，后处理能挽回多少同音错误”，不代表“没有任何热词、靠模型自动发现实体”的效果。

- `qwen3_asr_1.7b`：CER 6.93% → 6.76%（-0.17 个百分点）；实体准确率 91.88% → 95.62%；修复 6 个，误损 0 个；改动 5 句 6 处；约 19 ms/句。
- `firered_asr2_aed`：CER 8.80% → 8.48%（-0.32 个百分点）；实体准确率 84.38% → 90.62%；修复 10 个，误损 0 个；改动 8 句 10 处；约 4.6 ms/句。
- `whispercpp_large_v3_turbo`：CER 8.95% → 8.28%（-0.67 个百分点）；实体准确率 78.75% → 91.88%；修复 21 个，误损 0 个；改动 17 句 21 处；约 5.0 ms/句。
- `faster_whisper_large_v3_turbo`：CER 8.90% → 8.25%（-0.65 个百分点）；实体准确率 80.62% → 92.50%；修复 19 个，误损 0 个；改动 16 句 19 处；约 4.2 ms/句。
- `whisper_openai_large_v3_turbo`：CER 8.90% → 8.25%（-0.65 个百分点）；实体准确率 80.62% → 92.50%；修复 19 个，误损 0 个；改动 16 句 19 处；约 4.9 ms/句。

结论：5 套模型全部 CER 下降、实体准确率上升、实体误损为 0；改动耗时约 4–20 ms/句，相对 ASR 推理（秒级到十几秒）可忽略，不改变 RTF。英文 Whisper 系模型因专名错误更多，后处理收益更大（实体准确率 +12 到 +13 个百分点）。

完整数据见 `evidence/zh_context_eval_20261223.md` 与 `evidence/zh_context_eval_20261223.json`；复现命令：

```powershell
python -X utf8 scripts/eval_zh_context.py --out-dir evidence
```

评测清单在 `data/zh_context_eval_manifest.json`（100 条参考文本与 5 套模型假设，不含音频；FLEURS 数据集遵循 CC-BY 4.0，引用请标注 Google FLEURS）。

### 不填热词：参考文本自动提取 vs 全局大词表

- `context_auto`：热词留空，每句只给参考文本，自动提取专名。5 套模型的 CER、实体准确率、修复/误损、改动数与上面“人工给术语表”完全一致；自动专名对参考文本专名覆盖率 99.38%，平均耗时 4.6–6.3 ms/句。
- `global_glossary` 反例：把全语料共享的 137 个专名一次性当热词，不提供当前话题参考文本。出现普通词误改（`魅力→美丽`、`不胜→布什`、`上去→山区`、`三十→三世` 等），Qwen CER 6.93→7.83（+0.90 个百分点）、FireRed 8.80→9.72（+0.92 个百分点）变差。结论：按当前话题给参考文本自动提取，不要建无话题全局大词表。

完整数据：`evidence/zh_context_auto_eval_20261223.md`；复现：

```powershell
python -X utf8 scripts/eval_context_modes.py --out-dir evidence
```

### 长文本与多热词压测

把会议句重复到 19980 字、配合 300 个热词，优化后纠错 p50 50 ms / p95 75 ms，整条流水线约 95 ms，所有预期改动全部命中，无漏改。优化前同样规模约 1885 ms，约 30–38 倍提升。数据在 `evidence/zh_context_stress_20261223.json`，复现：

```powershell
python -X utf8 scripts/stress_zh_context.py --out evidence/zh_context_stress_20261223.json
```

## Web Demo 真实验证

- 已用内置浏览器实际访问 `http://127.0.0.1:8765`，点击两个示例并读取页面状态；两个示例热词框均为空，完全依赖参考文本自动提取。
- 真实 ASR 样例：自动提取 `阿根廷、克里斯蒂娜、费尔南德斯、柯克纳、布宜诺斯艾利斯、拉普拉塔、拉普拉塔市`；纠错 3 处（`菲尔兰德斯→费尔南德斯`、`克克纳→柯克纳`、`布以诺斯埃里斯→布宜诺斯艾利斯`），润色补句末标点，最终结果与参考文本一致。
- 会议口语样例：自动提取 `智谱清言、通义听悟、飞书妙记、豆包办公`；纠错 3 处（`制谱清盐→智谱清言`、`通易听物→通义听悟`、`飞书庙记→飞书妙记`），润色去赘词、数字时间规范与标点，最终文本：`我们下周要接入智谱清言和通义听悟，再对比飞书妙记，豆包办公这条线由项目组负责，预算50000元，周三下午3点半开会。`
- 真实接口返回保存在 `evidence/demo_webui_run.json`，服务请求日志保存在 `evidence/demo_server.log`（全部 200，无 404），截图在 `screenshots/webui_desktop.png`、`webui_meeting.png`、`webui_mobile.png`。

## 测试

```powershell
python -X utf8 -m unittest discover -s tests -v
```

当前 37 项测试全部通过，覆盖：模糊音归并、实体同音、无别名纠错、别名与规范名保护、默认不插删字、英文大小写、去赘词边界、去“额头上”不误删、数字/时间、开关关闭、换行句界、端到端流水线、参考文本自动提取与关闭自动提取、各后端原生提示构造/长度限制/不支持标记/结构字符剥离；新增 LLM 润色护栏（数字/专名/长度/相似度/拒答）、成功应用、失败回退、未知 provider、流水线默认关闭/开启、OpenAI 兼容调用与 pasAgent 脚本定位测试。

## 目录结构

```text
zASR-zh-context/
  start_demo.cmd                  Windows 双击启动脚本
  requirements-zh.txt             Python 依赖
  zasr_zh/                        核心 Python 包
    pinyin_fuzzy.py               无声调拼音 + 普通话模糊音归并
    context.py                    热词/别名/参考文本自动提取与区间 DP
    polish.py                     确定性中文润色
    llm_polish.py                 可选 LLM 润色、pasAgent/OpenAI 适配与防编造护栏
    native.py                     各后端原生提示词构造与能力矩阵
    pipeline.py                   纠错 → 确定性润色 → 可选 LLM 润色流水线
    cli.py                        命令行入口
  demo/
    app.py                        本地离线 HTTP 服务（仅标准库）
    index.html / app.css / app.js 中文 Web 界面
  scripts/eval_zh_context.py      100 条中文 A/B 评测（人工术语表上界）
  scripts/eval_context_modes.py   参考文本自动提取 vs 全局词表反例
  scripts/stress_zh_context.py    长文本 + 多热词压测
  scripts/make_native_eval_manifest.py  从 FLEURS 中文验证集生成原生评测清单
  scripts/native_asr_runner.py    用各后端环境跑原生提示/无提示识别
  scripts/eval_native_prompts.py  原生/后处理/叠加三组 A/B 汇总
  data/zh_context_eval_manifest.json  评测清单
  tests/test_zasr_zh.py           核心单元测试
  tests/test_llm_polish.py        LLM 润色与护栏测试
  evidence/                       评测报告、原生 A/B、压测、Web 接口返回、服务日志
  screenshots/                    桌面、会议、手机真实截图
  docs/                           中文使用指南、研究与设计说明、LLM 润色与 Pascal Agent v3 对接指南
```

## 已知边界与下一步

- **当前已落地**：跨后端的中文后处理纠错与基础润色、参考文本自动提取专名（默认开启）、100 条 FLEURS 真实普通话朗读句 A/B、自动提取与全局词表反例、长文本压测、Qwen3-ASR / faster-whisper / whisper.cpp 服务层原生 `context` / `hotwords` 透传、中文 Web Demo（桌面/手机）、中文文档与 37 项测试；阶段四可选 LLM 润色已对接 `LingoFuse-pasAgent-v3` 并通过真实本地模型联调（默认关闭、护栏回退）。
- **上下文范围**：自动提取只覆盖 jieba 专名、中文引号/书名号内短语和标签枚举；不打通篇无关长文，不做向量检索或语义模型。实测无话题全局大词表会误改普通词，请按当前话题提供参考文本或手动热词。
- **纠错范围**：只改同长度近音片段，默认不处理多字、少字、语序和整句改写；这是为了零误损采取的保守策略。
- **评测范围**：中文后处理 100 条来自 FLEURS 朗读句；阶段三在 FLEURS 中文验证集 409 条真实音频里取 20 条含至少 2 个自动提取专名的样本完成 CPU 原生上下文 A/B：faster-whisper `hotwords` CER 16.85→14.73%、实体 80.52→97.40%，`initial_prompt` CER 16.85→14.53%，Qwen3-ASR `context` CER 16.45→15.34%、实体 87.01→97.40%，whisper.cpp `--prompt` 净 CER/实体持平（部分专名变好但混入繁体与间隔号）；叠加后处理后 faster-whisper CER 14.23%、实体 100%。数据见 `evidence/native_eval_20261223_{faster_whisper_hotwords,faster_whisper_prompt,qwen3_asr_prompt,whisper_cpp_prompt}.{json,md}`。本轮本机 CUDA 初始化报 `integrity checks failed`，只能用 CPU；自发性口语、近场噪声、多人会议仍待补。
- **后端原生上下文**：已核验真实接口并接入 Qwen3-ASR、faster-whisper、whisper.cpp；FireRedASR2-AED 与 sherpa-onnx SenseVoice 不支持原生 prompt/hotword，Vosk 只有限制整句词表的 grammar，三者继续只用后处理兜底。当前原生 A/B 通过各后端官方 Python API / `whisper-cli` 实测；服务层 worker 透传改动已通过 `py_compile`，完整服务联调待 GPU 恢复后补测。
- **润色范围**：默认是可解释的规则润色；可显式开启可选 LLM 润色（`LingoFuse-pasAgent-v3` 或 OpenAI 兼容端点）。LLM 结果需通过数字、专名、长度比例与相似度护栏；4B 级小模型仍可能改变分句逻辑关系，正式使用建议更高能力模型并人工复核，默认仍保持确定性模式。
- **中文默认体验推广**：本项目已中文优先；前面 7 个 zASR 开源仓库的英文 Demo/文档尚未批量改成中文默认或双语入口。

更详细的研究取舍、算法细节、失败案例与分阶段路线见 `docs/研究与设计说明.md`；面向不懂英文用户的操作步骤见 `docs/中文使用指南.md`。

## English Overview

`zASR-zh-context` is an offline-first, backend-agnostic Chinese ASR post-processor for Mandarin. It corrects homophones and proper nouns using a hotword/alias glossary with fuzzy pinyin matching and context weighting, then applies deterministic Chinese polishing (fillers, numbers/time, punctuation). An optional LLM polish stage can call `LingoFuse-pasAgent-v3` or any OpenAI-compatible endpoint; it is disabled by default and guarded by number, proper-noun, length and similarity checks with deterministic fallback. On 100 FLEURS Mandarin utterances across five ASR systems, CER dropped by 0.17 to 0.67 percentage points and entity accuracy rose by 3.7 to 13.1 points with zero entity damage. The Web UI and user documentation are Chinese-first by design; run `python -X utf8 demo/app.py --port 8765` and open `http://127.0.0.1:8765`.

## 开源协议与第三方声明

本项目自有代码与文档采用 Apache License 2.0，完整文本见 `LICENSE`。依赖组件与 FLEURS 数据来源见 `THIRD_PARTY_NOTICES.md`；本仓库不包含任何 ASR 模型权重，用户需按所接后端的许可自行下载模型。平台支持边界见 `PLATFORM_COMPATIBILITY.md`。

## 授权与法律风险自评清单

> 本清单为工程自评，不构成法律意见，也不构成权利无瑕疵担保；使用或分发前请阅读根 `LICENSE`、`THIRD_PARTY_NOTICES.md` 与 `LICENSES/`。

- **根许可**：Apache-2.0（见根目录 `LICENSE`）；第三方组件保留其原许可。
- **源码再分发**：保留根 `LICENSE`、版权声明、源文件头归属与第三方许可提示；修改第三方文件须保留原声明并注明修改。
- **二进制与模型分发**：随包附带本仓库的许可与第三方声明；若 Release 附件包含第三方库/模型，按上游要求附带其许可全文与归属。
- **商业/闭源分发**：核对根许可与全部第三方许可的署名、源代码提供、专利及再分发义务。
- **专利与标准**：如涉及编解码、算法、模型或行业标准，仓库许可不授予专利许可，商业分发前自行做 FTO/专利评估。
- **无担保**：软件按“现状”提供，不附带适销性、特定用途适用性或不侵权担保，使用风险自担。
- **结论**：如不能接受上述任一残余风险，请先替换相关组件、取得授权或停止使用/分发。

<!-- ZMODELS:START -->
## 可用大模型（ModelScope PassByYou888）

本项目的本地大模型由 [PassByYou888](https://www.modelscope.cn/organization/PassByYou888) 托管在 ModelScope，共 14 个适用模型；每个模型在本项目中的作用、原始发源地（上游）、许可与下载命令见 [MODELS.md](MODELS.md)，网站存档见 [zpascal.net/models.html](https://zpascal.net/models.html)。

适用模型：`qwen3-4b-instruct-2507-gguf`、`campplus-3dspeaker-16k`、`qwen3-8b-gguf`、`frcrn-ans-cirm-16k`、`emotion2vec-plus-large`、`zipformer-audio-tagging`、`moss-tts-nano-100m`、`vibevoice-1.5b`、`moss-ttsd-v0.5`、`dolphin-cn-dialect-base`、`dolphin-small`、`tele-speech-asr1.0-base`、`seaco-paraformer-large`、`belle-whisper-large-v3-turbo-zh-ct2`
<!-- ZMODELS:END -->
