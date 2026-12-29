"use strict";

window.addEventListener("beforeunload", (event) => {
  if (window.__TAURI__) return;
  event.preventDefault();
  event.returnValue = "关闭界面?系统可能中断。";
});

const $ = (id) => document.getElementById(id);
const brandLogo = $("brand-logo");
const logoBytes = Uint8Array.from(atob(brandLogo.dataset.logo), (char) => char.charCodeAt(0));
createImageBitmap(new Blob([logoBytes], {type: "image/png"})).then((image) => {
  brandLogo.getContext("2d").drawImage(image, 0, 0);
  image.close();
});

const roles = {
  main: "主Agent",
  literature: "文献Agent",
  worker: "研究 Worker",
  verifier: "独立核验Agent",
  paper: "论文Agent",
};
const efforts = {
  "": "模型默认", none: "不启用 (none)", minimal: "最少 (minimal)",
  low: "低 (low)", medium: "中 (medium)", high: "高 (high)", xhigh: "极高 (xhigh)", max: "最高 (max)",
};
const kinds = {text: "文本", image: "图像", audio: "音频", embedding: "向量", other: "其他"};
const defaultBase = "https://api.openai.com/v1";
const statuses = {
  queued: "已排队", running: "进行中", waiting: "等待中", done: "已完成",
  completed: "目标已核验", inconclusive: "尚未解决", stopped: "已停止",
  stopping: "正在停止", failed: "运行失败", error: "出错", idle: "待启动",
  pausing: "正在保存后暂停", paused: "已暂停",
};
const scopes = {partial: "阶段结果", proof: "证明", counterexample: "反例"};
const labels = {
  summary: "摘要", findings: "发现", dead_ends: "未奏效的路线",
  open_questions: "待解问题", verdicts: "验证记录", next_steps: "后续方向",
  sources: "来源", papers: "论文", citations: "引用", references: "参考文献", title: "标题",
  authors: "作者", year: "年份", doi: "DOI", url: "链接", read_status: "阅读范围",
  coverage: "阅读范围", evidence: "原文定位", relevance: "相关性", limitations: "限制",
  locator: "原文位置", locators: "原文位置", notes: "笔记", claim: "论断", query: "检索词",
  synthesis: "文献综述", search_summary: "检索摘要", access: "阅读范围", access_detail: "查阅说明",
  identifier: "文献标识", id: "编号", source: "原文来源", format: "格式", passage_count: "提取片段数",
  finding: "阅读发现", applicability: "适用性", arxiv_id: "arXiv", round: "轮次", curation_error: "整理错误",
  route_board: "路线与工作量记录", last_work: "最近工作量", last_fact: "最近核验事实",
  review_due: "待审计", last_verdict: "最近判定", unresolved_rounds: "未形成新事实的轮数",
  advice: "主 Agent 建议", next_step: "下一步", size: "工作量", kind: "类别", route: "核验形式", reason: "选择依据",
  metrics: "送审规模", proof_chars: "证明字数", source_count: "核验来源数", dependency_count: "依赖数",
  replay_count: "重放材料数", submission_id: "提交编号",
};
const active = (status) => ["queued", "running", "stopping", "pausing"].includes(status);
const literatureCoverage = {
  public_full_text_passages: "已阅读正文片段",
  web_source_cited_partial: "已查阅网页",
  public_text_extracted_no_passage_cited: "已提取正文，暂无可定位结论",
  web_only_unconfirmed: "仍待核查",
};
let models = [];
let suggested = {};
let modelKey = "";
let modelBase = "";
let searchModels = [];
let searchKey = "";
let searchBase = "";
let templates;
let runId = null;
let runStatus = "idle";
let cursor = 0;
let events = [];
let eventTotal = 0;
let recentHistory;
let historyLoadFailed = false;
let managingHistory = false;
let deletingHistory = false;
let historyGeneration = 0;
const selectedHistory = new Set();
let timer;
let navigation = 0;
let seen = Object.create(null);
let startPending = false;
let stopPending = false;
let pausePending = false;
let resumePending = false;
let resumable = false;
let pauseSupported = false;
let fastPauseSupported = false;
let retrySupported = false;
let retryActions = {};
const retryPending = new Set();
let actorPauseControls = {};
const actorPausePending = new Set();
let guidanceAvailable = false;
let guidancePending = false;
const guidanceTypes = {
  clue: ["补充线索", "Worker 自行判断是否采用，使用前须重新验证。"],
  information: ["补充信息", "作为用户给定的数学前提，可直接引用。"],
  suggestion: ["研究建议", "Worker 优先评估，遇到障碍时可说明理由。"],
  direction: ["调整方向", "Worker 下一轮按指示调整路线，若与原任务冲突则说明。"],
};

function node(tag, className, text) {
  const result = document.createElement(tag);
  if (className) result.className = className;
  if (text !== undefined) result.textContent = text;
  return result;
}

function agentDisplayText(text) {
  return text.replace(/子\s*Agent/g, "Agent")
    .replaceAll("主 Agent", "主Agent")
    .replaceAll("文献 Agent", "文献Agent")
    .replaceAll("论文 Agent", "论文Agent")
    .replaceAll("独立验证器", "独立核验Agent")
    .replaceAll("验证器", "核验Agent")
    .replaceAll("论文代理", "论文Agent")
    .replaceAll("角色", "Agent");
}

function notify(message = "", isError = false) {
  const element = $("notification");
  element.hidden = !message;
  element.textContent = agentDisplayText(message);
  element.classList.toggle("error", isError);
}

async function request(path, payload) {
  if (payload && !payload.grants && (path === "/api/runs" || /\/(resume|retry)$/.test(path))) {
    payload = {...payload, online_search: $("online-search").checked,
      search_query: $("search-query").value, download_sources: $("download-sources").checked};
  }
  const options = payload === undefined ? {} : {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload),
  };
  const {status, data} = await transport(path, payload, options);
  if (status === 403 && data.scope && data.destination && !payload?.grants?.[data.scope]) {
    if (!window.confirm(data.error + "\n\n" + data.destination)) throw new Error("已取消外发。");
    return request(path, {...payload, grants: {...payload.grants, [data.scope]: data.destination}});
  }
  if (status >= 400) throw new Error(data.error || "本地服务请求失败 (" + status + ")");
  return data;
}

function option(value, label) {
  const el = node("option", null, label);
  el.value = value;
  return el;
}

