const $ = id => document.getElementById(id);
let selectedRun = null, selectedAgent = null, session = null;
let notebookGeneration = 0, searchGeneration = 0, notebookReady = false, notebookWritePending = false;
let selectedProfile = null;
function showConditioning(profile) {
  if (!profile || typeof profile.enabled !== 'boolean' || typeof profile.profile_id !== 'string' || !['balanced','analytical','empathetic'].includes(profile.decision_style) || !['constructive','skeptical','none'].includes(profile.challenge_style) || !['verbosity','directness','exploration','collaboration'].every(key => typeof profile[key] === 'number' && Number.isFinite(profile[key]) && profile[key] >= 0 && profile[key] <= 1) || (profile.mbti_tag !== null && typeof profile.mbti_tag !== 'string')) throw new Error('Conditioning profile unavailable or invalid.');
  const fields = $("conditioning-form").elements;
  for (const key of ['decision_style','challenge_style','verbosity','mbti_tag']) fields[key].value = String(profile[key] ?? '');
  $("conditioning-profile").textContent = JSON.stringify({
    profile_id: profile.profile_id, enabled: profile.enabled, decision_style: profile.decision_style,
    challenge_style: profile.challenge_style, directness: profile.directness, exploration: profile.exploration,
    collaboration: profile.collaboration, verbosity: profile.verbosity, mbti_tag: profile.mbti_tag
  }, null, 2);
  selectedProfile = profile;
  $("conditioning-state").textContent = profile.enabled ? 'Enabled' : 'Disabled';
  $("conditioning-state").className = 'pill ' + (profile.enabled ? 'warn' : '');
}
const currentNotebook = (agent, generation) => selectedAgent === agent && notebookGeneration === generation;
function notebookMessage(text) {
  $("notebook-search-results").textContent = text;
}
const pollingStopped = new Set(["COMPLETED", "FAILED", "CANCELLED", "PARTIAL", "AWAITING_RESTART_VERIFICATION"]);
const shouldPoll = run => run && !pollingStopped.has(run.state) && run.error !== "WORKFLOW_PLAN_INTEGRITY";
let runPollTimer = null, pendingWorkflowRequest = null;
let registeredTemplates = new Map(), runRecords = new Map(), selectionGeneration = 0;

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    credentials: "same-origin",
    cache: "no-store",
    headers: {
      "X-ORQEVIA-PWA": "1",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {}),
    },
  });
  const type = response.headers.get("content-type") || "";
  const value = type.includes("json") ? await response.json() : await response.text();
  if (!response.ok) {
    const error = new Error(typeof value === "string" ? value : value?.detail || "Request failed");
    error.status = response.status;
    throw error;
  }
  return value;
}

function setMessage(text, error = false) {
  $("workflow-message").textContent = text;
  $("workflow-message").classList.toggle("bad", error);
}

function pill(text, state = "") {
  const node = document.createElement("span");
  node.className = "pill " + state;
  node.textContent = text;
  return node;
}

function mutate(path, method, body) {
  return request(path, { method, body: JSON.stringify(body), headers: { "X-ORQEVIA-PWA": "1" } });
}

async function loadSession() {
  session = await request("/pwa/api/session");
  const ok = session?.authenticated && session.role === "OWNER";
  $("session-state").textContent = ok ? "Owner connected" : "Owner required";
  $("session-state").className = "pill " + (ok ? "ok" : "bad");
  if (!ok) setMessage("Open ORQEVIA first and verify Owner access.", true);
  return ok;
}

function showWorkflowTemplate() {
  const form = $("workflow-form"), choice = $("workflow-template").value;
  const documentReview = choice === "document-review.v1";
  const financials = $("financial-inputs"), document = $("document-inputs");
  financials.hidden = financials.disabled = documentReview;
  document.hidden = document.disabled = !documentReview;
  $("sme-workflow-guide").hidden = documentReview;
  $("document-workflow-guide").hidden = !documentReview;
  if (documentReview && form.elements.title.value === "Singapore SME Profitability Analysis") {
    form.elements.title.value = "Document Evidence Review";
  } else if (!documentReview && form.elements.title.value === "Document Evidence Review") {
    form.elements.title.value = "Singapore SME Profitability Analysis";
  }
  if (documentReview && form.elements.project_key.value === "ORQ-002") form.elements.project_key.value = "DOC-001";
  else if (!documentReview && form.elements.project_key.value === "DOC-001") form.elements.project_key.value = "ORQ-002";
  const template = registeredTemplates.get(choice);
  $("template-state").textContent = template ? `${template.agent_count} registered tasks` : "Template unavailable";
  $("template-state").className = "pill " + (template ? "ok" : "bad");
}

