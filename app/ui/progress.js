
"use strict";

const $ = id => document.getElementById(id);
const labels = {
  PASS: "Đạt", FAIL: "Không đạt", BLOCKED: "Bị chặn", ERROR: "Lỗi kiểm thử",
  NOT_RUN: "Chưa chạy", INCONCLUSIVE: "Cần thêm bằng chứng", STALE: "Cần kiểm lại",
  CURRENT: "Còn hiệu lực", UNKNOWN: "Chưa xác minh", IMPLEMENTED: "Có triển khai",
  IN_PROGRESS: "Đang phát triển", DESIGNED: "Có thiết kế", NOT_STARTED: "Chưa bắt đầu",
  PENDING: "Chờ xem/nghe", APPROVED: "Đã duyệt", NOT_REQUIRED: "Không yêu cầu",
  QUEUED: "Chờ chạy", RUNNING: "Đang chạy", COMPLETED: "Đã chạy xong",
  CANCELLED: "Đã dừng", INTERRUPTED: "Bị gián đoạn", DISCONNECTED: "Chưa có cập nhật"
};
const feature = {
  sources: "Nguồn", reference: "Phân tích reference", excerpt: "Đoạn trích",
  component: "Component", styles: "Style pack", episode: "Dựng tập", audio: "Âm thanh và render",
  feedback: "Chỉnh sửa và A/B/C", reliability: "Khôi phục", review: "Kiểm và duyệt",
  distribution: "Cài đặt", learning: "Cá nhân hóa"
};
const eventText = {
  task_started: "Worker đã bắt đầu", check_started: "Bắt đầu ca", check_finished: "Xong ca",
  artifact_created: "Đã lưu bằng chứng", task_blocked: "Thiếu nguồn lực", task_finished: "Worker đã kết thúc"
};
const activeStates = new Set(["QUEUED", "RUNNING", "DISCONNECTED"]);
let model = null;
let last = "";
let busy = false;
let updating = false;
let key;

function node(tag, value, attrs = {}) {
  const el = document.createElement(tag);
  if (value !== undefined && value !== null) el.textContent = value;
  for (const [name, text] of Object.entries(attrs)) el.setAttribute(name, text);
  return el;
}

function date(value) {
  return value ? new Date(value).toLocaleString("vi-VN") : "—";
}

function chip(value) {
  const tone = ["PASS", "CURRENT"].includes(value) ? "pass" :
    ["FAIL", "ERROR"].includes(value) ? "fail" :
    ["BLOCKED", "STALE", "INCONCLUSIVE", "RUNNING", "PENDING", "DISCONNECTED"].includes(value) ? "wait" : "default";
  return node("span", labels[value] || value, {class: "progress-chip", "data-tone": tone});
}

function options(id, values, preservePlaceholder = false) {
  const select = $(id);
  const selected = select.value;
  if (preservePlaceholder) select.querySelectorAll("option:not([value=''])").forEach(option => option.remove());
  else select.replaceChildren();
  for (const [value, title] of values) select.append(node("option", title, {value}));
  if ([...select.options].some(option => option.value === selected)) select.value = selected;
}

function setList(id, items, fallback) {
  $(id).replaceChildren(...(items.length ? items : [fallback]).map(text => node("li", text)));
}

