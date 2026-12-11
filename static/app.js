/* Frontend controller for Software Engineer Daily Work Register */

const state = {
  view: "dashboard",
  meta: null,
  currentDate: todayIso(),
  currentDaily: null,
  dailyLogsIndex: [],
  weeklyList: [],
  monthlyList: [],
  resumeItems: [],
  dashboard: null,
  rulesChecked: JSON.parse(localStorage.getItem("dwr_rules_checked") || "{}"),
};

const VIEW_META = {
  dashboard: ["Engineering Dashboard", "Real-time overview of logs, bugs solved, git velocity, and impact"],
  daily: ["Daily Work Log", "Structured daily record of tasks, technical work, bugs, git, learnings & impact"],
  weekly: ["Weekly Engineering Summary", "Synthesize weekly contributions and prepare for team syncs"],
  monthly: ["Monthly Engineering Summary", "End-of-month operational visibility & performance self-evaluation"],
  resume: ["Resume Achievement Bank", "Convert real engineering work into verified, high-impact resume bullets"],
  rules: ["Rules & Backup", "Best practices for maintaining your register and local SQLite data tools"],
};

function todayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function currentMondayIso() {
  const now = new Date();
  const day = now.getDay(); // 0=Sun..6=Sat
  const diff = day === 0 ? -6 : 1 - day;
  now.setDate(now.getDate() + diff);
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function addDaysIso(iso, days) {
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  return dt.toISOString().slice(0, 10);
}

function dayNameFromIso(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  return ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"][dt.getUTCDay()] || "Monday";
}

function esc(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function toast(msg, type = "info") {
  const container = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

function setStatusBadge(text) {
  document.getElementById("save-status-badge").textContent = text;
}

async function api(url, options = {}) {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (resp.status === 401 && !url.startsWith("/api/auth/")) {
    showPinLock();
    throw new Error("Authentication required");
  }
  const ctype = resp.headers.get("content-type") || "";
  if (ctype.includes("application/json")) {
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
    return data;
  }
  const text = await resp.text();
  if (!resp.ok) throw new Error(text || `HTTP ${resp.status}`);
  return text;
}

function setMobileMenu(open) {
  const sidebar = document.getElementById("app-sidebar");
  const backdrop = document.getElementById("mobile-backdrop");
  if (!sidebar || !backdrop) return;
  sidebar.classList.toggle("open", open);
  backdrop.classList.toggle("hidden", !open);
}

function showPinLock() {
  document.getElementById("pin-lock-screen").classList.remove("hidden");
  document.getElementById("pin-input").focus();
}

function hidePinLock() {
  document.getElementById("pin-lock-screen").classList.add("hidden");
  document.getElementById("pin-error").classList.add("hidden");
}

function downloadTextFile(filename, content, mime = "text/markdown;charset=utf-8") {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// --- Navigation & Theme ---

function switchView(viewName) {
  setMobileMenu(false);
  state.view = viewName;
  document.querySelectorAll(".view").forEach((el) => el.classList.remove("active"));
  document.getElementById(`view-${viewName}`).classList.add("active");

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });

  const [title, sub] = VIEW_META[viewName] || ["Work Register", ""];
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;

  if (viewName === "dashboard") loadDashboard();
  if (viewName === "weekly") loadWeeklyView();
  if (viewName === "monthly") loadMonthlyView();
  if (viewName === "resume") loadResumeView();
  if (viewName === "rules") renderRulesView();
}

function initTheme() {
  const saved = localStorage.getItem("dwr_theme") || "dark";
  applyTheme(saved);
  document.getElementById("btn-theme-toggle").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    applyTheme(next);
  });
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("dwr_theme", theme);
  document.getElementById("btn-theme-toggle").textContent =
    theme === "dark" ? "☀ Light Mode" : "🌙 Dark Mode";
}

// --- Dashboard ---

async function loadDashboard() {
  try {
    const data = await api("/api/dashboard?days=90");
    state.dashboard = data;
    renderDashboard(data);
  } catch (err) {
    toast(`Failed to load dashboard: ${err.message}`, "error");
  }
}

function renderDashboard(data) {
  const k = data.kpis;
  document.getElementById("sidebar-streak").textContent = `Streak: ${k.current_streak} day${k.current_streak === 1 ? "" : "s"}`;

  const kpiCards = [
    { label: "Logged Days", value: k.total_days, sub: `${k.current_streak}d active streak` },
    { label: "Total Hours", value: `${k.total_hours}h`, sub: `Avg ${k.avg_hours_per_day}h / day` },
    { label: "Tasks Completed", value: `${k.tasks_done} / ${k.total_tasks}`, sub: `${k.completion_rate}% completion rate` },
    { label: "Bugs Solved", value: k.bugs_solved, sub: "Root causes documented" },
    { label: "Git Velocity", value: `${k.prs_opened} PRs`, sub: `${k.commits_logged} commits • ${k.reviews_completed} reviews` },
    { label: "Resume Bullets", value: k.resume_bullets, sub: `${k.weekly_summaries}W / ${k.monthly_summaries}M summaries` },
  ];

  document.getElementById("dashboard-kpis").innerHTML = kpiCards
    .map(
      (c) => `
      <div class="kpi-card">
        <div class="kpi-label">${esc(c.label)}</div>
        <div class="kpi-value">${esc(c.value)}</div>
        <div class="kpi-sub">${esc(c.sub)}</div>
      </div>`
    )
    .join("");

  // Heatmap
  const heatEl = document.getElementById("dashboard-heatmap");
  heatEl.innerHTML = data.heatmap
    .map((cell) => {
      let level = 0;
      if (cell.logged) {
        if (cell.hours >= 8 || cell.tasks_done >= 3) level = 3;
        else if (cell.hours >= 4 || cell.tasks_done >= 1) level = 2;
        else level = 1;
      }
      const title = `${cell.date}: ${cell.logged ? `${cell.hours}h, ${cell.tasks_done} done, ${cell.bugs_solved} bugs` : "No log (click to add)"}`;
      return `<button type="button" class="heat-cell level-${level}" data-date="${cell.date}" title="${esc(title)}"></button>`;
    })
    .join("");

  heatEl.querySelectorAll(".heat-cell").forEach((btn) => {
    btn.addEventListener("click", () => openDailyLog(btn.dataset.date));
  });

  // Standup Generator
  renderStandup(data.standup_source);

  // Weekly Trend SVG Chart
  renderWeeklyTrendChart(data.weekly_trend);

  // Tech stack bars
  renderBarList(
    document.getElementById("chart-tech-stack"),
    data.top_technologies,
    "Log technology usage in Daily Logs to populate this chart."
  );

  // Work categories bars
  renderBarList(
    document.getElementById("chart-work-categories"),
    data.work_categories,
    "Fill Section B in Daily Logs to track engineering focus areas."
  );

  // Recent Logs
  const recentEl = document.getElementById("dashboard-recent-logs");
  if (!data.recent_logs.length) {
    recentEl.innerHTML = `<p class="muted">No daily logs recorded yet. Click "+ Log Today's Work" to create your first entry.</p>`;
  } else {
    recentEl.innerHTML = data.recent_logs
      .map(
        (r) => `
        <div class="recent-item" data-date="${esc(r.log_date)}">
          <div>
            <strong>${esc(r.log_date)}</strong> <span class="muted">(${esc(r.day_of_week)})</span>
            <div class="muted">${esc(r.team_project || "No project")} • ${esc(r.work_location)}</div>
            ${r.accomplished ? `<div style="font-size:12.5px;margin-top:3px">${esc(r.accomplished.slice(0, 110))}${r.accomplished.length > 110 ? "..." : ""}</div>` : ""}
          </div>
          <div style="text-align:right;white-space:nowrap">
            <div><strong>${esc(r.working_hours)}h</strong></div>
            <div class="muted">${r.tasks_count} tasks • ${r.bugs_count} bugs</div>
          </div>
        </div>`
      )
      .join("");
    recentEl.querySelectorAll(".recent-item").forEach((el) => {
      el.addEventListener("click", () => openDailyLog(el.dataset.date));
    });
  }
}