async function loadTemplates() {
  try {
    const value = await request("/pwa/api/project-workflows/templates");
    registeredTemplates = new Map((value.templates || []).map(item => [item.template_id, item]));
    for (const option of $("workflow-template").options) option.disabled = !registeredTemplates.has(option.value);
    if (!registeredTemplates.has($("workflow-template").value) && registeredTemplates.size) {
      const available = [...$("workflow-template").options].find(option => !option.disabled);
      if (available) $("workflow-template").value = available.value;
    }
    showWorkflowTemplate();
  } catch (error) {
    $("template-state").textContent = "Template unavailable";
    $("template-state").className = "pill bad";
  }
}

$("workflow-template").addEventListener("change", showWorkflowTemplate);

function statusClass(status) {
  return "status-" + String(status || "").toLowerCase();
}

function renderRun(run) {
  const detail = $("run-detail");
  detail.replaceChildren();
  detail.classList.remove("hidden");
  const title = document.createElement("div");
  title.className = "card-title";
  const heading = document.createElement("div");
  const eyebrow = document.createElement("p");
  eyebrow.className = "eyebrow";
  eyebrow.textContent = run.project_id;
  const h3 = document.createElement("h3");
  h3.textContent = `${run.state} · phase ${run.current_phase}`;
  heading.append(eyebrow, h3);
  const count = run.summary.agents ?? run.tasks.length;
  const label = run.template_id === "document-review.v1" ? "tasks" : "agents";
  title.append(heading, pill(`${run.summary.completed}/${count} ${label}`, run.summary.completed === count ? "ok" : "warn"));
  detail.append(title);
  const progress = document.createElement("div");
  progress.className = "progress";
  const bar = document.createElement("span");
  bar.style.width = `${count > 0 ? Math.round(run.summary.completed / count * 100) : 0}%`;
  progress.append(bar);
  detail.append(progress);
  const meta = document.createElement("p");
  meta.className = "muted";
  meta.textContent = `Run ${run.run_id} · ${run.summary.handoffs} handoffs · ${run.summary.failed} failed`;
  detail.append(meta);
  if (run.verification_status === "UNVERIFIED_MODEL_ADVISORY") {
    const advisory = document.createElement("p");
    advisory.className = "message";
    advisory.textContent = "Document review is advisory. Independent evidence verification is not established.";
    detail.append(advisory);
  }
  if (run.error === "WORKFLOW_PLAN_INTEGRITY") {
    const warning = document.createElement("p");
    warning.className = "message bad";
    warning.textContent = "Stored workflow plan integrity could not be established. New tasks are not dispatched.";
    detail.append(warning);
  }
  if (["QUEUED", "RUNNING", "RETRYING"].includes(run.state) && !run.cancel_requested) {
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "secondary";
    cancel.textContent = "Cancel run";
    cancel.addEventListener("click", async () => {
      setMessage("Cancellation requested. Waiting for ORQEVIA to confirm.");
      const generation = ++selectionGeneration;
      clearTimeout(runPollTimer);
      try {
        const current = await mutate(`/pwa/api/project-workflows/${encodeURIComponent(run.run_id)}/cancel`, "POST", {});
        if (generation !== selectionGeneration || selectedRun?.run_id !== run.run_id) return;
        selectedRun = current;
        renderRun(current);
        updateRunItem(current);
      } catch (error) {
        if (generation === selectionGeneration) setMessage(error.message, true);
      } finally {
        if (generation === selectionGeneration) schedulePoll();
      }
    });
    detail.append(cancel);
  }
  if (run.state === "FINALIZING") {
    const note = document.createElement("p");
    note.className = "message";
    note.textContent = "Finalizing durable results. New cancellation requests are no longer accepted.";
    detail.append(note);
  }
  if (run.state === "AWAITING_RESTART_VERIFICATION") {
    const note = document.createElement("p");
    note.className = "message";
    note.textContent = "Artifacts are ready. Restart the backend, then verify the saved decision from the execution environment.";
    detail.append(note);
  }
  const grid = document.createElement("div");
  grid.className = "task-grid";
  for (const task of run.tasks) {
    const row = document.createElement("div");
    row.className = "task";
    const agent = document.createElement("strong");
    agent.textContent = `${task.agent_id.toUpperCase()} · ${task.responsibility}`;
    const state = document.createElement("small");
    state.className = statusClass(task.status);
    state.textContent = `${task.status} · ${task.queue_job_id || "pending"}`;
    row.append(agent, state);
    grid.append(row);
  }
  detail.append(grid);
  if (run.artifacts.length) {
    const artifacts = document.createElement("div");
    artifacts.className = "artifacts";
    for (const artifact of run.artifacts) {
      const link = document.createElement("a");
      link.href = `/pwa/api/project-workflows/${encodeURIComponent(run.run_id)}/artifacts/${encodeURIComponent(artifact.name)}`;
      link.download = artifact.name;
      link.textContent = artifact.name;
      artifacts.append(link);
    }
    detail.append(artifacts);
  }
}

