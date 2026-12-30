"use strict";

window.addEventListener("beforeunload", (event) => {
  if (window.pywebview) return;
  event.preventDefault();
  event.returnValue = "关闭界面?系统可能中断。";
});

const $ = (id) => document.getElementById(id);
const I18N = window.SyzygyI18n;
const MD = window.SyzygyMarkdown;
const t = (key) => (I18N ? I18N.t(key) : key);

/* ============== Desktop Bridge (pywebview) Helpers ============== */
function desktopApi() {
  return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
}

function syncDesktopChrome() {
  const api = desktopApi();
  if (!api) return;
  const dataBtn = $("open-data-folder");
  if (dataBtn) dataBtn.hidden = false;
  const runBtn = $("open-run-folder-btn");
  if (runBtn) runBtn.hidden = !runId;
  if (I18N && typeof api.set_close_behavior === "function") {
    api.set_close_behavior(I18N.prefs.closeBehavior || "exit").catch(() => {});
  }
  if (I18N && typeof api.set_language === "function") {
    api.set_language(I18N.lang).catch(() => {});
  }
}

window.addEventListener("pywebviewready", () => {
  syncDesktopChrome();
  seen.artifacts = "";
  if (lastSnapshot) renderRecords(lastSnapshot);
});

/* ============== Animate UI Ripple Button & React Bits Spotlight ============== */
document.addEventListener("click", (event) => {
  const button = event.target.closest(".button");
  if (!button || button.disabled) return;
  const rect = button.getBoundingClientRect();
  const circle = document.createElement("span");
  circle.className = "ripple-circle";
  circle.style.left = (event.clientX - rect.left) + "px";
  circle.style.top = (event.clientY - rect.top) + "px";
  button.appendChild(circle);
  window.setTimeout(() => circle.remove(), 650);
});

document.addEventListener("mousemove", (event) => {
  const card = event.target.closest(".spotlight-card, .actor");
  if (!card) return;
  const rect = card.getBoundingClientRect();
  card.style.setProperty("--mx", (event.clientX - rect.left) + "px");
  card.style.setProperty("--my", (event.clientY - rect.top) + "px");
});

document.addEventListener("click", (event) => {
  const link = event.target.closest("a[target='_blank']");
  if (!link) return;
  const api = desktopApi();
  if (api && typeof api.open_external === "function" && /^https?:\/\//i.test(link.href)) {
    event.preventDefault();
    api.open_external(link.href);
  }
});

/* ============== Motion Primitives Segmented View Switcher ============== */
let activeView = "all";
const viewButtons = [...document.querySelectorAll("#view-switcher .seg-btn")];
const viewSlider = $("view-slider");

function positionSlider(slider, target, offset = 3) {
  if (!slider || !target) return;
  slider.style.width = target.offsetWidth + "px";
  slider.style.transform = `translateX(${target.offsetLeft - offset}px)`;
}

function repositionAllSliders() {
  const activeBtn = viewButtons.find((b) => b.getAttribute("aria-pressed") === "true");
  if (activeBtn) positionSlider(viewSlider, activeBtn, 3);
  const activeTab = tabs.find((tBtn) => tBtn.getAttribute("aria-selected") === "true");
  if (activeTab) positionSlider($("record-tab-slider"), activeTab, 14);
}

function setActiveView(view, scrollTarget = null) {
  activeView = view;
  const content = $("workspace-content");
  content.classList.remove("view-filtered-setup", "view-filtered-monitor", "view-filtered-records");
  if (view !== "all") content.classList.add("view-filtered-" + view);
  for (const btn of viewButtons) {
    const selected = btn.dataset.view === view;
    btn.setAttribute("aria-pressed", String(selected));
    if (selected) positionSlider(viewSlider, btn, 3);
  }
  for (const nav of document.querySelectorAll(".nav-link")) {
    nav.classList.toggle("active", nav.dataset.viewTarget === view);
  }
  if (scrollTarget) {
    const el = $(scrollTarget);
    if (el) el.scrollIntoView({behavior: "smooth", block: "start"});
  }
}

for (const btn of viewButtons) {
  btn.addEventListener("click", () => setActiveView(btn.dataset.view));
}
for (const nav of document.querySelectorAll(".nav-link")) {
  nav.addEventListener("click", (event) => {
    const hash = (nav.getAttribute("href") || "").replace(/^#/, "");
    if (activeView !== "all" && nav.dataset.viewTarget && nav.dataset.viewTarget !== activeView) {
      setActiveView("all");
    }
    if (hash) {
      event.preventDefault();
      const target = $(hash);
      if (target) target.scrollIntoView({behavior: "smooth", block: "start"});
    }
  });
}
window.addEventListener("resize", repositionAllSliders);

function syncRailToggle() {
  const collapsed = Boolean(I18N ? I18N.prefs.railCollapsed : document.body.classList.contains("rail-collapsed"));
  document.body.classList.toggle("rail-collapsed", collapsed);
  const btn = $("toggle-rail");
  if (btn) btn.setAttribute("aria-expanded", String(!collapsed));
}

$("toggle-rail")?.addEventListener("click", () => {
  const next = !document.body.classList.contains("rail-collapsed");
  if (I18N) I18N.setPref("railCollapsed", next);
  else document.body.classList.toggle("rail-collapsed", next);
  syncRailToggle();
  requestAnimationFrame(repositionAllSliders);
  window.setTimeout(repositionAllSliders, 260);
});

/* ============== Constants & State ============== */
const coreRoleKeys = ["main", "literature", "worker", "verifier", "paper"];
const roleKeys = ["main", "coordinator", "literature", "worker", "verifier", "paper"];
const effortKeys = ["", "none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"];
const kinds = {text: "文本", image: "图像", audio: "音频", embedding: "向量", other: "其他"};
const defaultBase = "https://api.openai.com/v1";
const scopes = {partial: "阶段结果", proof: "证明", counterexample: "反例"};
const scopesEn = {partial: "Partial Result", proof: "Proof", counterexample: "Counterexample"};
const scopeLabel = (s) => (I18N?.lang === "en" ? (scopesEn[s] || "Accepted") : (scopes[s] || "已接受"));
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
  engineering_errors: "工程异常次数",
  advice: "主 Agent 建议", next_step: "下一步", size: "工作量", kind: "类别", route: "核验形式", reason: "选择依据",
  metrics: "送审规模", proof_chars: "证明字数", source_count: "核验来源数", dependency_count: "依赖数",
  replay_count: "重放材料数", submission_id: "提交编号", latest_reviews: "最近审查记录",
  worker_rounds: "各路线轮次",
};
const labelsEn = {
  summary: "Summary", findings: "Findings", dead_ends: "Dead Ends",
  open_questions: "Open Questions", verdicts: "Verdicts", next_steps: "Next Steps",
  sources: "Sources", papers: "Papers", citations: "Citations", references: "References", title: "Title",
  authors: "Authors", year: "Year", doi: "DOI", url: "URL", read_status: "Coverage",
  coverage: "Coverage", evidence: "Evidence", relevance: "Relevance", limitations: "Limitations",
  locator: "Locator", locators: "Locators", notes: "Notes", claim: "Claim", query: "Query",
  synthesis: "Literature Synthesis", search_summary: "Search Summary", access: "Access Level", access_detail: "Access Detail",
  identifier: "Identifier", id: "ID", source: "Source", format: "Format", passage_count: "Passages Extracted",
  finding: "Reading Finding", applicability: "Applicability", arxiv_id: "arXiv", round: "Round", curation_error: "Curation Error",
  route_board: "Route & Workload Board", last_work: "Latest Workload", last_fact: "Latest Verified Fact",
  review_due: "Audit Due", last_verdict: "Latest Verdict", unresolved_rounds: "Unresolved Rounds",
  engineering_errors: "Engineering Faults",
  advice: "Main Agent Advice", next_step: "Next Step", size: "Size", kind: "Kind", route: "Review Route", reason: "Routing Reason",
  metrics: "Submission Metrics", proof_chars: "Proof Chars", source_count: "Sources", dependency_count: "Dependencies",
  replay_count: "Replay Artifacts", submission_id: "Submission ID", latest_reviews: "Latest Reviews",
  worker_rounds: "Worker Rounds",
};
const fieldLabel = (key) => (I18N?.lang === "en" ? (labelsEn[key] || key.replaceAll("_", " ")) : (labels[key] || key.replaceAll("_", " ")));
const active = (status) => ["queued", "running", "stopping", "pausing"].includes(status);
const literatureCoverage = {
  public_full_text_passages: "已阅读正文片段",
  web_source_cited_partial: "已查阅网页",
  public_text_extracted_no_passage_cited: "已提取正文，暂无可定位结论",
  web_only_unconfirmed: "仍待核查",
};
const literatureCoverageEn = {
  public_full_text_passages: "Full-text passages read",
  web_source_cited_partial: "Web page consulted",
  public_text_extracted_no_passage_cited: "Text extracted (no cited passage)",
  web_only_unconfirmed: "Unconfirmed web metadata",
};
const coverageLabel = (val) => (I18N?.lang === "en" ? (literatureCoverageEn[val] || val) : (literatureCoverage[val] || val));
const EVENT_FILTERS = ["all", "submission", "review", "error"];
const EVENT_CAP = 350;

const roleLabel = (role) => (I18N ? I18N.roleLabel(role) : role);
const statusLabel = (code) => (I18N ? I18N.statusLabel(code) : code);
const effortLabel = (val) => (I18N ? I18N.effortLabel(val) : val);

let models = [];
let suggested = {};
let modelKey = "";
let modelBase = "";
let chatgptReference = "";
let chatgptConnecting = false;
let apiBeforeChatGPT = null;
let searchModels = [];
let searchKey = "";
let searchBase = "";
let templates;
let runId = null;
let runStatus = "idle";
let lastSnapshot = null;
let cursor = 0;
let eventCounts = {all: 0, submission: 0, review: 0, error: 0};
let eventsByFilter = {all: [], submission: [], review: [], error: []};
let eventFilter = "all";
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
let savedCredentials = [];
let taskEditedByUser = false;
let taskMode = "edit";
let taskExpanded = false;
let dismissedVaultSave = {main: "", search: ""};

const guidanceTypes = {
  clue: ["补充线索", "Worker 自行判断是否采用，使用前须重新验证。"],
  information: ["补充信息", "作为用户给定的数学前提，可直接引用。"],
  suggestion: ["研究建议", "Worker 优先评估，遇到障碍时可说明理由。"],
  direction: ["调整方向", "Worker 下一轮按指示调整路线，若与原任务冲突则说明。"],
};
const guidanceTypesEn = {
  clue: ["Clue", "Workers decide whether to use it and must independently verify before citing."],
  information: ["Given Premise", "Treated as a user-supplied mathematical premise usable directly."],
  suggestion: ["Suggestion", "Workers prioritize evaluating this route and explain any obstacles."],
  direction: ["Redirect", "Workers pivot to this instruction next round, noting any conflict with the task."],
};

function node(tag, className, text) {
  const result = document.createElement(tag);
  if (className) result.className = className;
  if (text !== undefined) result.textContent = text;
  return result;
}

function agentDisplayText(text) {
  return String(text || "").replace(/子\s*Agent/g, "Agent")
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
  const options = payload === undefined ? {} : {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(payload),
  };
  const response = await fetch(path, {...options, cache: "no-store"});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "本地服务请求失败 (" + response.status + ")");
  return data;
}

function option(value, label) {
  const el = node("option", null, label);
  el.value = value;
  return el;
}

function setKpiValue(id, value) {
  const el = $(id);
  if (!el) return;
  const text = String(value);
  if (el.textContent !== text) {
    el.textContent = text;
    el.classList.remove("bump");
    void el.offsetWidth;
    el.classList.add("bump");
  }
}

/* ============== VS Code-Style Markdown + KaTeX Editor & Live Preview ============== */
let previewTimer = null;
function renderTaskPreview() {
  const preview = $("task-preview");
  if (!preview || !MD) return;
  preview.innerHTML = MD.render($("task-text").value);
}

function scheduleTaskPreview() {
  clearTimeout(previewTimer);
  previewTimer = window.setTimeout(renderTaskPreview, 90);
}