function modelPicker(id, label, onChange) {
  const box = node("div", "model-picker");
  const input = node("input");
  input.id = id;
  input.type = "text";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-label", label);
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-expanded", "false");
  const menu = node("div", "model-menu");
  menu.id = id + "-options";
  menu.setAttribute("role", "listbox");
  menu.setAttribute("aria-label", label);
  menu.hidden = true;
  input.setAttribute("aria-controls", menu.id);
  const toggle = node("button", "model-toggle");
  toggle.type = "button";
  toggle.tabIndex = -1;
  toggle.setAttribute("aria-label", "展开或收起" + label);
  toggle.setAttribute("aria-controls", menu.id);
  box.append(input, toggle, menu);
  let items = [];
  let matches = [];
  let selected = "";
  let placeholder = "";
  let activeIndex = -1;

  function setActive(index, scroll = false) {
    if (activeIndex >= 0) menu.children[activeIndex]?.classList.remove("active-option");
    activeIndex = index;
    const option = index >= 0 && menu.children[index];
    if (!option) {
      input.removeAttribute("aria-activedescendant");
      return;
    }
    option.classList.add("active-option");
    input.setAttribute("aria-activedescendant", option.id);
    if (scroll) {
      const top = option.offsetTop;
      const bottom = top + option.offsetHeight;
      if (top < menu.scrollTop) menu.scrollTop = top;
      else if (bottom > menu.scrollTop + menu.clientHeight) menu.scrollTop = bottom - menu.clientHeight;
    }
  }

  function renderOptions() {
    const query = input.value.trim().toLocaleLowerCase();
    matches = items.filter((item) => !query || (item.value && item.label.toLocaleLowerCase().includes(query)));
    const options = matches.map((item, index) => {
      const option = node("div", "model-option", item.label);
      option.id = menu.id + "-" + index;
      option.dataset.index = index;
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", String(item.value === selected));
      return option;
    });
    const empty = node("div", "model-empty", "没有匹配的模型");
    empty.setAttribute("role", "status");
    menu.replaceChildren(...(options.length ? options : [empty]));
    menu.scrollTop = 0;
    activeIndex = -1;
    const current = matches.findIndex((item) => item.value === selected);
    setActive(matches.length ? Math.max(0, current) : -1);
  }

  function open() {
    if (!menu.hidden || input.disabled) return;
    input.placeholder = items.find((item) => item.value === selected)?.label || placeholder;
    input.value = "";
    menu.hidden = false;
    input.setAttribute("aria-expanded", "true");
    renderOptions();
  }

  function close() {
    menu.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    input.placeholder = placeholder;
    input.value = items.find((item) => item.value === selected)?.label || "";
    input.title = input.value;
  }

  function choose(index) {
    selected = matches[index].value;
    close();
    onChange();
  }

  input.addEventListener("focus", open);
  input.addEventListener("click", open);
  input.addEventListener("blur", close);
  input.addEventListener("input", () => {
    if (menu.hidden) {
      menu.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }
    renderOptions();
  });
  input.addEventListener("keydown", (event) => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (menu.hidden) {
        open();
        setActive(activeIndex, true);
      } else if (matches.length) {
        const direction = event.key === "ArrowDown" ? 1 : -1;
        setActive((activeIndex + direction + matches.length) % matches.length, true);
      }
    } else if (!menu.hidden && event.key === "Enter") {
      event.preventDefault();
      if (activeIndex >= 0) choose(activeIndex);
    } else if (!menu.hidden && event.key === "Escape") {
      event.preventDefault();
      close();
    }
  });
  toggle.addEventListener("mousedown", (event) => event.preventDefault());
  toggle.addEventListener("click", () => {
    if (menu.hidden) {
      open();
      input.focus();
    } else close();
  });
  menu.addEventListener("mousedown", (event) => {
    if (event.target.closest(".model-option")) event.preventDefault();
  });
  menu.addEventListener("click", (event) => {
    const option = event.target.closest(".model-option");
    if (option) choose(Number(option.dataset.index));
  });

  return {
    box, input,
    get value() { return selected; },
    setOptions(choices, {value = "", hint, disabled}) {
      items = choices;
      selected = value;
      placeholder = hint;
      input.disabled = toggle.disabled = disabled;
      close();
    },
  };
}

const modelPickers = {};
for (const [role, label] of Object.entries(roles)) {
  const row = node("div", "role-row");
  const title = node("label", null, label);
  title.htmlFor = "model-" + role;
  const model = modelPicker(title.htmlFor, label + "模型", () => syncCapability(role));
  modelPickers[role] = model;
  const capability = node("span", "capability");
  capability.id = "capability-" + role;
  capability.setAttribute("aria-live", "polite");
  const effort = node("select");
  effort.id = "effort-" + role;
  effort.setAttribute("aria-label", label + "推理强度");
  effort.title = "推理强度由所选模型支持的程度决定，留空时使用模型默认值";
  effort.append(...Object.entries(efforts).map(([value, label]) => option(value, label)));
  row.append(title, model.box, capability, effort);
  $("role-table").append(row);
}

const searchPicker = modelPicker("search-model", "检索模型", () => syncCapability("literature"));
const inheritedSearch = {value: "", label: "沿用上方文献Agent的模型"};
searchPicker.setOptions([], {hint: inheritedSearch.label, disabled: true});
$("search-model-picker").replaceWith(searchPicker.box);

const modelOf = (id) => models.find((item) => item.id === id);

function describeRole(role, entry) {
  if (!entry) return ["未选择模型", "missing"];
  const caps = entry.capabilities || {};
  if (entry.kind !== "text") return [kinds[entry.kind] || "其他接口", "bad"];
  if (caps.responses === false) return ["不支持 Responses", "bad"];
  if (role === "literature") {
    if (caps.web === true) return ["网页检索 ✓", "good"];
    if (caps.web === false) return ["无网页检索 · 仅读正文", "warn"];
    return ["网页检索 ?", "warn"];
  }
  if (caps.responses === true) return ["Responses ✓", "good"];
  return ["Responses ?", "warn"];
}

function syncCapability(role) {
  const entry = modelOf(modelPickers[role].value);
  const searchEntry = role === "literature" && searchModels.find((item) => item.id === searchPicker.value);
  const [text, level] = searchEntry
    ? [searchEntry.capabilities?.web === true ? "独立检索 ✓" : "独立检索 ?", searchEntry.capabilities?.web === true ? "good" : "warn"]
    : describeRole(role, entry);
  const element = $("capability-" + role);
  element.textContent = text;
  element.dataset.level = level;
  element.title = searchEntry ? "联网检索和网页读取走独立线路。正文整理仍使用本行模型。"
    : entry?.notes?.length ? entry.notes.join("\n") : text;
  const effort = $("effort-" + role);
  if (entry && entry.capabilities?.reasoning === false) {
    effort.value = "";
    effort.disabled = true;
    effort.title = "该模型不报告推理强度支持，使用默认值";
  } else {
    effort.disabled = false;
    effort.title = "推理强度由所选模型支持的程度决定，留空时使用模型默认值";
  }
}

function showModels() {
  const texts = models.filter((item) => item.kind === "text");
  const others = models.filter((item) => item.kind !== "text");
  $("model-count").hidden = !models.length;
  $("model-count").textContent = models.length + " 个模型 · 文本 " + texts.length;
  const supported = texts.filter((item) => item.capabilities?.responses !== false);
  const preferred = supported.find((item) => /^gpt-6(?:-[a-z]+)?$/.test(item.id))
    || supported.find((item) => /^gpt-5(?:\.\d+)?$/.test(item.id))
    || supported.find((item) => /^gpt-4o$/.test(item.id))
    || supported.find((item) => item.capabilities?.responses === true)
    || supported[0];
  for (const role of Object.keys(roles)) {
    const picker = modelPickers[role];
    const previous = picker.value;
    const usable = texts.map((item) => {
      const notes = item.capabilities?.web === false && role === "literature" ? "（无网页检索）" : "";
      return {value: item.id, label: item.id + notes};
    });
    const rest = others.map((item) => ({value: item.id, label: item.id + "（" + (kinds[item.kind] || "其他") + "）"}));
    const target = suggested[role] || preferred?.id || "";
    const value = models.some((item) => item.id === previous) ? previous
      : models.some((item) => item.id === target) ? target : "";
    picker.setOptions([...usable, ...rest], {value, hint: models.length ? "选择或搜索模型" : "请先识别模型",
      disabled: !models.length});
    syncCapability(role);
  }
}

function baseValue() {
  return $("api-base").value.trim() || defaultBase;
}