async function loadRuns(select = selectedRun?.run_id) {
  const value = await request("/pwa/api/project-workflows?limit=20");
  const runs = value.runs || [];
  runRecords = new Map(runs.map(run => [run.run_id, run]));
  const list = $("runs");
  list.replaceChildren();
  if (!runs.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "No workflow runs yet.";
    list.append(empty);
    return;
  }
  for (const run of runs) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "run-item";
    button.dataset.runId = run.run_id;
    const body = document.createElement("span");
    const name = document.createElement("strong");
    name.textContent = `${run.project_id} · ${run.state}`;
    const meta = document.createElement("small");
    meta.textContent = `${run.summary.completed}/${run.summary.agents ?? run.tasks.length} completed · ${run.run_id.slice(0, 8)} · ${run.updated_at}`;
    body.append(name, meta);
    button.append(body, pill(`${run.summary.handoffs} handoffs`));
    button.addEventListener("click", () => {
      selectionGeneration++;
      selectedRun = runRecords.get(run.run_id);
      renderRun(selectedRun);
      schedulePoll();
    });
    list.append(button);
    if (select === run.run_id) selectedRun = run;
  }
  if (selectedRun) renderRun(selectedRun);
}

function updateRunItem(run) {
  runRecords.set(run.run_id, run);
  const button = [...$("runs").querySelectorAll(".run-item")].find(item => item.dataset.runId === run.run_id);
  if (!button) return;
  button.querySelector("strong").textContent = `${run.project_id} · ${run.state}`;
  button.querySelector("small").textContent = `${run.summary.completed}/${run.summary.agents ?? run.tasks.length} completed · ${run.run_id.slice(0, 8)} · ${run.updated_at}`;
  button.querySelector(".pill").textContent = `${run.summary.handoffs} handoffs`;
}

function schedulePoll(delay = 2000) {
  clearTimeout(runPollTimer);
  runPollTimer = shouldPoll(selectedRun) ? setTimeout(pollRun, delay) : null;
}

async function pollRun() {
  runPollTimer = null;
  if (!shouldPoll(selectedRun)) return;
  const runId = selectedRun.run_id, generation = selectionGeneration;
  try {
    const current = await request(`/pwa/api/project-workflows/${encodeURIComponent(runId)}`);
    if (generation !== selectionGeneration || selectedRun?.run_id !== runId) return;
    selectedRun = current;
    renderRun(current);
    updateRunItem(current);
    schedulePoll();
  } catch (error) {
    if (generation !== selectionGeneration || selectedRun?.run_id !== runId) return;
    setMessage(error.message, true);
    schedulePoll(5000);
  }
}

$("workflow-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (!session?.authenticated || session.role !== "OWNER") {
    setMessage("Owner access is required.", true);
    return;
  }
  const form = new FormData(event.currentTarget);
  const templateId = String(form.get("template_id") || "");
  if (!registeredTemplates.has(templateId)) {
    setMessage("The selected registered workflow is unavailable.", true);
    return;
  }
  const body = {
    template_id: templateId,
    project_key: String(form.get("project_key") || "").trim(),
    title: String(form.get("title") || "").trim(),
  };
  if (templateId === "document-review.v1") {
    body.source_ref = String(form.get("source_ref") || "").trim();
    body.source_text = String(form.get("source_text") || "");
  } else {
    body.currency = "SGD";
    body.inputs = Object.fromEntries(
      ["revenue", "rent", "salaries", "inventory", "utilities", "marketing", "other_expenses"]
        .map(key => [key, Number(form.get(key))])
    );
  }
  const fingerprint = JSON.stringify(body);
  if (pendingWorkflowRequest?.fingerprint !== fingerprint) {
    pendingWorkflowRequest = {fingerprint, key: `ui-${crypto.randomUUID()}`};
  }
  body.idempotency_key = pendingWorkflowRequest.key;
  const button = event.currentTarget.querySelector('button[type="submit"]');
  if (button.disabled) return;
  button.disabled = true;
  setMessage("Starting the durable workflow…");
  try {
    selectedRun = await mutate("/pwa/api/project-workflows", "POST", body);
    selectionGeneration++;
    pendingWorkflowRequest = null;
    setMessage(`Run ${selectedRun.run_id} started.`);
    renderRun(selectedRun);
    updateRunItem(selectedRun);
    await loadRuns(selectedRun.run_id);
  } catch (error) {
    setMessage(error.message, true);
  } finally {
    button.disabled = false;
    schedulePoll(1000);
  }
});

