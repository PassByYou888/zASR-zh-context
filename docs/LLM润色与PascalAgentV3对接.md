# 可选 LLM 润色：与 LingoFuse-pasAgent-v3 对接说明

本文说明 `zASR-zh-context` 第四阶段“可选 LLM 润色”的实现方式、与 `LingoFuse-pasAgent-v3` 的连接方法、护栏规则和真实实测结果。

## 1. 两个项目怎么结合

- `zASR-zh-context` 是独立的中文听写后处理项目，负责“上下文纠错 → 确定性中文润色 → 防编造护栏”。不装 LLM、不启动 pasAgent 时，它仍然完整可用，所有处理都在本机离线完成。
- `LingoFuse-pasAgent-v3` 是 Pascal 智能体与 LLM 服务底座，提供 `llm_service.py`（本地 GGUF 推理）、`llm_proxy.py` / `llm_proxy_tool.py`（转发到 LM Studio 等 OpenAI 兼容后端）以及 Pascal / Python 客户端。
- 为了把两者接起来，`LingoFuse-pasAgent-v3` 新增了 `src/asr_polish.py`：它是“中文听写润色”专用客户端，通过 LingoFuse 调用正在运行的 pasAgent v3 LLM 服务，构造严格的润色系统提示词，忽略模型思考段，只返回最终正文。
- `zASR-zh-context` 新增 `zasr_zh/llm_polish.py`：把确定性润色后的文本交给 `src/asr_polish.py`（子进程方式，使用 `--result-file` 避免原生日志混入 JSON），再对返回文本做护栏校验；不通过就自动回退到确定性结果。
- 两个仓库各自独立发布、独立版本管理，通过“LingoFuse 端点 + 命令行 JSON 契约”连接，不做代码拷贝，也不强绑定目录。

链路示意：

```text
ASR 原始文本
  → zASR 上下文纠错（热词/别名/参考文本）
  → zASR 确定性中文润色（去赘词/数字时间/标点）
  → [可选] zasr_zh/llm_polish.py
        → LingoFuse-pasAgent-v3/src/asr_polish.py
              → LingoFuse RPC: ipc:llm_service / LLM_Service
                    → llm_service（本地 GGUF）或 llm_proxy（LM Studio 等）
  → 防编造护栏（数字/专名/长度比例/相似度/拒答检查）
  → 通过：采用 LLM 文本；不通过或失败：保留确定性文本
```

## 2. 先启动 Pascal Agent v3 的 LLM 服务

任选一种已在 `LingoFuse-pasAgent-v3` 中可用的服务端，默认共用端点 `ipc:llm_service`、应用名 `LLM_Service`，同一时刻只运行一个：

- 本地 GGUF 完全离线：`python -X utf8 src/llm_service.py --model-path <模型.gguf> --endpoint ipc:llm_service --app-name LLM_Service`
- 转发 LM Studio 等 OpenAI 兼容后端：`python -X utf8 src/llm_proxy.py --backend-url http://127.0.0.1:1234/v1`
- 需要服务端代管 Pascal 工具：使用 `src/llm_proxy_tool.py`

如果指定了自定义端点或应用名，zASR 侧也要同步填写 `--llm-endpoint` / `--llm-server-app`。

## 3. 在 zASR 中开启 LLM 润色

### 3.1 命令行

```powershell
python -X utf8 -m zasr_zh `
  --text "嗯，那个，我们下周要接入制谱清盐和通易听物，再对比飞书庙记，豆包办公这条线由项目组负责，预算五万元，周三下午三点半开会" `
  --context "项目：智谱清言接入与通义听悟对比，飞书妙记整理会议，豆包办公负责会议纪要。" `
  --llm-polish --llm-provider pasagent `
  --pasagent-root <LingoFuse-pasAgent-v3 根目录> `
  --llm-style dictation --llm-timeout 180
```

- 不加 `--llm-polish` 时完全走原离线模式，不触发任何 LLM 调用。
- `--llm-style dictation` 为忠实听写整理（默认）；`meeting` 为会议记录风格；`note` 为精简笔记风格。
- `--llm-provider openai` 可改用任意 OpenAI 兼容 `/v1/chat/completions` 端点，配合 `--llm-endpoint http://127.0.0.1:1234/v1 --llm-model <模型名>`；API Key 用环境变量 `ZASR_LLM_API_KEY`。

### 3.2 Web 工作台

启动时传入 pasAgent 根目录：

```powershell
python -X utf8 demo/app.py --port 8765 --pasagent-root <LingoFuse-pasAgent-v3 根目录> --llm-style dictation
```

打开 `http://127.0.0.1:8765`，勾选“LLM 智能润色（Pascal Agent v3）”后点击“开始纠错与润色”。结果区“LLM 润色”统计会显示“关闭 / 已润色 / 未改动 / 已回退”；失败时左侧会提示原因，最终文本仍保留确定性结果。默认不勾选。