function renderSummary() {
  $("progressData").hidden = false;
  $("baselineId").textContent = [
    "Benchmark v" + model.benchmark_version,
    model.checkout.commit ? "Commit " + model.checkout.commit.slice(0, 8) : "Commit chưa xác định",
    model.updated_at ? "Cập nhật " + date(model.updated_at) : "Chưa có lượt chạy"
  ].join(" · ");
  setList("verifiedList", model.criteria.filter(row => row.eligible_pass).slice(0, 8).map(row => row.title),
    "Chưa có bằng chứng đủ điều kiện.");
  $("latestVerified").textContent = model.latest_success ? "Vừa kiểm chứng · " + model.latest_success : "";
  const running = model.runs.find(run => activeStates.has(run.state));
  const task = model.tasks.find(item => ["RUNNING", "DISCONNECTED"].includes(item.state));
  $("summaryActivity").textContent = running ? labels[running.state] + " · " + running.suite :
    task ? labels[task.state] + " · " + task.title : "Chưa có tác vụ có tín hiệu đang chạy.";
  setList("nextSteps", model.next_steps.map(step => step.action), "Chưa có việc bắt buộc tiếp theo.");
  const stats = [
    ["Tiêu chí MVP đã kiểm chứng", model.mvp.passed + "/" + model.mvp.total, model.mvp.assessed + " tiêu chí có kết luận"],
    ["Cổng bắt buộc đã đạt", model.critical.passed + "/" + model.critical.total, model.blocker || "Đã kiểm đủ cổng"],
    ["Hành trình đã xác minh", model.journeys.filter(journey => journey.passed).length + "/" + model.journeys.length,
      model.journeys.filter(journey => journey.passed).map(journey => journey.title).join(", ") || "Chưa có hành trình đạt"],
    ["Mục cần kiểm", model.mvp.unresolved, model.mvp.not_run + " chưa chạy · " + model.mvp.stale + " hết hiệu lực"],
    ["MP4 chờ xem/nghe", model.media_pending, "Trong workspace hiện tại"]
  ];
  $("metrics").replaceChildren(...stats.map(([heading, number, detail]) => {
    const card = node("div");
    card.append(node("span", heading), node("strong", number), node("span", detail));
    return card;
  }));
  $("implementation").textContent = Object.entries(model.implementation)
    .filter(([,count]) => count > 0).map(([state, count]) => labels[state] + " " + count).join(" · ");
  $("scopeInfo").replaceChildren(node("p", model.scope_change.reason));
  for (const [field, title] of [["added", "Thêm"], ["removed", "Bỏ"], ["changed", "Đổi"]]) {
    if (model.scope_change[field].length) $("scopeInfo").append(node("p", title + " · " + model.scope_change[field].join(", ")));
  }
  $("scopeInfo").append(node("p", Object.entries(model.counts)
    .map(([scope, counts]) => scope + " " + counts.passed + "/" + counts.total).join(" · ")));
  $("meta").textContent = model.checkout.root + " · Final evaluation chưa đánh giá";
}

function cell(title, ...children) {
  const element = node("td", null, {"data-label": title});
  element.append(...children);
  return element;
}

function renderCriteria() {
  const scope = $("scope").value;
  const filter = $("filterStatus").value;
  const group = $("feature").value;
  const style = $("style").value;
  const archive = Number($("version").value) !== model.benchmark_version;
  const rows = archive ? [] : model.criteria.filter(row =>
    (!scope || row.scope === scope) &&
    (!filter || row.verification_result === filter || row.evidence_freshness === filter) &&
    (!group || row.feature_id === group) && (!style || row.style_pack === style));
  $("criteria").replaceChildren(...rows.map(row => {
    const tr = node("tr", null, {"data-criterion": row.criterion_id});
    const review = row.requires_human_review ? node("small", labels[row.human_review]) : document.createTextNode("");
    const open = node("button", row.title, {type: "button"});
    open.addEventListener("click", () => openCriterion(row));
    tr.append(cell("Tính năng", open, node("small", feature[row.feature_id] + " · " + row.scope)),
      cell("Triển khai", chip(row.implementation_state)),
      cell("Kiểm chứng", chip(row.verification_result), review),
      cell("Bằng chứng", chip(row.evidence_freshness)),
      cell("Cần làm tiếp", node("small", row.eligible_pass ? "—" : row.next_action || row.details)));
    return tr;
  }));
  $("criteriaEmpty").hidden = rows.length > 0;
  $("criteriaEmpty").textContent = archive ?
    "Đang xem baseline trước. Các lần chạy tương ứng xuất hiện trong lịch sử bên dưới." :
    "Chưa có tiêu chí khớp bộ lọc.";
}