function renderStandup(src) {
  const el = document.getElementById("standup-preview");
  if (!src) {
    el.textContent = "No daily logs yet.\nCreate today's log to generate a standup summary automatically.";
    return;
  }
  const doneTasks = (src.tasks || [])
    .filter((t) => (t.status || "").toLowerCase() === "done" && (t.description || t.ticket_id))
    .map((t) => `• ${t.ticket_id ? `[${t.ticket_id}] ` : ""}${t.description}`);
  const activeTasks = (src.tasks || [])
    .filter((t) => (t.status || "").toLowerCase() !== "done" && (t.description || t.ticket_id))
    .map((t) => `• ${t.ticket_id ? `[${t.ticket_id}] ` : ""}${t.description} (${t.status})`);

  const lines = [
    `Standup Update (from ${src.log_date}):`,
    "",
    "Completed / Yesterday:",
    ...(doneTasks.length ? doneTasks : [`• ${src.deliverables?.completed_today || src.summary?.accomplished || "See daily log"}`]),
    "",
    "Today / Next:",
    ...(activeTasks.length ? activeTasks : [`• ${src.deliverables?.next_day_plan || src.summary?.focus_tomorrow || "Continue planned sprint items"}`]),
    "",
    `Blockers: ${src.deliverables?.blockers?.trim() || "None"}`,
  ];
  el.textContent = lines.join("\n");
}