async function loadModels() {
  const key = $("api-key").value.trim();
  if (!key) {
    notify("请输入 API Key。", true);
    $("api-key").focus();
    return;
  }
  const base = baseValue();
  const probe = $("probe-models").checked;
  $("fetch-models").disabled = true;
  $("fetch-models").textContent = probe ? "检测能力…" : "识别中…";
  notify();
  try {
    const data = await request("/api/models", {api_key: key, base_url: base, probe});
    if ($("api-key").value.trim() !== key || baseValue() !== base) return;
    const entries = Array.isArray(data.models) ? data.models : [];
    models = entries.filter((item) => item && typeof item.id === "string" && item.id);
    suggested = data.suggested && typeof data.suggested === "object" ? data.suggested : {};
    modelKey = key;
    modelBase = base;
    const resolved = typeof data.base_url === "string" && data.base_url ? data.base_url : base;
    showModels();
    if (!models.length) {
      notify("此密钥在该地址下没有可见模型。", true);
      return;
    }
    const texts = models.filter((item) => item.kind === "text").length;
    const web = models.filter((item) => item.capabilities?.web === true).length;
    const unknown = models.filter((item) => item.kind === "text" && item.capabilities?.web === null).length;
    const hint = web ? "" : unknown
      ? "文献Agent需要能网页检索的模型，可重新勾选检测或手动核对。"
      : "该地址没有网页检索模型：文献Agent将只依据任务书中的链接与 arXiv 正文，不编造来源。";
    notify(`已识别 ${models.length} 个模型（文本 ${texts}，可网页检索 ${web}）。地址 ${resolved}。` + (hint ? " " + hint : ""));
  } catch (error) {
    notify("无法识别模型。 " + error.message, true);
  } finally {
    $("fetch-models").disabled = false;
    $("fetch-models").textContent = "识别模型";
  }
}

function resetModels() {
  if (!models.length) return;
  modelKey = "";
  modelBase = "";
  models = [];
  suggested = {};
  showModels();
}

function searchBaseValue() {
  return $("search-base").value.trim() || baseValue();
}

function showSearchModels() {
  const previous = searchPicker.value;
  const usable = searchModels.filter((item) => item.kind === "text"
    && item.capabilities?.responses !== false);
  const web = usable.filter((item) => item.capabilities?.web !== false);
  const list = web.length ? web : usable;
  const value = list.some((item) => item.id === previous) ? previous
    : (web.find((item) => item.id === "deepseek-flash") || web[0])?.id || "";
  searchPicker.setOptions([inheritedSearch, ...list.map((item) => ({
    value: item.id, label: item.id + (item.capabilities?.web === true ? "（网页检索 ✓）" : ""),
  }))], {value, hint: inheritedSearch.label, disabled: !list.length});
  $("search-status").textContent = list.length
    ? `已识别 ${list.length} 个候选模型，${web.filter((item) => item.capabilities?.web === true).length} 个已检测到网页检索。`
    : "尚未识别检索模型，文献检索将沿用上方配置。";
  $("search-status").dataset.level = list.length ? "good" : "";
  syncCapability("literature");
}

function resetSearchModels() {
  if (!searchModels.length) return;
  searchModels = [];
  searchKey = "";
  searchBase = "";
  showSearchModels();
}

async function loadSearchModels() {
  const base = searchBaseValue();
  const sameBase = base.replace(/\/$/, "") === baseValue().replace(/\/$/, "");
  const key = $("search-key").value.trim() || (sameBase ? $("api-key").value.trim() : "");
  if (!key) {
    notify("请填写检索 API Key。", true);
    $("search-key").focus();
    return;
  }
  $("fetch-search-models").disabled = true;
  $("fetch-search-models").textContent = "识别中…";
  $("search-status").textContent = "正在识别检索模型…";
  $("search-status").dataset.level = "";
  try {
    const data = await request("/api/models", {
      api_key: key, base_url: base, probe: $("probe-models").checked, route: "search",
    });
    if (base !== searchBaseValue() || key !== ($("search-key").value.trim() || (sameBase ? $("api-key").value.trim() : ""))) return;
    searchModels = Array.isArray(data.models) ? data.models.filter((item) => item?.id) : [];
    searchKey = key;
    searchBase = base;
    showSearchModels();
  } catch (error) {
    searchModels = [];
    searchKey = "";
    searchBase = "";
    showSearchModels();
    $("search-status").textContent = "无法识别检索模型。 " + error.message;
    $("search-status").dataset.level = "bad";
  } finally {
    $("fetch-search-models").disabled = false;
    $("fetch-search-models").textContent = "识别检索模型";
  }
}

$("fetch-search-models").addEventListener("click", loadSearchModels);
$("search-base").addEventListener("input", resetSearchModels);
$("search-key").addEventListener("input", resetSearchModels);
$("search-key").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !$("fetch-search-models").disabled) loadSearchModels();
});

$("api-key").addEventListener("input", () => {
  if ($("api-key").value.trim() !== modelKey) resetModels();
  if (!$("search-key").value.trim()) resetSearchModels();
});
$("api-base").addEventListener("input", () => {
  if (baseValue() !== (modelBase || defaultBase)) resetModels();
  if (!$("search-base").value.trim()) resetSearchModels();
});
$("api-key").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !$("fetch-models").disabled) loadModels();
});
$("fetch-models").addEventListener("click", loadModels);

function updateCount() {
  $("task-count").textContent = $("task-text").value.length.toLocaleString("zh-CN") + " 字符";
}

function setTask(value, source) {
  $("task-text").value = value;
  $("task-note").textContent = source;
  updateCount();
  notify("任务书已载入。");
}

$("task-text").addEventListener("input", updateCount);
$("upload-task").addEventListener("click", () => $("task-file").click());
$("task-file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  if (!/\.(md|txt)$/i.test(file.name)) {
    notify("请选择 .md 或 .txt 文件。", true);
    return;
  }
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let value;
    if ((bytes[0] === 255 && bytes[1] === 254) || (bytes[0] === 254 && bytes[1] === 255)) {
      value = new TextDecoder(bytes[0] === 255 ? "utf-16le" : "utf-16be").decode(bytes);
    } else {
      try {
        value = new TextDecoder("utf-8", {fatal: true}).decode(bytes);
      } catch {
        value = new TextDecoder("gb18030", {fatal: true}).decode(bytes);
      }
    }
    setTask(value, file.name);
  } catch (error) {
    notify("无法读取任务书。 " + error.message, true);
  }
});

async function showTemplate(kind) {
  try {
    templates ||= await request("/api/templates");
    const text = templates[kind];
    if (typeof text !== "string" || !text.trim()) throw new Error("本地模板文件缺失。");
    if (kind === "task") {
      setTask(text, "示例任务书");
    } else {
      const panel = $("example-panel");
      $("example-text").textContent = text;
      panel.open = true;
      panel.hidden = false;
      panel.scrollIntoView({block: "nearest"});
    }
  } catch (error) {
    notify(error.message, true);
  }
}

$("load-task").addEventListener("click", () => showTemplate("task"));
$("load-example").addEventListener("click", () => showTemplate("example"));

function setStatus(status) {
  runStatus = status;
  const pill = $("run-status");
  pill.textContent = statuses[status] || status;
  pill.dataset.status = status;
  $("start-run").disabled = startPending || resumePending || (runId !== null && active(status));
  $("stop-run").hidden = runId === null || !active(status);
  $("stop-run").disabled = stopPending || status === "stopping";
  $("pause-run").hidden = !runId || !pauseSupported || !active(status) || status === "stopping";
  $("pause-run").disabled = pausePending || status === "pausing";
  $("pause-options").hidden = !runId || !fastPauseSupported || !active(status) || status === "stopping";
  $("pause-mode").disabled = pausePending || status === "pausing";
  $("pause-run").textContent = status === "pausing" ? "正在保存…"
    : fastPauseSupported && $("pause-mode").value === "quick" ? "整理并暂停" : "保存后暂停";
  $("resume-run").hidden = !runId || !resumable;
  $("resume-run").disabled = resumePending || startPending;
  $("resume-options").hidden = !runId || !resumable;
  $("resume-run").textContent = resumePending ? "正在恢复…" : "继续研究";
}