function openCriterion(row) {
  $("dialogTitle").textContent = row.title;
  const body = $("dialogContent");
  body.replaceChildren(node("p", row.acceptance_condition));
  const showStatus = node("p");
  showStatus.append(chip(row.verification_result), " ", chip(row.evidence_freshness));
  if (row.requires_human_review) showStatus.append(" ", chip(row.human_review));
  body.append(showStatus, node("p", row.freshness_reason || row.details));
  body.append(node("p", row.source.path + (row.source.line ? " · dòng " + row.source.line : "")));
  if (row.changed_dependencies?.length) {
    body.append(node("p", "Dependency đã đổi · " + row.changed_dependencies.join(", ")));
  }
  const requirements = node("ul");
  for (const evidence of row.required_evidence) requirements.append(node("li", evidence));
  body.append(requirements);
  for (const check of row.checks) {
    const section = node("section");
    const expected = check.control === "negative" ? " · Đối chứng lỗi" : "";
    section.append(node("h3", check.check_id + expected), chip(check.result), node("p", check.expected),
      node("pre", typeof check.observed === "object" ? JSON.stringify(check.observed, null, 2) : check.observed));
    if (check.time_ranges.length) section.append(node("p", "Mốc nguồn · " +
      check.time_ranges.map(range => range.join("–") + " s").join(", ")));
    const links = node("ul");
    const artifacts = check.evidence_refs.filter(item => item.url);
    for (const artifact of artifacts) {
      const link = node("a", artifact.path.split("/").at(-1), {href: artifact.url, target: "_blank", rel: "noopener"});
      if (artifact.path.endsWith(".mp4")) {
        const line = node("li");
        const preview = node("details");
        preview.append(node("summary", "Xem clip " + artifact.path.split("/").at(-1)));
        preview.addEventListener("toggle", () => {
          if (preview.open && !preview.querySelector("video")) preview.append(
            node("video", null, {src: artifact.url, controls: "", preload: "metadata", playsinline: ""}));
          if (!preview.open) preview.querySelector("video")?.pause();
        });
        line.append(preview, link);
        links.append(line);
      } else {
        const line = node("li");
        line.append(link);
        links.append(line);
      }
    }
    section.append(links);
    body.append(section);
  }
  if (row.commands?.length) {
    const details = node("details");
    details.append(node("summary", "Lệnh đã chạy"));
    for (const command of row.commands) details.append(node("pre", JSON.stringify(command.command || command.operation)));
    body.append(details);
  }
  if (row.history.length) {
    const history = node("details");
    history.append(node("summary", "Lịch sử · " + row.history.length + " lần thử"));
    const entries = node("ul");
    for (const item of row.history) entries.append(node("li", [
      date(item.at), item.run_id.slice(0, 8), labels[item.result] || labels[item.state] || item.state
    ].join(" · ")));
    history.append(entries);
    body.append(history);
  }
  if (row.next_action) body.append(node("p", row.next_action));
  $("criterionDialog").showModal();
}

function controls() {
  const running = model?.runs.some(run => activeStates.has(run.state));
  $("runForm").querySelectorAll("button").forEach(button => { button.disabled = Boolean(running || busy); });
  const budget = model?.suites[$("suite").value];
  $("budget").textContent = budget ? budget.cases.join(", ") + " · tối đa " + budget.max_wall_seconds +
    " giây · " + budget.paid_calls + " lượt gọi trả phí" : "";
}

function renderRuns() {
  const active = model.runs.find(run => activeStates.has(run.state));
  const visible = model.runs.filter(run => run.benchmark_version === Number($("version").value));
  const done = visible.filter(run => run.state === "COMPLETED");
  $("activeWork").textContent = active ?
    [labels[active.state], active.suite, active.events.at(-1)?.case_id, active.heartbeat && "Cập nhật " + date(active.heartbeat)].filter(Boolean).join(" · ") :
    "Chưa có benchmark đang chạy có tín hiệu.";
  $("runs").replaceChildren(...visible.map(run => {
    const item = node("li", null, {"data-run": run.id});
    item.append(chip(run.state), node("strong", run.suite + " · " + run.id.slice(0, 8)),
      node("span", "Lượt " + run.attempt + (run.duration_seconds !== null ? " · " + run.duration_seconds + " s" : "")));
    if (activeStates.has(run.state)) {
      const cancel = node("button", "Dừng sau ca", {type: "button"});
      cancel.addEventListener("click", () => action("/api/benchmark/cancel", {run_id: run.id}));
      item.append(cancel);
    }
    const detail = [date(run.submitted), "v" + run.benchmark_version,
      run.source_commit?.slice(0, 8), run.runtime.platform, "Python " + run.runtime.python,
      run.attempt > 1 && "Lần đầu " + run.first_id.slice(0, 8), run.result &&
      Object.entries(run.result).filter(([,count]) => count).map(([state,count]) => (labels[state] || state) + " " + count).join(", "),
      run.message].filter(Boolean);
    item.append(node("small", detail.join(" · ")));
    const open = node("button", "Chi tiết lần chạy", {type: "button", class: "soft"});
    open.addEventListener("click", () => openAttempt(run));
    item.append(open);
    if (run.events.length) {
      const events = node("details");
      const summary = run.events.at(-1);
      events.append(node("summary", eventText[summary.type]));
      const list = node("ul");
      for (const event of run.events) list.append(node("li", [date(event.at), eventText[event.type], event.case_id, event.message].filter(Boolean).join(" · ")));
      events.append(list);
      item.append(events);
    }
    return item;
  }));
  if (!visible.length) $("runs").append(node("li", "Chưa có lần chạy trong baseline này.", {class: "progress-empty"}));
  $("compareForm").hidden = done.length < 2;
  for (const select of ["compareBefore", "compareAfter"]) {
    options(select, done.map(run => [run.id, run.suite + " · " + run.id.slice(0, 8)]));
  }
  controls();
}

