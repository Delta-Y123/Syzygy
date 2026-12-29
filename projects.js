"use strict";

(() => {
  const dialog = $("projects");
  const picker = $("project-picker");
  const view = $("project-view");
  const notice = $("project-notice");
  const roles = {owner: "负责人", researcher: "研究者", reviewer: "审阅者", reader: "只读", removed: "已移除"};
  const kinds = {create: "建项", member: "成员", task: "任务", discussion: "讨论", proof: "证明", review: "复核", merge: "合并"};
  const tabs = ["事实与证明", "成员与贡献", "协作记录", "交换与同步"];
  let current, device, tab = 0, busy = false;
  const short = value => value.slice(0, 10);
  const api = (action, data = {}) => request("/api/projects", {action, project: picker.value, ...data});
  const paragraph = text => node("p", "", text);
  const row = (...items) => {
    const element = node("div", "project-tools");
    element.append(...items);
    return element;
  };
  const author = key => (current.members[key]?.name || "未知成员") + " · " + short(key);
  const details = (title, value) => {
    const el = node("details");
    el.append(node("summary", "", title), node("pre", "", typeof value === "string" ? value : JSON.stringify(value, null, 2)));
    return el;
  };

  function handle(callback) {
    return async () => {
      if (busy) return;
      busy = true;
      picker.disabled = true;
      notice.textContent = "";
      try {
        await callback();
      } catch (error) {
        notice.textContent = String(error.message || error);
      } finally {
        busy = false;
        picker.disabled = false;
      }
    };
  }
  function button(label, action, primary = false) {
    const el = node("button", "button " + (primary ? "primary" : "secondary"), label);
    el.type = "button";
    el.onclick = handle(action);
    return el;
  }

  function form(title, fields, preview, submit = "确认") {
    const modal = $("project-form");
    const content = $("project-fields");
    $("form-title").textContent = title;
    $("form-submit").textContent = submit;
    content.replaceChildren();
    if (preview) content.append(node("pre", "", typeof preview === "string" ? preview : JSON.stringify(preview, null, 2)));
    for (const [name, label, value = "", choices] of fields) {
      const field = node("label", "", label);
      const input = node(choices ? "select" : name === "text" ? "textarea" : "input");
      if (choices) {
        for (const [key, text] of Object.entries(choices)) input.append(option(key, text));
      }
      if (value) input.value = value;
      input.required = true;
      input.name = name;
      field.append(input);
      content.append(field);
    }
    modal.returnValue = "";
    $("form-cancel").onclick = () => modal.close();
    modal.querySelector("form").onsubmit = event => {
      event.preventDefault();
      modal.close("ok");
    };
    modal.showModal();
    return new Promise(resolve => modal.addEventListener("close", () => {
      const data = Object.fromEntries(new FormData(modal.querySelector("form")));
      resolve(modal.returnValue === "ok" ? data : null);
    }, {once: true}));
  }

  async function catalog(selected = picker.value) {
    const data = await api("list");
    device = data.device;
    $("device-key").textContent = device;
    picker.replaceChildren(...Object.entries(data.projects).map(([id, title]) => option(id, title)));
    if (data.projects[selected]) picker.value = selected;
    await refresh();
  }
  async function refresh() {
    view.replaceChildren();
    $("project-tabs").replaceChildren();
    if (!picker.value) {
      view.append(paragraph("新建项目后可关联本机运行，或导入课题组发来的签名项目包。"));
      return;
    }
    current = await api("view");
    render();
  }
  function render() {
    $("project-tabs").replaceChildren(...tabs.map((name, i) => button(name, () => {
      tab = i;
      render();
    }, tab === i)));
    view.replaceChildren();
    [facts, members, activity, exchange][tab]();
    view.scrollTop = 0;
  }
  async function post(kind, data, parents = []) {
    if (!data) return;
    await api("post", {kind, data, parents});
    await refresh();
    notice.textContent = "已记入本机项目。导出或同步时可预览共享内容。";
  }

  function facts() {
    const tools = row(button("关联本机运行", async () => {
      const {runs} = await request("/api/runs");
      const available = runs.filter(run => !current.runs.includes(run.id));
      if (!available.length) throw Error("暂无可关联的运行。");
      const options = Object.fromEntries(available.map(run => [run.id, short(run.id) + " · " + run.title]));
      const data = await form("选择运行", [["run", "本机关联", "", options]]);
      if (data) {
        await api("link", data);
        await refresh();
      }
    }, true));
    view.append(tools);
    if (!current.runs.length) view.append(paragraph("关联运行后可浏览已验收事实、证明段和核验记录。"));
    for (const run of current.runs) {
      const header = row(node("strong", "", "运行 " + short(run)), button("解除关联", async () => {
        await api("unlink", {run});
        await refresh();
      }));
      if (current.missing.includes(run)) header.append("来源缺失或损坏");
      else header.append(button("打开原稿", () => { dialog.close(); openRun(run); }));
      view.append(header);
      for (const [ref, entry] of Object.entries(current.graph)) {
        if (!ref.startsWith(run + "/")) continue;
        const fact = entry.fact;
        const article = node("article");
        article.id = "fact-" + ref;
        article.append(node("h3", "", ref.split("/")[1] + " · " + fact.statement),
          node("small", "", fact.submission + " · 版本 " + short(fact.revision)));
        if (fact.dependencies.length) {
          const deps = row("依赖");
          for (const parent of fact.dependencies) {
            if (current.graph[parent]) deps.append(button(parent.split("/")[1], () => $("fact-" + parent).scrollIntoView()));
            else deps.append(paragraph(parent.split("/")[1] + " · " + (fact.premises[parent] || "来源缺失")));
          }
          article.append(deps);
        }
        article.append(details("证明段", entry.segments), details("核验记录", [entry.review, entry.verification]));
        article.append(row(button("对比版本", async () => {
          const options = {};
          for (const [id, item] of Object.entries(current.graph)) {
            if (id !== ref) options[id] = short(id) + " · " + item.fact.statement;
          }
          if (!Object.keys(options).length) throw Error("需要至少两个事实。");
          const choice = await form("比较证明段", [["ref", "另一版本", "", options]]);
          if (!choice) return;
          const index = item => Object.fromEntries(item.segments.map(segment => [segment.id, segment.text]));
          const a = index(entry), b = index(current.graph[choice.ref]);
          const diff = [...new Set([...Object.keys(a), ...Object.keys(b)])].filter(id => a[id] !== b[id])
            .map(id => id + "\n原文　" + (a[id] || "缺失") + "\n对照　" + (b[id] || "缺失"));
          await form("证明段变化", [], diff.join("\n\n") || "证明段相同", "关闭");
        }), button("加入任务书", async () => {
          const proof = await api("preview", {ref});
          const task = $("task-text").value + "\n\n## 待复核的参考材料\n" + JSON.stringify(proof, null, 2);
          if (new TextEncoder().encode(task).length > 180000) {
            throw Error("加入证明及依赖后任务书将超过 180 KB，请先缩短任务书或选择较小的证明。");
          }
          if (!await form("将选定证明与依赖附到当前任务书", [], proof, "附加材料")) return;
          $("task-text").value = task;
          updateCount();
          dialog.close();
        }), button("提议共享", async () => {
          const proof = await api("preview", {ref});
          const data = await form("将证明及全部依赖加入协作记录", [["text", "贡献说明"]], proof, "签署提议");
          if (data) await post("proof", {...data, anchor: ref, facts: proof.facts});
        })));
        view.append(article);
      }
    }
  }

  function members() {
    view.append(paragraph("项目编号　" + picker.value));
    if (current.members[device]?.role === "owner") {
      view.append(button("登记或调整权限", async () => {
        const {owner, ...choices} = roles;
        await post("member", await form("成员管理", [["name", "姓名"], ["key", "已核对的设备公钥"],
          ["role", "权限", "reader", choices]]));
      }, true));
    }
    for (const [key, member] of Object.entries(current.members)) {
      const events = current.events.filter(event => event.author === key);
      const contributions = Object.entries(kinds).map(([kind, label]) => {
        const count = events.filter(event => event.kind === kind).length;
        return count ? label + " " + count : "";
      }).filter(Boolean);
      const article = node("article");
      article.append(node("h3", "", member.name + " · " + roles[member.role]), node("code", "", key),
        paragraph(contributions.join("　") || "暂无贡献记录"));
      view.append(article);
    }
  }

  const states = values => Object.fromEntries(values.map(value => [value, value]));
  async function task(event) {
    const users = Object.keys(current.members).filter(id => ["owner", "researcher"].includes(current.members[id].role));
    const data = event?.data || {};
    const fields = [["text", "待证问题与验收条件", data.text], ["anchor", "目标或义务编号", data.anchor || "项目"],
      ["assignee", "负责人", data.assignee || device, Object.fromEntries(users.map(key => [key, author(key)]))],
      ["state", "进度", data.state, states(["待领", "进行", "待审", "退修", "完成"])]];
    await post("task", await form("研究任务", fields), event ? [event.id] : []);
  }
  async function discussion(event) {
    const fields = [["anchor", "事实、证明段或问题", event?.data.anchor || "项目"],
      ["text", "讨论内容（支持输入 LaTeX 源文）"], ["state", "状态", "讨论", states(["讨论", "已解决", "重新打开"])]];
    await post("discussion", await form("数学讨论", fields), event ? [event.id] : []);
  }
  async function propose(event) {
    const fields = [["anchor", "证明目标", event?.data.anchor], ["text", "证明正文或修订说明", event?.data.text]];
    const data = await form("提出证明", fields, event?.data.facts);
    if (data) await post("proof", {...data, facts: event?.data.facts || []}, event ? [event.id] : []);
  }
  function activity() {
    const role = current.members[device]?.role;
    const write = ["owner", "researcher"].includes(role);
    const review = ["owner", "reviewer"].includes(role);
    const tools = row();
    if (write) tools.append(button("研究任务", () => task(), true), button("提出证明", () => propose()));
    if (write || review) tools.append(button("发起讨论", () => discussion()));
    const approved = current.events.filter(e => e.kind === "review" && e.data.decision === "通过"
      && current.heads.includes(e.parents[0]));
    if (role === "owner" && approved.length) tools.append(button("合并已复核版本", async () => {
      const proofs = approved.map(e => current.events.find(p => p.id === e.parents[0]));
      const data = await form("合并记录", [["text", "合并结果与取舍"], ["ids", "输入要合并的复核编号，以空格分隔"]],
        approved.map((e, i) => ({复核编号: short(e.id), 证明: proofs[i].data})));
      if (!data) return;
      const parents = data.ids.trim().split(/\s+/).map(id => {
        const matches = approved.filter(e => short(e.id) === id);
        if (matches.length !== 1) throw Error("复核编号无效。");
        return matches[0].id;
      });
      await post("merge", {text: data.text}, parents);
    }));
    view.append(tools);
    for (const event of [...current.events].reverse()) {
      const {id, kind, data, parents} = event;
      const card = node("article");
      card.append(node("h3", "", [kinds[kind], data.anchor, data.state, data.decision, data.assignee && author(data.assignee)]
        .filter(Boolean).join(" · ")), paragraph(data.text || data.title || data.name + " · " + roles[data.role]));
      card.append(node("small", "", author(event.author) + "　" + new Date(event.at).toLocaleString()
        + "　" + short(id) + (parents.length ? " ← " + parents.map(short).join(", ") : "")));
      if (data.facts?.length) card.append(details("事实、证明与依赖", data.facts));
      const actions = row();
      if (write || review) actions.append(button("回复", () => discussion(event)));
      if (write && kind === "task" && current.heads.includes(id)) actions.append(button("更新任务", () => task(event)));
      if (write && kind === "proof") actions.append(button("提交修订", () => propose(event)));
      if (review && kind === "proof" && event.author !== device) actions.append(button("复核", async () => {
        await post("review", await form("独立复核", [["text", "复核依据"],
          ["decision", "结论", "退修", states(["退修", "通过"])]], data), [id]);
      }));
      card.append(actions);
      view.append(card);
    }
  }

  async function download() {
    const packet = await api("export");
    if (!await form("导出项目全部协作记录与成员公钥", [], packet, "保存离线包")) return;
    const contents = JSON.stringify(packet);
    if (window.__TAURI__) return window.__TAURI__.core.invoke("save_package", {contents});
    const link = node("a");
    link.href = URL.createObjectURL(new Blob([contents], {type: "application/json"}));
    link.download = "Syzygy-" + short(picker.value) + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 5000);
  }
  async function sync() {
    const url = current.server;
    if (!await form("拉取课题组更新", [], "向 " + url + " 发送设备公钥、项目编号及同步进度。", "拉取")) return;
    let result = await api("sync", {url});
    await refresh();
    if (result.pending.length && await form("确认向 " + url + " 发送", [],
      {项目: picker.value, 成员: current.members, 待发送: result.pending}, "确认发送")) {
      result = await api("sync", {url, approval: result.approval});
      await refresh();
    }
    notice.textContent = "已发送 " + result.sent + " 条，本地待发送 " + result.pending.length + " 条。";
    if (result.blocked.length) {
      notice.textContent += " 因权限或依赖变化保留在本机的版本：" + result.blocked.map(short).join("、");
    }
  }
  function exchange() {
    view.append(node("h3", "", "离线交换"), paragraph("项目包包含已签署的协作记录。请通过课题组认可的加密渠道交付。"),
      button("预览并导出", download), node("hr"), node("h3", "", "自托管同步"));
    if (current.server) {
      view.append(paragraph(current.server), row(button("手动同步", sync, true), button("解除绑定", async () => {
        await api("disconnect");
        await refresh();
      })));
    } else {
      view.append(paragraph("当前仅保存在本机。绑定后每次同步仍需手动确认。"), button("绑定服务", async () => {
        const data = await form("绑定课题组服务", [["url", "HTTPS 服务地址"]]);
        if (data) {
          await api("bind", data);
          await refresh();
        }
      }));
    }
  }

  $("open-projects").onclick = handle(async () => { dialog.showModal(); await catalog(); });
  $("close-projects").onclick = () => dialog.close();
  picker.onchange = handle(refresh);
  $("create-project").onclick = handle(async () => {
    const data = await form("新建本地项目", [["title", "项目名称"], ["name", "我的姓名"]]);
    if (!data) return;
    const {project} = await api("create", {data});
    tab = 0;
    await catalog(project);
  });
  $("import-project").onclick = () => $("project-file").click();
  $("project-file").onchange = handle(async () => {
    const file = $("project-file").files[0];
    $("project-file").value = "";
    if (!file) return;
    if (file.size > 16 * 1024 * 1024) throw Error("离线包超过 16 MiB。");
    const packet = JSON.parse(await file.text());
    const data = await form("核对项目包来源", [["trusted_owner", "输入通过独立渠道核实的负责人公钥"]], packet, "验证并导入");
    if (!data) return;
    const result = await api("import", {...data, package: packet, project: packet.project});
    tab = 2;
    await catalog(packet.project);
    notice.textContent = "新增 " + result.added + " 条协作记录。";
  });
})();