function nameOf(actor) {
  if (roles[actor]) return roles[actor];
  if (actor === "system") return "运行控制";
  const reviewPlanner = /^main-review-worker-(\d+)$/.exec(actor);
  if (reviewPlanner) return "主Agent · Worker " + reviewPlanner[1] + " 核验规划";
  const reviewPart = /^verifier-worker-(\d+)-part-(.+)$/.exec(actor);
  if (reviewPart) return "Worker " + reviewPart[1] + " · 核验分项 " + reviewPart[2];
  const worker = /^worker[-_]?(\d+)$/i.exec(actor);
  if (worker) return "Worker " + worker[1];
  if (/^verifier/i.test(actor)) return "独立核验Agent";
  if (actor === "paper-verifier") return "稿件审阅";
  if (actor.startsWith("paper-section-")) return "撰写小节 " + actor.slice("paper-section-".length);
  if (actor === "paper-plan") return "稿件编排";
  if (actor === "paper-revision") return "定向修订";
  if (actor === "paper-writing") return "全文撰写";
  return actor;
}

function actorDisplayName(actor, label = "", actors = {}) {
  const numbered = /^(worker[-_]?|verifier-worker-)(\d+)$/i.exec(actor);
  if (!numbered) return agentDisplayText(label || nameOf(actor));
  const verifier = numbered[1].toLowerCase().startsWith("verifier");
  const number = numbered[2];
  const direction = agentDisplayText((verifier && actors["worker-" + number]?.label) || label)
    .replace(/^(?:整体审查|独立核验Agent|核验Agent)(?:\s*[·:：-]\s*|$)/, "")
    .replace(/^(?:Worker|Verifier)\s*\d+(?=\s|[·:：-]|$)[\s·:：-]*/i, "")
    .trim();
  return (verifier ? "Verifier " : "Worker ") + number + (direction ? " " + direction : "");
}

function pill(text, status) {
  const result = node("span", "pill", text);
  if (status) result.dataset.status = status;
  return result;
}

function verdictMessage(data) {
  const result = data.verdict?.verdict;
  const id = data.submission_id;
  if (result === "repair") return (id ? id + " " : "") + "已退回，修订意见见活动日志。";
  if (result === "accept") return (id ? id + " " : "") + "已通过核验，审查意见见活动日志。";
  return agentDisplayText(data.message || "");
}

function appendActorRetry(card, name, title, status) {
  const action = retryActions[name];
  if (action && status !== "error" && !action.pending) {
    card.append(node("small", "retry-error", "待重试：" + action.error));
  }
  if (action || (status === "error" && !retrySupported)) {
    const retry = node("button", "button secondary actor-retry");
    retry.type = "button";
    const reviewing = action?.stage === "verifier" || /^verifier|^paper-verifier/.test(name);
    const pending = action?.pending || retryPending.has(action?.target);
    retry.textContent = pending ? "重试处理中…" : reviewing ? "↻ 重新验证" : "↻ 重试";
    retry.disabled = !action?.available || Boolean(pending);
    retry.setAttribute("aria-label", title + (reviewing ? "重新验证" : "重试"));
    retry.title = !retrySupported ? "请在保存暂停后重启本地服务，启用Agent重试功能。"
      : !action?.available ? "等待该步骤结束处理或保存完成后可重试。" : "只重试这个失败步骤，保留已完成的研究。";
    retry.addEventListener("click", () => retryAgent(name, action));
    card.append(retry);
  }
}

function appendActorPause(card, name, title, control) {
  if (!control || control.status === "pausing") return;
  const tools = node("div", "actor-pause-tools");
  const actions = control.status === "paused"
    ? [["resume", "继续"]]
    : [["finish", "等当前调用完成"], ["quick", "整理并暂停"]];
  for (const [mode, text] of actions) {
    const button = node("button", "button secondary", text);
    button.type = "button";
    button.dataset.pauseMode = mode;
    button.disabled = actorPausePending.has(name);
    button.setAttribute("aria-label", title + " · " + text);
    button.addEventListener("click", () => changeActorPause(name, mode, tools));
    tools.append(button);
  }
  card.append(tools);
}

function renderActors(actors, workerRounds = {}, verificationGraphs = {}) {
  const entries = Object.entries(actors || {});
  const paperSteps = entries.filter(([name]) => name.startsWith("paper-"));
  const planners = entries.filter(([name]) => /^main-review-worker-\d+$/.test(name));
  const parts = entries.filter(([name]) => /^verifier-worker-\d+-part-/.test(name));
  const controlRoots = Object.keys(actorPauseControls);
  const reviewRoots = [...new Set([...parts.map(([name]) => name.split("-part-")[0]),
    ...controlRoots.filter(name => name.startsWith("verifier-worker-")),
    ...Object.entries(verificationGraphs || {}).filter(([, graph]) => Object.keys(graph.units || {}).length).map(([worker]) => "verifier-" + worker)])];
  const ordered = [
    ...Object.keys(roles).filter((name) => name !== "worker" && !(name === "verifier" && (reviewRoots.length || entries.some(([key]) => /^verifier-worker-\d+$/.test(key))))),
    ...entries.map(([name]) => name).filter((name) => (!(name in roles) || name === "worker") && !name.startsWith("paper-") && !/^main-review-worker-\d+$/.test(name) && !/^verifier-worker-\d+-part-/.test(name)),
    ...controlRoots.filter(name => /^worker-\d+$/.test(name) && !actors?.[name]),
    ...reviewRoots.filter(name => !actors?.[name]),
  ];
  if (!ordered.some((name) => /^worker/i.test(name))) ordered.splice(2, 0, "worker");
  const cards = ordered.map((name) => {
    const data = actors?.[name] ?? {};
    const pauseControl = actorPauseControls[name];
    const verifier = actors?.["verifier-" + name];
    const waitingForRound = runStatus === "running" && data.status === "done"
      && data.message === "本轮验证完成。" && verifier?.verdict?.verdict === "repair";
    let status = waitingForRound ? "waiting" : data.status || "idle";
    const children = name === "paper" ? paperSteps : name === "main" ? planners : parts.filter(([key, value]) => key.startsWith(name + "-part-") && (!data.submission_id || !value.submission_id || value.submission_id === data.submission_id));
    if (children.length) {
      const all = [status, ...children.map(([, value]) => value.status)];
      status = ["error", "running", "waiting", "paused"].find(value => all.includes(value)) || status;
    }
    if (pauseControl && pauseControl.status !== "ready") status = pauseControl.status;
    const card = node("article", name === "paper" ? "actor paper-progress-card" : "actor");
    card.dataset.status = status;
    card.dataset.actor = name;
    const heading = node("header");
    const route = /^verifier-worker-(\d+)$/.exec(name);
    const title = actorDisplayName(name, data.label, actors);
    heading.append(node("strong", null, title), pill(statuses[status] || status, status));
    const message = pauseControl?.status === "paused" ? "已暂停，继续后从保存的步骤续接。"
      : pauseControl?.status === "pausing" ? (pauseControl.mode === "quick" ? "正在整理已收到的内容。" : "正在等待当前调用完成。")
      : waitingForRound ? "已收到退回意见，当前运行会等同轮其他路线结束后再继续。"
      : verdictMessage(data) || "等待任务分派";
    card.append(heading);
    if (Number.isInteger(workerRounds[name])) {
      const attempt = data.round === workerRounds[name] && Number.isInteger(data.attempt)
        ? " · 第 " + data.attempt + " 次提交" : "";
      card.append(node("small", "actor-round", "第 " + workerRounds[name] + " 轮" + attempt));
    }
    card.append(node("p", null, message));
    appendActorPause(card, name, title, pauseControl);
    appendActorRetry(card, name, title, status);
    if (children.length) {
      for (const [planner, progress] of children) {
        const line = node("div", name === "main" ? "main-review-line" : name === "paper" ? "paper-progress-line" : "unit-review-line");
        const label = agentDisplayText(progress.label || nameOf(planner));
        const caption = node("div", "main-review-caption");
        caption.append(node("small", null, label.replace(/^主\s*Agent\s*·\s*/, "")), pill(statuses[progress.status] || progress.status, progress.status));
        line.append(caption, node("p", null, agentDisplayText(progress.message || "")));
        appendActorRetry(line, planner, label, progress.status);
        card.append(line);
      }
    }
    if (route) {
      const graph = verificationGraphs?.["worker-" + route[1]];
      if (graph?.units && Object.keys(graph.units).length) {
        const details = node("details", "dependency-map");
        details.append(node("summary", null, "逻辑衔接 · " + Object.keys(graph.units).length + " 项"));
        const meanings = {pass: "通过", repair: "需修订", conditional: "条件成立", undetermined: "未完成", exhausted: "待继续", pending: "待核验", running: "核验中", blocked: "前提待补证", skipped: "本稿已退回"};
        for (const unit of Object.values(graph.units)) {
          const parents = (unit.depends_on || []).map(id => id + "（" + (meanings[graph.units[id]?.status] || "待确认") + "）");
          const blockers = unit.blocked_by?.length ? "（" + unit.blocked_by.join("、") + "）" : "";
          details.append(node("p", null, (parents.length ? parents.join("、") + " → " : "独立核验 → ") + unit.id + " · " + unit.title + (unit.mode === "join" ? " [父目标衔接审查]" : "") + " · " + (meanings[unit.status] || unit.status) + blockers));
        }
        details.append(node("p", null, "分项通过后仍须完成父目标衔接与整体审查；未成立的前提不能作为已核验事实。"));
        card.append(details);
      }
    }
    return card;
  });
  $("actor-list").replaceChildren(...cards);
}