### 3.3 Python 调用

```python
from zasr_zh import process
res = process(
    "嗯，那个，预算五万元，周三下午三点半开会",
    {"context_text": "会议背景：预算讨论"},
    enable_llm_polish=True,
    llm_config={
        "provider": "pasagent",
        "endpoint": "ipc:llm_service",
        "server_app": "LLM_Service",
        "style": "dictation",
        "pasagent_root": r"<LingoFuse-pasAgent-v3 根目录>",
        "timeout": 180,
    },
)
print(res.final)
print(res.llm_polish)
```

## 4. 返回结构与护栏

`ProcessResult.llm_polish` 字段：

- `enabled`：本次是否开启 LLM 润色。
- `ok / applied / changed`：调用是否成功、是否实际改写、前后是否不同。
- `provider / style / model / elapsed_ms`：后端、风格、模型标识与耗时。
- `original / text`：LLM 处理前（确定性润色结果）与处理后的文本；失败时 `text` 等于 `original`。
- `error`：失败或护栏拦截原因；成功为空字符串。
- `guard`：护栏结果，包含 `ok`、`reason`、`similarity`、`orig_chars`、`candidate_chars`。

护栏规则（任一不通过即丢弃 LLM 结果）：

- 空输出、代码块/思考标签残留、拒答/元话语（“抱歉”“作为 AI”“我无法”“以下是润色”等）。
- 原文中出现的阿拉伯数字、百分比、金额、时间 token 必须在结果中全部保留；不允许把 `50000元` 改回“五万元”。
- 上下文自动提取词与显式热词规范名若出现在原文，必须仍出现在结果中。
- 结果长度相对原文不能过短或过长：原文不少于 8 字时限定约 0.55～1.5 倍加 8 字余量；短文本限制在 18 字与 2 倍加 8 字余量内。
- 原文不少于 12 字时，用 `difflib.SequenceMatcher` 算字符相似度，低于 0.60 判为过度改写。

## 5. 真实联调证据

- 服务端：`LingoFuse-pasAgent-v3/src/llm_service.py`，LingoFuse 端点 `ipc:llm_service`，应用名 `LLM_Service`，本地 Qwen3-4B-Instruct-2507 Q8_0 GGUF，CPU 32 线程。
- 客户端：`zASR-zh-context` CLI / Web / Python 三种入口均已实跑通。
- 样例：会议口语样例先修复“制谱清盐→智谱清言、通易听物→通义听悟、飞书庙记→飞书妙记”三处，确定性润色得到“预算50000元、周三下午3点半”；LLM 再整理为“我们下周将接入智谱清言和通义听悟，并与飞书妙记、豆包办公进行对比。该条线由项目组负责，预算为50000元，周三下午3点半开会。”，护栏通过（similarity=0.860，数字与 4 个专名全部保留），约 12 秒（CPU 4B）。
- 证据文件：`evidence/llm_polish_pasagent_20261223.json` 与 `evidence/llm_polish_pasagent_20261223.md`；单元测试见 `tests/test_llm_polish.py`。

## 6. 已知边界与排错

- **小模型语义漂移**：4B 级模型可能把“豆包办公这条线由项目组负责”并入前一句的对比对象。护栏保证数字、专名、长度与相似度，但不做深度语义等价判断；正式使用建议换更高能力模型、使用 `dictation` 保守风格，并保留人工复核。
- **CPU 速度**：4B Q8 在 CPU 上单次约 12 秒，9B/20B 会更慢；建议使用 GPU 版 `llama-cpp-python` 或 `llm_proxy` 转发到已加速的 LM Studio。
- **连接失败**：确认 `LingoFuse64.dll` 在 PATH、enabled 端点已启动、应用名一致；`pasagent_script_found=false` 时检查 `--pasagent-root` 是否指向含 `src/asr_polish.py` 的仓库根目录。
- **stdout 混入日志**：LingoFuse 原生运行时可能向 stdout 打印连接日志；`asr_polish.py --result-file <路径>` 会把纯 JSON 写到文件，zASR 集成已使用该方式。手动命令行调试时建议也用 `--result-file`。
- **服务不可用**：zASR 不会让请求整体失败，`llm_polish.ok=false` 并给出 `error`，最终文本保持确定性结果。

## 7. 相关仓库

- zASR-zh-context：https://github.com/PassByYou888/zASR-zh-context ，Gitee：https://gitee.com/passbyyou888/zASR-zh-context
- LingoFuse-pasAgent-v3：https://github.com/PassByYou888/LingoFuse-pasAgent-v3 （新增加 `src/asr_polish.py` 听写润色客户端，说明见仓库根目录 `ASR_Polish_Guide.md`）