$("refresh-runs").addEventListener("click", async () => {
  try {
    if (!registeredTemplates.size) await loadTemplates();
    await loadRuns();
    setMessage("Project runs refreshed.");
    schedulePoll();
  } catch (error) {
    setMessage(error.message, true);
  }
});

async function loadNotebooks() {
  try {
    const health = await request("/pwa/api/notebooks/health");
    $("notebook-health").textContent = `${health.agents_provisioned}/21 ready · ${health.indexed} indexed`;
    $("notebook-health").className = "pill " + (health.status === "READY" ? "ok" : "warn");
    const directory = await request("/pwa/api/notebooks");
    const node = $("agent-directory");
    node.replaceChildren();
    for (const agent of directory.agents) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "agent-button";
      const name = document.createElement("strong");
      name.textContent = `${agent.agent_id.toUpperCase()} · ${agent.name}`;
      const role = document.createElement("small");
      role.textContent = agent.role;
      button.append(name, role);
      button.addEventListener("click", () => { void openNotebook(agent.agent_id, button); });
      node.append(button);
    }
  } catch (error) {
    $("notebook-health").textContent = "Unavailable";
    $("notebook-health").className = "pill bad";
  }
}

async function openNotebook(agentId, button) {
  if (notebookWritePending) { notebookMessage("A notebook change is pending. Wait for its outcome before switching."); return; }
  if (selectedAgent && selectedAgent !== agentId && $("record-form").elements.content.value.trim()) {
    notebookMessage("Save or clear your current memory draft before switching notebooks.");
    return;
  }
  const generation = ++notebookGeneration;
  ++searchGeneration;
  selectedAgent = agentId;
  notebookReady = false;
  selectedProfile = null;
  for (const item of document.querySelectorAll(".agent-button")) item.classList.remove("active");
  button?.classList.add("active");
  $("notebook-title").textContent = agentId.toUpperCase();
  $("export-notebook").disabled = true;
  $("record-fields").disabled = true;
  $("record-availability").textContent = "Select an available notebook to write memory.";
  $("conditioning-profile").textContent = "Loading selected profile…";
  $("notebook-records").replaceChildren();
  $("conditioning-state").textContent = "Loading";
  $("conditioning-state").className = "pill";
  notebookMessage("Loading selected notebook…");
  try {
    const value = await request(`/pwa/api/notebooks/${encodeURIComponent(agentId)}?limit=100`);
    if (!currentNotebook(agentId, generation)) return;
    const profile = await request(`/pwa/api/notebooks/conditioning/${encodeURIComponent(agentId)}`);
    if (!currentNotebook(agentId, generation)) return;
    showConditioning(profile.profile);
    renderRecords(value.records || []);
    notebookReady = true;
    $("export-notebook").disabled = false;
    $("record-fields").disabled = false;
    $("record-availability").textContent = "Ready to write to the selected notebook.";
    notebookMessage("");
  } catch {
    if (!currentNotebook(agentId, generation)) return;
    $("conditioning-profile").textContent = "Selected profile unavailable.";
    $("conditioning-state").textContent = "Unavailable";
    $("conditioning-state").className = "pill bad";
    notebookMessage("Notebook unavailable. Select it again to retry.");
  }
}

function renderRecords(records) {
  const node = $("notebook-records");
  node.replaceChildren();
  if (!records.length) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "No records in this notebook yet.";
    node.append(empty);
    return;
  }
  for (const record of records) {
    const row = document.createElement("div");
    row.className = "memory-record";
    const header = document.createElement("header");
    const title = document.createElement("strong");
    title.textContent = `${record.section} · ${record.record_type}`;
    const meta = document.createElement("small");
    meta.textContent = `${record.verification_status} · v${record.version} · ${record.updated_at}`;
    header.append(title, meta);
    const content = document.createElement("pre");
    content.textContent = JSON.stringify(record.content, null, 2);
    const source = document.createElement("small");
    source.className = "muted";
    source.textContent = `Source: ${record.source}${record.source_ref ? ` · ${record.source_ref}` : ""}`;
    row.append(header, content, source);
    node.append(row);
  }
}