function setTaskMode(mode) {
  taskMode = mode;
  const wb = $("md-workbench");
  wb.dataset.mode = mode;
  for (const btn of document.querySelectorAll("#md-mode-group .md-mode-btn")) {
    btn.setAttribute("aria-pressed", String(btn.dataset.mdMode === mode));
  }
  if (mode === "split" && !taskExpanded) {
    setTaskExpanded(true);
  }
  if (mode !== "edit") renderTaskPreview();
}

function setTaskExpanded(expanded) {
  taskExpanded = expanded;
  $("setup-grid").classList.toggle("task-expanded", expanded);
  const btn = $("toggle-task-expand");
  btn.setAttribute("aria-pressed", String(expanded));
  const outIcon = btn.querySelector(".expand-icon-out");
  const inIcon = btn.querySelector(".expand-icon-in");
  if (outIcon) outIcon.hidden = expanded;
  if (inIcon) inIcon.hidden = !expanded;
  const labelEl = $("toggle-task-expand-label");
  if (labelEl) labelEl.textContent = expanded ? t("mdCollapse") : t("mdExpand");
}

for (const btn of document.querySelectorAll("#md-mode-group .md-mode-btn")) {
  btn.addEventListener("click", () => setTaskMode(btn.dataset.mdMode));
}
$("toggle-task-expand").addEventListener("click", () => setTaskExpanded(!taskExpanded));

// Synchronized scroll from Markdown editor -> Live Preview in Split Mode
$("task-text").addEventListener("scroll", () => {
  if (taskMode !== "split") return;
  const ta = $("task-text");
  const prev = $("task-preview");
  const maxSrc = ta.scrollHeight - ta.clientHeight;
  if (maxSrc <= 0) return;
  const ratio = ta.scrollTop / maxSrc;
  prev.scrollTop = ratio * (prev.scrollHeight - prev.clientHeight);
});

// Formatting Toolbar (VS Code shortcuts)
function applyMarkdownFormat(kind) {
  const ta = $("task-text");
  const start = ta.selectionStart;
  const end = ta.selectionEnd;
  const selected = ta.value.slice(start, end);
  let insert = "";
  let cursorShift = 0;

  if (kind === "h1") {
    insert = `# ${selected || "Topic Title"}`;
    cursorShift = insert.length;
  } else if (kind === "h2") {
    insert = `## ${selected || "Section Heading"}`;
    cursorShift = insert.length;
  } else if (kind === "bold") {
    insert = `**${selected || "重要术语"}**`;
    cursorShift = selected ? insert.length : insert.length - 2;
  } else if (kind === "italic") {
    insert = `*${selected || "强调内容"}*`;
    cursorShift = selected ? insert.length : insert.length - 1;
  } else if (kind === "inline-math") {
    insert = `\\(${selected || "x \\in \\mathbb{R}"}\\)`;
    cursorShift = selected ? insert.length : insert.length - 2;
  } else if (kind === "block-math") {
    insert = `\n$$\n${selected || "T(r) = \\int_1^r \\frac{n(t)}{t}\\,dt"}\n$$\n`;
    cursorShift = insert.length - 4;
  } else if (kind === "table") {
    insert = `\n| 阶段 | 研究对象 | 交付目标 |\n| :--- | :--- | :--- |\n| (A) 基线 | 特殊情形 | 复核已知界 |\n| (B) 主目标 | 完整参数域 | 严格证明或反例 |\n`;
    cursorShift = insert.length;
  } else if (kind === "list") {
    insert = selected
      ? selected.split("\n").map((l) => "- " + l).join("\n")
      : "- **(A) 阶段目标。** 说明局部引理或退化分支。";
    cursorShift = insert.length;
  }

  ta.setRangeText(insert, start, end, "end");
  ta.selectionStart = ta.selectionEnd = start + cursorShift;
  ta.focus();
  taskEditedByUser = true;
  updateCount();
  scheduleTaskPreview();
}

for (const btn of document.querySelectorAll(".md-tool-btn")) {
  btn.addEventListener("click", () => applyMarkdownFormat(btn.dataset.mdInsert));
}

function loadStandardSkeleton(announce = true) {
  if (!MD) return;
  const text = MD.skeleton(I18N ? I18N.lang : "zh");
  $("task-text").value = text;
  $("task-note").textContent = t("taskNoteSkeleton");
  taskEditedByUser = false;
  updateCount();
  renderTaskPreview();
  if (announce) notify(I18N?.lang === "en" ? "Standard task skeleton restored." : "已恢复标准任务书骨架。");
}

$("load-skeleton").addEventListener("click", () => loadStandardSkeleton(true));

/* ============== Browser-Style Encrypted Credential Vault ============== */
function isManagedToken(key) {
  return key.startsWith("@syzygy-vault:") || key.startsWith("@syzygy-chatgpt:") || key === "@research-agent-local";
}

function hostGuess(base) {
  try {
    return new URL(base || defaultBase).hostname || base || "api.openai.com";
  } catch {
    return base || "API";
  }
}

function vaultPrefix(scope) {
  return scope === "search" ? "search" : "main";
}

function vaultFieldIds(scope) {
  return scope === "search"
    ? {base: "search-base", key: "search-key", menu: "search-vault-menu", btn: "open-search-vault",
      count: "search-vault-count", saveBar: "search-vault-save", label: "search-vault-label"}
    : {base: "api-base", key: "api-key", menu: "main-vault-menu", btn: "open-main-vault",
      count: "main-vault-count", saveBar: "main-vault-save", label: "main-vault-label"};
}

function closeVaultMenus() {
  for (const scope of ["main", "search"]) {
    const ids = vaultFieldIds(scope);
    $(ids.menu).hidden = true;
    $(ids.btn).setAttribute("aria-expanded", "false");
  }
}

function updateVaultSavePrompt(scope) {
  const ids = vaultFieldIds(scope);
  const rawKey = $(ids.key).value.trim();
  const rawBase = $(ids.base).value.trim();
  const sig = rawBase + "|" + rawKey;
  const shouldShow = rawKey.length >= 10
    && !isManagedToken(rawKey)
    && dismissedVaultSave[scope] !== sig
    && !(scope === "main" && chatgptReference);
  const bar = $(ids.saveBar);
  bar.hidden = !shouldShow;
  if (shouldShow && !$(ids.label).value.trim()) {
    const suffix = scope === "search" ? (I18N?.lang === "en" ? "Search" : "检索") : (I18N?.lang === "en" ? "Primary" : "主力");
    $(ids.label).value = `${hostGuess(rawBase)} · ${suffix}`;
  }
}

function renderVaultMenus() {
  for (const scope of ["main", "search"]) {
    const ids = vaultFieldIds(scope);
    const preferred = savedCredentials.filter((c) => c.scope === scope);
    const others = savedCredentials.filter((c) => c.scope !== scope);
    const ordered = [...preferred, ...others];
    $(ids.count).textContent = String(preferred.length);
    const menu = $(ids.menu);
    if (!ordered.length) {
      menu.replaceChildren(node("div", "vault-empty", t("vaultEmpty")));
      continue;
    }
    const items = ordered.map((entry) => {
      const row = node("div", "vault-item");
      const mainBtn = node("button", "vault-item-main");
      mainBtn.type = "button";
      const scopeTag = entry.scope === scope ? "" : (entry.scope === "search" ? " [检索]" : " [主线路]");
      mainBtn.append(
        node("strong", null, entry.label + scopeTag),
        node("span", "vault-item-meta", `${entry.base_url} · ${entry.key_hint}`)
      );
      mainBtn.addEventListener("click", () => {
        if (scope === "main" && chatgptReference) {
          showChatGPTConnection({connected: false});
          request("/api/chatgpt/use-api", {}).catch(() => {});
        }
        $(ids.base).value = entry.base_url;
        $(ids.key).value = entry.token;
        $(ids.key).title = `${entry.label} (${entry.key_hint})`;
        $(ids.saveBar).hidden = true;
        if (scope === "main") resetModels();
        else resetSearchModels();
        closeVaultMenus();
        notify(t("vaultFilledNotice") + ` (${entry.label})`);
      });
      const delBtn = node("button", "vault-item-del", "×");
      delBtn.type = "button";
      delBtn.title = t("deleteBtn");
      delBtn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        try {
          const res = await request("/api/credentials/delete", {id: entry.id});
          savedCredentials = res.credentials || [];
          if ($(ids.key).value.trim() === entry.token) $(ids.key).value = "";
          renderVaultMenus();
          notify(t("vaultDeletedNotice"));
        } catch (err) {
          notify(err.message, true);
        }
      });
      row.append(mainBtn, delBtn);
      return row;
    });
    menu.replaceChildren(...items);
  }
}

async function loadSavedCredentials() {
  try {
    const data = await request("/api/credentials");
    savedCredentials = Array.isArray(data.credentials) ? data.credentials : [];
    renderVaultMenus();
  } catch {
    // Graceful fallback in browser smoke test fixtures without /api/credentials.
  }
}

async function saveCurrentCredential(scope) {
  const ids = vaultFieldIds(scope);
  const base = $(ids.base).value.trim() || (scope === "search" ? searchBaseValue() : baseValue());
  const key = $(ids.key).value.trim();
  const label = $(ids.label).value.trim();
  if (!key) {
    $(ids.key).focus();
    return;
  }
  try {
    const res = await request("/api/credentials", {scope, base_url: base, api_key: key, label});
    savedCredentials = res.credentials || [];
    if (res.credential?.token) {
      $(ids.base).value = res.credential.base_url;
      $(ids.key).value = res.credential.token;
      $(ids.key).title = `${res.credential.label} (${res.credential.key_hint})`;
    }
    $(ids.label).value = "";
    $(ids.saveBar).hidden = true;
    renderVaultMenus();
    notify(t("vaultSavedNotice"));
  } catch (err) {
    notify(err.message, true);
  }
}

for (const scope of ["main", "search"]) {
  const ids = vaultFieldIds(scope);
  $(ids.btn).addEventListener("click", (ev) => {
    ev.stopPropagation();
    const menu = $(ids.menu);
    const willOpen = menu.hidden;
    closeVaultMenus();
    if (willOpen) {
      renderVaultMenus();
      menu.hidden = false;
      $(ids.btn).setAttribute("aria-expanded", "true");
    }
  });
  // Browser-like autofill popup on clicking empty key/base field when saved entries exist
  for (const fieldId of [ids.base, ids.key]) {
    $(fieldId).addEventListener("focus", () => {
      if (!$(fieldId).value.trim() && savedCredentials.length && !(scope === "main" && chatgptReference)) {
        closeVaultMenus();
        renderVaultMenus();
        $(ids.menu).hidden = false;
        $(ids.btn).setAttribute("aria-expanded", "true");
      }
    });
  }
  $(`save-${vaultPrefix(scope)}-vault`).addEventListener("click", () => saveCurrentCredential(scope));
  $(`dismiss-${vaultPrefix(scope)}-vault`).addEventListener("click", () => {
    dismissedVaultSave[scope] = $(ids.base).value.trim() + "|" + $(ids.key).value.trim();
    $(ids.saveBar).hidden = true;
  });
}

document.addEventListener("click", (event) => {
  if (!event.target.closest(".vault-trigger-wrap") && !event.target.closest("#api-base") && !event.target.closest("#api-key")
      && !event.target.closest("#search-base") && !event.target.closest("#search-key")) {
    closeVaultMenus();
  }
});