function formatTime(value, full = false) {
  if (value === null || value === undefined) return "";
  const time = new Date(typeof value === "number" && value < 1e12 ? value * 1000 : value);
  if (Number.isNaN(time.valueOf())) return String(value);
  return full ? time.toLocaleString("zh-CN") : time.toLocaleTimeString("zh-CN", {hour12: false});
}

function renderEvent(event) {
  const row = node("li", "event-row");
  row.dataset.status = event.status || "";
  const actor = event.label?.startsWith("整体审查") ? event.label
    : actorDisplayName(event.actor || "system", event.label);
  const content = node("div");
  content.append(node("p", null, verdictMessage(event)));
  const submission = event.submission;
  if (submission && typeof submission === "object") {
    const details = node("details", "event-detail");
    details.append(node("summary", null, "提交 " + (submission.id || "") + " " + (scopes[submission.scope] || "")));
    if (submission.statement) details.append(node("p", null, submission.statement));
    if (submission.argument) details.append(node("p", null, submission.argument));
    if (submission.dependencies?.length) details.append(node("p", null, "依赖 " + submission.dependencies.join("，")));
    if (submission.guidance_feedback) details.append(node("p", null, "提示处理 · " + submission.guidance_feedback));
    content.append(details);
  }
  if (event.verdict?.feedback) {
    const reviewDetails = node("details", "event-detail");
    reviewDetails.append(node("summary", null, "查看审查意见"), node("p", null, event.verdict.feedback));
    content.append(reviewDetails);
  }
  if (event.review_plan?.units) {
    const details = node("details", "event-detail");
    const units = Object.values(event.review_plan.units);
    details.append(node("summary", null, "查看主Agent核验计划 · " + units.length + " 份"));
    details.append(node("p", null, event.review_plan.rationale || ""));
    for (const unit of units) {
      details.append(node("p", null, unit.id + " · " + unit.title + " · 上限 " + unit.output_tokens.toLocaleString() + " tokens"),
        node("p", null, unit.question), node("p", null, "核验义务：" + unit.obligation_ids.join("、") + "；前置核验：" + (unit.depends_on.join("、") || "无")));
    }
    content.append(details);
  }
  if (event.unit_review) {
    const details = node("details", "event-detail");
    details.append(node("summary", null, "查看分项核验依据"), node("p", null, event.unit_review.feedback || ""));
    for (const finding of event.unit_review.findings || []) {
      details.append(node("p", null, finding.obligation_id + " · " + finding.evidence));
    }
    if (event.unit_review.conditional_on?.length) {
      details.append(node("p", null, "以下前提尚未成立，当前只能条件通过：" + event.unit_review.conditional_on.join("、")));
    }
    content.append(details);
  }
  if (event.summary) content.append(node("p", "event-detail", event.summary));
  const time = node("time", null, formatTime(event.time));
  if (typeof event.time === "string") time.dateTime = event.time;
  row.append(time, node("strong", null, actor), content);
  return row;
}

function appendEvents(items) {
  const fresh = items.filter((event) => Number(event.seq) > cursor);
  if (!fresh.length) return;
  for (const event of fresh) cursor = Math.max(cursor, Number(event.seq));
  eventTotal += fresh.length;
  events = [...events, ...fresh].slice(-350);
  const list = $("event-list");
  const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 30;
  list.append(...fresh.slice(-350).map(renderEvent));
  while (list.children.length > events.length) list.firstElementChild.remove();
  $("event-count").textContent = eventTotal + " 条事件" + (eventTotal > events.length ? " · 最近 " + events.length + " 条" : "");
  $("event-empty").hidden = true;
  if (atEnd) list.scrollTop = list.scrollHeight;
}