function renderWeeklyTrendChart(trend) {
  const container = document.getElementById("chart-weekly-trend");
  if (!trend || !trend.length) {
    container.innerHTML = `<p class="muted">No weekly data yet. Log daily hours and tasks to see trends.</p>`;
    return;
  }
  const maxHrs = Math.max(10, ...trend.map((t) => t.hours));
  const w = 520;
  const h = 175;
  const padL = 32;
  const padB = 28;
  const plotW = w - padL - 12;
  const plotH = h - padB - 16;
  const barSlot = plotW / trend.length;
  const barW = Math.min(34, barSlot * 0.56);

  const bars = trend
    .map((item, idx) => {
      const barH = Math.max(2, (item.hours / maxHrs) * plotH);
      const x = padL + idx * barSlot + (barSlot - barW) / 2;
      const y = 12 + (plotH - barH);
      const label = item.week_start.slice(5);
      return `
        <g>
          <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${barH.toFixed(1)}" rx="4" fill="var(--primary)" opacity="0.88">
            <title>Week ${esc(item.week_start)}: ${item.hours}h, ${item.tasks_done} tasks done</title>
          </rect>
          <text x="${(x + barW / 2).toFixed(1)}" y="${(y - 4).toFixed(1)}" text-anchor="middle" font-size="10" fill="var(--muted)">${item.hours}h</text>
          <text x="${(x + barW / 2).toFixed(1)}" y="${h - 8}" text-anchor="middle" font-size="10" fill="var(--muted)">${esc(label)}</text>
        </g>`;
    })
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" role="img" aria-label="Weekly Hours Bar Chart">
      <line x1="${padL}" y1="${12 + plotH}" x2="${w - 8}" y2="${12 + plotH}" stroke="var(--border)" />
      ${bars}
    </svg>`;
}

function renderBarList(el, items, emptyText) {
  const nonZero = (items || []).filter((i) => i.count > 0);
  if (!nonZero.length) {
    el.innerHTML = `<p class="muted">${esc(emptyText)}</p>`;
    return;
  }
  const max = Math.max(...nonZero.map((i) => i.count), 1);
  el.innerHTML = nonZero
    .map(
      (item) => `
      <div class="bar-row">
        <div class="bar-label" title="${esc(item.name)}">${esc(item.name)}</div>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.round((item.count / max) * 100)}%"></div></div>
        <div class="bar-val">${item.count}</div>
      </div>`
    )
    .join("");
}

// --- Daily Work Log ---

async function refreshDailyHistorySelect() {
  const data = await api("/api/daily");
  state.dailyLogsIndex = data.items || [];
  const sel = document.getElementById("daily-history-select");
  sel.innerHTML = `<option value="">Jump to saved log (${state.dailyLogsIndex.length})...</option>` +
    state.dailyLogsIndex
      .map((l) => `<option value="${esc(l.log_date)}">${esc(l.log_date)} (${esc(l.day_of_week)}) — ${l.working_hours}h</option>`)
      .join("");
}

async function openDailyLog(logDate) {
  switchView("daily");
  await loadDailyLog(logDate);
}

async function loadDailyLog(logDate) {
  state.currentDate = logDate;
  document.getElementById("daily-date-picker").value = logDate;
  try {
    const res = await api(`/api/daily/${encodeURIComponent(logDate)}`);
    state.currentDaily = res.item;
    const pill = document.getElementById("daily-exists-pill");
    if (res.exists) {
      pill.textContent = "Saved in SQLite";
      pill.className = "pill pill-saved";
    } else {
      pill.textContent = "New Entry (Unsaved)";
      pill.className = "pill pill-muted";
    }
    populateDailyForm(res.item);
    await refreshDailyHistorySelect();
  } catch (err) {
    toast(`Failed to load ${logDate}: ${err.message}`, "error");
  }
}

function populateDailyForm(item) {
  document.getElementById("f-log-date").value = item.log_date;
  document.getElementById("f-day-of-week").value = item.day_of_week || dayNameFromIso(item.log_date);
  document.getElementById("f-working-hours").value = item.working_hours ?? 8.0;
  document.getElementById("f-team-project").value = item.team_project || "";
  document.getElementById("f-manager-mentor").value = item.manager_mentor || "";
  document.getElementById("f-work-location").value = item.work_location || "Remote";

  renderTasksTable(item.tasks || []);

  const tw = item.technical_work || {};
  ["feature_dev", "backend_api", "frontend_dev", "database_sql", "infra_devops", "testing_debugging", "refactoring_opt"].forEach((k) => {
    document.getElementById(`tw-${k}`).value = tw[k] || "";
  });

  renderTechTable(item.technologies || []);
  renderBugsTable(item.bugs || []);

  const git = item.git || {};
  ["branch", "commits", "prs_opened", "reviews_completed", "reviews_received", "files_modified", "tests_written"].forEach((k) => {
    document.getElementById(`git-${k}`).value = git[k] || "";
  });

  const deliv = item.deliverables || {};
  ["completed_today", "still_in_progress", "pending_tasks", "blockers", "next_day_plan"].forEach((k) => {
    document.getElementById(`deliv-${k}`).value = deliv[k] || "";
  });
  ["completed_checked", "in_progress_checked", "pending_checked", "blockers_checked", "next_plan_checked"].forEach((k) => {
    document.getElementById(`deliv-${k}`).checked = Boolean(deliv[k]);
  });

  const lrn = item.learnings || {};
  ["new_concepts", "architecture_insights", "feedback_received", "mistakes_improvements", "docs_resources"].forEach((k) => {
    document.getElementById(`lrn-${k}`).value = lrn[k] || "";
  });

  const imp = item.impact || {};
  ["time_saved", "performance_improvement", "bugs_eliminated", "apis_delivered", "users_benefited", "automation_introduced", "other_impact"].forEach((k) => {
    document.getElementById(`imp-${k}`).value = imp[k] || "";
  });

  const sm = item.summary || {};
  ["accomplished", "challenging", "learned", "focus_tomorrow"].forEach((k) => {
    document.getElementById(`sm-${k}`).value = sm[k] || "";
  });
}

function renderTasksTable(tasks) {
  const tbody = document.getElementById("tasks-tbody");
  const rows = tasks.length ? tasks : [{ ticket_id: "", description: "", priority: "Medium", status: "Todo" }];
  tbody.innerHTML = rows
    .map(
      (t, idx) => `
      <tr>
        <td class="muted">${idx + 1}</td>
        <td><input type="text" class="task-ticket" value="${esc(t.ticket_id)}" placeholder="ENG-101" /></td>
        <td><input type="text" class="task-desc" value="${esc(t.description)}" placeholder="Task description..." /></td>
        <td>
          <select class="task-priority">
            ${["Low", "Medium", "High", "Critical"]
              .map((p) => `<option value="${p}" ${t.priority === p ? "selected" : ""}>${p}</option>`)
              .join("")}
          </select>
        </td>
        <td>
          <select class="task-status">
            ${["Todo", "In Progress", "In Review", "Blocked", "Done"]
              .map((s) => `<option value="${s}" ${t.status === s ? "selected" : ""}>${s}</option>`)
              .join("")}
          </select>
        </td>
        <td><button type="button" class="btn btn-ghost btn-sm btn-remove-row" title="Remove">✕</button></td>
      </tr>`
    )
    .join("");
  tbody.querySelectorAll(".btn-remove-row").forEach((btn) => {
    btn.addEventListener("click", (e) => e.target.closest("tr").remove());
  });
}

function addTaskRow() {
  const tasks = collectTasksFromDom();
  tasks.push({ ticket_id: "", description: "", priority: "Medium", status: "Todo" });
  renderTasksTable(tasks);
}

function collectTasksFromDom() {
  return Array.from(document.querySelectorAll("#tasks-tbody tr")).map((tr) => ({
    ticket_id: tr.querySelector(".task-ticket").value.trim(),
    description: tr.querySelector(".task-desc").value.trim(),
    priority: tr.querySelector(".task-priority").value,
    status: tr.querySelector(".task-status").value,
  }));
}

function renderTechTable(technologies) {
  const tbody = document.getElementById("tech-tbody");
  const rows = technologies.length ? technologies : [{ tool: "", usage: "" }];
  tbody.innerHTML = rows
    .map(
      (item) => `
      <tr>
        <td><input type="text" class="tech-tool" value="${esc(item.tool)}" placeholder="Technology / Tool" /></td>
        <td><input type="text" class="tech-usage" value="${esc(item.usage)}" placeholder="How I used it today..." /></td>
        <td><button type="button" class="btn btn-ghost btn-sm btn-remove-row" title="Remove">✕</button></td>
      </tr>`
    )
    .join("");
  tbody.querySelectorAll(".btn-remove-row").forEach((btn) => {
    btn.addEventListener("click", (e) => e.target.closest("tr").remove());
  });
}

function addTechRow() {
  const techs = collectTechFromDom();
  techs.push({ tool: "", usage: "" });
  renderTechTable(techs);
}

function collectTechFromDom() {
  return Array.from(document.querySelectorAll("#tech-tbody tr"))
    .map((tr) => ({
      tool: tr.querySelector(".tech-tool").value.trim(),
      usage: tr.querySelector(".tech-usage").value.trim(),
    }))
    .filter((r) => r.tool || r.usage);
}

function renderBugsTable(bugs) {
  const tbody = document.getElementById("bugs-tbody");
  const rows = bugs.length ? bugs : [{ problem: "", root_cause: "", solution: "", result: "" }];
  tbody.innerHTML = rows
    .map(
      (b) => `
      <tr>
        <td><textarea rows="2" class="bug-problem" placeholder="What failed?">${esc(b.problem)}</textarea></td>
        <td><textarea rows="2" class="bug-root" placeholder="Exact root cause...">${esc(b.root_cause)}</textarea></td>
        <td><textarea rows="2" class="bug-solution" placeholder="Resolution steps...">${esc(b.solution)}</textarea></td>
        <td><textarea rows="2" class="bug-result" placeholder="Verified result...">${esc(b.result)}</textarea></td>
        <td>
          <div style="display:flex;flex-direction:column;gap:4px">
            <button type="button" class="btn btn-secondary btn-sm btn-promote-bug" title="Send to Resume Bank">Resume +</button>
            <button type="button" class="btn btn-ghost btn-sm btn-remove-row" title="Remove">✕</button>
          </div>
        </td>
      </tr>`
    )
    .join("");

  tbody.querySelectorAll(".btn-remove-row").forEach((btn) => {
    btn.addEventListener("click", (e) => e.target.closest("tr").remove());
  });
  tbody.querySelectorAll(".btn-promote-bug").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      const tr = e.target.closest("tr");
      promoteToResumeBuilder({
        engineering_work: tr.querySelector(".bug-problem").value.trim(),
        technical_challenge: tr.querySelector(".bug-root").value.trim(),
        action_taken: tr.querySelector(".bug-solution").value.trim(),
        measurable_result: tr.querySelector(".bug-result").value.trim(),
        source_date: document.getElementById("f-log-date").value,
        tags: "Bugfix",
      });
    });
  });
}

function addBugRow() {
  const bugs = collectBugsFromDom(false);
  bugs.push({ problem: "", root_cause: "", solution: "", result: "" });
  renderBugsTable(bugs);
}

function collectBugsFromDom(stripEmpty = true) {
  const list = Array.from(document.querySelectorAll("#bugs-tbody tr")).map((tr) => ({
    problem: tr.querySelector(".bug-problem").value.trim(),
    root_cause: tr.querySelector(".bug-root").value.trim(),
    solution: tr.querySelector(".bug-solution").value.trim(),
    result: tr.querySelector(".bug-result").value.trim(),
  }));
  return stripEmpty ? list.filter((b) => b.problem || b.root_cause || b.solution || b.result) : list;
}

function collectDailyFormPayload() {
  const logDate = document.getElementById("f-log-date").value || state.currentDate;
  return {
    log_date: logDate,
    day_of_week: document.getElementById("f-day-of-week").value,
    working_hours: parseFloat(document.getElementById("f-working-hours").value || "0"),
    team_project: document.getElementById("f-team-project").value.trim(),
    manager_mentor: document.getElementById("f-manager-mentor").value.trim(),
    work_location: document.getElementById("f-work-location").value,
    tasks: collectTasksFromDom().filter((t) => t.ticket_id || t.description),
    technical_work: {
      feature_dev: document.getElementById("tw-feature_dev").value.trim(),
      backend_api: document.getElementById("tw-backend_api").value.trim(),
      frontend_dev: document.getElementById("tw-frontend_dev").value.trim(),
      database_sql: document.getElementById("tw-database_sql").value.trim(),
      infra_devops: document.getElementById("tw-infra_devops").value.trim(),
      testing_debugging: document.getElementById("tw-testing_debugging").value.trim(),
      refactoring_opt: document.getElementById("tw-refactoring_opt").value.trim(),
    },
    technologies: collectTechFromDom(),
    bugs: collectBugsFromDom(true),
    git: {
      branch: document.getElementById("git-branch").value.trim(),
      commits: document.getElementById("git-commits").value.trim(),
      prs_opened: document.getElementById("git-prs_opened").value.trim(),
      reviews_completed: document.getElementById("git-reviews_completed").value.trim(),
      reviews_received: document.getElementById("git-reviews_received").value.trim(),
      files_modified: document.getElementById("git-files_modified").value.trim(),
      tests_written: document.getElementById("git-tests_written").value.trim(),
    },
    deliverables: {
      completed_today: document.getElementById("deliv-completed_today").value.trim(),
      still_in_progress: document.getElementById("deliv-still_in_progress").value.trim(),
      pending_tasks: document.getElementById("deliv-pending_tasks").value.trim(),
      blockers: document.getElementById("deliv-blockers").value.trim(),
      next_day_plan: document.getElementById("deliv-next_day_plan").value.trim(),
      completed_checked: document.getElementById("deliv-completed_checked").checked,
      in_progress_checked: document.getElementById("deliv-in_progress_checked").checked,
      pending_checked: document.getElementById("deliv-pending_checked").checked,
      blockers_checked: document.getElementById("deliv-blockers_checked").checked,
      next_plan_checked: document.getElementById("deliv-next_plan_checked").checked,
    },
    learnings: {
      new_concepts: document.getElementById("lrn-new_concepts").value.trim(),
      architecture_insights: document.getElementById("lrn-architecture_insights").value.trim(),
      feedback_received: document.getElementById("lrn-feedback_received").value.trim(),
      mistakes_improvements: document.getElementById("lrn-mistakes_improvements").value.trim(),
      docs_resources: document.getElementById("lrn-docs_resources").value.trim(),
    },
    impact: {
      time_saved: document.getElementById("imp-time_saved").value.trim(),
      performance_improvement: document.getElementById("imp-performance_improvement").value.trim(),
      bugs_eliminated: document.getElementById("imp-bugs_eliminated").value.trim(),
      apis_delivered: document.getElementById("imp-apis_delivered").value.trim(),
      users_benefited: document.getElementById("imp-users_benefited").value.trim(),
      automation_introduced: document.getElementById("imp-automation_introduced").value.trim(),
      other_impact: document.getElementById("imp-other_impact").value.trim(),
    },
    summary: {
      accomplished: document.getElementById("sm-accomplished").value.trim(),
      challenging: document.getElementById("sm-challenging").value.trim(),
      learned: document.getElementById("sm-learned").value.trim(),
      focus_tomorrow: document.getElementById("sm-focus_tomorrow").value.trim(),
    },
  };
}

async function saveDailyLog() {
  const payload = collectDailyFormPayload();
  try {
    setStatusBadge("Saving...");
    const res = await api(`/api/daily/${encodeURIComponent(payload.log_date)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    state.currentDate = res.item.log_date;
    state.currentDaily = res.item;
    document.getElementById("daily-date-picker").value = res.item.log_date;
    const pill = document.getElementById("daily-exists-pill");
    pill.textContent = "Saved in SQLite";
    pill.className = "pill pill-saved";
    setStatusBadge(`Saved ${res.item.log_date}`);
    toast(`Daily log saved for ${res.item.log_date}`, "success");
    await refreshDailyHistorySelect();
  } catch (err) {
    setStatusBadge("Save failed");
    toast(`Save error: ${err.message}`, "error");
  }
}