/* ============== Searchable Model Picker Combobox ============== */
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
    const opt = index >= 0 && menu.children[index];
    if (!opt) {
      input.removeAttribute("aria-activedescendant");
      return;
    }
    opt.classList.add("active-option");
    input.setAttribute("aria-activedescendant", opt.id);
    if (scroll) {
      const top = opt.offsetTop;
      const bottom = top + opt.offsetHeight;
      if (top < menu.scrollTop) menu.scrollTop = top;
      else if (bottom > menu.scrollTop + menu.clientHeight) menu.scrollTop = bottom - menu.clientHeight;
    }
  }

  function positionMenu() {
    if (menu.hidden) return;
    const rect = input.getBoundingClientRect();
    const pad = 10;
    const gap = 5;
    const spaceBelow = window.innerHeight - rect.bottom - pad;
    const spaceAbove = rect.top - pad;
    const flipUp = spaceBelow < 230 && spaceAbove > spaceBelow;
    menu.classList.toggle("open-up", flipUp);
    const width = Math.min(window.innerWidth - pad * 2, Math.max(rect.width, 220));
    const left = Math.max(pad, Math.min(rect.left, window.innerWidth - width - pad));
    menu.style.left = left + "px";
    menu.style.width = width + "px";
    if (flipUp) {
      menu.style.top = "auto";
      menu.style.bottom = Math.max(pad, window.innerHeight - rect.top + gap) + "px";
      menu.style.maxHeight = Math.min(280, Math.max(120, spaceAbove - gap)) + "px";
    } else {
      menu.style.bottom = "auto";
      menu.style.top = (rect.bottom + gap) + "px";
      menu.style.maxHeight = Math.min(280, Math.max(120, spaceBelow - gap)) + "px";
    }
  }

  function renderOptions() {
    const query = input.value.trim().toLocaleLowerCase();
    matches = items.filter((item) => !query || (item.value && item.label.toLocaleLowerCase().includes(query)));
    const options = matches.map((item, index) => {
      const opt = node("div", "model-option", item.label);
      opt.id = menu.id + "-" + index;
      opt.dataset.index = index;
      opt.setAttribute("role", "option");
      opt.setAttribute("aria-selected", String(item.value === selected));
      return opt;
    });
    const empty = node("div", "model-empty", I18N?.lang === "en" ? "No matching models" : "没有匹配的模型");
    empty.setAttribute("role", "status");
    menu.replaceChildren(...(options.length ? options : [empty]));
    menu.scrollTop = 0;
    activeIndex = -1;
    const current = matches.findIndex((item) => item.value === selected);
    setActive(matches.length ? Math.max(0, current) : -1);
    positionMenu();
  }

  function open() {
    if (!menu.hidden || input.disabled) return;
    input.placeholder = items.find((item) => item.value === selected)?.label || placeholder;
    input.value = "";
    menu.hidden = false;
    input.setAttribute("aria-expanded", "true");
    renderOptions();
    window.addEventListener("scroll", positionMenu, true);
    window.addEventListener("resize", positionMenu);
  }

  function close() {
    menu.hidden = true;
    menu.classList.remove("open-up");
    window.removeEventListener("scroll", positionMenu, true);
    window.removeEventListener("resize", positionMenu);
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    input.placeholder = placeholder;
    input.value = selected ? (items.find((item) => item.value === selected)?.label || "") : "";
    input.title = input.value || placeholder;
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
    const opt = event.target.closest(".model-option");
    if (opt) choose(Number(opt.dataset.index));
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
const roleTitleEls = {};
for (const role of roleKeys) {
  const row = node("div", role === "coordinator" ? "role-row role-coordinator" : "role-row");
  const title = node("label", null, roleLabel(role));
  title.htmlFor = "model-" + role;
  roleTitleEls[role] = title;
  const model = modelPicker(title.htmlFor, roleLabel(role) + "模型", () => syncCapability(role));
  modelPickers[role] = model;
  const capability = node("span", "capability");
  capability.id = "capability-" + role;
  capability.setAttribute("aria-live", "polite");
  const effort = node("select");
  effort.id = "effort-" + role;
  effort.setAttribute("aria-label", roleLabel(role) + "推理强度");
  effort.append(...effortKeys.map((value) => option(value, effortLabel(value))));
  row.append(title, model.box, capability, effort);
  $("role-table").append(row);
}

const searchPicker = modelPicker("search-model", "备用通道模型", () => {
  syncCapability("literature");
  syncCapability("coordinator");
});
const inheritedSearch = () => ({
  value: "",
  label: I18N?.lang === "en" ? "Disabled (Primary channel only)" : "不启用备用通道（仅使用主通道）",
});
searchPicker.setOptions([], {hint: inheritedSearch().label, disabled: true});
$("search-model-picker").replaceWith(searchPicker.box);

const modelOf = (id) => models.find((item) => item.id === id);

function describeRole(role, entry) {
  const en = I18N?.lang === "en";
  if (!entry) {
    if (role === "coordinator") return [en ? "Optional" : "留空自选", "missing"];
    return [en ? "Not selected" : "未选择模型", "missing"];
  }
  const caps = entry.capabilities || {};
  if (entry.kind !== "text") return [kinds[entry.kind] || "Other", "bad"];
  if (caps.responses === false) return [en ? "No Responses" : "不支持 Responses", "bad"];
  if (role === "literature") {
    if (caps.web === true) return [en ? "Web Search ✓" : "网页检索 ✓", "good"];
    if (caps.web === false) return [en ? "No Web · Text only" : "无网页检索 · 仅读正文", "warn"];
    return [en ? "Web Search ?" : "网页检索 ?", "warn"];
  }
  if (caps.responses === true) return ["Responses ✓", "good"];
  return ["Responses ?", "warn"];
}

function syncCapability(role) {
  const entry = modelOf(modelPickers[role].value);
  const backupEntry = searchModels.find((item) => item.id === searchPicker.value);
  const en = I18N?.lang === "en";
  let text, level, tooltip;
  if (role === "literature" && backupEntry) {
    const primaryHasWeb = entry?.capabilities?.web === true;
    const backupHasWeb = backupEntry.capabilities?.web === true;
    text = primaryHasWeb
      ? (en ? "Web + Backup ✓" : "主+备检索 ✓")
      : backupHasWeb ? (en ? "Backup Web ✓" : "备用联网 ✓") : (en ? "Backup Web ?" : "备用联网 ?");
    level = (primaryHasWeb || backupHasWeb) ? "good" : "warn";
    tooltip = primaryHasWeb
      ? "主通道支持联网检索，备用通道将在主通道不可用时自动兜底。"
      : "主通道无联网能力时，文献联网检索与网页读取自动走备用 API 通道。";
  } else if (role === "coordinator" && entry && backupEntry) {
    text = en ? "Primary + Backup ✓" : "主+备通道 ✓";
    level = "good";
    tooltip = "统筹 Agent 默认走主通道；主通道断联时自动切换至备用 API 通道保持自愈与告警在线。";
  } else {
    [text, level] = describeRole(role, entry);
    tooltip = role === "coordinator" && !entry
      ? "留空则不调用统筹模型（仅启用确定性兜底）；请按需自选模型。"
      : entry?.notes?.length ? entry.notes.join("\n") : text;
  }
  const element = $("capability-" + role);
  element.textContent = text;
  element.dataset.level = level;
  element.title = tooltip;
  const effort = $("effort-" + role);
  const gpt = /^(?:openai\/)?gpt-/i.test(entry?.id || "");
  const supported = Array.isArray(entry?.reasoning_efforts) ? entry.reasoning_efforts : null;
  for (const item of effort.options) {
    const extra = item.value === "ultra";
    item.hidden = extra && !gpt;
    item.disabled = item.hidden || Boolean(item.value && supported && !supported.includes(item.value));
  }
  if ([...effort.options].some(item => item.selected && item.disabled)) effort.value = "";
  if (entry && entry.capabilities?.reasoning === false) {
    effort.value = "";
    effort.disabled = true;
  } else {
    effort.disabled = false;
  }
}

function showModels() {
  const en = I18N?.lang === "en";
  const texts = models.filter((item) => item.kind === "text");
  const others = models.filter((item) => item.kind !== "text");
  $("model-count").hidden = !models.length;
  $("model-count").textContent = en ? `${models.length} models · ${texts.length} text` : `${models.length} 个模型 · 文本 ${texts.length}`;
  const supported = texts.filter((item) => item.capabilities?.responses !== false);
  const preferred = supported.find((item) => /^gpt-6(?:-[a-z]+)?$/.test(item.id))
    || supported.find((item) => /^gpt-5(?:\.\d+)?$/.test(item.id))
    || supported.find((item) => /^gpt-4o$/.test(item.id))
    || supported.find((item) => item.capabilities?.responses === true)
    || supported[0];
  for (const role of roleKeys) {
    const picker = modelPickers[role];
    const previous = picker.value;
    const usable = texts.map((item) => {
      const notes = item.capabilities?.web === false && role === "literature" ? (en ? " (no web)" : "（无网页检索）") : "";
      return {value: item.id, label: (item.display_name ? item.display_name + " · " : "") + item.id + notes};
    });
    const rest = others.map((item) => ({value: item.id, label: item.id + "（" + (kinds[item.kind] || "其他") + "）"}));
    if (role === "coordinator") {
      // Never auto-assign a default Coordinator model; leave empty for the user to choose explicitly.
      const noneOpt = {value: "", label: en ? "Disabled (leave blank · deterministic fallback)" : "不启用（留空 · 仅确定性兜底）"};
      const value = models.some((item) => item.id === previous) ? previous : "";
      picker.setOptions(models.length ? [noneOpt, ...usable, ...rest] : [], {
        value,
        hint: models.length ? (en ? "Optional · Select Coordinator model" : "默认留空 · 请自行选择统筹模型") : (en ? "Discover models first" : "请先识别模型"),
        disabled: !models.length,
      });
    } else {
      const target = suggested[role] || preferred?.id || "";
      const value = models.some((item) => item.id === previous) ? previous
        : models.some((item) => item.id === target) ? target : "";
      picker.setOptions([...usable, ...rest], {
        value,
        hint: models.length ? (en ? "Select or search model" : "选择或搜索模型") : (en ? "Discover models first" : "请先识别模型"),
        disabled: !models.length,
      });
    }
    syncCapability(role);
  }
}

function baseValue() {
  return $("api-base").value.trim() || defaultBase;
}

function showChatGPTConnection(data) {
  const button = $("connect-chatgpt");
  if (data.connected && data.reference) {
    if (!chatgptReference) apiBeforeChatGPT = {base: $("api-base").value, key: $("api-key").value};
    const changed = $("api-key").value !== data.reference || baseValue() !== data.base_url;
    chatgptReference = data.reference;
    $("api-base").value = data.base_url;
    $("api-key").value = data.reference;
    $("api-key").title = "通过本机保存的 ChatGPT 登录连接，无需填写 API Key";
    $("main-vault-save").hidden = true;
    button.textContent = t("connectedChatGPT");
    button.setAttribute("aria-pressed", "true");
    $("key-description").textContent = t("keyHelpChatGPT");
    if (changed) resetModels();
  } else {
    chatgptReference = "";
    button.textContent = t("connectChatGPT");
    button.setAttribute("aria-pressed", "false");
    $("key-description").textContent = t("keyHelpDefault");
  }
}

$("connect-chatgpt").addEventListener("click", async () => {
  if (chatgptConnecting) return;
  const button = $("connect-chatgpt");
  if (chatgptReference) {
    try {
      await request("/api/chatgpt/use-api", {});
      $("api-base").value = apiBeforeChatGPT?.base || "";
      $("api-key").value = apiBeforeChatGPT?.key || "";
      $("api-key").title = "";
      showChatGPTConnection({connected: false});
      apiBeforeChatGPT = null;
      resetModels();
      notify("已切回 API 连接。研究记录中的 ChatGPT 连接仍保留，可再次连接原账号。");
    } catch (error) { notify(error.message, true); }
    return;
  }
  const api = desktopApi();
  let popup = null;
  if (!api || typeof api.open_external !== "function") {
    popup = window.open("about:blank", "_blank");
    if (!popup) { notify("请允许此本机页面打开登录窗口，再点击连接。", true); return; }
    popup.opener = null;
  }
  chatgptConnecting = true;
  button.disabled = true;
  button.textContent = t("waitingChatGPT");
  try {
    const login = await request("/api/chatgpt/connect", {});
    const url = new URL(login.url);
    if (url.origin !== "https://auth.openai.com") throw new Error("登录地址无效。");
    if (api && typeof api.open_external === "function") await api.open_external(url.href);
    else if (popup) popup.location.href = url.href;
    notify("请在系统浏览器打开的 OpenAI 登录页授权 Syzygy 使用 ChatGPT 套餐，然后回到此窗口。");
    const deadline = Date.now() + 310000;
    while (Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 1000));
      const data = await request("/api/chatgpt/status");
      if (data.login_status === "failed") throw new Error(data.error || "连接未完成，请重试。");
      if (data.login_status === "completed" && data.connected) {
        showChatGPTConnection(data);
        notify("已连接 ChatGPT。后续请求将使用套餐额度；请点击“识别模型”继续。");
        return;
      }
      if (!data.pending && data.login_status !== "completed") break;
    }
    throw new Error("登录等待已结束，请点击连接重试。");
  } catch (error) {
    notify("ChatGPT 连接未完成。 " + error.message, true);
  } finally {
    chatgptConnecting = false;
    button.disabled = false;
    if (!chatgptReference) showChatGPTConnection({connected: false});
    try { if (popup && !popup.closed && popup.location.href === "about:blank") popup.close(); } catch {}
  }
});

