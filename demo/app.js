const $ = (id) => document.getElementById(id);

const STAGE_NAMES = {
  remove_fillers: "去口语赘词",
  normalize_numbers: "数字/时间规范",
  fix_punctuation: "标点整理",
  add_clause_breaks: "按连接词断句",
  terminal_punctuation: "句末标点",
};

const KIND_NAMES = {
  phonetic: "同音/近音纠错",
  alias: "别名规范",
  case: "大小写规范",
};

let EXAMPLES = [];

function escapeText(value) {
  return String(value ?? "");
}

function setStatus(text, cls) {
  const pill = $("status-pill");
  pill.textContent = text;
  pill.className = "status-pill" + (cls ? " " + cls : "");
}

function showError(msg) {
  const el = $("error-msg");
  if (!msg) {
    el.hidden = true;
    el.textContent = "";
  } else {
    el.hidden = false;
    el.textContent = msg;
  }
}

function parseHotwordLabels(raw) {
  return raw.split(/\r?\n/).map((line) => line.trim()).filter(Boolean).map((line) => {
    const idx = line.indexOf("|");
    return idx >= 0 ? line.slice(0, idx).trim() : line;
  }).filter(Boolean);
}

function renderChanges(result) {
  const list = $("change-list");
  list.innerHTML = "";
  const changes = result.context?.changes || [];
  $("change-count").textContent = `${changes.length} 处改动`;
  if (!changes.length) {
    const p = document.createElement("p");
    p.className = "empty-line";
    p.textContent = result.enable_context
      ? "没有发现需要纠正的热词；已是规范名的片段保持不变。"
      : "上下文纠错已关闭。";
    list.appendChild(p);
    return;
  }
  changes.forEach((ch) => {
    const item = document.createElement("div");
    item.className = "change-item";

    const before = document.createElement("span");
    before.className = "before";
    before.textContent = ch.before;

    const arrow = document.createElement("span");
    arrow.textContent = "→";

    const after = document.createElement("span");
    after.className = "to";
    after.textContent = ch.after;

    const tag = document.createElement("span");
    tag.className = "tag";
    const kind = KIND_NAMES[ch.kind] || ch.kind;
    const hits = ch.context_hits ? ` · 参考命中 ${ch.context_hits}` : "";
    tag.textContent = `${kind}${hits}`;

    item.append(before, arrow, after, tag);
    list.appendChild(item);
  });
}

function renderResult(result) {
  const finalEl = $("final-text");
  finalEl.textContent = result.final || "（空结果）";

  $("stage-original").textContent = result.original || "—";
  $("stage-corrected").textContent = result.corrected || "—";

  const contextChanges = result.context?.changes?.length || 0;
  const polishStages = result.polish?.changes?.length || 0;
  $("stat-context").textContent = String(contextChanges);
  $("stat-polish").textContent = String(polishStages);
  $("stat-time").textContent = result.elapsed_ms < 1000
    ? `${Math.round(result.elapsed_ms)} ms`
    : `${(result.elapsed_ms / 1000).toFixed(2)} s`;

  const llm = result.llm_polish || {};
  const llmStat = $("stat-llm");
  if (!llm.enabled) {
    llmStat.textContent = "关闭";
  } else if (llm.ok && llm.applied) {
    llmStat.textContent = "已润色";
  } else if (llm.ok) {
    llmStat.textContent = "未改动";
  } else {
    llmStat.textContent = "已回退";
  }
  if (llm.enabled && !llm.ok) {
    showError(`LLM 润色未生效，已保留确定性结果：${llm.error || "未知原因"}`);
  }

  renderChanges(result);

  const rawHotwords = $("hotwords").value;
  const explicitLabels = parseHotwordLabels(rawHotwords);
  const autoTerms = result.context?.auto_terms || [];
  const used = $("used-hotwords");
  used.innerHTML = "";
  if (result.enable_context && (explicitLabels.length || autoTerms.length)) {
    explicitLabels.forEach((label) => {
      const chip = document.createElement("span");
      chip.className = "hotword-chip";
      chip.textContent = label;
      used.appendChild(chip);
    });
    autoTerms.forEach((label) => {
      const chip = document.createElement("span");
      chip.className = "hotword-chip auto";
      chip.textContent = label + " · 自动";
      used.appendChild(chip);
    });
  } else {
    const span = document.createElement("span");
    span.className = "empty-line";
    span.textContent = result.enable_context ? "未填写热词，也未从参考文本提取到专名" : "上下文纠错已关闭";
    used.appendChild(span);
  }

  const polishNames = (result.polish?.changes || []).map((x) => STAGE_NAMES[x.stage] || x.stage);
  let status = contextChanges + polishStages > 0
    ? `处理完成 · 共 ${contextChanges + polishStages} 步改动`
    : "处理完成 · 无需改动";
  if (llm.enabled && llm.ok && llm.applied) {
    status += " · LLM 已润色";
  } else if (llm.enabled && !llm.ok) {
    status += " · LLM 已回退";
  }
  setStatus(status, "done");
}