$("notebook-search").addEventListener("submit", async event => {
  event.preventDefault();
  if (!selectedAgent || !notebookReady || notebookWritePending) return;
  const agent = selectedAgent, generation = notebookGeneration, search = ++searchGeneration;
  const query = String(new FormData(event.currentTarget).get("query") || "").trim();
  if (!query) return;
  try {
    const value = await mutate("/pwa/api/notebooks/search", "POST", { query, agent_id: agent, limit: 20 });
    if (!currentNotebook(agent, generation) || search !== searchGeneration) return;
    $("notebook-search-results").replaceChildren();
    const summary = document.createElement("p");
    summary.className = "muted";
    summary.textContent = `${value.results.length} result(s) · ${value.retrieval.mode}${value.retrieval.degraded ? " · degraded" : ""}`;
    $("notebook-search-results").append(summary);
    renderRecords(value.results);
  } catch (error) {
    if (currentNotebook(agent, generation) && search === searchGeneration) notebookMessage(error.message);
  }
});

$("record-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (!selectedAgent || !notebookReady || notebookWritePending) return;
  const agent = selectedAgent, generation = notebookGeneration;
  const element = event.currentTarget;
  const form = new FormData(element);
  notebookWritePending = true;
  ++searchGeneration;
  const submit = element.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    await mutate(`/pwa/api/notebooks/${encodeURIComponent(agent)}/records`, "POST", {
      section: String(form.get("section")),
      content: { text: String(form.get("content")) },
      source: String(form.get("source")),
      verification_status: "agent_reported",
      confidence: 0.7,
      idempotency_key: `ui-note-${crypto.randomUUID()}`,
    });
    if (currentNotebook(agent, generation)) element.reset();
  } catch (error) {
    if (currentNotebook(agent, generation)) notebookMessage(error.message);
    return;
  } finally {
    notebookWritePending = false;
    submit.disabled = false;
  }
  if (currentNotebook(agent, generation)) await openNotebook(agent, document.querySelector(".agent-button.active"));
});

$("export-notebook").addEventListener("click", () => {
  if (selectedAgent && notebookReady) location.href = `/pwa/api/notebooks/${encodeURIComponent(selectedAgent)}/export`;
});

async function setConditioning(enabled) {
  if (!selectedAgent || !notebookReady || notebookWritePending || !selectedProfile) return;
  const agent = selectedAgent, generation = notebookGeneration, profile = selectedProfile;
  const form = new FormData($("conditioning-form"));
  const mbti = String(form.get("mbti_tag") || "").trim().toUpperCase() || null;
  notebookWritePending = true;
  try {
    const saved = await mutate(`/pwa/api/notebooks/conditioning/${encodeURIComponent(agent)}`, "PUT", {
      enabled,
      profile_id: enabled && profile.profile_id === 'neutral' ? 'owner-configured' : profile.profile_id,
      decision_style: enabled ? String(form.get('decision_style')) : profile.decision_style,
      challenge_style: enabled ? String(form.get('challenge_style')) : profile.challenge_style,
      directness: profile.directness,
      exploration: profile.exploration,
      collaboration: profile.collaboration,
      verbosity: enabled ? Number(form.get('verbosity')) : profile.verbosity,
      mbti_tag: enabled ? mbti : profile.mbti_tag,
    });
    if (!currentNotebook(agent, generation)) return;
    showConditioning(saved);
  } catch (error) {
    if (currentNotebook(agent, generation)) notebookMessage(error.message);
  } finally {
    notebookWritePending = false;
  }
}

$("conditioning-form").addEventListener("submit", event => {
  event.preventDefault();
  setConditioning(true);
});
$("disable-conditioning").addEventListener("click", () => setConditioning(false));

for (const button of document.querySelectorAll("[data-tab]")) {
  button.addEventListener("click", () => {
    for (const item of document.querySelectorAll("[data-tab]")) item.classList.toggle("active", item === button);
    const notebooks = button.dataset.tab === "notebooks";
    $("workflow-panel").classList.toggle("hidden", notebooks);
    $("notebooks-panel").classList.toggle("hidden", !notebooks);
    if (notebooks) void loadNotebooks();
  });
}

(async () => {
  if (await loadSession()) {
    await loadTemplates();
    await loadRuns();
  }
})().catch(error => {
  if (!session) $("session-state").textContent = "Connection unavailable";
  setMessage(`Project tools unavailable: ${error.message}. Use Refresh to retry, or restore your connection in Command Center.`, true);
});