async function deleteDailyLog() {
  const logDate = document.getElementById("f-log-date").value || state.currentDate;
  if (!confirm(`Delete daily log for ${logDate}?`)) return;
  try {
    await api(`/api/daily/${encodeURIComponent(logDate)}`, { method: "DELETE" });
    toast(`Deleted log for ${logDate}`, "info");
    await loadDailyLog(logDate);
  } catch (err) {
    toast(`Delete failed: ${err.message}`, "error");
  }
}

async function exportDailyMarkdown() {
  const logDate = document.getElementById("f-log-date").value || state.currentDate;
  try {
    const md = await api(`/api/daily/${encodeURIComponent(logDate)}/markdown`);
    downloadTextFile(`daily-log-${logDate}.md`, md);
  } catch (err) {
    toast("Save the daily log first before exporting Markdown.", "error");
  }
}

// --- Weekly Summary ---

async function loadWeeklyView(weekStart = null) {
  const targetWeek = weekStart || document.getElementById("weekly-start-input").value || currentMondayIso();
  document.getElementById("weekly-start-input").value = targetWeek;
  document.getElementById("weekly-end-input").value = addDaysIso(targetWeek, 4);

  const listRes = await api("/api/weekly");
  state.weeklyList = listRes.items || [];
  const sel = document.getElementById("weekly-history-select");
  sel.innerHTML = `<option value="">Saved weeks (${state.weeklyList.length})...</option>` +
    state.weeklyList
      .map((w) => `<option value="${esc(w.week_start)}">${esc(w.week_start)} to ${esc(w.week_end)}</option>`)
      .join("");

  const res = await api(`/api/weekly/${encodeURIComponent(targetWeek)}`);
  if (res.exists && res.item) {
    document.getElementById("weekly-end-input").value = res.item.week_end;
    populateWeeklyForm(res.item);
    document.getElementById("weekly-source-info").textContent = "Loaded saved weekly summary";
  } else {
    populateWeeklyForm({ summary: {}, reflection: {} });
    document.getElementById("weekly-source-info").textContent = "New weekly summary — click Auto-Populate to pull from daily logs";
  }
}