function urlOf(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

function addValue(parent, value) {
  if (value === null || value === undefined || value === "" || (Array.isArray(value) && !value.length)) return;
  if (Array.isArray(value)) {
    const list = node("ul");
    for (const entry of value) {
      const item = node("li");
      addValue(item, entry);
      if (item.hasChildNodes()) list.append(item);
    }
    if (list.hasChildNodes()) parent.append(list);
  } else if (typeof value === "object") {
    for (const [key, item] of Object.entries(value)) {
      if (item === null || item === "" || (Array.isArray(item) && !item.length)) continue;
      const line = node("div");
      line.append(node("strong", null, (labels[key] || key.replaceAll("_", " ")) + " "));
      addValue(line, key === "access" && typeof item === "string" ? (literatureCoverage[item] || item) : item);
      parent.append(line);
    }
  } else {
    const url = typeof value === "string" ? urlOf(value) : null;
    if (url) {
      const link = node("a", null, value);
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      parent.append(link);
    } else {
      parent.append(document.createTextNode(String(value)));
    }
  }
}

function updatePanel(name, signature, build) {
  const key = JSON.stringify(signature);
  if (seen[name] === key) return;
  seen[name] = key;
  const panel = $("panel-" + name);
  panel.replaceChildren(...build());
}

function renderRecords(data) {
  const facts = data.facts || [];
  const outcome = data.outcome;
  updatePanel("facts", [facts, outcome], () => {
    if (!facts.length) return [node("p", "empty", "暂无通过独立核验的事实。")];
    return [...facts].reverse().map((fact) => {
      const item = node("article", "record-item");
      const mark = outcome?.id === fact.id ? "研究目标已通过核验" : scopes[fact.scope] || "已接受";
      item.append(pill(mark, "done"), node("h3", null, fact.id + " · " + fact.statement));
      if (fact.argument) {
        const proof = node("details");
        proof.append(node("summary", null, "展开论证"), node("p", null, fact.argument));
        item.append(proof);
      }
      if (fact.dependencies?.length) item.append(node("p", "muted", "依赖 " + fact.dependencies.join("，")));
      if (fact.user_premises?.length) {
        item.append(node("p", "muted", "使用的用户前提 " + fact.user_premises.map(premise => premise.id).join("、")));
      }
      return item;
    });
  });
  for (const [name, empty] of [
    ["memory", "主Agent整理后的研究摘要、发现和待解问题会显示在这里。"],
    ["literature", "文献Agent完成检索和阅读后会在这里列出来源与阅读笔记。"],
  ]) {
    const source = name === "memory" && data.route_board
      ? {...(data.memory || {}), route_board: data.route_board} : data[name] || {};
    updatePanel(name, source, () => {
      const result = Object.entries(source).map(([key, value]) => {
        const content = node("div");
        addValue(content, value);
        if (!content.hasChildNodes()) return null;
        const article = node("article", "record-item");
        article.append(node("h3", null, labels[key] || key.replaceAll("_", " ")), content);
        return article;
      }).filter(Boolean);
      return result.length ? result : [node("p", "empty", empty)];
    });
  }
  updatePanel("artifacts", [runId, data.artifacts, data.paper], () => {
    const result = [];
    for (const filename of data.artifacts || []) {
      if (typeof filename !== "string") continue;
      const link = node("a", "button secondary download", "↓ " + filename);
      link.href = "/api/runs/" + encodeURIComponent(runId) + "/files/" + encodeURIComponent(filename);
      link.download = filename;
      if (window.__TAURI__) {
        const id = runId;
        link.onclick = (event) => {
          event.preventDefault();
          window.__TAURI__.core.invoke("save_artifact", {id, name: filename})
            .catch(error => notify(String(error), true));
        };
      }
      result.push(link);
    }
    if (data.paper?.draft) result.unshift(node("p", "empty", "这是阶段草稿，正式结果取决于独立核验。"));
    const checks = [["math_pass", "稿件数学复核"], ["editorial_pass", "编辑复核"], ["layout_pass", "PDF 排版验收"]];
    for (const [field, label] of checks) {
      if (typeof data.paper?.[field] === "boolean") {
        result.push(node("p", "empty", label + (data.paper[field] ? "已通过" : "待处理")));
      }
    }
    if (data.paper?.review_passed === false) result.push(node("p", "empty", "稿件尚未通过全文审阅。"));
    if (data.paper?.pdf_built === false) result.push(node("p", "empty", "PDF 暂未生成。"));
    return result.length ? result : [node("p", "empty", "论文Agent输出后可下载 LaTeX 和 PDF。")];
  });
}

function refreshGuidanceForm() {
  $("guidance-fields").disabled = !guidanceAvailable || guidancePending;
  $("guidance-send").textContent = guidancePending ? "提交中…" : "提交给各 Worker";
  const kind = $("guidance-form").elements["guidance-type"].value;
  $("guidance-help").textContent = guidanceAvailable ? guidanceTypes[kind][1] + " 各 Worker 从自己的下一轮起接收。"
    : "请选择一条正在研究或已暂停、可继续研究的运行。";
}

function renderGuidance(data) {
  guidanceAvailable = data.guidance_available === true;
  refreshGuidanceForm();
  const items = data.user_guidance || [];
  const key = JSON.stringify(items);
  if (key === seen.guidance) return;
  seen.guidance = key;
  $("guidance-list").replaceChildren(...[...items].reverse().map(item => {
    const record = node("article", "record-item");
    const deliveries = Object.entries(item.worker_rounds || {}).map(([worker, round]) =>
      actorDisplayName(worker, data.actors?.[worker]?.label) + " · 第 " + round + " 轮");
    record.append(node("h3", null, item.id + " · " + (guidanceTypes[item.type]?.[0] || item.type)),
      node("p", "guidance-text", item.content),
      node("p", "muted", deliveries.length ? "已纳入 " + deliveries.join("、") : "等待各 Worker 的下一轮"));
    return record;
  }));
}

async function submitGuidance(event) {
  event.preventDefault();
  if (!runId || !guidanceAvailable || guidancePending) return;
  const id = runId;
  const content = $("guidance-content").value.trim();
  if (!content) {
    $("guidance-content").focus();
    return;
  }
  const type = $("guidance-form").elements["guidance-type"].value;
  const status = $("guidance-status");
  guidancePending = true;
  refreshGuidanceForm();
  status.classList.remove("error");
  status.textContent = "";
  try {
    const item = await request("/api/runs/" + encodeURIComponent(id) + "/guidance", {type, content});
    if (runId !== id) return;
    $("guidance-content").value = "";
    status.textContent = item.id + " 已保存，等待各 Worker 的下一轮。";
  } catch (error) {
    if (runId !== id) return;
    status.classList.add("error");
    status.textContent = "保存提示失败。 " + error.message;
  } finally {
    if (runId === id) {
      guidancePending = false;
      refreshGuidanceForm();
      clearTimeout(timer);
      poll(navigation);
    }
  }
}

function renderSnapshot(data) {
  const previousStatus = runStatus;
  resumable = data.resumable === true;
  pauseSupported = data.pause_supported === true;
  fastPauseSupported = (data.pause_modes || []).includes("quick");
  retrySupported = data.retry_supported === true;
  retryActions = data.retry_actions || {};
  actorPauseControls = data.actor_pause_controls || {};
  setStatus(data.status || "idle");
  const help = $("pause-help");
  help.hidden = !["pausing", "paused"].includes(data.status) && !resumable;
  help.textContent = data.status === "pausing"
    ? data.pause_mode === "quick"
      ? "正在中断原调用并整理已收到的文字。每个Agent的短总结最多等待 " + (data.pause_summary_seconds || 20) + " 秒，超时保存原文。请等到“已暂停”后关机。"
      : "正在等待当前调用结束并保存，请保持电脑和网络连接。显示“已暂停”后即可关机；不会继续派发新调用。"
    : data.status === "paused"
      ? "进度已保存，可以关闭网页和本地服务、断网或关机。下次打开这条运行历史，点击“继续研究”。" + (data.pause_mode === "quick" ? " 快速暂停无法保留尚未返回的内容，恢复时可能需要重做部分步骤。" : "")
      : "可从最近保存的步骤继续。默认沿用此运行的模型配置；勾选“使用上方模型配置继续”可更换后续调用所用模型。";
  const workerRounds = data.worker_rounds || {};
  const roundText = Object.keys(workerRounds).length ? "各路线独立计轮"
    : Number.isInteger(data.round) && data.round > 0 ? "第 " + data.round + " 轮" : "";
  $("run-title").textContent = [data.title || data.id, roundText].filter(Boolean).join(" · ");
  const error = $("run-error");
  error.hidden = !data.error;
  error.textContent = agentDisplayText(data.error || "");
  error.classList.toggle("error", Boolean(data.error));
  const versionHelp = $("retry-version-help");
  versionHelp.hidden = retrySupported || !Object.values(data.actors || {}).some(actor => actor.status === "error");
  versionHelp.textContent = "Agent重试功能已安装。当前运行仍使用旧服务：请先保存后暂停，显示已暂停后关闭旧服务并重新启动，即可启用。";
  const serialized = JSON.stringify([data.status, data.actors, workerRounds, retryActions, [...retryPending],
    actorPauseControls, [...actorPausePending]]);
  if (seen.actors !== serialized) {
    seen.actors = serialized;
    renderActors(data.actors, workerRounds, data.verification_graphs);
  }
  appendEvents(data.events || []);
  renderRecords(data);
  renderGuidance(data);
  if (previousStatus !== data.status) refreshHistory();
}

async function poll(token) {
  if (!runId || token !== navigation) return;
  const id = runId;
  let keepPolling = true;
  try {
    const data = await request("/api/runs/" + encodeURIComponent(id) + "?after=" + cursor);
    if (token !== navigation) return;
    renderSnapshot(data);
    keepPolling = active(data.status) || data.settling === true || (data.status === "paused" && !data.resumable);
  } catch (error) {
    if (token !== navigation) return;
    $("run-error").hidden = false;
    $("run-error").classList.add("error");
    $("run-error").textContent = "无法读取最新进度，正在重试。 " + error.message;
  }
  if (token === navigation && keepPolling) timer = window.setTimeout(() => poll(token), 1100);
}

function openRun(id) {
  clearTimeout(timer);
  navigation += 1;
  if (runId !== id) {
    $("guidance-form").reset();
    $("guidance-status").textContent = "";
    $("guidance-status").classList.remove("error");
    guidancePending = false;
  }
  runId = id;
  cursor = 0;
  eventTotal = 0;
  events = [];
  seen = Object.create(null);
  stopPending = false;
  pausePending = resumePending = resumable = pauseSupported = false;
  fastPauseSupported = false;
  retrySupported = false;
  retryActions = {};
  retryPending.clear();
  actorPauseControls = {};
  actorPausePending.clear();
  $("retry-version-help").hidden = true;
  $("pause-help").hidden = true;
  $("resume-current-settings").checked = false;
  $("run-error").hidden = true;
  $("event-list").replaceChildren();
  $("event-count").textContent = "0 条事件";
  $("event-empty").hidden = false;
  $("run-title").textContent = id ? "正在读取运行记录…" : "启动后跟踪各Agent与核验活动。";
  setStatus(id ? "queued" : "idle");
  renderActors();
  renderRecords({});
  renderGuidance({});
  renderHistory();
  if (id) poll(navigation);
}

function canDeleteHistory(run) {
  return run.deletable === true;
}

function historyMessage(message) {
  $("history-message").textContent = message;
  $("history-message").hidden = !message;
}

function updateHistoryControls() {
  const eligible = (recentHistory || []).filter(canDeleteHistory);
  const ids = new Set(eligible.map((run) => run.id));
  for (const id of selectedHistory) {
    if (!ids.has(id)) selectedHistory.delete(id);
  }
  const all = $("select-history-all");
  all.disabled = deletingHistory || !eligible.length;
  all.checked = eligible.length > 0 && selectedHistory.size === eligible.length;
  all.indeterminate = selectedHistory.size > 0 && !all.checked;
  $("history-selected").textContent = "已选 " + selectedHistory.size + " 条";
  $("delete-history").disabled = deletingHistory || !selectedHistory.size;
  $("manage-history").disabled = deletingHistory;
}

function renderHistory() {
  if (recentHistory === undefined) return;
  $("manage-history").textContent = managingHistory ? "完成" : "管理";
  $("manage-history").setAttribute("aria-pressed", String(managingHistory));
  $("history-tools").hidden = !managingHistory;
  updateHistoryControls();
  const entries = recentHistory.map((run) => {
    const entry = node("button", "history-entry");
    entry.type = "button";
    entry.setAttribute("aria-current", String(run.id === runId));
    const title = run.title || run.id;
    entry.title = title;
    entry.append(node("strong", null, title), node("small", null, [statuses[run.status] || run.status, formatTime(run.created, true)].filter(Boolean).join(" · ")));
    entry.addEventListener("click", () => {
      if (run.id !== runId) openRun(run.id);
      $("monitor").scrollIntoView();
    });
    if (!managingHistory) return entry;
    const row = node("div", "history-select-row");
    const checkbox = node("input");
    checkbox.type = "checkbox";
    checkbox.setAttribute("aria-label", "选择「" + title + "」");
    checkbox.disabled = deletingHistory || !canDeleteHistory(run);
    checkbox.checked = selectedHistory.has(run.id);
    if (!canDeleteHistory(run)) checkbox.title = "运行或清理完成后可以删除";
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) selectedHistory.add(run.id);
      else selectedHistory.delete(run.id);
      updateHistoryControls();
    });
    row.append(checkbox, entry);
    return row;
  });
  $("history-list").replaceChildren(...(entries.length ? entries : [node("p", "rail-empty", "暂无运行记录")]));
}

