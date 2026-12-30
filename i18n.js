"use strict";

/* ============================================================================
   Syzygy Bilingual i18n (zh-CN Default + English) & Appearance Preferences
   ============================================================================ */
(function (global) {
  const PREFS_KEY = "syzygy.prefs.v1";
  const DEFAULT_PREFS = {
    lang: "zh",
    fontSize: "14.5",
    fontFamily: "sans",
    contrast: "standard",
    density: "comfortable",
    motion: "full",
    closeBehavior: "exit",
    railCollapsed: false,
  };

  const DICT = {
    zh: {
      pageTitle: "Syzygy · 数学研究工作台",
      brandSubtitle: "数学研究工作台",
      eyebrowWorkspace: "工作区",
      navTask: "任务书",
      navConfig: "模型配置",
      navMonitor: "研究进度",
      navRecords: "研究记录",
      eyebrowHistory: "运行历史",
      manage: "管理",
      done: "完成",
      newRunTitle: "返回新建运行",
      selectAll: "全选",
      deleteBtn: "删除",
      noHistory: "暂无运行记录",
      localWorkspace: "本地工作区",
      folderBtn: "目录",
      settingsBtn: "设置",
      crumbRoot: "研究项目",
      crumbDefault: "数学研究",
      viewAll: "全览",
      viewSetup: "配置编排",
      viewMonitor: "实时监控",
      viewRecords: "记录与论文",
      toggleRailTitle: "收起或展开侧边栏",
      heroEyebrow: "MATHEMATICAL RESEARCH WORKBENCH",
      heroVerifiedSeal: "✦ Q.E.D. 目标已核验",
      heroTitleDefault: "研究工作台",
      heroSubtitleDefault: "编排文献检索、并行推导与独立核验，在同一处追踪研究证据和论文产物。",
      heroSubtitleActive: "独立多路线并行推进、依赖 DAG 分项核验与结构化论文编译。",
      heroFormalTargetSummary: "展开完整形式化目标",
      heroFormalTargetHide: "收起完整形式化目标",
      kpiRounds: "推进轮次",
      kpiFacts: "已核验事实",
      kpiRoutes: "路线与核验项",
      kpiPaper: "论文与复核",
      kpiWaiting: "等待启动",
      kpiIndependentPass: "独立审查通过",
      kpiDagSchedule: "DAG 分项调度",
      kpiPaperWait: "待生成",
      kpiPaperSubWait: "目标通过后写作",
      kpiPaperPdfOk: "PDF 通过",
      kpiPaperAllPass: "数学·编辑·排版 ✓",
      kpiPaperTexReady: "LaTeX 就绪",
      kpiPaperStudying: "研究中",

      taskEyebrow: "任务输入",
      taskTitle: "研究任务书",
      importFile: "↑ 导入文件",
      mdModeEdit: "编辑",
      mdModeSplit: "分屏预览",
      mdModePreview: "纯预览",
      mdExpand: "宽屏",
      mdCollapse: "缩小",
      loadSample: "载入示例任务",
      loadSkeleton: "恢复标准骨架",
      viewFormatExample: "查看格式范例",
      taskPlaceholder: "使用 Markdown 与 LaTeX 编写研究任务书，或导入 .md / .txt 文件。",
      taskNoteSkeleton: "标准任务书骨架 · 支持 Markdown & LaTeX 实时预览",
      taskNotePlain: "Markdown / LaTeX",
      formatExampleSummary: "任务书格式范例",
      previewLabel: "实时渲染预览 (Markdown + KaTeX)",

      configEyebrow: "研究编排",
      configTitle: "模型配置",
      connectChatGPT: "连接至 ChatGPT",
      connectedChatGPT: "ChatGPT 已连接",
      waitingChatGPT: "等待 ChatGPT 登录…",
      apiBaseLabel: "API 地址（Responses 兼容）",
      apiKeyLabel: "API Key",
      savedKeysBtn: "已保存密钥",
      fetchModels: "识别模型",
      fetchingModels: "识别中…",
      probingModels: "检测能力…",
      probeRowText: "实测 Responses 与网页检索能力（会发送少量请求）",
      keyHelpDefault: "默认留空。填写兼容 Responses 接口的地址与密钥，支持像浏览器密码一样加密保存并一键自动填入；也可连接 ChatGPT 套餐。",
      keyHelpChatGPT: "正在使用 ChatGPT 套餐。请继续点击“识别模型”，选择模型与推理强度。此连接的输出长度由服务端限制，现有输出上限参数不发送。",
      vaultSavePrompt: "保存此地址与密钥以便下次点击自动填入？",
      vaultLabelPlaceholder: "备注名称（如 OpenRouter 主力）",
      vaultBackupLabelPlaceholder: "备注名称（如 DeepSeek 备用通道）",
      vaultSaveBtn: "保存密钥",
      vaultDismissBtn: "暂不",
      vaultEmpty: "暂无已保存的密钥。手动输入后可一键加密保存。",
      vaultSavedNotice: "密钥已通过 Windows 本机加密保存，下次点击即可自动填入。",
      vaultDeletedNotice: "已移除该保存的密钥。",
      vaultFilledNotice: "已自动填入保存的 API 配置。",
      searchPanelSummary: "备用 API 通道（联网搜索 & 统筹 Agent 断联备用）",
      searchPanelHelp: "可选备用通道：当主通道无联网搜索能力时承担文献联网检索与网页读取；当主通道断联或限流时作为统筹 Agent 的高可用备用通道。只需选择一个备用模型即可。",
      searchBaseLabel: "备用 API 地址",
      searchKeyLabel: "备用 API Key",
      fetchSearchModels: "识别备用模型",
      searchModelLabel: "备用通道模型",
      colAgent: "子Agent",
      colModel: "模型",
      colCap: "能力",
      colEffort: "推理强度",

      maxRoundsLabel: "每条路线轮次上限",
      maxRoundsHint: "0 表示持续研究",
      workerTokensLabel: "Worker 首次输出上限",
      workerTokensHint: "tokens · 触顶后可提高到 128,000",
      resumeCurrentSettings: "使用上方模型配置继续",
      pauseModeLabel: "暂停方式",
      pauseQuick: "快速整理可见进度",
      pauseFinish: "等待当前调用完成",
      pauseBtnFinish: "保存后暂停",
      pauseBtnQuick: "整理并暂停",
      pausingBtn: "正在保存…",
      resumeBtn: "继续研究",
      resumingBtn: "正在恢复…",
      stopBtn: "停止运行",
      startBtn: "开始研究",

      monitorEyebrow: "实时监控",
      monitorTitle: "研究进度",
      runTitleDefault: "启动后跟踪各Agent与核验活动。",
      openRunFolder: "打开运行目录",
      timelineTitle: "活动时间线",
      filterAll: "全部",
      filterSubmission: "正式提交",
      filterReview: "核验与审查",
      filterError: "异常",
      eventEmptyDefault: "研究启动后，模型调用、提交与验证反馈会显示在这里。",
      eventEmptyFiltered: "当前筛选条件下暂无事件。",

      recordsEyebrow: "研究产物",
      recordsTitle: "研究记录与论文",
      viewSnapshot: "查看本轮任务书与模型",
      hideSnapshot: "收起任务书与模型",
      snapshotTitle: "运行快照 · 原任务书与模型配置",
      copyTaskToEditor: "载入到任务书编辑区",
      snapshotModels: "模型与参数",
      snapshotTask: "原始 TASK.md（渲染预览）",
      tabFacts: "已核验事实",
      tabMemory: "全局记忆",
      tabLiterature: "公开文献",
      tabArtifacts: "LaTeX / PDF",
      tabGuidance: "输入提示",
      guidanceClue: "补充线索",
      guidanceInfo: "补充信息",
      guidanceSuggestion: "研究建议",
      guidanceDirection: "调整方向",
      guidanceDeliveryLabel: "注入时机",
      guidanceDeliveryAuto: "统筹 Agent 择机注入",
      guidanceDeliveryImmediate: "下一轮立即注入",
      guidanceDeliveryDeadline: "最迟 N 轮内强制注入",
      guidanceMaxWaitLabel: "不晚于接下来",
      guidanceRoundsUnit: "轮内",
      guidanceTargetLabel: "目标路线",
      guidanceTargetAuto: "统筹自动匹配路线",
      guidanceTargetAll: "全部路线",
      guidancePlaceholder: "输入数学线索、前提或路线指示",
      guidanceSend: "提交给各 Worker",
      guidanceSending: "提交中…",
      guidanceDisabledHelp: "请选择一条正在研究或已暂停、可继续研究的运行。",
      footerText: "Syzygy · 数学研究工作台 · Ivory Atelier Edition",

      deleteDialogTitle: "删除运行记录？",
      cancel: "取消",
      confirmDelete: "永久删除",

      // Settings modal
      settingsTitle: "工作台偏好设置",
      settingsSubtitle: "自定义界面语言、字体字号、对比度与动效，配置自动保存至本机。",
      prefLang: "界面语言 / Language",
      prefFontSize: "字体字号",
      prefFontSizeSm: "紧凑 (13px)",
      prefFontSizeMd: "标准 (14.5px)",
      prefFontSizeLg: "舒适 (16px)",
      prefFontSizeXl: "大号 (17.5px)",
      prefFontFamily: "字体方案",
      prefFontSans: "现代无衬线",
      prefFontSerif: "学术衬线",
      prefFontMono: "代码等宽",
      prefContrast: "对比度与底色",
      prefContrastStd: "标准柔光",
      prefContrastHigh: "增强高对比",
      prefContrastWarm: "护眼暖纸",
      prefDensity: "界面密度",
      prefDensityComf: "标准舒适",
      prefDensityComp: "信息紧凑",
      prefMotion: "微交互动效",
      prefMotionFull: "流畅动效",
      prefMotionReduced: "减弱动效",
      prefCloseBehavior: "关闭窗口时",
      prefCloseExit: "直接退出",
      prefCloseTray: "缩小到托盘（后台继续运行）",
      prefReset: "恢复默认",
      prefClose: "完成",
    },
    en: {
      pageTitle: "Syzygy · Mathematical Research Workbench",
      brandSubtitle: "Research Workbench",
      eyebrowWorkspace: "WORKSPACE",
      navTask: "Task Spec",
      navConfig: "Model Setup",
      navMonitor: "Live Progress",
      navRecords: "Records & Paper",
      eyebrowHistory: "RUN HISTORY",
      manage: "Manage",
      done: "Done",
      newRunTitle: "Start a new research run",
      selectAll: "Select all",
      deleteBtn: "Delete",
      noHistory: "No saved runs yet",
      localWorkspace: "Local Workspace",
      folderBtn: "Folder",
      settingsBtn: "Settings",
      crumbRoot: "Research",
      crumbDefault: "Mathematics",
      viewAll: "Overview",
      viewSetup: "Setup",
      viewMonitor: "Live Monitor",
      viewRecords: "Records & Paper",
      toggleRailTitle: "Collapse or Expand Sidebar",
      heroEyebrow: "MATHEMATICAL RESEARCH WORKBENCH",
      heroVerifiedSeal: "✦ Q.E.D. Verified",
      heroTitleDefault: "Research Workbench",
      heroSubtitleDefault: "Orchestrate literature review, parallel derivations, independent DAG verification, and LaTeX/PDF publication.",
      heroSubtitleActive: "Parallel route exploration, dependency-aware DAG verification, and structured LaTeX typesetting.",
      heroFormalTargetSummary: "Show Full Formal Target",
      heroFormalTargetHide: "Hide Formal Target",
      kpiRounds: "Max Rounds",
      kpiFacts: "Verified Facts",
      kpiRoutes: "Routes & Units",
      kpiPaper: "Paper & Audit",
      kpiWaiting: "Ready to launch",
      kpiIndependentPass: "Audit passed",
      kpiDagSchedule: "DAG unit scheduling",
      kpiPaperWait: "Pending",
      kpiPaperSubWait: "Drafted after Q.E.D.",
      kpiPaperPdfOk: "PDF Passed",
      kpiPaperAllPass: "Math · Edit · Layout ✓",
      kpiPaperTexReady: "LaTeX Ready",
      kpiPaperStudying: "In Progress",

      taskEyebrow: "TASK SPECIFICATION",
      taskTitle: "Research Task Book",
      importFile: "↑ Import File",
      mdModeEdit: "Edit",
      mdModeSplit: "Split Preview",
      mdModePreview: "Preview",
      mdExpand: "Expand",
      mdCollapse: "Shrink",
      loadSample: "Load Sample Task",
      loadSkeleton: "Reset Standard Skeleton",
      viewFormatExample: "Format Reference",
      taskPlaceholder: "Author your mathematical task in Markdown + LaTeX, or import a .md / .txt file.",
      taskNoteSkeleton: "Standard Task Skeleton · Live Markdown & LaTeX Preview",
      taskNotePlain: "Markdown / LaTeX",
      formatExampleSummary: "Task Book Format Reference",
      previewLabel: "Live Rendered Preview (Markdown + KaTeX)",

      configEyebrow: "ORCHESTRATION",
      configTitle: "Model Configuration",
      connectChatGPT: "Connect ChatGPT",
      connectedChatGPT: "ChatGPT Connected",
      waitingChatGPT: "Waiting for ChatGPT…",
      apiBaseLabel: "API Base URL (Responses Compatible)",
      apiKeyLabel: "API Key",
      savedKeysBtn: "Saved Keys",
      fetchModels: "Discover Models",
      fetchingModels: "Loading…",
      probingModels: "Probing…",
      probeRowText: "Probe Responses API & web search capabilities (sends a few lightweight calls)",
      keyHelpDefault: "Empty by default. Enter a Responses-compatible endpoint & API key, save encrypted credentials for one-click autofill like a browser vault, or connect ChatGPT.",
      keyHelpChatGPT: "Using your ChatGPT plan. Click 'Discover Models' to choose models and reasoning efforts. Output limits are managed by the service.",
      vaultSavePrompt: "Save this endpoint & key for one-click autofill next time?",
      vaultLabelPlaceholder: "Label (e.g. OpenRouter Primary)",
      vaultBackupLabelPlaceholder: "Label (e.g. DeepSeek Backup Channel)",
      vaultSaveBtn: "Save Key",
      vaultDismissBtn: "Not now",
      vaultEmpty: "No saved keys yet. Enter a key to save it encrypted on this device.",
      vaultSavedNotice: "Credential encrypted via Windows DPAPI and saved for one-click autofill.",
      vaultDeletedNotice: "Removed saved credential.",
      vaultFilledNotice: "Autofilled saved API credential.",
      searchPanelSummary: "Backup API Channel (Web Search & Coordinator Failover)",
      searchPanelHelp: "Optional backup channel: serves literature web search when the primary channel lacks web access, and acts as Coordinator Agent's failover channel if the primary gateway disconnects. Pick a single model.",
      searchBaseLabel: "Backup API Base URL",
      searchKeyLabel: "Backup API Key",
      fetchSearchModels: "Discover Backup Models",
      searchModelLabel: "Backup Channel Model",
      colAgent: "Agent",
      colModel: "Model",
      colCap: "Capability",
      colEffort: "Reasoning Effort",

      maxRoundsLabel: "Max Rounds / Route",
      maxRoundsHint: "0 = unlimited until Q.E.D.",
      workerTokensLabel: "Worker Initial Output Cap",
      workerTokensHint: "tokens · escalates up to 128,000",
      resumeCurrentSettings: "Resume with current model config",
      pauseModeLabel: "Pause Mode",
      pauseQuick: "Quick summarize visible output",
      pauseFinish: "Wait for active call to finish",
      pauseBtnFinish: "Save & Pause",
      pauseBtnQuick: "Summarize & Pause",
      pausingBtn: "Saving…",
      resumeBtn: "Resume Research",
      resumingBtn: "Resuming…",
      stopBtn: "Stop Run",
      startBtn: "Start Research",

      monitorEyebrow: "LIVE MONITOR",
      monitorTitle: "Research Progress",
      runTitleDefault: "Track parallel agents and verification DAGs once started.",
      openRunFolder: "Open Run Folder",
      timelineTitle: "Activity Timeline",
      filterAll: "All",
      filterSubmission: "Submissions",
      filterReview: "Verification",
      filterError: "Errors",
      eventEmptyDefault: "Model calls, submissions, and verification verdicts appear here once running.",
      eventEmptyFiltered: "No events match the current filter.",

      recordsEyebrow: "ARTIFACTS & MEMORY",
      recordsTitle: "Research Records & Paper",
      viewSnapshot: "Inspect Run Task & Models",
      hideSnapshot: "Hide Run Snapshot",
      snapshotTitle: "Run Snapshot · Original Task & Model Config",
      copyTaskToEditor: "Load into Task Editor",
      snapshotModels: "Models & Parameters",
      snapshotTask: "Original TASK.md (Rendered)",
      tabFacts: "Verified Facts",
      tabMemory: "Global Memory",
      tabLiterature: "Literature",
      tabArtifacts: "LaTeX / PDF",
      tabGuidance: "User Guidance",
      guidanceClue: "Clue",
      guidanceInfo: "Given Premise",
      guidanceSuggestion: "Suggestion",
      guidanceDirection: "Redirect",
      guidanceDeliveryLabel: "Delivery Timing",
      guidanceDeliveryAuto: "Coordinator Scheduled",
      guidanceDeliveryImmediate: "Immediate Next Round",
      guidanceDeliveryDeadline: "Hard Deadline (≤ N Rounds)",
      guidanceMaxWaitLabel: "Within next",
      guidanceRoundsUnit: "rounds",
      guidanceTargetLabel: "Target Routes",
      guidanceTargetAuto: "Coordinator Auto-Match",
      guidanceTargetAll: "All Active Routes",
      guidancePlaceholder: "Enter mathematical clues, premises, or route adjustments",
      guidanceSend: "Send to Workers",
      guidanceSending: "Sending…",
      guidanceDisabledHelp: "Select an active or resumable paused run to inject guidance.",
      footerText: "Syzygy · Mathematical Research Workbench · Ivory Atelier Edition",

      deleteDialogTitle: "Delete Run History?",
      cancel: "Cancel",
      confirmDelete: "Delete Permanently",

      settingsTitle: "Workspace Preferences",
      settingsSubtitle: "Customize language, typography, contrast, and motion. Saved automatically on this device.",
      prefLang: "Language / 界面语言",
      prefFontSize: "Font Size",
      prefFontSizeSm: "Compact (13px)",
      prefFontSizeMd: "Standard (14.5px)",
      prefFontSizeLg: "Comfortable (16px)",
      prefFontSizeXl: "Large (17.5px)",
      prefFontFamily: "Typeface",
      prefFontSans: "Modern Sans",
      prefFontSerif: "Academic Serif",
      prefFontMono: "Code Monospace",
      prefContrast: "Contrast & Surface",
      prefContrastStd: "Standard Porcelain",
      prefContrastHigh: "High Contrast",
      prefContrastWarm: "Warm Paper",
      prefDensity: "Layout Density",
      prefDensityComf: "Comfortable",
      prefDensityComp: "Compact",
      prefMotion: "Micro-Interactions",
      prefMotionFull: "Smooth Motion",
      prefMotionReduced: "Reduced Motion",
      prefCloseBehavior: "When Closing Window",
      prefCloseExit: "Exit Application",
      prefCloseTray: "Minimize to Tray (Keep Running)",
      prefReset: "Reset Defaults",
      prefClose: "Done",
    },
  };

  const STATUS_MAP = {
    zh: {
      queued: "已排队", running: "进行中", waiting: "等待中", done: "已完成",
      completed: "目标已核验", inconclusive: "尚未解决", stopped: "已停止",
      stopping: "正在停止", failed: "运行失败", error: "出错", idle: "待启动",
      pausing: "正在保存后暂停", paused: "已暂停",
    },
    en: {
      queued: "Queued", running: "Running", waiting: "Waiting", done: "Verified",
      completed: "Verified (Q.E.D.)", inconclusive: "Inconclusive", stopped: "Stopped",
      stopping: "Stopping", failed: "Failed", error: "Error", idle: "Idle",
      pausing: "Pausing", paused: "Paused",
    },
  };

  const ROLE_MAP = {
    zh: {
      main: "主Agent", coordinator: "统筹Agent", literature: "文献Agent", worker: "研究 Worker",
      verifier: "独立核验Agent", paper: "论文Agent",
    },
    en: {
      main: "Main Agent", coordinator: "Coordinator Agent", literature: "Literature Agent", worker: "Research Worker",
      verifier: "Verifier Agent", paper: "Paper Agent",
    },
  };

  const EFFORT_MAP = {
    zh: {
      "": "模型默认", none: "不启用 (none)", minimal: "最少 (minimal)",
      low: "低 (low)", medium: "中 (medium)", high: "高 (high)",
      xhigh: "极高 (xhigh)", max: "最高 (max)", ultra: "Ultra (ultra)",
    },
    en: {
      "": "Model Default", none: "None", minimal: "Minimal",
      low: "Low", medium: "Medium", high: "High",
      xhigh: "Extra High (xhigh)", max: "Max", ultra: "Ultra",
    },
  };

  function loadPrefs() {
    try {
      const saved = JSON.parse(global.localStorage.getItem(PREFS_KEY) || "{}");
      return {...DEFAULT_PREFS, ...(saved && typeof saved === "object" ? saved : {})};
    } catch {
      return {...DEFAULT_PREFS};
    }
  }

  let prefs = loadPrefs();
  const listeners = [];

  function savePrefs() {
    try {
      global.localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
    } catch {}
  }

  function t(key) {
    const lang = prefs.lang === "en" ? "en" : "zh";
    return DICT[lang][key] ?? DICT.zh[key] ?? key;
  }

  const ROUTE_LABELS_EN = {
    "正向证明": "Direct Proof",
    "反向检验": "Counterexample Search",
    "正向证明 核验规划": "Direct Proof · Review Plan",
    "反向检验 核验规划": "Counterexample Search · Review Plan",
    "整体审查": "Overall Review",
    "稿件审阅": "Paper Review",
    "稿件编排": "Paper Outline",
    "定向修订": "Targeted Revision",
    "全文撰写": "Full Draft",
  };

  const PROGRESS_EXACT_EN = {
    "读取任务书并规划独立研究路线。": "Parsing task book and planning independent research routes.",
    "检索公开文献并定位可读全文。": "Searching public literature and locating readable full text.",
    "正在检索公开论文并定位可访问正文": "Searching scholarly papers and locating accessible full text.",
    "正在按论文段落和方程整理引用及适用条件": "Extracting citations, passages, and applicability conditions.",
    "在线阅读工具已打开公开页面。": "Online reader opened public source page.",
    "本轮阅读没有返回新的网页证据，继续使用已取得的正文。": "No additional web evidence returned; continuing with fetched full text.",
    "本轮检索没有找到可核对的论文链接": "No verifiable paper links found in this search round.",
    "整理已收到的各路线核验结果。": "Curating verified outcomes across active routes.",
    "全局记忆检查点已保存。": "Global Memory checkpoint saved.",
    "运行已停止。": "Run stopped.",
    "已结束当前调度。": "Current schedule ended.",
    "上一次运行已中断。": "Previous run was interrupted.",
    "上一次本地服务已中断。可从最近保存的步骤继续，未完成的调用需要重新执行。": "Previous local session was interrupted. You may resume from the latest saved checkpoint; unfinished calls will rerun.",
    "工作进度已保存，等待继续。": "Progress saved; awaiting resume.",
    "进度已保存，已暂停。现在可以关闭网页和本地服务、断网或关机；下次从运行历史继续。": "Progress saved and paused. You may safely close the app or shut down, then resume from Run History.",
    "从本地保存的进度继续研究，保留各路线轮次、独立笔记和待核验提交。": "Resuming from saved local checkpoint with route rounds, private notes, and pending submissions preserved.",
    "所选 Agent 重试完成，进度已保存。其他路线保持原进度，可按需继续研究。": "Selected agent retry finished and saved. Other routes remain intact and ready to resume.",
    "组织论文章节与引用。": "Organizing manuscript sections and citations.",
    "为各项结论安排唯一证明位置。": "Assigning unique proof locations for each verified result.",
    "编译 PDF 并检查公式、引用和版面。": "Compiling PDF and checking equations, references, and layout.",
    "正文已写好，等待独立审阅。": "Draft complete; awaiting independent review.",
    "数学与编辑复核均通过。": "Both mathematical and editorial reviews passed.",
    "定向修订完成，等待复核。": "Targeted revision complete; awaiting re-review.",
    "已生成 paper.tex 和 paper.pdf。": "Generated paper.tex and paper.pdf.",
    "研究已形成论文与 PDF。": "Research completed with final LaTeX manuscript and PDF.",
    "已生成待审稿件。请查看论文复核意见。": "Draft manuscript generated; please inspect reviewer comments.",
    "主 Agent 正在评估核验工作量并规划拆分。": "Main Agent is analyzing verification structure and planning units.",
    "主 Agent 正在拆解核验逻辑依赖（预算装箱由统筹 Agent 编排）。": "Main Agent is decomposing verification logic DAG (Coordinator handles packing & budgets).",
    "所有分项已返回，正在独立审查完整原文、逻辑衔接和声明范围。": "All unit checks returned; running independent overall review of composition and scope.",
    "正在独立核验局部引理的全部推导、衔接与范围。": "Independently verifying full derivation, composition, and scope of local lemma.",
    "单次核验暂未闭合，进入分项核验与整体审查。": "Single-pass check inconclusive; escalating to unit DAG and overall review.",
    "整体审查确认原稿缺口，提前结束本次分项调度并退回修订。": "Overall reviewer confirmed proof gaps; halting remaining units and returning for revision.",
    "整体审查独立复算后解除缺口。": "Overall reviewer independently recomputed and cleared the flagged gap.",
    "本轮仍有未解决的退回意见，等待下一轮换线继续。": "Unresolved revision comments remain; pivoting sub-route on next round.",
    "已收到手动重试请求，正在重新执行该步骤。": "Manual retry requested; re-executing failed step.",
    "正在重试已保存的失败步骤。": "Retrying saved failed step.",
    "已请求继续，子 Agent 将从保存的步骤续接。": "Resume requested; agent continuing from saved step.",
    "已请求暂停，等待当前调用完成。": "Pause requested; waiting for active call to finish.",
    "已请求整理后暂停，将保存本角色收到的文字。": "Quick pause requested; summarizing visible partial output.",
    "本角色的暂停笔记和已收到文字已保存；未完成内容尚未核验。": "Pause note and partial output saved (unverified).",
    "API 已连接，等待模型输出。": "API connected; awaiting model output.",
    "模型正在推理。": "Model is reasoning.",
    "模型正在生成正式提交。": "Model is generating formal submission.",
    "模型正在生成审查意见。": "Model is generating review verdict.",
    "正在接收非流式响应，等待完整结果。": "Receiving buffered response; waiting for completion.",
    "主通道无联网搜索能力，自动切换至备用 API 通道执行联网检索。": "Primary channel lacks web search; switched to Backup API Channel for web retrieval.",
    "主通道联网请求异常，尝试通过备用 API 通道完成文献检索。": "Primary web request failed; retrying via Backup API Channel.",
    "输出达到上限，正在收束为更小的可核验结论。": "Output cap reached; narrowing to a smaller independently verifiable claim.",
    "等待任务分派": "Awaiting assignment",
    "分项核验结束：通过。": "Unit check finished: Passed.",
    "分项核验结束：需修订。": "Unit check finished: Revision needed.",
    "分项核验结束：未完成。": "Unit check finished: Incomplete.",
    "分项核验结束：仅条件通过。": "Unit check finished: Conditional pass.",
    "分项核验结束：需要进一步拆分。": "Unit check finished: Further split required.",
  };

  function translateRouteName(text) {
    if (prefs.lang !== "en" || !text) return text || "";
    let out = String(text);
    for (const [zh, en] of Object.entries(ROUTE_LABELS_EN)) {
      if (out.includes(zh)) out = out.replaceAll(zh, en);
    }
    out = out.replace(/核验规划/g, "Review Plan").replace(/分项\s*/g, "Unit ").replace(/主\s*Agent/g, "Main Agent");
    return out;
  }

  function translateProgress(text) {
    if (prefs.lang !== "en" || !text) return text || "";
    const raw = String(text).trim();
    if (PROGRESS_EXACT_EN[raw]) return PROGRESS_EXACT_EN[raw];
    let m;
    if ((m = /^已规划 (\d+) 条独立路线。$/.exec(raw))) return `Planned ${m[1]} independent research routes.`;
    if ((m = /^已启动 (\d+) 条路线，各路线独立计轮。$/.exec(raw))) return `Launched ${m[1]} routes with independent round pacing.`;
    if ((m = /^已整理 (\d+) 篇文献记录。$/.exec(raw))) return `Compiled ${m[1]} literature records.`;
    if ((m = /^已整理 (\d+) 条文献，其中 (\d+) 条附有可追溯的阅读笔记$/.exec(raw))) return `Compiled ${m[1]} references (${m[2]} with source-grounded reading notes).`;
    if ((m = /^正在查阅与任务相关的文献（(\d+) 条候选）$/.exec(raw))) return `Reading task-relevant papers (${m[1]} candidates).`;
    if ((m = /^网页检索已执行，取得 (\d+) 条来源链接。$/.exec(raw))) return `Web search completed with ${m[1]} source URLs.`;
    if ((m = /^已按本次论证规划 (\d+) 份独立核验。(.*)$/.exec(raw))) {
      const adj = m[2].match(/已为 (\d+) 份任务补足预算余量/);
      return `Planned ${m[1]} independent verification units.` + (adj ? ` Padded budget headroom for ${adj[1]} units.` : "");
    }
    if ((m = /^主 Agent 正在规划本次核验，输出上限 ([\d,]+) tokens。$/.exec(raw))) return `Main Agent planning verification DAG (output cap ${m[1]} tokens).`;
    if ((m = /^统筹 Agent 已为 (\d+) 个数学核验单元编译预算与装箱参数（有效上限 ([\d,]+) tokens）。$/.exec(raw))) {
      return `Coordinator compiled budgets and packing for ${m[1]} verification units (effective cap ${m[2]} tokens).`;
    }
    if ((m = /^第 (\d+) 轮 · 第 (\d+) 次提交 · (研究|根据退回意见修订|更换子路线)$/.exec(raw))) {
      const act = {"研究": "Exploring", "根据退回意见修订": "Revising per review", "更换子路线": "Pivoting sub-route"}[m[3]];
      return `Round ${m[1]} · Attempt ${m[2]} · ${act}`;
    }
    if ((m = /^(S-[^\s]+) 已通过核验。$/.exec(raw))) return `${m[1]} passed independent verification.`;
    if ((m = /^(S-[^\s]+) 已退回，修订意见已发给 Worker。$/.exec(raw))) return `${m[1]} returned for revision; feedback delivered to Worker.`;
    if ((m = /^开始核验「(.+?)」的 (S-[^\s]+)：(.+?)（整体上限 ([\d,]+) tokens）。$/.exec(raw))) {
      const mode = m[3].includes("独立完整核验") ? "Direct single-pass audit" : "DAG decomposition & overall audit";
      return `Verifying ${m[2]} (${translateRouteName(m[1])}): ${mode} (cap ${m[4]} tokens).`;
    }
    if ((m = /^分别核验：(.+?)，输出上限 ([\d,]+) tokens/.exec(raw))) {
      return `Checking unit: ${m[1]} (output cap ${m[2]} tokens).`;
    }
    if ((m = /^复用分项核验证据：(.+?)（来自 (S-[^\s]+)）。$/.exec(raw))) {
      return `Reused certified unit evidence: ${m[1]} (from ${m[2]}).`;
    }
    if ((m = /^合并尚未开始的串行分项：(\d+) 组 → (\d+) 组，全部原核验义务保留。$/.exec(raw))) {
      return `Packed serial pending units: ${m[1]} → ${m[2]} groups (all obligations preserved).`;
    }
    if ((m = /^已按 ID 查阅归档材料（(\d+) 条可用）。$/.exec(raw))) return `Resolved ${m[1]} archived record(s) by ID.`;
    if ((m = /^该路线已达到 (\d+) 轮上限。$/.exec(raw))) return `Route reached the ${m[1]}-round limit.`;
    if ((m = /^已规划 (\d+) 节及结论依赖。$/.exec(raw))) return `Outlined ${m[1]} sections and claim dependency map.`;
    if ((m = /^撰写(.+?)。$/.exec(raw))) return `Drafting ${translateRouteName(m[1])}.`;
    if ((m = /^独立审阅第 (\d+) 版稿件的数学与编辑质量。$/.exec(raw))) return `Independently reviewing draft v${m[1]} for math and editorial rigor.`;
    if ((m = /^定向修订 (\d+) 个稿件对象。$/.exec(raw))) return `Applying targeted revisions to ${m[1]} manuscript block(s).`;
    if ((m = /^第 (\d+) 轮纳入用户提示 (.+?)。(.*)$/.exec(raw))) {
      return `Round ${m[1]} incorporated user guidance ${m[2]}.` + (m[3] ? " (Hard deadline enforced)" : "");
    }
    if ((m = /^(.+?) · 正在向 (.+?) 发送请求，等待网关响应。$/.exec(raw))) return `${m[1]} · Sending request to ${m[2]}…`;
    if ((m = /^(.+?) · (API 已连接，等待模型输出。|模型正在推理。|模型正在生成正式提交。|模型正在生成审查意见。|正在接收非流式响应，等待完整结果。)$/.exec(raw))) {
      return `${m[1]} · ${PROGRESS_EXACT_EN[m[2]] || m[2]}`;
    }
    if ((m = /^本次输出上限 ([\d,]+) tokens。$/.exec(raw))) return `Output cap set to ${m[1]} tokens.`;
    if ((m = /^已收录 (F-[^\s]+) · ([\s\S]+)$/.exec(raw))) return `Recorded verified fact ${m[1]} · ${m[2]}`;
    if ((m = /^\[统筹自动恢复\] ([^\s]+) 第 (\d+)\/(\d+) 次退避重试（等待 (\d+)s）：([\s\S]+)$/.exec(raw))) {
      return `[Coordinator Auto-Recovery] ${m[1]} retry ${m[2]}/${m[3]} after ${m[4]}s backoff.`;
    }
    if ((m = /^\[统筹熔断隔离\] ([^\s]+) 已停止自动重试并隔离：([\s\S]+)$/.exec(raw))) {
      return `[Coordinator Isolated] ${m[1]} halted after retry limit; healthy sibling routes continue.`;
    }
    if ((m = /^已编排展示摘要：(.+)$/.exec(raw))) return `Updated hero display summary: ${m[1]}`;
    if ((m = /^主通道暂不可用，统筹 Agent 已切换至备用 API 通道（(.+)）。$/.exec(raw))) {
      return `Primary channel degraded; Coordinator failed over to Backup API Channel (${m[1]}).`;
    }
    if ((m = /^仅重试 ([^\s]+) 的失败步骤。$/.exec(raw))) return `Retrying failed step for ${m[1]} only.`;
    if ((m = /^([\s\S]+) 本步骤已保留，等待手动重试。$/.exec(raw))) return `${m[1]} Step preserved; awaiting manual retry.`;
    if ((m = /^模型输出格式有误，正在请求重新提交（第 (\d+)(?:\/(\d+))? 次）。$/.exec(raw))) {
      return `Malformed model JSON; requesting clean resubmission (attempt ${m[1]}${m[2] ? "/" + m[2] : ""}).`;
    }
    if ((m = /^正在自动修复模型提交（第 (\d+)(?:\/(\d+))? 次）：([\s\S]+)$/.exec(raw))) {
      return `Auto-repairing submission schema (attempt ${m[1]}${m[2] ? "/" + m[2] : ""}): ${m[3]}`;
    }
    return raw;
  }

  function applyAppearance() {
    const root = document.documentElement;
    root.lang = prefs.lang === "en" ? "en" : "zh-CN";
    root.dataset.font = prefs.fontFamily || "sans";
    root.dataset.contrast = prefs.contrast || "standard";
    root.dataset.density = prefs.density || "comfortable";
    root.dataset.motion = prefs.motion || "full";
    root.style.setProperty("--base-font-size", (prefs.fontSize || "14.5") + "px");
    document.title = t("pageTitle");
    if (document.body) {
      document.body.classList.toggle("rail-collapsed", Boolean(prefs.railCollapsed));
    }

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.dataset.i18n;
      if (key) el.textContent = t(key);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const key = el.dataset.i18nPlaceholder;
      if (key) el.placeholder = t(key);
    });
    document.querySelectorAll("[data-i18n-title]").forEach((el) => {
      const key = el.dataset.i18nTitle;
      if (key) el.title = t(key);
    });
  }

  function setPref(key, value) {
    prefs = {...prefs, [key]: value};
    savePrefs();
    applyAppearance();
    listeners.forEach((fn) => { try { fn(prefs, key); } catch {} });
  }

  function resetPrefs() {
    prefs = {...DEFAULT_PREFS};
    savePrefs();
    applyAppearance();
    listeners.forEach((fn) => { try { fn(prefs, "reset"); } catch {} });
  }

  global.SyzygyI18n = {
    get prefs() { return {...prefs}; },
    get lang() { return prefs.lang === "en" ? "en" : "zh"; },
    t,
    statusLabel(code) { return (STATUS_MAP[this.lang] || STATUS_MAP.zh)[code] || code; },
    roleLabel(role) { return (ROLE_MAP[this.lang] || ROLE_MAP.zh)[role] || role; },
    effortLabel(val) { return (EFFORT_MAP[this.lang] || EFFORT_MAP.zh)[val] || val; },
    translateRouteName,
    translateProgress,
    setPref,
    resetPrefs,
    applyAppearance,
    onChange(fn) { listeners.push(fn); },
  };
})(window);