function populateWeeklyForm(data) {
  const s = data.summary || {};
  ["major_tasks", "features_delivered", "bugs_resolved", "prs_merged", "technologies_used", "major_challenges", "new_concepts", "measurable_impact", "pending_work"].forEach((k) => {
    document.getElementById(`wk-${k}`).value = s[k] || "";
  });
  const r = data.reflection || {};
  ["biggest_achievement", "most_challenging_problem", "team_feedback"].forEach((k) => {
    document.getElementById(`wk-${k}`).value = r[k] || "";
  });
}

async function autoPopulateWeekly() {
  const start = document.getElementById("weekly-start-input").value || currentMondayIso();
  try {
    const draft = await api(`/api/weekly/draft/${encodeURIComponent(start)}`);
    document.getElementById("weekly-end-input").value = draft.week_end;
    populateWeeklyForm(draft);
    document.getElementById("weekly-source-info").textContent = `Drafted from ${draft.source_days_count} daily log(s)`;
    toast(`Populated from ${draft.source_days_count} daily log(s)`, "success");
  } catch (err) {
    toast(`Auto-populate error: ${err.message}`, "error");
  }
}

async function saveWeeklySummary() {
  const weekStart = document.getElementById("weekly-start-input").value;
  const weekEnd = document.getElementById("weekly-end-input").value || addDaysIso(weekStart, 4);
  const payload = {
    week_start: weekStart,
    week_end: weekEnd,
    summary: {
      major_tasks: document.getElementById("wk-major_tasks").value.trim(),
      features_delivered: document.getElementById("wk-features_delivered").value.trim(),
      bugs_resolved: document.getElementById("wk-bugs_resolved").value.trim(),
      prs_merged: document.getElementById("wk-prs_merged").value.trim(),
      technologies_used: document.getElementById("wk-technologies_used").value.trim(),
      major_challenges: document.getElementById("wk-major_challenges").value.trim(),
      new_concepts: document.getElementById("wk-new_concepts").value.trim(),
      measurable_impact: document.getElementById("wk-measurable_impact").value.trim(),
      pending_work: document.getElementById("wk-pending_work").value.trim(),
    },
    reflection: {
      biggest_achievement: document.getElementById("wk-biggest_achievement").value.trim(),
      most_challenging_problem: document.getElementById("wk-most_challenging_problem").value.trim(),
      team_feedback: document.getElementById("wk-team_feedback").value.trim(),
    },
  };
  try {
    await api(`/api/weekly/${encodeURIComponent(weekStart)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    toast(`Weekly summary saved (${weekStart})`, "success");
    await loadWeeklyView(weekStart);
  } catch (err) {
    toast(`Save weekly failed: ${err.message}`, "error");
  }
}

async function deleteWeeklySummary() {
  const weekStart = document.getElementById("weekly-start-input").value;
  if (!confirm(`Delete weekly summary for ${weekStart}?`)) return;
  await api(`/api/weekly/${encodeURIComponent(weekStart)}`, { method: "DELETE" });
  toast(`Deleted weekly summary ${weekStart}`);
  await loadWeeklyView(weekStart);
}

function exportWeeklyMarkdown() {
  const start = document.getElementById("weekly-start-input").value;
  const end = document.getElementById("weekly-end-input").value;
  const fields = [
    ["Major Tasks Completed", "wk-major_tasks"],
    ["Features Delivered", "wk-features_delivered"],
    ["Bugs Resolved", "wk-bugs_resolved"],
    ["PRs Merged", "wk-prs_merged"],
    ["Technologies Used", "wk-technologies_used"],
    ["Major Challenges", "wk-major_challenges"],
    ["New Concepts Learned", "wk-new_concepts"],
    ["Measurable Impact", "wk-measurable_impact"],
    ["Pending Work", "wk-pending_work"],
  ];
  const lines = [`# Weekly Engineering Summary (${start} to ${end})`, ""];
  fields.forEach(([label, id]) => {
    lines.push(`## ${label}`, document.getElementById(id).value.trim() || "-", "");
  });
  lines.push(
    "## Weekly Reflection",
    `- **Biggest Engineering Achievement This Week:** ${document.getElementById("wk-biggest_achievement").value.trim() || "-"}`,
    `- **Most Challenging Problem Solved:** ${document.getElementById("wk-most_challenging_problem").value.trim() || "-"}`,
    `- **Feedback Received from the Team:** ${document.getElementById("wk-team_feedback").value.trim() || "-"}`
  );
  downloadTextFile(`weekly-summary-${start}.md`, lines.join("\n"));
}

// --- Monthly Summary ---

async function loadMonthlyView(monthKey = null) {
  const target = monthKey || document.getElementById("monthly-key-input").value || todayIso().slice(0, 7);
  document.getElementById("monthly-key-input").value = target;

  const listRes = await api("/api/monthly");
  state.monthlyList = listRes.items || [];
  const sel = document.getElementById("monthly-history-select");
  sel.innerHTML = `<option value="">Saved months (${state.monthlyList.length})...</option>` +
    state.monthlyList.map((m) => `<option value="${esc(m.month_key)}">${esc(m.month_key)}</option>`).join("");

  const res = await api(`/api/monthly/${encodeURIComponent(target)}`);
  if (res.exists && res.item) {
    populateMonthlyForm(res.item);
    document.getElementById("monthly-source-info").textContent = "Loaded saved monthly summary";
  } else {
    populateMonthlyForm({ metrics: {}, growth: {} });
    document.getElementById("monthly-source-info").textContent = "New monthly summary — click Auto-Populate to pull from daily logs";
  }
}

function populateMonthlyForm(data) {
  const m = data.metrics || {};
  [
    "features_developed",
    "apis_contributed",
    "bugs_fixed",
    "prs_opened_merged",
    "code_reviews_performed",
    "tests_added",
    "systems_worked_on",
    "technologies_used",
    "performance_improvements",
    "automation_delivered",
    "major_contributions",
  ].forEach((k) => {
    document.getElementById(`mo-${k}`).value = m[k] || "";
  });

  const g = data.growth || {};
  ["new_technologies", "architecture_concepts", "areas_of_improvement", "responsibilities_gained"].forEach((k) => {
    document.getElementById(`mo-${k}`).value = g[k] || "";
  });
}

async function autoPopulateMonthly() {
  const monthKey = document.getElementById("monthly-key-input").value || todayIso().slice(0, 7);
  try {
    const draft = await api(`/api/monthly/draft/${encodeURIComponent(monthKey)}`);
    populateMonthlyForm(draft);
    document.getElementById("monthly-source-info").textContent = `Drafted from ${draft.source_days_count} daily log(s)`;
    toast(`Populated from ${draft.source_days_count} daily log(s)`, "success");
  } catch (err) {
    toast(`Auto-populate failed: ${err.message}`, "error");
  }
}

async function saveMonthlySummary() {
  const monthKey = document.getElementById("monthly-key-input").value;
  const payload = {
    month_key: monthKey,
    metrics: {
      features_developed: document.getElementById("mo-features_developed").value.trim(),
      apis_contributed: document.getElementById("mo-apis_contributed").value.trim(),
      bugs_fixed: document.getElementById("mo-bugs_fixed").value.trim(),
      prs_opened_merged: document.getElementById("mo-prs_opened_merged").value.trim(),
      code_reviews_performed: document.getElementById("mo-code_reviews_performed").value.trim(),
      tests_added: document.getElementById("mo-tests_added").value.trim(),
      systems_worked_on: document.getElementById("mo-systems_worked_on").value.trim(),
      technologies_used: document.getElementById("mo-technologies_used").value.trim(),
      performance_improvements: document.getElementById("mo-performance_improvements").value.trim(),
      automation_delivered: document.getElementById("mo-automation_delivered").value.trim(),
      major_contributions: document.getElementById("mo-major_contributions").value.trim(),
    },
    growth: {
      new_technologies: document.getElementById("mo-new_technologies").value.trim(),
      architecture_concepts: document.getElementById("mo-architecture_concepts").value.trim(),
      areas_of_improvement: document.getElementById("mo-areas_of_improvement").value.trim(),
      responsibilities_gained: document.getElementById("mo-responsibilities_gained").value.trim(),
    },
  };
  try {
    await api(`/api/monthly/${encodeURIComponent(monthKey)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    toast(`Monthly summary saved (${monthKey})`, "success");
    await loadMonthlyView(monthKey);
  } catch (err) {
    toast(`Save monthly failed: ${err.message}`, "error");
  }
}

async function deleteMonthlySummary() {
  const monthKey = document.getElementById("monthly-key-input").value;
  if (!confirm(`Delete monthly summary for ${monthKey}?`)) return;
  await api(`/api/monthly/${encodeURIComponent(monthKey)}`, { method: "DELETE" });
  toast(`Deleted monthly summary ${monthKey}`);
  await loadMonthlyView(monthKey);
}

function exportMonthlyMarkdown() {
  const mk = document.getElementById("monthly-key-input").value;
  const fields = [
    ["Features Developed", "mo-features_developed"],
    ["APIs / Services Contributed To", "mo-apis_contributed"],
    ["Bugs Fixed", "mo-bugs_fixed"],
    ["PRs Opened / Merged", "mo-prs_opened_merged"],
    ["Code Reviews Performed", "mo-code_reviews_performed"],
    ["Tests Added", "mo-tests_added"],
    ["Systems / Modules Worked On", "mo-systems_worked_on"],
    ["Technologies Used", "mo-technologies_used"],
    ["Performance Improvements", "mo-performance_improvements"],
    ["Automation Delivered", "mo-automation_delivered"],
    ["Major Contributions", "mo-major_contributions"],
  ];
  const lines = [`# Monthly Engineering Summary — ${mk}`, ""];
  fields.forEach(([label, id]) => {
    lines.push(`## ${label}`, document.getElementById(id).value.trim() || "-", "");
  });
  lines.push(
    "## Technical Growth",
    `- **New Technologies Learned:** ${document.getElementById("mo-new_technologies").value.trim() || "-"}`,
    `- **Architecture Concepts Understood:** ${document.getElementById("mo-architecture_concepts").value.trim() || "-"}`,
    `- **Areas of Improvement:** ${document.getElementById("mo-areas_of_improvement").value.trim() || "-"}`,
    `- **Responsibilities Gained:** ${document.getElementById("mo-responsibilities_gained").value.trim() || "-"}`
  );
  downloadTextFile(`monthly-summary-${mk}.md`, lines.join("\n"));
}

// --- Resume Achievement Bank ---

function promoteToResumeBuilder(prefill) {
  switchView("resume");
  clearResumeForm();
  document.getElementById("res-engineering_work").value = prefill.engineering_work || "";
  document.getElementById("res-technical_challenge").value = prefill.technical_challenge || "";
  document.getElementById("res-action_taken").value = prefill.action_taken || "";
  document.getElementById("res-measurable_result").value = prefill.measurable_result || "";
  document.getElementById("res-source_date").value = prefill.source_date || "";
  document.getElementById("res-tags").value = prefill.tags || "";
  composeResumeBullet();
  toast("Pre-filled Resume Achievement Builder — review and save!", "info");
}

function composeResumeBullet() {
  const work = document.getElementById("res-engineering_work").value.trim();
  const challenge = document.getElementById("res-technical_challenge").value.trim();
  const action = document.getElementById("res-action_taken").value.trim();
  const result = document.getElementById("res-measurable_result").value.trim();

  const parts = [];
  if (action) parts.push(action);
  else if (work) parts.push(`Engineered ${work}`);
  if (work && action && !action.toLowerCase().includes(work.toLowerCase())) {
    parts[0] = `${action} for ${work}`;
  }
  if (challenge) parts.push(`addressing ${challenge}`);
  if (result) parts.push(`resulting in ${result}`);

  const bullet = parts.join(", ") + (parts.length ? "." : "");
  document.getElementById("res-resume_bullet").value = bullet;
}

async function loadResumeView() {
  const res = await api("/api/resume");
  state.resumeItems = res.items || [];
  document.getElementById("resume-count").textContent = String(state.resumeItems.length);
  const tbody = document.getElementById("resume-tbody");
  if (!state.resumeItems.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="muted">No resume achievements saved yet. Add one above or promote a bug/impact from a Daily Log.</td></tr>`;
    return;
  }
  tbody.innerHTML = state.resumeItems
    .map(
      (item) => `
      <tr>
        <td>${esc(item.engineering_work)}</td>
        <td>${esc(item.technical_challenge)}</td>
        <td>${esc(item.action_taken)}</td>
        <td>${esc(item.measurable_result)}</td>
        <td><strong>${esc(item.resume_bullet)}</strong></td>
        <td>
          <div style="display:flex;gap:4px;flex-wrap:wrap">
            <button type="button" class="btn btn-secondary btn-sm btn-copy-bullet" data-id="${item.id}">Copy</button>
            <button type="button" class="btn btn-ghost btn-sm btn-edit-bullet" data-id="${item.id}">Edit</button>
            <button type="button" class="btn btn-danger btn-sm btn-del-bullet" data-id="${item.id}">Del</button>
          </div>
        </td>
      </tr>`
    )
    .join("");

  tbody.querySelectorAll(".btn-copy-bullet").forEach((btn) => {
    btn.addEventListener("click", () => {
      const found = state.resumeItems.find((x) => x.id === Number(btn.dataset.id));
      if (found) {
        navigator.clipboard.writeText(found.resume_bullet || found.measurable_result);
        toast("Resume bullet copied!", "success");
      }
    });
  });

  tbody.querySelectorAll(".btn-edit-bullet").forEach((btn) => {
    btn.addEventListener("click", () => {
      const found = state.resumeItems.find((x) => x.id === Number(btn.dataset.id));
      if (!found) return;
      document.getElementById("res-edit-id").value = String(found.id);
      document.getElementById("resume-form-title").textContent = "Edit Achievement Entry";
      document.getElementById("btn-clear-resume-form").classList.remove("hidden");
      document.getElementById("res-engineering_work").value = found.engineering_work;
      document.getElementById("res-technical_challenge").value = found.technical_challenge;
      document.getElementById("res-action_taken").value = found.action_taken;
      document.getElementById("res-measurable_result").value = found.measurable_result;
      document.getElementById("res-source_date").value = found.source_date;
      document.getElementById("res-tags").value = found.tags;
      document.getElementById("res-resume_bullet").value = found.resume_bullet;
    });
  });

  tbody.querySelectorAll(".btn-del-bullet").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Delete this resume achievement?")) return;
      await api(`/api/resume/${btn.dataset.id}`, { method: "DELETE" });
      toast("Deleted achievement");
      await loadResumeView();
    });
  });
}

function clearResumeForm() {
  document.getElementById("res-edit-id").value = "";
  document.getElementById("resume-form-title").textContent = "Add Achievement Entry";
  document.getElementById("btn-clear-resume-form").classList.add("hidden");
  ["engineering_work", "technical_challenge", "action_taken", "measurable_result", "source_date", "tags", "resume_bullet"].forEach((k) => {
    document.getElementById(`res-${k}`).value = "";
  });
}

async function saveResumeAchievement() {
  const editId = document.getElementById("res-edit-id").value;
  const payload = {
    engineering_work: document.getElementById("res-engineering_work").value.trim(),
    technical_challenge: document.getElementById("res-technical_challenge").value.trim(),
    action_taken: document.getElementById("res-action_taken").value.trim(),
    measurable_result: document.getElementById("res-measurable_result").value.trim(),
    source_date: document.getElementById("res-source_date").value.trim(),
    tags: document.getElementById("res-tags").value.trim(),
    resume_bullet: document.getElementById("res-resume_bullet").value.trim(),
  };
  if (!payload.resume_bullet && !payload.engineering_work) {
    toast("Enter at least Engineering Work or Resume Bullet.", "error");
    return;
  }
  try {
    if (editId) {
      await api(`/api/resume/${editId}`, { method: "PUT", body: JSON.stringify(payload) });
      toast("Updated resume achievement", "success");
    } else {
      await api("/api/resume", { method: "POST", body: JSON.stringify(payload) });
      toast("Added resume achievement", "success");
    }
    clearResumeForm();
    await loadResumeView();
  } catch (err) {
    toast(`Save failed: ${err.message}`, "error");
  }
}

function exportResumeMarkdown() {
  const lines = ["# Resume Achievement Bank", ""];
  state.resumeItems.forEach((item) => {
    if (item.resume_bullet) lines.push(`- ${item.resume_bullet}`);
  });
  downloadTextFile("resume-achievements.md", lines.join("\n"));
}

// --- Rules & Backup ---

async function renderRulesView() {
  const rules = state.meta?.rules || [];
  const container = document.getElementById("rules-checklist");
  container.innerHTML = rules
    .map(
      (r) => `
      <label class="rule-item">
        <input type="checkbox" data-rule-id="${esc(r.id)}" ${state.rulesChecked[r.id] ? "checked" : ""} />
        <div>
          <strong>${esc(r.title)}</strong>
          <div class="muted">${esc(r.description)}</div>
        </div>
      </label>`
    )
    .join("");
  container.querySelectorAll("input[type='checkbox']").forEach((cb) => {
    cb.addEventListener("change", () => {
      state.rulesChecked[cb.dataset.ruleId] = cb.checked;
      localStorage.setItem("dwr_rules_checked", JSON.stringify(state.rulesChecked));
    });
  });

  try {
    const health = await api("/api/health");
    document.getElementById("db-location-label").textContent = `SQLite Database Path: ${health.db}`;
  } catch {
    // ignore
  }
}

// --- Global Search ---

function initSearch() {
  const input = document.getElementById("global-search-input");
  const dropdown = document.getElementById("search-results-dropdown");
  let timer = null;

  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (!q) {
      dropdown.classList.add("hidden");
      return;
    }
    timer = setTimeout(async () => {
      try {
        const res = await api(`/api/search?q=${encodeURIComponent(q)}`);
        const items = [];
        if (res.daily_logs.length) {
          items.push(`<div class="search-group-label">Daily Logs</div>`);
          res.daily_logs.forEach((d) => {
            items.push(
              `<div class="search-result-item" data-type="daily" data-date="${esc(d.log_date)}">
                <strong>${esc(d.log_date)} — ${esc(d.team_project || "Log")}</strong>
                <span class="muted">${esc((d.accomplished || `${d.working_hours}h logged`).slice(0, 90))}</span>
              </div>`
            );
          });
        }
        if (res.resume_achievements.length) {
          items.push(`<div class="search-group-label">Resume Bank</div>`);
          res.resume_achievements.forEach((r) => {
            items.push(
              `<div class="search-result-item" data-type="resume">
                <strong>${esc(r.engineering_work || "Achievement")}</strong>
                <span class="muted">${esc((r.resume_bullet || r.measurable_result).slice(0, 90))}</span>
              </div>`
            );
          });
        }
        if (!items.length) {
          items.push(`<div class="search-group-label">No matches found</div>`);
        }
        dropdown.innerHTML = items.join("");
        dropdown.classList.remove("hidden");

        dropdown.querySelectorAll(".search-result-item").forEach((el) => {
          el.addEventListener("click", () => {
            dropdown.classList.add("hidden");
            if (el.dataset.type === "daily") openDailyLog(el.dataset.date);
            else switchView("resume");
          });
        });
      } catch {
        // ignore search transient errors
      }
    }, 200);
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search-box")) dropdown.classList.add("hidden");
  });
}

// --- Bootstrap ---

async function ensureAuthenticated() {
  const status = await api("/api/auth/status");
  if (!status.auth_required || status.authenticated) {
    hidePinLock();
    return;
  }
  showPinLock();
  await new Promise((resolve) => {
    const form = document.getElementById("pin-login-form");
    const errEl = document.getElementById("pin-error");
    const handler = async (e) => {
      e.preventDefault();
      errEl.classList.add("hidden");
      const pin = document.getElementById("pin-input").value;
      try {
        await api("/api/auth/login", { method: "POST", body: JSON.stringify({ pin }) });
        form.removeEventListener("submit", handler);
        hidePinLock();
        resolve();
      } catch {
        errEl.classList.remove("hidden");
      }
    };
    form.addEventListener("submit", handler);
  });
}

async function init() {
  initTheme();
  initSearch();

  document.getElementById("btn-mobile-menu").addEventListener("click", () => {
    const isOpen = document.getElementById("app-sidebar").classList.contains("open");
    setMobileMenu(!isOpen);
  });
  document.getElementById("mobile-backdrop").addEventListener("click", () => setMobileMenu(false));

  await ensureAuthenticated();

  state.meta = await api("/api/meta");

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  document.getElementById("btn-log-today").addEventListener("click", () => openDailyLog(todayIso()));
  document.getElementById("btn-copy-standup").addEventListener("click", () => {
    const text = document.getElementById("standup-preview").textContent;
    navigator.clipboard.writeText(text);
    toast("Standup copied to clipboard!", "success");
  });

  // Daily listeners
  document.getElementById("daily-date-picker").addEventListener("change", (e) => {
    if (e.target.value) loadDailyLog(e.target.value);
  });
  document.getElementById("f-log-date").addEventListener("change", (e) => {
    if (e.target.value) {
      document.getElementById("f-day-of-week").value = dayNameFromIso(e.target.value);
    }
  });
  document.getElementById("btn-prev-day").addEventListener("click", () => loadDailyLog(addDaysIso(state.currentDate, -1)));
  document.getElementById("btn-next-day").addEventListener("click", () => loadDailyLog(addDaysIso(state.currentDate, 1)));
  document.getElementById("btn-jump-today").addEventListener("click", () => loadDailyLog(todayIso()));
  document.getElementById("daily-history-select").addEventListener("change", (e) => {
    if (e.target.value) loadDailyLog(e.target.value);
  });

  document.getElementById("btn-add-task").addEventListener("click", addTaskRow);
  document.getElementById("btn-add-tech").addEventListener("click", addTechRow);
  document.getElementById("btn-add-bug").addEventListener("click", addBugRow);
  document.getElementById("btn-save-daily").addEventListener("click", saveDailyLog);
  document.getElementById("btn-save-daily-bottom").addEventListener("click", saveDailyLog);
  document.getElementById("btn-delete-daily").addEventListener("click", deleteDailyLog);
  document.getElementById("btn-export-daily-md").addEventListener("click", exportDailyMarkdown);

  document.getElementById("btn-promote-impact-resume").addEventListener("click", () => {
    const imp = [
      document.getElementById("imp-performance_improvement").value.trim(),
      document.getElementById("imp-time_saved").value.trim(),
      document.getElementById("imp-bugs_eliminated").value.trim(),
      document.getElementById("imp-apis_delivered").value.trim(),
      document.getElementById("imp-automation_introduced").value.trim(),
      document.getElementById("imp-other_impact").value.trim(),
    ].filter(Boolean).join("; ");
    promoteToResumeBuilder({
      engineering_work: document.getElementById("f-team-project").value.trim(),
      technical_challenge: document.getElementById("sm-challenging").value.trim(),
      action_taken: document.getElementById("sm-accomplished").value.trim(),
      measurable_result: imp,
      source_date: document.getElementById("f-log-date").value,
      tags: "Impact",
    });
  });

  // Weekly listeners
  document.getElementById("weekly-start-input").addEventListener("change", (e) => {
    if (e.target.value) loadWeeklyView(e.target.value);
  });
  document.getElementById("weekly-history-select").addEventListener("change", (e) => {
    if (e.target.value) loadWeeklyView(e.target.value);
  });
  document.getElementById("btn-weekly-autopopulate").addEventListener("click", autoPopulateWeekly);
  document.getElementById("btn-save-weekly").addEventListener("click", saveWeeklySummary);
  document.getElementById("btn-delete-weekly").addEventListener("click", deleteWeeklySummary);
  document.getElementById("btn-export-weekly-md").addEventListener("click", exportWeeklyMarkdown);

  // Monthly listeners
  document.getElementById("monthly-key-input").addEventListener("change", (e) => {
    if (e.target.value) loadMonthlyView(e.target.value);
  });
  document.getElementById("monthly-history-select").addEventListener("change", (e) => {
    if (e.target.value) loadMonthlyView(e.target.value);
  });
  document.getElementById("btn-monthly-autopopulate").addEventListener("click", autoPopulateMonthly);
  document.getElementById("btn-save-monthly").addEventListener("click", saveMonthlySummary);
  document.getElementById("btn-delete-monthly").addEventListener("click", deleteMonthlySummary);
  document.getElementById("btn-export-monthly-md").addEventListener("click", exportMonthlyMarkdown);

  // Resume listeners
  document.getElementById("btn-draft-bullet").addEventListener("click", composeResumeBullet);
  document.getElementById("btn-save-resume").addEventListener("click", saveResumeAchievement);
  document.getElementById("btn-clear-resume-form").addEventListener("click", clearResumeForm);
  document.getElementById("btn-export-resume-md").addEventListener("click", exportResumeMarkdown);

  // Backup / Import listeners
  document.getElementById("btn-export-json").addEventListener("click", () => {
    window.location.href = "/api/export/json";
  });
  document.getElementById("input-import-json").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const res = await api("/api/import/json", { method: "POST", body: JSON.stringify(parsed) });
      const c = res.imported;
      toast(`Imported ${c.daily_logs} daily, ${c.weekly_summaries} weekly, ${c.monthly_summaries} monthly, ${c.resume_achievements} resume items`, "success");
      loadDashboard();
    } catch (err) {
      toast(`Import failed: ${err.message}`, "error");
    } finally {
      e.target.value = "";
    }
  });

  // Keyboard shortcut Ctrl+S to save current active form
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      if (state.view === "daily") saveDailyLog();
      else if (state.view === "weekly") saveWeeklySummary();
      else if (state.view === "monthly") saveMonthlySummary();
      else if (state.view === "resume") saveResumeAchievement();
    }
  });

  await loadDashboard();
}

init().catch((err) => {
  toast(`Initialization error: ${err.message}`, "error");
});
