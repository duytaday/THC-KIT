"use strict";

(() => {
  const el = id => document.getElementById(id);
  const number = new Intl.NumberFormat("vi-VN", {maximumFractionDigits: 2});
  function fmt(value) {
    if (!Number.isFinite(value)) return "—";
    const units = ["B", "KiB", "MiB", "GiB", "TiB"];
    const scale = Math.min(units.length - 1, Math.floor(Math.log2(Math.max(1, Math.abs(value))) / 10));
    return number.format(value / 1024 ** scale) + " " + units[scale];
  }
  const names = {
    SAFE_REGENERABLE: "Có thể dọn",
    PROTECTED: "Được giữ",
    EXPENSIVE_TO_RECREATE: "Tốn chi phí tạo lại",
    UNKNOWN: "Chưa phân loại",
  };
  let secret, plan;
  const actions = [...el("storage").querySelectorAll("button")];

  async function request(action, payload = {}) {
    if (!secret) {
      const state = await fetch("/api/state", {cache: "no-store"});
      if (!state.ok) throw new Error("Không đọc được workspace.");
      secret = (await state.json()).key;
    }
    const response = await fetch("/api/storage", {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Cutroom-Key": secret},
      body: JSON.stringify({action, ...payload}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Không đọc được Storage.");
    return data;
  }

  function renderStatus(data) {
    el("storageVolume").textContent = data.drives.map(drive =>
      drive.drive + " · trống " + fmt(drive.free) + " · đã dùng " + fmt(drive.used)
    ).join(" | ");
    el("storageGroups").textContent = data.logical_bytes
      ? Object.entries(names).map(([name, label]) => label + " " + fmt(data.logical_bytes[name])).join(" · ")
      : "";
    el("storageJobs").textContent = data.active_jobs.length
      ? "Job đang giữ dữ liệu · " + data.active_jobs.map(job => job.id.slice(0, 8) + " " + job.state).join(", ")
      : "Không có job đang giữ dữ liệu.";
    const recent = data.history[0];
    el("storageRecent").textContent = recent ? resultText(recent) : "";
  }

  function resultText(result) {
    return result.status + " · đã xóa " + fmt(result.logical_deleted) +
      " · chênh lệch trống ổ " + fmt(result.filesystem_free_delta);
  }

  function renderRows(rows) {
    el("storageRows").replaceChildren(...rows.map(row => {
      const tr = document.createElement("tr");
      for (const [label, value] of [
        ["Tệp", row.path], ["Loại", row.kind], ["Job", row.job?.slice(0, 8) || "—"],
        ["Logic", fmt(row.logical_bytes)],
        ["Phụ thuộc", row.dependencies + " nguồn · giữ " + row.retention_seconds + " s"],
        ["Lý do", row.reason], ["Trạng thái", names[row.class] || row.class],
      ]) {
        const cell = tr.insertCell();
        cell.dataset.label = label;
        cell.textContent = value;
      }
      return tr;
    }));
    el("storageTable").hidden = !rows.length;
  }

  async function execute(work) {
    actions.forEach(button => { button.disabled = true; });
    try { await work(); }
    catch (error) { el("storageMessage").textContent = error.message; }
    finally {
      actions.forEach(button => { button.disabled = false; });
      el("storageApply").disabled = !plan?.rows.length;
    }
  }

  el("storageScan").onclick = () => execute(async () => {
    plan = null;
    const data = await request("scan");
    renderStatus(data);
    renderRows(data.rows);
    el("storageMessage").textContent = data.scan_errors ? "Mục không đọc được · " + data.scan_errors : "";
  });
  el("storagePlan").onclick = () => execute(async () => {
    plan = await request("plan");
    renderRows(plan.rows);
    el("storageMessage").textContent = plan.rows.length + " tệp · " + fmt(plan.logical_bytes) +
      " logic · " + fmt(plan.estimated_allocated_bytes) + " cấp phát ước tính";
  });
  el("storageApply").onclick = () => execute(async () => {
    if (!plan?.rows.length) return;
    const result = await request("apply", {plan: plan.id});
    plan = null;
    const data = await request("scan");
    renderStatus(data);
    renderRows(data.rows);
    el("storageMessage").textContent = resultText(result) +
      (result.status === "PARTIAL" ? " · một số tệp được bỏ qua" : "");
  });
  el("storageHistory").onclick = () => execute(async () => {
    const {history} = await request("history");
    const list = el("storageHistoryList");
    list.replaceChildren(...history.map(result => {
      const li = document.createElement("li");
      li.textContent = new Date(result.finished_at * 1000).toLocaleString("vi-VN") + " · " + resultText(result);
      return li;
    }));
    el("storageMessage").textContent = history.length ? "" : "Chưa có lượt dọn.";
  });
  execute(async () => renderStatus(await request("status")));
})();