function changedChatGPTFields() {
  if (chatgptReference && ($("api-key").value.trim() !== chatgptReference || baseValue() !== defaultBase)) {
    showChatGPTConnection({connected: false});
    request("/api/chatgpt/use-api", {}).catch(() => {});
  }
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
  $("fetch-models").textContent = probe ? t("probingModels") : t("fetchingModels");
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
    updateVaultSavePrompt("main");
    if (!models.length) {
      notify("此密钥在该地址下没有可见模型。", true);
      return;
    }
    const texts = models.filter((item) => item.kind === "text").length;
    const web = models.filter((item) => item.capabilities?.web === true).length;
    notify(`已识别 ${models.length} 个模型（文本 ${texts}，可网页检索 ${web}）。地址 ${resolved}。`);
  } catch (error) {
    notify("无法识别模型。 " + error.message, true);
  } finally {
    $("fetch-models").disabled = false;
    $("fetch-models").textContent = t("fetchModels");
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
  const en = I18N?.lang === "en";
  const previous = searchPicker.value;
  const usable = searchModels.filter((item) => item.kind === "text" && item.capabilities?.responses !== false);
  const web = usable.filter((item) => item.capabilities?.web === true);
  const others = usable.filter((item) => item.capabilities?.web !== true);
  const list = [...web, ...others];
  const value = list.some((item) => item.id === previous) ? previous
    : (web.find((item) => item.id === "deepseek-flash") || web[0] || list[0])?.id || "";
  const inh = inheritedSearch();
  searchPicker.setOptions([inh, ...list.map((item) => ({
    value: item.id, label: item.id + (item.capabilities?.web === true ? (en ? " (Web ✓)" : "（网页检索 ✓）") : ""),
  }))], {value, hint: inh.label, disabled: !list.length});
  $("search-status").textContent = list.length
    ? (en
      ? `Found ${list.length} backup models (${web.length} web-capable). Used for web search fallback & Coordinator failover.`
      : `已识别 ${list.length} 个备用候选模型（其中 ${web.length} 个支持网页检索），将用于联网兜底与统筹断联备用。`)
    : (en ? "No backup model discovered yet; primary API channel will be used." : "尚未识别备用模型，当前仅使用主 API 通道。");
  $("search-status").dataset.level = list.length ? "good" : "";
  syncCapability("literature");
  syncCapability("coordinator");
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
    notify(I18N?.lang === "en" ? "Please enter Backup API Key." : "请填写备用 API Key。", true);
    $("search-key").focus();
    return;
  }
  $("fetch-search-models").disabled = true;
  $("fetch-search-models").textContent = t("fetchingModels");
  $("search-status").textContent = I18N?.lang === "en" ? "Discovering backup models…" : "正在识别备用模型…";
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
    updateVaultSavePrompt("search");
  } catch (error) {
    searchModels = [];
    searchKey = "";
    searchBase = "";
    showSearchModels();
    $("search-status").textContent = "无法识别检索模型。 " + error.message;
    $("search-status").dataset.level = "bad";
  } finally {
    $("fetch-search-models").disabled = false;
    $("fetch-search-models").textContent = t("fetchSearchModels");
  }
}

$("fetch-search-models").addEventListener("click", loadSearchModels);
$("search-base").addEventListener("input", () => { resetSearchModels(); updateVaultSavePrompt("search"); });
$("search-key").addEventListener("input", () => { resetSearchModels(); updateVaultSavePrompt("search"); });
$("search-key").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !$("fetch-search-models").disabled) loadSearchModels();
});

$("api-key").addEventListener("input", () => {
  changedChatGPTFields();
  if ($("api-key").value.trim() !== modelKey) resetModels();
  if (!$("search-key").value.trim()) resetSearchModels();
  updateVaultSavePrompt("main");
});
$("api-base").addEventListener("input", () => {
  changedChatGPTFields();
  if (baseValue() !== (modelBase || defaultBase)) resetModels();
  if (!$("search-base").value.trim()) resetSearchModels();
  updateVaultSavePrompt("main");
});
$("api-key").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !$("fetch-models").disabled) loadModels();
});
$("fetch-models").addEventListener("click", loadModels);

/* ============== Task Input & File Import ============== */
function updateCount() {
  const n = $("task-text").value.length.toLocaleString(I18N?.lang === "en" ? "en-US" : "zh-CN");
  $("task-count").textContent = I18N?.lang === "en" ? `${n} chars` : `${n} 字符`;
}

function setTask(value, source) {
  $("task-text").value = value;
  $("task-note").textContent = source;
  taskEditedByUser = true;
  updateCount();
  renderTaskPreview();
  notify(I18N?.lang === "en" ? "Task book loaded." : "任务书已载入。");
}

$("task-text").addEventListener("input", () => {
  taskEditedByUser = true;
  updateCount();
  scheduleTaskPreview();
});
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
      setTask(text, I18N?.lang === "en" ? "Sample Task Book" : "示例任务书");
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

/* ============== Status, Orb & Hero KPI Sync ============== */
function setStatus(status) {
  runStatus = status;
  const label = statusLabel(status);
  const runPill = $("run-status");
  runPill.textContent = label;
  runPill.dataset.status = status;

  const orbBadge = $("orb-badge");
  if (orbBadge) {
    orbBadge.dataset.status = status;
    $("orb-status-text").textContent = label;
  }
  $("hero-verified-seal").hidden = status !== "completed";

  $("start-run").disabled = startPending || resumePending || (runId !== null && active(status));
  $("stop-run").hidden = runId === null || !active(status);
  $("stop-run").disabled = stopPending || status === "stopping";
  $("pause-run").hidden = !runId || !pauseSupported || !active(status) || status === "stopping";
  $("pause-run").disabled = pausePending || status === "pausing";
  $("pause-options").hidden = !runId || !fastPauseSupported || !active(status) || status === "stopping";
  $("pause-mode").disabled = pausePending || status === "pausing";
  $("pause-run").textContent = status === "pausing" ? t("pausingBtn")
    : fastPauseSupported && $("pause-mode").value === "quick" ? t("pauseBtnQuick") : t("pauseBtnFinish");
  $("resume-run").hidden = !runId || !resumable;
  $("resume-run").disabled = resumePending || startPending;
  $("resume-options").hidden = !runId || !resumable;
  $("resume-run").textContent = resumePending ? t("resumingBtn") : t("resumeBtn");

  $("workspace-content").classList.toggle("mode-run", Boolean(runId));
  syncDesktopChrome();
}

function updateHeroMetrics(data) {
  const en = I18N?.lang === "en";
  if (!data || !runId) {
    $("crumb-title").textContent = t("crumbDefault");
    $("hero-title").textContent = t("heroTitleDefault");
    $("hero-tags").hidden = true;
    $("hero-tags").replaceChildren();
    $("hero-subtitle").textContent = t("heroSubtitleDefault");
    $("hero-stage-headline").hidden = true;
    $("hero-stage-headline").textContent = "";
    $("hero-formal-details").hidden = true;
    $("hero-formal-details").open = false;
    $("hero-formal-body").replaceChildren();
    setKpiValue("kpi-rounds", "0");
    $("kpi-rounds-sub").textContent = t("kpiWaiting");
    setKpiValue("kpi-facts", "0");
    $("kpi-facts-sub").textContent = t("kpiIndependentPass");
    setKpiValue("kpi-routes", "0");
    $("kpi-routes-sub").textContent = t("kpiDagSchedule");
    setKpiValue("kpi-paper", t("kpiPaperWait"));
    $("kpi-paper-sub").textContent = "LaTeX / PDF";
    return;
  }

  const display = data.display || {};
  const localized = (en ? display.en : display.zh) || display;
  const title = localized.title || display.title || data.title || data.id;
  $("crumb-title").textContent = title;
  $("hero-title").textContent = title;

  const tags = Array.isArray(localized.tags) ? localized.tags.filter(Boolean)
    : Array.isArray(display.tags) ? display.tags.filter(Boolean) : [];
  $("hero-tags").hidden = !tags.length;
  $("hero-tags").replaceChildren(...tags.map((tag) => node("span", "hero-tag", String(tag))));

  const subtitleSource = localized.subtitle_md || display.subtitle_md || data.plan?.target || "";
  if (subtitleSource && MD?.renderMathText) {
    $("hero-subtitle").innerHTML = MD.renderMathText(subtitleSource);
  } else {
    $("hero-subtitle").textContent = subtitleSource || t("heroSubtitleActive");
  }

  const stageHeadline = localized.stage_headline || display.stage_headline || "";
  $("hero-stage-headline").hidden = !stageHeadline;
  $("hero-stage-headline").textContent = stageHeadline;

  const formalTarget = display.formal_target || data.plan?.target || "";
  const showFormal = Boolean(formalTarget && formalTarget.length > 60);
  $("hero-formal-details").hidden = !showFormal;
  if (showFormal) {
    if (MD?.renderMathText) {
      $("hero-formal-body").innerHTML = MD.renderMathText(formalTarget);
    } else {
      $("hero-formal-body").textContent = formalTarget;
    }
  }

  const wr = data.worker_rounds || {};
  const roundNums = Object.values(wr).filter(Number.isInteger);
  const maxRound = roundNums.length ? Math.max(...roundNums) : (Number.isInteger(data.round) ? data.round : 0);
  const totalRounds = roundNums.reduce((a, b) => a + b, 0);
  setKpiValue("kpi-rounds", en ? `R${maxRound}` : `${maxRound} 轮`);
  $("kpi-rounds-sub").textContent = roundNums.length > 1
    ? (en ? `${totalRounds} total rounds` : `共 ${totalRounds} 轮推进`)
    : statusLabel(data.status);

  const factsCount = (data.facts || []).length;
  setKpiValue("kpi-facts", en ? String(factsCount) : `${factsCount} 条`);
  const shortOutcome = data.outcome?.id ? data.outcome.id.replace("worker-", "w") : "";
  $("kpi-facts-sub").textContent = shortOutcome ? (en ? `Final ${shortOutcome}` : `终稿 ${shortOutcome}`) : t("kpiIndependentPass");

  const workerKeys = Object.keys(data.actors || {}).filter((k) => /^worker-\d+$/.test(k));
  const routeCount = Math.max(workerKeys.length, Object.keys(wr).length);
  const partCount = Object.keys(data.actors || {}).filter((k) => /-part-/.test(k)).length;
  setKpiValue("kpi-routes", en ? `${routeCount} routes` : `${routeCount} 路线`);
  $("kpi-routes-sub").textContent = partCount
    ? (en ? `${partCount} unit checks` : `${partCount} 项分项核验`)
    : t("kpiDagSchedule");

  const paper = data.paper || {};
  const hasPdf = (data.artifacts || []).includes("paper.pdf");
  const hasTex = (data.artifacts || []).includes("paper.tex");
  if (paper.pdf_built || hasPdf) {
    setKpiValue("kpi-paper", t("kpiPaperPdfOk"));
    $("kpi-paper-sub").textContent = paper.math_pass && paper.editorial_pass && paper.layout_pass
      ? t("kpiPaperAllPass") : "paper.tex / .pdf";
  } else if (hasTex) {
    setKpiValue("kpi-paper", t("kpiPaperTexReady"));
    $("kpi-paper-sub").textContent = "paper.tex";
  } else {
    setKpiValue("kpi-paper", active(data.status) ? t("kpiPaperStudying") : t("kpiPaperWait"));
    $("kpi-paper-sub").textContent = t("kpiPaperSubWait");
  }
}