async function refreshHistory(reopen = false) {
  const generation = ++historyGeneration;
  try {
    const data = await request("/api/runs");
    if (generation !== historyGeneration) return;
    recentHistory = data.runs || [];
    if (historyLoadFailed) {
      historyLoadFailed = false;
      historyMessage("");
    }
    if (managingHistory && !data.history_management) {
      historyMessage("当前本机服务版本较旧。重启后可管理运行历史。");
    }
    setStatus(runStatus);
    if (reopen && !runId && !startPending) {
      const running = recentHistory.find((run) => active(run.status))
        || recentHistory.find((run) => run.status === "paused")
        || recentHistory.find((run) => run.resumable);
      if (running) openRun(running.id);
    }
    renderHistory();
  } catch {
    if (generation !== historyGeneration) return;
    historyLoadFailed = true;
    if (recentHistory === undefined) $("history-list").replaceChildren();
    historyMessage("暂时无法读取运行历史。");
  }
}

$("manage-history").addEventListener("click", () => {
  managingHistory = !managingHistory;
  selectedHistory.clear();
  historyMessage("");
  renderHistory();
  if (managingHistory) refreshHistory();
});

$("select-history-all").addEventListener("change", (event) => {
  selectedHistory.clear();
  if (event.target.checked) {
    for (const run of (recentHistory || []).filter(canDeleteHistory)) selectedHistory.add(run.id);
  }
  renderHistory();
});

$("delete-history").addEventListener("click", async () => {
  if (!selectedHistory.size) return;
  const selection = [...selectedHistory];
  let references;
  try {
    ({references} = await request("/api/projects", {action: "references"}));
  } catch (error) {
    historyMessage("无法核对项目引用，请稍后重试。 " + error.message);
    return;
  }
  if (selection.length !== selectedHistory.size || !selection.every(id => selectedHistory.has(id))) return;
  const count = selection.filter(id => references[id]).length;
  $("delete-history-summary").textContent =
    "将永久删除 " + selection.length + " 条运行及其本地记录、文献笔记与论文文件。" +
    (count ? " 其中 " + count + " 条被项目引用，删除后将无法追溯原稿。" : "");
  $("delete-history-dialog").showModal();
});

$("cancel-history-delete").addEventListener("click", () => $("delete-history-dialog").close());

$("confirm-history-delete").addEventListener("click", async () => {
  const ids = [...selectedHistory];
  $("delete-history-dialog").close();
  if (!ids.length || deletingHistory) return;
  deletingHistory = true;
  renderHistory();
  try {
    const result = await request("/api/runs/delete", {ids});
    ++historyGeneration;
    const deleted = new Set(result.deleted);
    recentHistory = recentHistory.filter((run) => !deleted.has(run.id));
    for (const id of deleted) selectedHistory.delete(id);
    if (deleted.has(runId)) openRun((recentHistory.find((run) => active(run.status)) || recentHistory[0])?.id || null);
    const skipped = result.skipped || [];
    historyMessage("已删除 " + deleted.size + " 条。" + (skipped.length ? " " + skipped[0].reason : ""));
  } catch (error) {
    historyMessage("删除失败。 " + error.message);
  } finally {
    deletingHistory = false;
    renderHistory();
    refreshHistory();
  }
});