async function openAttempt(run) {
  try {
    const detail = await fetchJson("/api/benchmark/run?id=" + encodeURIComponent(run.id));
    const body = $("dialogContent");
    $("dialogTitle").textContent = run.suite + " · " + run.id.slice(0, 8);
    const summary = node("p");
    summary.append(chip(detail.state), " · Benchmark v" + detail.request.benchmark_version);
    body.replaceChildren(summary, node("p", detail.message || ""));
    for (const [id, result] of Object.entries(detail.results)) {
      const section = node("section");
      section.append(node("h3", id), chip(result.verification_result), node("p", result.details));
      for (const check of result.checks) {
        if (!check.evidence_refs.length) continue;
        const group = node("p", check.check_id + " ");
        for (const artifact of check.evidence_refs.filter(item => item.url)) {
          group.append(node("a", artifact.path.split("/").at(-1), {href:artifact.url,target:"_blank",rel:"noopener"}), " ");
        }
        section.append(group);
      }
      body.append(section);
    }
    $("criterionDialog").showModal();
  } catch (error) {
    $("notice").textContent = error.message;
  }
}

async function fetchJson(path, request) {
  const response = await fetch(path, request);
  const doc = await response.json();
  if (!response.ok) throw new Error(doc.error || "Không đọc được trạng thái THC.");
  return doc;
}

async function refresh() {
  if (updating) return;
  updating = true;
  try {
    const updated = await fetchJson("/api/benchmark");
    const text = JSON.stringify(updated);
    if (text === last) return;
    const first = !model;
    model = updated;
    last = text;
    if (first) {
      options("feature", Object.entries(feature), true);
      options("style", [...new Set(model.criteria.map(row => row.style_pack).filter(Boolean))].map(value => [value,value]), true);
    }
    options("version", model.versions.map(value => [String(value), "v" + value]));
    if (first) $("version").value = String(model.benchmark_version);
    renderSummary();
    renderCriteria();
    renderRuns();
    if (first) $("notice").textContent = "";
  } catch (error) {
    $("notice").textContent = error.message + " Tải lại trang để thử kết nối.";
  } finally {
    updating = false;
  }
}

async function action(path, body) {
  if (busy) return;
  busy = true;
  controls();
  try {
    key ||= (await fetchJson("/api/state")).key;
    const result = await fetchJson(path, {method: "POST", headers: {
      "Content-Type": "application/json", "X-Cutroom-Key": key
    }, body: JSON.stringify(body)});
    $("notice").textContent = result.state === "CANCEL_REQUESTED" ?
      "Worker sẽ dừng ở checkpoint kế tiếp." : "Đã gửi yêu cầu tới worker cục bộ.";
    await refresh();
  } catch (error) {
    $("notice").textContent = error.message;
  } finally {
    busy = false;
    controls();
  }
}

for (const filter of ["scope", "filterStatus", "feature", "style", "version"]) {
  $(filter).addEventListener("change", () => { renderCriteria(); if (filter === "version") renderRuns(); });
}
$("suite").addEventListener("change", controls);
$("runForm").addEventListener("submit", event => {
  event.preventDefault();
  action("/api/benchmark/run", {suite: $("suite").value});
});
$("rerun").addEventListener("click", () => action("/api/benchmark/run", {suite: $("suite").value, rerun_unresolved: true}));
$("compareForm").addEventListener("submit", async event => {
  event.preventDefault();
  const query = new URLSearchParams({before: $("compareBefore").value, after: $("compareAfter").value});
  try {
    const result = await fetchJson("/api/benchmark/compare?" + query);
    $("compareResult").textContent = result.comparable ?
      result.changes.length ? result.changes.map(change => change.criterion_id + " " +
        labels[change.before] + " → " + labels[change.after]).join(", ") : "Cùng điều kiện, kết luận giữ nguyên." :
      result.reason;
  } catch (error) {
    $("compareResult").textContent = error.message;
  }
});
$("criterionDialog").addEventListener("close", () => $("dialogContent").replaceChildren());
$("notice").textContent = "Đang đọc sổ benchmark…";
refresh();
setInterval(refresh, 5000);