/* ============== Actors & Inline DAG Rendering ============== */
function nameOf(actor) {
  if (roleKeys.includes(actor)) return roleLabel(actor);
  if (actor === "system") return I18N?.lang === "en" ? "System" : "运行控制";
  const reviewPlanner = /^main-review-worker-(\d+)$/.exec(actor);
  if (reviewPlanner) return (I18N?.lang === "en" ? "Main · Worker " : "主Agent · Worker ") + reviewPlanner[1] + (I18N?.lang === "en" ? " Plan" : " 核验规划");
  const reviewPart = /^verifier-worker-(\d+)-part-(.+)$/.exec(actor);
  if (reviewPart) return "Worker " + reviewPart[1] + (I18N?.lang === "en" ? " · Unit " : " · 核验分项 ") + reviewPart[2];
  const worker = /^worker[-_]?(\d+)$/i.exec(actor);
  if (worker) return "Worker " + worker[1];
  if (/^verifier/i.test(actor)) return roleLabel("verifier");
  if (actor === "paper-verifier") return I18N?.lang === "en" ? "Paper Review" : "稿件审阅";
  if (actor.startsWith("paper-section-")) return (I18N?.lang === "en" ? "Section " : "撰写小节 ") + actor.slice("paper-section-".length);
  if (actor === "paper-plan") return I18N?.lang === "en" ? "Paper Outline" : "稿件编排";
  if (actor === "paper-revision") return I18N?.lang === "en" ? "Targeted Revision" : "定向修订";
  if (actor === "paper-writing") return I18N?.lang === "en" ? "Full Draft" : "全文撰写";
  return actor;
}

function actorDisplayName(actor, label = "", actors = {}) {
  const numbered = /^(worker[-_]?|verifier-worker-)(\d+)$/i.exec(actor);
  if (!numbered) {
    const raw = agentDisplayText(label || nameOf(actor));
    return I18N ? I18N.translateRouteName(raw) : raw;
  }
  const verifier = numbered[1].toLowerCase().startsWith("verifier");
  const number = numbered[2];
  let direction = agentDisplayText((verifier && actors["worker-" + number]?.label) || label)
    .replace(/^(?:整体审查|独立核验Agent|核验Agent)(?:\s*[·:：-]\s*|$)/, "")
    .replace(/^(?:Worker|Verifier)\s*\d+(?=\s|[·:：-]|$)[\s·:：-]*/i, "")
    .trim();
  if (I18N && direction) direction = I18N.translateRouteName(direction);
  return (verifier ? "Verifier " : "Worker ") + number + (direction ? " " + direction : "");
}

function pill(text, status) {
  const result = node("span", "pill", text);
  if (status) result.dataset.status = status;
  return result;
}

function verdictMessage(data) {
  const en = I18N?.lang === "en";
  const result = data.verdict?.verdict;
  const id = data.submission_id;
  if (result === "repair") {
    return (id ? id + " " : "") + (en ? "returned for revision; see activity timeline." : "已退回，修订意见见活动日志。");
  }
  if (result === "accept") {
    return (id ? id + " " : "") + (en ? "passed verification; see activity timeline." : "已通过核验，审查意见见活动日志。");
  }
  const msg = agentDisplayText(data.message || "");
  return I18N ? I18N.translateProgress(msg) : msg;
}

function appendActorRetry(card, name, title, status) {
  const en = I18N?.lang === "en";
  const action = retryActions[name];
  if (action && status !== "error" && !action.pending) {
    card.append(node("small", "retry-error", (en ? "Pending retry: " : "待重试：") + action.error));
  }
  if (action || (status === "error" && !retrySupported)) {
    const retry = node("button", "button secondary actor-retry");
    retry.type = "button";
    const reviewing = action?.stage === "verifier" || /^verifier|^paper-verifier/.test(name);
    const pending = action?.pending || retryPending.has(action?.target);
    retry.textContent = pending
      ? (en ? "Retrying…" : "重试处理中…")
      : reviewing ? (en ? "↻ Re-verify" : "↻ 重新验证") : (en ? "↻ Retry" : "↻ 重试");
    retry.disabled = !action?.available || Boolean(pending);
    retry.setAttribute("aria-label", title + (reviewing ? (en ? " Re-verify" : "重新验证") : (en ? " Retry" : "重试")));
    retry.addEventListener("click", () => retryAgent(name, action));
    card.append(retry);
  }
}