async function startRun() {
  const key = $("api-key").value.trim();
  const base = baseValue();
  const task = $("task-text").value;
  const rounds = $("max-rounds").valueAsNumber;
  const workerOutput = $("worker-output-tokens").valueAsNumber;
  if (!task.trim()) {
    notify("请导入或填写任务书。", true);
    $("task-text").focus();
    return;
  }
  if (!key || modelKey !== key || base !== modelBase) {
    notify("请填写 API Key 与地址并识别模型。", true);
    $("api-key").focus();
    return;
  }
  if (!Number.isSafeInteger(rounds) || rounds < 0 || rounds > 1000) {
    notify("轮次上限须在 0–1000 之间。", true);
    $("max-rounds").focus();
    return;
  }
  if (!Number.isSafeInteger(workerOutput) || workerOutput < 4096 || workerOutput > 128000) {
    notify("Worker 首次输出上限须在 4,096–128,000 tokens 之间。", true);
    $("worker-output-tokens").focus();
    return;
  }
  const configuration = {};
  for (const [role, label] of Object.entries(roles)) {
    const picker = modelPickers[role];
    const model = picker.value;
    if (!model) {
      notify("请为" + label + "选择模型。", true);
      picker.input.focus();
      return;
    }
    const entry = modelOf(model);
    if (entry && entry.kind !== "text") {
      notify(label + "需要文本模型，" + model + " 属于" + (kinds[entry.kind] || "其他") + "接口。", true);
      picker.input.focus();
      return;
    }
    configuration[role] = {model, effort: $("effort-" + role).value};
  }
  const searchModel = searchPicker.value;
  if ($("online-search").checked && !searchModel && ($("search-base").value.trim() || $("search-key").value.trim())) {
    notify("请先识别并选择检索模型，或清空独立检索配置以沿用主 API。", true);
    $("fetch-search-models").focus();
    return;
  }
  notify("正在创建研究运行…");
  startPending = true;
  setStatus(runStatus);
  const search = searchModel ? {
    base_url: searchBase || base,
    api_key: searchKey || key,
    model: searchModel,
    effort: "",
  } : null;
  try {
    const data = await request("/api/runs", {
      api_key: key, base_url: base, task, roles: configuration, max_rounds: rounds, search,
      worker_output_tokens: workerOutput,
    });
    if (!data.id) throw new Error("本地服务未返回运行编号。");
    openRun(data.id);
    refreshHistory();
    notify("研究已启动。");
    $("monitor").scrollIntoView();
  } catch (error) {
    notify("启动失败。 " + error.message, true);
  } finally {
    startPending = false;
    setStatus(runStatus);
  }
}

async function stopRun() {
  const id = runId;
  if (!id || stopPending) return;
  stopPending = true;
  setStatus(runStatus);
  try {
    await request("/api/runs/" + encodeURIComponent(id) + "/stop", {});
    notify("已请求停止。");
    if (id === runId && active(runStatus)) setStatus("stopping");
  } catch (error) {
    notify("停止请求失败。 " + error.message, true);
  } finally {
    if (id === runId) {
      stopPending = false;
      setStatus(runStatus);
    }
  }
}

async function pauseRun() {
  const id = runId;
  if (!id || pausePending) return;
  pausePending = true;
  setStatus(runStatus);
  try {
    await request("/api/runs/" + encodeURIComponent(id) + "/pause", {mode: fastPauseSupported ? $("pause-mode").value : "finish"});
    if (id === runId) {
      setStatus("pausing");
      notify("已请求保存后暂停。请等待“已暂停”提示后再关机或断网。");
    }
  } catch (error) {
    notify("暂停请求失败。 " + error.message, true);
  } finally {
    if (id === runId) { pausePending = false; setStatus(runStatus); }
  }
}

async function resumeRun() {
  const id = runId;
  if (!id || !resumable || resumePending) return;
  resumePending = true;
  setStatus(runStatus);
  try {
    const body = {
      base_url: baseValue(), api_key: $("api-key").value.trim(),
      search: {base_url: $("search-base").value.trim(), api_key: $("search-key").value.trim()},
      use_current_settings: $("resume-current-settings").checked,
    };
    if (body.use_current_settings) {
      body.roles = Object.fromEntries(Object.keys(roles).map((role) => [role,
        {model: modelPickers[role].value, effort: $("effort-" + role).value}]));
      body.max_rounds = $("max-rounds").valueAsNumber;
      body.worker_output_tokens = $("worker-output-tokens").valueAsNumber;
      if (searchPicker.value) {
        body.search.model = searchPicker.value;
        body.search.effort = "";
      } else body.search = null;
    }
    const data = await request("/api/runs/" + encodeURIComponent(id) + "/resume", body);
    if (id === runId) openRun(data.id);
    refreshHistory();
    notify("已从保存的进度继续研究。已完成的提交和各路线轮次保持保留。");
  } catch (error) {
    notify("恢复失败。 " + error.message, true);
  } finally {
    if (id === runId) { resumePending = false; setStatus(runStatus); }
  }
}

async function retryAgent(actor, action) {
  const id = runId;
  if (!id || !action?.available || retryPending.has(action.target)) return;
  retryPending.add(action.target);
  const cardButtons = document.querySelectorAll(".actor-retry");
  for (const button of cardButtons) button.disabled = true;
  try {
    await request("/api/runs/" + encodeURIComponent(id) + "/retry", {
      actor, retry_token: action.token,
      base_url: baseValue(), api_key: $("api-key").value.trim(),
      search: {base_url: $("search-base").value.trim(), api_key: $("search-key").value.trim()},
    });
    notify("已提交重试请求，将从这个Agent的失败步骤继续。");
  } catch (error) {
    notify("重试失败。 " + error.message, true);
  } finally {
    retryPending.delete(action.target);
    if (id === runId) {
      seen.actors = "";
      clearTimeout(timer);
      poll(navigation);
      refreshHistory();
    }
  }
}

async function changeActorPause(actor, mode, tools) {
  const id = runId;
  if (!id || actorPausePending.has(actor)) return;
  actorPausePending.add(actor);
  for (const button of tools.querySelectorAll("button")) button.disabled = true;
  try {
    await request("/api/runs/" + encodeURIComponent(id) + "/actor-pause", {actor, mode});
  } catch (error) {
    notify("Agent操作失败。 " + error.message, true);
  } finally {
    if (id === runId) {
      actorPausePending.delete(actor);
      seen.actors = "";
      clearTimeout(timer);
      poll(navigation);
    }
  }
}

$("start-run").addEventListener("click", startRun);
$("stop-run").addEventListener("click", stopRun);
$("pause-run").addEventListener("click", pauseRun);
$("pause-mode").addEventListener("change", () => setStatus(runStatus));
$("resume-run").addEventListener("click", resumeRun);
$("guidance-form").addEventListener("change", refreshGuidanceForm);
$("guidance-form").addEventListener("submit", submitGuidance);
$("new-run").addEventListener("click", () => {
  $("task").scrollIntoView();
  $("task-text").focus({preventScroll: true});
  openRun(null);
});

const tabs = [...$("record-tabs").querySelectorAll("[role=tab]")];
function activateTab(selected, focus = false) {
  for (const tab of tabs) {
    const isSelected = tab === selected;
    tab.setAttribute("aria-selected", String(isSelected));
    tab.tabIndex = isSelected ? 0 : -1;
    $("panel-" + tab.dataset.panel).hidden = !isSelected;
  }
  if (focus) selected.focus();
}
for (const tab of tabs) {
  tab.addEventListener("click", () => activateTab(tab));
  tab.addEventListener("keydown", (event) => {
    const index = tabs.indexOf(tab);
    const next = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index + tabs.length - 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    activateTab(tabs[next], true);
  });
}

showModels();
updateCount();
const requestedRun = new URLSearchParams(window.location.search).get("run");
openRun(/^[0-9a-f]{32}$/.test(requestedRun || "") ? requestedRun : null);
refreshHistory(true);



async function loadDefaultConnections() {
  try {
    const defaults = await request("/api/default-connections");
    for (const [name, prefix] of [["main", "api"], ["search", "search"]]) {
      const base = $(prefix + "-base");
      const key = $(prefix + "-key");
      if (base.value.trim() || key.value.trim() || !defaults[name]) continue;
      base.value = defaults[name].base_url || "";
      key.value = defaults[name].key || "";
      if (key.value) key.title = "已使用本机保存的密钥，可输入新密钥覆盖本次会话";
    }
  } catch {
    // Defaults are optional. Manual entry remains available.
  }
}

loadDefaultConnections();