async function runProcess() {
  const text = $("asr-text").value.trim();
  if (!text) {
    showError("请先粘贴或输入一段识别文本。");
    setStatus("等待输入", "");
    return;
  }
  showError("");
  const btn = $("run-btn");
  btn.disabled = true;
  $("run-label").textContent = $("enable-llm-polish").checked ? "正在处理（含 LLM 润色）…" : "正在处理…";
  setStatus("处理中", "busy");

  const payload = {
    text,
    hotwords: $("hotwords").value,
    context_text: $("context").value,
    enable_context: $("enable-context").checked,
    auto_extract: $("auto-extract").checked,
    enable_polish: $("enable-polish").checked,
    enable_llm_polish: $("enable-llm-polish").checked,
    llm_style: $("llm-style").value,
    polish_options: {
      normalize_numbers: $("normalize-numbers").checked,
      remove_fillers: $("remove-fillers").checked,
      fix_punctuation: true,
      add_clause_breaks: true,
      terminal_punctuation: true,
    },
  };

  try {
    const resp = await fetch("/api/process", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) {
      throw new Error(data.error || `请求失败（HTTP ${resp.status}）`);
    }
    renderResult(data);
  } catch (err) {
    showError(err.message || "处理失败，请稍后再试。");
    setStatus("处理失败", "");
  } finally {
    btn.disabled = false;
    $("run-label").textContent = "开始纠错与润色";
  }
}

function applyExample(example) {
  if (!example) return;
  $("asr-text").value = example.text || "";
  $("hotwords").value = example.hotwords || "";
  $("context").value = example.context_text || "";
  $("example-note").textContent = example.description || "";
}

async function init() {
  try {
    const resp = await fetch("/api/examples");
    const data = await resp.json();
    EXAMPLES = data.examples || [];
  } catch (e) {
    EXAMPLES = [];
  }
  if (EXAMPLES.length) {
    applyExample(EXAMPLES[0]);
    await runProcess();
  }

  $("example-real").addEventListener("click", () => {
    const ex = EXAMPLES.find((x) => x.id === "real_asr") || EXAMPLES[0];
    applyExample(ex);
    runProcess();
  });
  $("example-meeting").addEventListener("click", () => {
    const ex = EXAMPLES.find((x) => x.id === "meeting") || EXAMPLES[1];
    applyExample(ex);
    runProcess();
  });
  $("run-btn").addEventListener("click", runProcess);
  $("copy-btn").addEventListener("click", async () => {
    const text = $("final-text").textContent || "";
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      $("copy-btn").textContent = "已复制";
      setTimeout(() => { $("copy-btn").textContent = "复制结果"; }, 1600);
    } catch (e) {
      const range = document.createRange();
      range.selectNodeContents($("final-text"));
      const sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      $("copy-btn").textContent = "已选中，可 Ctrl+C";
      setTimeout(() => { $("copy-btn").textContent = "复制结果"; }, 2200);
    }
  });
}

document.addEventListener("DOMContentLoaded", init);