function appendActorPause(card, name, title, control) {
  if (!control || control.status === "pausing") return;
  const tools = node("div", "actor-pause-tools");
  const en = I18N?.lang === "en";
  const actions = control.status === "paused"
    ? [["resume", en ? "Resume" : "继续"]]
    : [["finish", en ? "Wait & Pause" : "等当前调用完成"], ["quick", en ? "Quick Pause" : "整理并暂停"]];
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

function buildDagChain(units, verifierStatus) {
  const chain = node("div", "dag-chain");
  chain.setAttribute("aria-label", "分项核验拓扑链");
  const icons = {pass: "✓", running: "◉", repair: "!", pending: "○", blocked: "⏸", undetermined: "?"};
  const list = Object.values(units);
  list.slice(0, 6).forEach((unit, idx) => {
    if (idx > 0) chain.append(node("span", "dag-arrow", "→"));
    const tag = node("span", "dag-node-pill", `${unit.id} ${icons[unit.status] || "·"}`);
    tag.dataset.unitStatus = unit.status || "pending";
    tag.title = `${unit.id} · ${unit.title || ""} (${unit.status || "pending"})`;
    chain.append(tag);
  });
  if (list.length > 6) {
    chain.append(node("span", "dag-arrow", "…"), node("span", "dag-node-pill", `+${list.length - 6}`));
  }
  chain.append(node("span", "dag-arrow", "→"));
  const overallLabel = I18N?.lang === "en" ? (verifierStatus === "done" ? "Overall ✓" : "Overall") : (verifierStatus === "done" ? "整体审查 ✓" : "整体审查");
  const overall = node("span", "dag-node-pill", overallLabel);
  overall.dataset.unitStatus = verifierStatus === "done" ? "pass" : verifierStatus === "running" ? "running" : "pending";
  chain.append(overall);
  return chain;
}

function renderActors(actors, workerRounds = {}, verificationGraphs = {}, coordinatorState = null) {
  const entries = Object.entries(actors || {});
  const paperSteps = entries.filter(([name]) => name.startsWith("paper-"));
  const planners = entries.filter(([name]) => /^main-review-worker-\d+$/.test(name));
  const parts = entries.filter(([name]) => /^verifier-worker-\d+-part-/.test(name));
  const controlRoots = Object.keys(actorPauseControls);
  const diagnoses = coordinatorState?.diagnoses || {};
  const showCoordinator = Boolean(
    coordinatorState?.enabled || actors?.coordinator || Object.keys(diagnoses).length
  );
  const reviewRoots = [...new Set([...parts.map(([name]) => name.split("-part-")[0]),
    ...controlRoots.filter(name => name.startsWith("verifier-worker-")),
    ...Object.entries(verificationGraphs || {}).filter(([, graph]) => Object.keys(graph.units || {}).length).map(([worker]) => "verifier-" + worker)])];
  const visibleRoles = roleKeys.filter((name) => {
    if (name === "worker") return false;
    if (name === "coordinator") return showCoordinator;
    if (name === "verifier" && (reviewRoots.length || entries.some(([key]) => /^verifier-worker-\d+$/.test(key)))) return false;
    return true;
  });
  const ordered = [
    ...visibleRoles,
    ...entries.map(([name]) => name).filter((name) => (!roleKeys.includes(name) || name === "worker") && !name.startsWith("paper-") && !/^main-review-worker-\d+$/.test(name) && !/^verifier-worker-\d+-part-/.test(name)),
    ...controlRoots.filter(name => /^worker-\d+$/.test(name) && !actors?.[name]),
    ...reviewRoots.filter(name => !actors?.[name]),
  ];
  if (!ordered.some((name) => /^worker/i.test(name))) ordered.splice(showCoordinator ? 3 : 2, 0, "worker");

  const cards = ordered.map((name) => {
    const data = actors?.[name] ?? {};
    const pauseControl = actorPauseControls[name];
    const verifier = actors?.["verifier-" + name];
    const waitingForRound = runStatus === "running" && data.status === "done"
      && data.message === "本轮验证完成。" && verifier?.verdict?.verdict === "repair";
    let status = waitingForRound ? "waiting" : data.status || (name === "coordinator" && coordinatorState?.enabled ? "done" : "idle");
    const children = name === "paper" ? paperSteps
      : name === "main" ? planners
      : parts.filter(([key, value]) => key.startsWith(name + "-part-") && (!data.submission_id || !value.submission_id || value.submission_id === data.submission_id));
    if (children.length) {
      const all = [status, ...children.map(([, value]) => value.status)];
      status = ["error", "running", "waiting", "paused"].find(value => all.includes(value)) || status;
    }
    if (pauseControl && pauseControl.status !== "ready") status = pauseControl.status;

    const card = node("article", name === "paper" ? "actor paper-progress-card spotlight-card" : "actor spotlight-card");
    card.dataset.status = status;
    card.dataset.actor = name;
    const heading = node("header");
    const route = /^verifier-worker-(\d+)$/.exec(name);
    const title = actorDisplayName(name, data.label, actors);
    heading.append(node("strong", null, title), pill(statusLabel(status), status));
    const en = I18N?.lang === "en";
    const message = pauseControl?.status === "paused" ? (en ? "Paused; resumes from saved step." : "已暂停，继续后从保存的步骤续接。")
      : pauseControl?.status === "pausing" ? (pauseControl.mode === "quick" ? (en ? "Summarizing visible output." : "正在整理已收到的内容。") : (en ? "Waiting for current call." : "正在等待当前调用完成。"))
      : waitingForRound ? (en ? "Repair requested; waiting for sibling routes." : "已收到退回意见，当前运行会等同轮其他路线结束后再继续。")
      : verdictMessage(data) || (name === "coordinator"
        ? (en ? "Monitoring health, display curation & guidance scheduling." : "正在守护通道健康、展示编排与提示调度。")
        : (en ? "Awaiting assignment" : "等待任务分派"));
    card.append(heading);
    if (Number.isInteger(workerRounds[name])) {
      const attempt = data.round === workerRounds[name] && Number.isInteger(data.attempt)
        ? (en ? ` · Attempt ${data.attempt}` : " · 第 " + data.attempt + " 次提交") : "";
      card.append(node("small", "actor-round", (en ? `Round ${workerRounds[name]}` : "第 " + workerRounds[name] + " 轮") + attempt));
    }
    card.append(node("p", null, message));
    if (name === "coordinator" && coordinatorState) {
      const metaRow = node("div", "coord-meta-row");
      const onBackup = coordinatorState.channel === "backup";
      const chBadge = node("span", onBackup ? "coord-badge backup" : "coord-badge",
        onBackup ? (en ? "Backup Channel Active" : "备用通道已接管")
          : (en ? "Primary Channel" : "主通道在线"));
      metaRow.append(chBadge);
      if (coordinatorState.total_heals > 0) {
        metaRow.append(node("span", "coord-badge",
          en ? `Auto-healed ×${coordinatorState.total_heals}` : `自动恢复 ${coordinatorState.total_heals} 次`));
      }
      if (coordinatorState.backup_configured && !onBackup) {
        metaRow.append(node("span", "coord-badge", en ? "Backup Standby" : "备用通道待命"));
      }
      card.append(metaRow);
    }
    const diag = diagnoses[name];
    if (diag && diag.diagnosis) {
      const callout = node("div", "diagnosis-callout");
      callout.append(
        node("strong", null, en ? "Coordinator Diagnosis" : "统筹 Agent 故障诊断"),
        document.createTextNode(diag.diagnosis)
      );
      card.append(callout);
    }
    appendActorPause(card, name, title, pauseControl);
    appendActorRetry(card, name, title, status);

    if (route) {
      const graph = verificationGraphs?.["worker-" + route[1]];
      if (graph?.units && Object.keys(graph.units).length) {
        card.append(buildDagChain(graph.units, status));
        const details = node("details", "dependency-map");
        details.append(node("summary", null, (en ? "Dependency Graph · " : "逻辑衔接 · ") + Object.keys(graph.units).length + (en ? " units" : " 项")));
        const meanings = en
          ? {pass: "Passed", repair: "Needs Revision", conditional: "Conditional", undetermined: "Incomplete", exhausted: "Pending Split", pending: "Pending", running: "Checking", blocked: "Blocked by Premise", skipped: "Skipped"}
          : {pass: "通过", repair: "需修订", conditional: "条件成立", undetermined: "未完成", exhausted: "待继续", pending: "待核验", running: "核验中", blocked: "前提待补证", skipped: "本稿已退回"};
        for (const unit of Object.values(graph.units)) {
          const parents = (unit.depends_on || []).map(id => id + (en ? ` (${meanings[graph.units[id]?.status] || "Pending"})` : "（" + (meanings[graph.units[id]?.status] || "待确认") + "）"));
          const blockers = unit.blocked_by?.length ? (en ? ` (${unit.blocked_by.join(", ")})` : "（" + unit.blocked_by.join("、") + "）") : "";
          const prefix = parents.length ? parents.join(en ? ", " : "、") + " → " : (en ? "Independent → " : "独立核验 → ");
          const joinTag = unit.mode === "join" ? (en ? " [Parent Join Audit]" : " [父目标衔接审查]") : "";
          details.append(node("p", null, prefix + unit.id + " · " + unit.title + joinTag + " · " + (meanings[unit.status] || unit.status) + blockers));
        }
        details.append(node("p", null, en
          ? "Passing units still require parent join and overall review; unverified premises cannot be cited as facts."
          : "分项通过后仍须完成父目标衔接与整体审查；未成立的前提不能作为已核验事实。"));
        card.append(details);
      }
    }

    if (children.length) {
      const wrap = node("div", "actor-children-wrap");
      if (children.length > 4) {
        const summary = node("div", "actor-children-summary");
        summary.append(node("span", null, en
          ? (name === "paper" ? "Manuscript & Review Steps" : name === "main" ? "Route Review Plans" : "Unit Verification Details")
          : (name === "paper" ? "稿件与审阅阶段" : name === "main" ? "各路线核验规划" : "分项核验明细")),
          node("span", null, children.length + (en ? " items" : " 项")));
        wrap.append(summary);
      }
      for (const [planner, progress] of children) {
        const line = node("div", name === "main" ? "main-review-line" : name === "paper" ? "paper-progress-line" : "unit-review-line");
        const rawLabel = agentDisplayText(progress.label || nameOf(planner));
        const label = I18N ? I18N.translateRouteName(rawLabel) : rawLabel;
        const caption = node("div", "main-review-caption");
        caption.append(node("small", null, label.replace(/^(?:主\s*Agent|Main\s*Agent)\s*·\s*/, "")), pill(statusLabel(progress.status), progress.status));
        const pMsg = agentDisplayText(progress.message || "");
        line.append(caption, node("p", null, I18N ? I18N.translateProgress(pMsg) : pMsg));
        appendActorRetry(line, planner, label, progress.status);
        wrap.append(line);
      }
      card.append(wrap);
    }
    return card;
  });
  $("actor-list").replaceChildren(...cards);
}

/* ============== Activity Timeline & Filtering ============== */
function formatTime(value, full = false) {
  if (value === null || value === undefined) return "";
  const time = new Date(typeof value === "number" && value < 1e12 ? value * 1000 : value);
  if (Number.isNaN(time.valueOf())) return String(value);
  const loc = I18N?.lang === "en" ? "en-US" : "zh-CN";
  return full ? time.toLocaleString(loc) : time.toLocaleTimeString(loc, {hour12: false});
}

function matchesEventFilter(event, filter) {
  if (filter === "all") return true;
  if (filter === "submission") return Boolean(event.submission);
  if (filter === "review") return Boolean(event.verdict || event.review_plan || event.unit_review || /^verifier|^main-review/.test(event.actor || ""));
  if (filter === "error") return event.status === "error" || event.status === "failed";
  return true;
}

function renderEvent(event) {
  const en = I18N?.lang === "en";
  const row = node("li", "event-row");
  row.dataset.status = event.status || "";
  const actor = actorDisplayName(event.actor || "system", event.label);
  const content = node("div");
  content.append(node("p", null, verdictMessage(event)));
  const submission = event.submission;
  if (submission && typeof submission === "object") {
    const details = node("details", "event-detail");
    details.append(node("summary", null, (en ? "Submission " : "提交 ") + (submission.id || "") + " " + scopeLabel(submission.scope)));
    if (submission.statement) details.append(node("p", null, submission.statement));
    if (submission.argument) details.append(node("p", null, submission.argument));
    if (submission.dependencies?.length) details.append(node("p", null, (en ? "Dependencies: " : "依赖 ") + submission.dependencies.join(en ? ", " : "，")));
    if (submission.guidance_feedback) details.append(node("p", null, (en ? "Guidance Feedback · " : "提示处理 · ") + submission.guidance_feedback));
    content.append(details);
  }
  if (event.verdict?.feedback) {
    const reviewDetails = node("details", "event-detail");
    reviewDetails.append(node("summary", null, en ? "Inspect Review Verdict" : "查看审查意见"), node("p", null, event.verdict.feedback));
    content.append(reviewDetails);
  }
  if (event.review_plan?.units) {
    const details = node("details", "event-detail");
    const units = Object.values(event.review_plan.units);
    details.append(node("summary", null, en ? `Main Agent Review Plan · ${units.length} units` : "查看主Agent核验计划 · " + units.length + " 份"));
    details.append(node("p", null, event.review_plan.rationale || ""));
    for (const unit of units) {
      details.append(
        node("p", null, unit.id + " · " + unit.title + (en ? " · cap " : " · 上限 ") + unit.output_tokens.toLocaleString() + " tokens"),
        node("p", null, unit.question),
        node("p", null, en
          ? `Obligations: ${unit.obligation_ids.join(", ")}; Depends on: ${unit.depends_on.join(", ") || "None"}`
          : "核验义务：" + unit.obligation_ids.join("、") + "；前置核验：" + (unit.depends_on.join("、") || "无"))
      );
    }
    content.append(details);
  }
  if (event.unit_review) {
    const details = node("details", "event-detail");
    details.append(node("summary", null, en ? "Inspect Unit Evidence" : "查看分项核验依据"), node("p", null, event.unit_review.feedback || ""));
    for (const finding of event.unit_review.findings || []) {
      details.append(node("p", null, finding.obligation_id + " · " + finding.evidence));
    }
    if (event.unit_review.conditional_on?.length) {
      details.append(node("p", null, (en ? "Unverified upstream dependencies (conditional pass only): " : "以下前提尚未成立，当前只能条件通过：") + event.unit_review.conditional_on.join(en ? ", " : "、")));
    }
    content.append(details);
  }
  if (event.summary) content.append(node("p", "event-detail", event.summary));
  const time = node("time", null, formatTime(event.time));
  if (typeof event.time === "string") time.dateTime = event.time;
  row.append(time, node("strong", null, actor), content);
  return row;
}

function updateEventCountsUI() {
  const en = I18N?.lang === "en";
  const loc = en ? "en-US" : "zh-CN";
  for (const cat of EVENT_FILTERS) {
    const badge = document.querySelector(`.chip-count[data-count-for="${cat}"]`);
    if (badge) badge.textContent = eventCounts[cat].toLocaleString(loc);
  }
  const activeTotal = eventCounts[eventFilter] || 0;
  const shown = (eventsByFilter[eventFilter] || []).length;
  const catNames = en
    ? {all: "All", submission: "Submissions", review: "Verification", error: "Errors"}
    : {all: "全部", submission: "正式提交", review: "核验与审查", error: "异常"};
  const catLabel = catNames[eventFilter] || "";
  if (en) {
    $("event-count").textContent = `${catLabel} ${activeTotal.toLocaleString(loc)}`
      + (activeTotal > shown ? ` · latest ${shown}` : "");
  } else {
    $("event-count").textContent = `${catLabel} ${activeTotal.toLocaleString(loc)} 条`
      + (activeTotal > shown ? ` · 最近 ${shown} 条` : "");
  }
}

function redrawFilteredEvents(scrollToLatest = true) {
  const list = $("event-list");
  const visible = eventsByFilter[eventFilter] || [];
  list.replaceChildren(...visible.map(renderEvent));
  $("event-empty").hidden = visible.length > 0;
  $("event-empty").textContent = !visible.length && eventCounts.all > 0 ? t("eventEmptyFiltered") : t("eventEmptyDefault");
  updateEventCountsUI();
  if (scrollToLatest) {
    list.scrollTop = list.scrollHeight;
  }
}

function appendEvents(items) {
  const fresh = items.filter((event) => Number(event.seq) > cursor);
  if (!fresh.length) return;
  const isInitial = cursor === 0;
  for (const event of fresh) {
    cursor = Math.max(cursor, Number(event.seq));
    for (const cat of EVENT_FILTERS) {
      if (matchesEventFilter(event, cat)) {
        eventCounts[cat] += 1;
        eventsByFilter[cat].push(event);
      }
    }
  }
  for (const cat of EVENT_FILTERS) {
    if (eventsByFilter[cat].length > EVENT_CAP) {
      eventsByFilter[cat] = eventsByFilter[cat].slice(-EVENT_CAP);
    }
  }
  const list = $("event-list");
  const atEnd = isInitial || (list.scrollHeight - list.scrollTop - list.clientHeight < 30);
  if (isInitial) {
    redrawFilteredEvents(true);
    return;
  }
  const freshVisible = fresh.filter((e) => matchesEventFilter(e, eventFilter)).slice(-EVENT_CAP);
  if (freshVisible.length) {
    list.append(...freshVisible.map(renderEvent));
    while (list.children.length > EVENT_CAP) list.firstElementChild.remove();
    $("event-empty").hidden = true;
  }
  updateEventCountsUI();
  if (atEnd) list.scrollTop = list.scrollHeight;
}

for (const chip of document.querySelectorAll("#event-filters .filter-chip")) {
  chip.addEventListener("click", () => {
    eventFilter = chip.dataset.filter;
    for (const c of document.querySelectorAll("#event-filters .filter-chip")) {
      c.setAttribute("aria-pressed", String(c === chip));
    }
    redrawFilteredEvents(true);
  });
}

/* ============== Research Records, Snapshot & Artifacts ============== */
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
      if (key.startsWith("_")) continue;
      if (item === null || item === "" || (Array.isArray(item) && !item.length)) continue;
      const line = node("div");
      line.append(node("strong", null, fieldLabel(key) + " "));
      addValue(line, key === "access" && typeof item === "string" ? coverageLabel(item) : item);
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

let snapshotRawTask = "";
function renderRunSnapshot(data) {
  const hasSnapshot = Boolean(data.task_text || data.saved_settings);
  $("toggle-run-snapshot").hidden = !hasSnapshot;
  if (!hasSnapshot) {
    $("run-snapshot-card").hidden = true;
    return;
  }
  if (data.task_text) {
    snapshotRawTask = data.task_text;
    $("snapshot-task").innerHTML = MD ? MD.render(data.task_text) : "";
  }
  const container = $("snapshot-settings");
  const s = data.saved_settings || {};
  const rows = [];
  if (s.base_url) rows.push([I18N?.lang === "en" ? "Primary API" : "主 API 地址", s.chatgpt_connected ? "ChatGPT" : s.base_url]);
  for (const [role, cfg] of Object.entries(s.roles || {})) {
    const effortText = cfg?.effort ? ` (${cfg.effort})` : "";
    rows.push([roleLabel(role), (cfg?.model || "-") + effortText]);
  }
  if (s.search?.model) rows.push([I18N?.lang === "en" ? "Backup Channel" : "备用 API 通道", `${s.search.model} · ${s.search.base || s.search.base_url || ""}`]);
  if (s.worker_output_tokens) rows.push([I18N?.lang === "en" ? "Worker Cap" : "Worker 输出上限", Number(s.worker_output_tokens).toLocaleString() + " tokens"]);
  container.replaceChildren(...rows.map(([k, v]) => {
    const kv = node("div", "snapshot-kv");
    kv.append(node("span", null, k), node("strong", null, v));
    return kv;
  }));
}

$("toggle-run-snapshot").addEventListener("click", () => {
  const card = $("run-snapshot-card");
  card.hidden = !card.hidden;
  $("toggle-run-snapshot").textContent = card.hidden ? t("viewSnapshot") : t("hideSnapshot");
});

$("copy-task-to-editor").addEventListener("click", () => {
  if (!snapshotRawTask) return;
  setTask(snapshotRawTask, I18N?.lang === "en" ? "Loaded from run snapshot" : "来自历史运行快照");
  setActiveView("setup", "task");
});

function renderRecords(data) {
  const facts = data.facts || [];
  const outcome = data.outcome;
  updatePanel("facts", [facts, outcome, I18N?.lang], () => {
    if (!facts.length) return [node("p", "empty", I18N?.lang === "en" ? "No independently verified facts yet." : "暂无通过独立核验的事实。")];
    return [...facts].reverse().map((fact) => {
      const item = node("article", "record-item");
      const isGoal = outcome?.id === fact.id;
      if (isGoal) {
        item.append(node("span", "liquid-metal-seal", (I18N?.lang === "en" ? "✦ Target Verified · " : "✦ 研究目标已通过核验 · ") + fact.id));
      } else {
        item.append(pill(scopeLabel(fact.scope), "done"));
      }
      const heading = node("h3");
      if (MD?.renderMathText) {
        const prefix = node("span", null, fact.id + " · ");
        const stmtSpan = node("span");
        stmtSpan.innerHTML = MD.renderMathText(fact.statement || "");
        heading.append(prefix, stmtSpan);
      } else {
        heading.textContent = fact.id + " · " + fact.statement;
      }
      item.append(heading);
      if (fact.argument) {
        const proof = node("details");
        proof.append(node("summary", null, I18N?.lang === "en" ? "Expand Proof" : "展开完整论证"));
        if (MD?.render) {
          const argBody = node("div", "fact-argument md-preview");
          argBody.innerHTML = MD.render(fact.argument);
          proof.append(argBody);
        } else {
          proof.append(node("p", null, fact.argument));
        }
        item.append(proof);
      }
      if (fact.dependencies?.length) item.append(node("p", "muted", (I18N?.lang === "en" ? "Dependencies: " : "依赖 ") + fact.dependencies.join(I18N?.lang === "en" ? ", " : "，")));
      if (fact.user_premises?.length) {
        item.append(node("p", "muted", (I18N?.lang === "en" ? "User Premises: " : "使用的用户前提 ") + fact.user_premises.map(premise => premise.id).join(I18N?.lang === "en" ? ", " : "、")));
      }
      return item;
    });
  });

  for (const [name, empty] of [
    ["memory", I18N?.lang === "en" ? "Curated summaries, findings, and open questions appear here." : "主Agent整理后的研究摘要、发现和待解问题会显示在这里。"],
    ["literature", I18N?.lang === "en" ? "Discovered sources and reading notes appear here." : "文献Agent完成检索和阅读后会在这里列出来源与阅读笔记。"],
  ]) {
    const source = name === "memory" && data.route_board
      ? {...(data.memory || {}), route_board: data.route_board} : data[name] || {};
    updatePanel(name, [source, I18N?.lang], () => {
      const result = Object.entries(source).filter(([k]) => !k.startsWith("_")).map(([key, value]) => {
        const content = node("div");
        addValue(content, value);
        if (!content.hasChildNodes()) return null;
        const article = node("article", "record-item");
        article.append(node("h3", null, fieldLabel(key)), content);
        return article;
      }).filter(Boolean);
      return result.length ? result : [node("p", "empty", empty)];
    });
  }

  updatePanel("artifacts", [runId, data.artifacts, data.paper, Boolean(desktopApi()), I18N?.lang], () => {
    const result = [];
    const actions = node("div", "artifact-actions");
    const api = desktopApi();
    const en = I18N?.lang === "en";
    for (const filename of data.artifacts || []) {
      if (typeof filename !== "string") continue;
      const link = node("a", "button secondary download", (en ? "↓ Export " : "↓ 导出 ") + filename);
      link.href = "/api/runs/" + encodeURIComponent(runId) + "/files/" + encodeURIComponent(filename);
      link.download = filename;
      if (api && typeof api.save_artifact === "function") {
        link.addEventListener("click", async (event) => {
          event.preventDefault();
          try {
            const res = await api.save_artifact(runId, filename);
            if (res?.saved) notify((en ? "Exported to " : "已导出文件至 ") + res.path);
          } catch (err) {
            notify((en ? "Export failed: " : "导出失败：") + (err?.message || err), true);
          }
        });
      }
      actions.append(link);
    }
    if (api && runId && (data.artifacts || []).includes("paper.pdf") && typeof api.open_artifact === "function") {
      const preview = node("button", "button primary", en ? "↗ Open PDF" : "↗ 直接打开 PDF");
      preview.type = "button";
      preview.addEventListener("click", () => api.open_artifact(runId, "paper.pdf"));
      actions.append(preview);
    }
    if (api && runId && typeof api.open_run_folder === "function") {
      const openDir = node("button", "button secondary", t("openRunFolder"));
      openDir.type = "button";
      openDir.addEventListener("click", () => api.open_run_folder(runId));
      actions.append(openDir);
    }
    if (actions.hasChildNodes()) result.push(actions);

    if (data.paper?.draft) result.unshift(node("p", "empty", en ? "This is a partial draft pending verification." : "这是阶段草稿，正式结果取决于独立核验。"));
    const checkRow = node("div", "artifact-checks");
    const checks = en
      ? [["math_pass", "Math Audit"], ["editorial_pass", "Editorial Review"], ["layout_pass", "PDF Layout"]]
      : [["math_pass", "稿件数学复核"], ["editorial_pass", "编辑复核"], ["layout_pass", "PDF 排版验收"]];
    for (const [field, label] of checks) {
      if (typeof data.paper?.[field] === "boolean") {
        const ok = data.paper[field];
        checkRow.append(ok ? node("span", "liquid-metal-seal", "✓ " + label + (en ? " Passed" : "已通过")) : pill(label + (en ? " Pending" : "待处理"), "paused"));
      }
    }
    if (checkRow.hasChildNodes()) result.push(checkRow);
    if (data.paper?.review_passed === false) result.push(node("p", "empty", "稿件尚未通过全文审阅。"));
    if (data.paper?.pdf_built === false) result.push(node("p", "empty", "PDF 暂未生成。"));
    return result.length ? result : [node("p", "empty", en ? "LaTeX and PDF downloads appear once Paper Agent finishes." : "论文Agent输出后可下载 LaTeX 和 PDF。")];
  });
}

function refreshGuidanceForm() {
  $("guidance-fields").disabled = !guidanceAvailable || guidancePending;
  $("guidance-send").textContent = guidancePending ? t("guidanceSending") : t("guidanceSend");
  const delivery = $("guidance-delivery")?.value || "auto";
  if ($("guidance-deadline-wrap")) {
    $("guidance-deadline-wrap").hidden = delivery !== "deadline";
  }
  const kind = $("guidance-form").elements["guidance-type"].value;
  const map = I18N?.lang === "en" ? guidanceTypesEn : guidanceTypes;
  const en = I18N?.lang === "en";
  const timingNote = delivery === "deadline"
    ? (en ? ` Guaranteed injection within ${$("guidance-max-wait").value || 2} rounds.` : ` 硬截止保障：最迟在接下来 ${$("guidance-max-wait").value || 2} 轮内强制注入。`)
    : delivery === "immediate"
      ? (en ? " Delivered immediately on the next round." : " 将在各目标路线的下一轮立即注入。")
      : (en ? " Coordinator schedules the optimal injection round." : " 由统筹 Agent 结合研究进度择机安排注入轮次。");
  $("guidance-help").textContent = guidanceAvailable
    ? map[kind][1] + timingNote
    : t("guidanceDisabledHelp");
}

function syncGuidanceRouteOptions(data) {
  const select = $("guidance-target");
  if (!select) return;
  const prev = select.value || "auto";
  const en = I18N?.lang === "en";
  const routes = data?.plan?.routes || [];
  const opts = [
    option("auto", t("guidanceTargetAuto")),
    option("all", t("guidanceTargetAll")),
    ...routes.map((r, i) => option("worker-" + (i + 1), `Worker ${i + 1} · ${r.title || ""}`)),
  ];
  select.replaceChildren(...opts);
  if ([...select.options].some((o) => o.value === prev)) select.value = prev;
}

function renderGuidance(data) {
  guidanceAvailable = data.guidance_available === true;
  syncGuidanceRouteOptions(data);
  refreshGuidanceForm();
  const items = data.user_guidance || [];
  const key = JSON.stringify([items, I18N?.lang]);
  if (key === seen.guidance) return;
  seen.guidance = key;
  const map = I18N?.lang === "en" ? guidanceTypesEn : guidanceTypes;
  const en = I18N?.lang === "en";
  $("guidance-list").replaceChildren(...[...items].reverse().map(item => {
    const record = node("article", "record-item");
    const deliveries = Object.entries(item.worker_rounds || {}).map(([worker, round]) =>
      actorDisplayName(worker, data.actors?.[worker]?.label) + (en ? ` · R${round}` : " · 第 " + round + " 轮"));
    record.append(node("h3", null, item.id + " · " + (map[item.type]?.[0] || item.type)),
      node("p", "guidance-text", item.content));
    const metaBadges = node("div", "guidance-sched-meta");
    if (item.schedule && Object.keys(item.schedule).length) {
      const planText = Object.entries(item.schedule).map(([wid, s]) => {
        const dl = item.deadline_rounds?.[wid];
        const dlStr = dl ? (en ? ` (≤R${dl})` : `（≤第${dl}轮）`) : "";
        return `${wid} ${en ? "R" : "第"}${s.inject_round}${en ? "" : "轮"}${dlStr}`;
      }).join(" · ");
      metaBadges.append(node("span", "coord-badge", (en ? "Scheduled: " : "统筹排期：") + planText));
    }
    if (item.strategic_sync) {
      metaBadges.append(node("span", "coord-badge", en ? "Synced to Main Agent" : "已战略抄送主 Agent"));
    }
    if (metaBadges.hasChildNodes()) record.append(metaBadges);
    if (item.coordinator_summary) {
      record.append(node("p", "muted", item.coordinator_summary));
    }
    record.append(node("p", "muted", deliveries.length
      ? (en ? "Delivered: " : "已纳入 ") + deliveries.join("、")
      : (en ? "Scheduled for upcoming route rounds" : "等待目标路线的排期轮次")));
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
  const delivery_mode = $("guidance-delivery")?.value || "auto";
  const rawWait = Number($("guidance-max-wait")?.value);
  const max_wait_rounds = delivery_mode === "deadline" && Number.isInteger(rawWait) && rawWait >= 1 && rawWait <= 20 ? rawWait : null;
  const target_scope = $("guidance-target")?.value || "auto";
  const status = $("guidance-status");
  guidancePending = true;
  refreshGuidanceForm();
  status.classList.remove("error");
  status.textContent = "";
  try {
    const item = await request("/api/runs/" + encodeURIComponent(id) + "/guidance", {
      type, content, delivery_mode, max_wait_rounds, target_scope,
    });
    if (runId !== id) return;
    $("guidance-content").value = "";
    status.textContent = item.id + (item.coordinator_summary ? " · " + item.coordinator_summary : " 已保存，等待目标路线注入。");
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
  lastSnapshot = data;
  const previousStatus = runStatus;
  resumable = data.resumable === true;
  pauseSupported = data.pause_supported === true;
  fastPauseSupported = (data.pause_modes || []).includes("quick");
  retrySupported = data.retry_supported === true;
  retryActions = data.retry_actions || {};
  actorPauseControls = data.actor_pause_controls || {};
  setStatus(data.status || "idle");
  updateHeroMetrics(data);
  if (data.task_text !== undefined || data.saved_settings !== undefined) {
    renderRunSnapshot(data);
  }

  const en = I18N?.lang === "en";
  const help = $("pause-help");
  help.hidden = !["pausing", "paused"].includes(data.status) && !resumable;
  help.textContent = data.status === "pausing"
    ? data.pause_mode === "quick"
      ? (en
        ? `Interrupting active transports and summarizing partial text (max ${data.pause_summary_seconds || 20}s per agent). Wait for 'Paused' before closing.`
        : "正在中断原调用并整理已收到的文字。每个Agent的短总结最多等待 " + (data.pause_summary_seconds || 20) + " 秒，超时保存原文。请等到“已暂停”后关机。")
      : (en
        ? "Waiting for active calls to finish and save; no new calls will launch. Safe to close once 'Paused'."
        : "正在等待当前调用结束并保存，请保持电脑和网络连接。显示“已暂停”后即可关机；不会继续派发新调用。")
    : data.status === "paused"
      ? (en
        ? "Progress saved safely. You may close the app or shut down, then click 'Resume Research' from Run History." + (data.pause_mode === "quick" ? " Quick pause cannot retain unreceived tokens, so interrupted steps may rerun on resume." : "")
        : "进度已保存，可以关闭应用和本地服务、断网或关机。下次打开这条运行历史，点击“继续研究”。" + (data.pause_mode === "quick" ? " 快速暂停无法保留尚未返回的内容，恢复时可能需要重做部分步骤。" : ""))
      : (en
        ? "Resumable from the latest checkpoint. Original model config is reused by default; check 'Resume with current model config' to switch models."
        : "可从最近保存的步骤继续。默认沿用此运行的模型配置；勾选“使用上方模型配置继续”可更换后续调用所用模型。");

  const workerRounds = data.worker_rounds || {};
  const roundText = Object.keys(workerRounds).length ? (en ? "Independent route rounds" : "各路线独立计轮")
    : Number.isInteger(data.round) && data.round > 0 ? (en ? `Round ${data.round}` : "第 " + data.round + " 轮") : "";
  const disp = data.display || {};
  const runDisplayTitle = (en ? disp.en?.title : disp.zh?.title) || disp.title || data.title || data.id;
  $("run-title").textContent = [runDisplayTitle, roundText].filter(Boolean).join(" · ");

  const error = $("run-error");
  error.hidden = !data.error;
  const errMsg = agentDisplayText(data.error || "");
  error.textContent = I18N ? I18N.translateProgress(errMsg) : errMsg;
  error.classList.toggle("error", Boolean(data.error));

  const versionHelp = $("retry-version-help");
  versionHelp.hidden = retrySupported || !Object.values(data.actors || {}).some(actor => actor.status === "error");
  versionHelp.textContent = en
    ? "Agent retry is installed. Pause and restart the local service to enable it for this run."
    : "Agent重试功能已安装。当前运行仍使用旧服务：请先保存后暂停，显示已暂停后关闭旧服务并重新启动，即可启用。";

  const serialized = JSON.stringify([data.status, data.actors, workerRounds, data.verification_graphs,
    data.coordinator, retryActions, [...retryPending], actorPauseControls, [...actorPausePending], I18N?.lang]);
  if (seen.actors !== serialized) {
    seen.actors = serialized;
    renderActors(data.actors, workerRounds, data.verification_graphs, data.coordinator);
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
  lastSnapshot = null;
  snapshotRawTask = "";
  cursor = 0;
  eventCounts = {all: 0, submission: 0, review: 0, error: 0};
  eventsByFilter = {all: [], submission: [], review: [], error: []};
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
  $("run-snapshot-card").hidden = true;
  $("toggle-run-snapshot").hidden = true;
  $("toggle-run-snapshot").textContent = t("viewSnapshot");
  $("event-list").replaceChildren();
  updateEventCountsUI();
  $("event-empty").hidden = false;
  $("run-title").textContent = id ? (I18N?.lang === "en" ? "Loading run record…" : "正在读取运行记录…") : t("runTitleDefault");
  setStatus(id ? "queued" : "idle");
  updateHeroMetrics(null);
  renderActors();
  renderRecords({});
  renderGuidance({});
  renderHistory();
  if (id) poll(navigation);
}

/* ============== Run History Sidebar Management ============== */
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
  $("history-selected").textContent = I18N?.lang === "en" ? `${selectedHistory.size} selected` : "已选 " + selectedHistory.size + " 条";
  $("delete-history").disabled = deletingHistory || !selectedHistory.size;
  $("manage-history").disabled = deletingHistory;
}

function renderHistory() {
  if (recentHistory === undefined) return;
  $("manage-history").textContent = managingHistory ? t("done") : t("manage");
  $("manage-history").setAttribute("aria-pressed", String(managingHistory));
  $("history-tools").hidden = !managingHistory;
  updateHistoryControls();
  const en = I18N?.lang === "en";
  const entries = recentHistory.map((run) => {
    const entry = node("button", "history-entry");
    entry.type = "button";
    entry.setAttribute("aria-current", String(run.id === runId));
    const title = (en && run.title_en) ? run.title_en : (run.title || run.id);
    entry.title = title;
    const head = node("div", "history-entry-head");
    const dot = node("span", "history-dot");
    dot.dataset.status = run.status || "idle";
    head.append(dot, node("strong", null, title));
    entry.append(head, node("small", null, [statusLabel(run.status), formatTime(run.created, true)].filter(Boolean).join(" · ")));
    entry.addEventListener("click", () => {
      if (run.id !== runId) openRun(run.id);
      if (activeView === "setup") setActiveView("all");
      $("monitor").scrollIntoView({behavior: "smooth"});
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
  $("history-list").replaceChildren(...(entries.length ? entries : [node("p", "rail-empty", t("noHistory"))]));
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
      const target = recentHistory.find((run) => active(run.status))
        || recentHistory.find((run) => run.status === "paused")
        || recentHistory.find((run) => run.resumable)
        || recentHistory[0];
      if (target) openRun(target.id);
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

$("delete-history").addEventListener("click", () => {
  if (!selectedHistory.size) return;
  $("delete-history-summary").textContent = I18N?.lang === "en"
    ? `Permanently delete ${selectedHistory.size} run(s) including local checkpoints, notes, and paper files?`
    : "将永久删除 " + selectedHistory.size + " 条运行及其本地记录、文献笔记与论文文件。";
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

/* ============== Run Actions ============== */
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
  for (const role of roleKeys) {
    const label = roleLabel(role);
    const picker = modelPickers[role];
    const model = picker.value;
    if (!model) {
      if (role === "coordinator") continue; // Coordinator model is optional and user-selected.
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
  if (!searchModel && ($("search-base").value.trim() || $("search-key").value.trim())) {
    notify("请先识别并选择备用通道模型，或清空备用通道配置以仅使用主 API。", true);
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
  const litCap = modelOf(configuration.literature?.model)?.capabilities?.web;
  const primary_web_capable = typeof litCap === "boolean" ? litCap : null;
  try {
    const data = await request("/api/runs", {
      api_key: key, base_url: base, task, roles: configuration, max_rounds: rounds,
      search, backup: search, primary_web_capable,
      worker_output_tokens: workerOutput,
    });
    if (!data.id) throw new Error("本地服务未返回运行编号。");
    openRun(data.id);
    refreshHistory();
    notify("研究已启动。");
    if (activeView === "setup") setActiveView("all");
    $("monitor").scrollIntoView({behavior: "smooth"});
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
      const rolesObj = {};
      for (const role of roleKeys) {
        const m = modelPickers[role].value;
        if (role === "coordinator" && !m) continue;
        rolesObj[role] = {model: m, effort: $("effort-" + role).value};
      }
      body.roles = rolesObj;
      body.max_rounds = $("max-rounds").valueAsNumber;
      body.worker_output_tokens = $("worker-output-tokens").valueAsNumber;
      const litCap = modelOf(rolesObj.literature?.model)?.capabilities?.web;
      if (typeof litCap === "boolean") body.primary_web_capable = litCap;
      if (searchPicker.value) {
        body.search.model = searchPicker.value;
        body.search.effort = "";
        body.backup = body.search;
      } else {
        body.search = null;
        body.backup = null;
      }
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
  openRun(null);
  if (activeView !== "all" && activeView !== "setup") setActiveView("all");
  $("task").scrollIntoView({behavior: "smooth"});
  $("task-text").focus({preventScroll: true});
});

$("open-data-folder")?.addEventListener("click", () => {
  const api = desktopApi();
  if (api && typeof api.open_runs_root === "function") api.open_runs_root();
});
$("open-run-folder-btn")?.addEventListener("click", () => {
  const api = desktopApi();
  if (api && runId && typeof api.open_run_folder === "function") api.open_run_folder(runId);
});

/* ============== Record Tabs with Spring Slider (Scroll-Anchored) ============== */
const tabs = [...$("record-tabs").querySelectorAll("[role=tab]")];
function activateTab(selected, focus = false) {
  const tabBar = $("record-tabs");
  const beforeTop = tabBar ? tabBar.getBoundingClientRect().top : 0;
  for (const tab of tabs) {
    const isSelected = tab === selected;
    tab.setAttribute("aria-selected", String(isSelected));
    tab.tabIndex = isSelected ? 0 : -1;
    $("panel-" + tab.dataset.panel).hidden = !isSelected;
  }
  positionSlider($("record-tab-slider"), selected, 14);
  if (focus) selected.focus({preventScroll: true});
  if (tabBar) {
    const afterTop = tabBar.getBoundingClientRect().top;
    const delta = afterTop - beforeTop;
    if (Math.abs(delta) > 1) {
      window.scrollBy({top: delta, left: 0, behavior: "instant"});
    }
  }
}
for (const tab of tabs) {
  tab.addEventListener("click", () => activateTab(tab));
  tab.addEventListener("keydown", (event) => {
    const index = tabs.indexOf(tab);
    const next = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index - 1 + tabs.length) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    activateTab(tabs[next], true);
  });
}

/* ============== Settings Modal & Live i18n Synchronization ============== */
function syncSettingsChips() {
  if (!I18N) return;
  const prefs = I18N.prefs;
  document.querySelectorAll("#settings-dialog .pref-options").forEach((group) => {
    const key = group.dataset.prefKey;
    const current = String(prefs[key] ?? "");
    group.querySelectorAll(".pref-chip").forEach((chip) => {
      chip.setAttribute("aria-pressed", String(chip.dataset.prefVal === current));
    });
  });
}

function openSettings() {
  syncSettingsChips();
  $("settings-dialog").showModal();
}
$("open-settings").addEventListener("click", openSettings);
$("rail-settings-btn").addEventListener("click", openSettings);
$("close-settings").addEventListener("click", () => $("settings-dialog").close());
$("settings-x").addEventListener("click", () => $("settings-dialog").close());
$("reset-settings").addEventListener("click", () => {
  if (I18N) I18N.resetPrefs();
  syncSettingsChips();
});

document.querySelectorAll("#settings-dialog .pref-options").forEach((group) => {
  const key = group.dataset.prefKey;
  group.addEventListener("click", (event) => {
    const chip = event.target.closest(".pref-chip");
    if (!chip || !I18N) return;
    I18N.setPref(key, chip.dataset.prefVal);
    syncSettingsChips();
  });
});

if (I18N) {
  I18N.onChange((newPrefs, changedKey) => {
    syncRailToggle();
    const api = desktopApi();
    if (api) {
      if ((changedKey === "closeBehavior" || changedKey === "reset") && typeof api.set_close_behavior === "function") {
        api.set_close_behavior(newPrefs.closeBehavior || "exit").catch(() => {});
      }
      if ((changedKey === "lang" || changedKey === "reset") && typeof api.set_language === "function") {
        api.set_language(newPrefs.lang || "zh").catch(() => {});
      }
    }
    for (const role of roleKeys) {
      roleTitleEls[role].textContent = roleLabel(role);
      const sel = $("effort-" + role);
      for (const opt of sel.options) opt.textContent = effortLabel(opt.value);
    }
    showModels();
    showSearchModels();
    setStatus(runStatus);
    if (lastSnapshot) {
      renderSnapshot(lastSnapshot);
      redrawFilteredEvents(false);
    } else {
      updateHeroMetrics(null);
      updateEventCountsUI();
    }
    renderHistory();
    renderVaultMenus();
    if ((changedKey === "lang" || changedKey === "reset") && !taskEditedByUser) {
      loadStandardSkeleton(false);
    }
    updateCount();
    setTaskExpanded(taskExpanded);
    requestAnimationFrame(repositionAllSliders);
  });
}

/* ============== Boot Sequence ============== */
if (I18N) I18N.applyAppearance();
syncRailToggle();
setTaskExpanded(false);
loadStandardSkeleton(false);
showModels();
updateCount();
updateEventCountsUI();
requestAnimationFrame(repositionAllSliders);
syncDesktopChrome();

const requestedRun = new URLSearchParams(window.location.search).get("run");
openRun(/^[0-9a-f]{32}$/.test(requestedRun || "") ? requestedRun : null);
refreshHistory(true);
loadSavedCredentials();

// Note: Intentionally DO NOT auto-fill API Base/Key or Search API Base/Key on startup.
// Users pick from their encrypted browser-style credential vault or enter manually.
(async () => {
  try {
    const data = await request("/api/chatgpt/status");
    if (!chatgptConnecting) showChatGPTConnection(data);
  } catch {
    // Missing ChatGPT login must not disable API configuration.
  }
})();
