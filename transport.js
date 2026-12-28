"use strict";

async function transport(path, payload, options) {
  if (window.__TAURI__) {
    try {
      return await window.__TAURI__.core.invoke("api", {path, body: payload ?? null});
    } catch (error) {
      throw new Error(String(error));
    }
  }
  const response = await fetch(path, {...options, cache: "no-store"});
  return {status: response.status, data: await response.json().catch(() => ({}))};
}

if (window.__TAURI__) {
  const {core, event, window: windows} = window.__TAURI__;
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  const importer = document.getElementById("import-runs");
  importer.hidden = false;
  importer.onclick = async () => {
    if (!confirm("请先停止旧服务，再选择你自己的 runs 目录。将复制其中的任务、私有记录与恢复信息。")) return;
    try {
      const result = await core.invoke("import_runs");
      if (!result) return;
      alert(result.error || Object.entries(result).map(([id, status]) => id + "　" + status).join("\n") || "未找到运行。");
      refreshHistory();
    } catch (error) {
      notify(String(error), true);
    }
  };

  let closing = false;
  async function closeDesktop() {
    const {active} = await request("/api/health");
    if (active) {
      const dialog = document.getElementById("exit-dialog");
      dialog.returnValue = "cancel";
      dialog.showModal();
      await new Promise(resolve => dialog.addEventListener("close", resolve, {once: true}));
      const mode = dialog.returnValue;
      if (mode === "minimize") return windows.getCurrentWindow().minimize();
      if (!["quick", "finish"].includes(mode)) return;
      await request("/api/runs/" + active + "/pause", {mode});
      let deadline = Date.now() + 30000;
      while ((await request("/api/health")).active) {
        if (Date.now() > deadline) {
          if (confirm("仍在保存，强制退出可能丢失未保存的进度。确定强退？")) {
            return core.invoke("exit_app", {force: true});
          }
          deadline = Date.now() + 30000;
        }
        await delay(600);
      }
    }
    await core.invoke("exit_app", {force: false});
  }
  event.listen("close-request", async () => {
    if (closing) return;
    closing = true;
    try {
      await closeDesktop();
    } catch (error) {
      if (confirm(String(error) + "\n强退可能丢失未保存的进度。仍然退出？")) {
        await core.invoke("exit_app", {force: true});
      }
    } finally {
      closing = false;
    }
  });

  let failures = 0;
  async function heartbeat() {
    try {
      if (!closing) await request("/api/health");
      failures = 0;
    } catch {
      failures++;
      if (failures >= 3 && !closing) {
        notify("本地服务失去响应，正在检查进程。请勿重复提交。", true);
        if (failures <= 4) {
          await delay(failures === 3 ? 1000 : 4000);
          try {
            if (await core.invoke("reconnect")) {
              openRun(runId);
              refreshHistory();
              notify("研究服务已重启，请检查记录并手动继续。");
            }
          } catch (error) {
            notify(String(error), true);
          }
        }
      }
    } finally {
      setTimeout(heartbeat, 5000);
    }
  }
  setTimeout(heartbeat, 5000);
}
