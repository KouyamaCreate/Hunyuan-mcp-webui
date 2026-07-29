const config = window.__APP_CONFIG__ ?? { apiBaseUrl: "/api/v1", backend: "mock", contractVersion: "1.0.0" };
const state = {
  jobs: [],
  selectedJobId: null,
  selectedFile: null,
  pollTimer: null,
  contractInfo: null,
  contractValidations: new Map(),
  contractValidationInFlight: new Set()
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const modeLabels = {
  image_to_3d: "画像から3D",
  text_to_image: "テキスト → 1枚",
  text_to_multiview: "テキスト → 多方向"
};
const statusLabels = {
  queued: "QUEUED",
  running: "RUNNING",
  completed: "COMPLETED",
  succeeded: "COMPLETED",
  cancelled: "CANCELLED",
  failed: "FAILED"
};

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function formatTime(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("ja-JP", { hour: "2-digit", minute: "2-digit" }).format(new Date(value));
}

function formatBytes(value) {
  if (!value) return "—";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function currentJob() {
  return state.jobs.find((job) => job.id === state.selectedJobId) ?? null;
}

function toast(message, kind = "") {
  const region = $("#toast-region");
  const item = document.createElement("div");
  item.className = `toast ${kind}`;
  item.textContent = message;
  region.append(item);
  window.setTimeout(() => item.remove(), 3600);
}

async function request(path, options = {}) {
  const response = await fetch(`${config.apiBaseUrl}${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers ?? {}) },
    ...options
  });
  const contentType = response.headers.get("content-type") ?? "";
  const payload = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const requestError = new Error(payload?.error?.message ?? `HTTP ${response.status}`);
    requestError.code = payload?.error?.code;
    throw requestError;
  }
  return payload;
}

function setConnection(connected, label = connected ? "MCP connected" : "MCP unavailable") {
  const labelElement = $("[data-connection-label]");
  const dot = $(".connection-status .status-dot");
  labelElement.textContent = label;
  dot.classList.toggle("online", connected);
}

function replaceJob(job) {
  const existingIndex = state.jobs.findIndex((candidate) => candidate.id === job.id);
  if (existingIndex === -1) state.jobs.push(job);
  else state.jobs[existingIndex] = job;
  state.jobs.sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

function canonicalStatus(job) {
  return job.job_result?.status ?? job.status;
}

function canonicalArtifacts(job) {
  return job.job_result?.artifacts ?? [];
}

function artifactDownloadUrl(job, artifact) {
  return artifact.download_url ?? `${config.apiBaseUrl}/jobs/${encodeURIComponent(job.id)}/artifacts/${encodeURIComponent(artifact.id)}`;
}

function artifactFilename(artifact) {
  return artifact.metadata?.filename ?? artifact.path?.split("/").pop() ?? artifact.id;
}

function artifactDisplayKind(artifact) {
  return artifact.kind === "mesh" || artifact.media_type === "model/gltf-binary" ? "glb" : artifact.kind;
}

function renderHistory() {
  const list = $("[data-history-list]");
  $("[data-job-count]").textContent = String(state.jobs.length);
  if (!state.jobs.length) {
    list.innerHTML = '<div class="history-empty">生成を開始すると<br />ここに履歴が表示されます。</div>';
    return;
  }
  list.innerHTML = state.jobs.map((job) => {
    const title = job.prompt || job.inputImage?.name || modeLabels[job.mode];
    return `<button type="button" class="history-item ${job.id === state.selectedJobId ? "is-selected" : ""}" data-job-id="${escapeHtml(job.id)}">
      <span class="history-item-top"><strong>${escapeHtml(title)}</strong><time>${formatTime(job.createdAt)}</time></span>
      <span class="history-item-meta"><span class="mini-status ${escapeHtml(job.status)}"></span>${escapeHtml(statusLabels[job.status] ?? job.status)} · ${escapeHtml(modeLabels[job.mode])}</span>
    </button>`;
  }).join("");
}

function renderStages(job) {
  $("[data-stage-list]").innerHTML = job.stages.map((stage) => {
    const icon = stage.status === "completed" ? "✓" : stage.status === "running" ? "•" : stage.status === "cancelled" ? "!" : "";
    return `<div class="stage-item ${escapeHtml(stage.status)}" data-stage-id="${escapeHtml(stage.id)}">
      <span class="stage-icon">${icon}</span>
      <strong>${escapeHtml(stage.label)}</strong>
      <small>${escapeHtml(stage.status === "running" ? `${stage.progress}% · ${stage.detail}` : stage.status === "completed" ? "完了" : stage.status === "cancelled" ? "キャンセル" : stage.detail)}</small>
    </div>`;
  }).join("");
}

function renderArtifacts(job) {
  const artifacts = [...(canonicalArtifacts(job).length ? canonicalArtifacts(job) : job.artifacts)].sort((a, b) => {
    const aKind = artifactDisplayKind(a);
    const bKind = artifactDisplayKind(b);
    if (aKind === bKind) return String(a.created_at ?? a.path ?? "").localeCompare(String(b.created_at ?? b.path ?? ""));
    return aKind === "glb" ? 1 : -1;
  });
  $("[data-artifact-count]").textContent = `${artifacts.length} file${artifacts.length === 1 ? "" : "s"}`;
  $("[data-artifact-grid]").innerHTML = artifacts.length ? artifacts.map((artifact) => {
    const kind = artifactDisplayKind(artifact);
    const isImage = kind === "image";
    const filename = artifactFilename(artifact);
    const downloadUrl = artifactDownloadUrl(job, artifact);
    const label = artifact.view && artifact.view !== "single" ? artifact.view : artifact.role ?? artifact.label ?? kind;
    const sizeBytes = artifact.metadata?.size_bytes ?? artifact.sizeBytes;
    const preview = isImage
      ? `<img src="${escapeHtml(downloadUrl)}" alt="${escapeHtml(label)} preview" />`
      : `<div class="glb-preview" aria-label="Mock GLB preview"><div class="glb-object"></div><div class="glb-shadow"></div></div>`;
    return `<article class="artifact-card" data-testid="artifact-card">
      <div class="artifact-preview">${preview}<span class="artifact-type">${isImage ? "IMAGE" : "GLB"}</span></div>
      <div class="artifact-body"><div><strong>${escapeHtml(label)}</strong><small>${escapeHtml(filename)} · ${formatBytes(sizeBytes)} · ${escapeHtml(artifact.path ?? "")}</small></div><button class="download-button" type="button" data-action="download" data-artifact-url="${escapeHtml(downloadUrl)}" data-filename="${escapeHtml(filename)}" aria-label="${escapeHtml(filename)}をダウンロード" title="Download">↓</button></div>
    </article>`;
  }).join("") : '<div class="artifact-card artifact-placeholder"><div class="artifact-body"><div><strong>成果物を準備中</strong><small>工程が完了するとここに表示されます</small></div></div></div>';
}

function renderContract(job) {
  const request = job.job_request ?? null;
  const result = job.job_result ?? null;
  const manifest = job.asset_manifest ?? null;
  $("[data-contract-version]").textContent = `schema_version ${request?.schema_version ?? state.contractInfo?.schema_version ?? config.contractVersion}`;
  $("[data-contract-artifact-count]").textContent = `${result?.artifacts?.length ?? 0} artifacts`;
  $("[data-contract-request]").textContent = JSON.stringify(request ?? {}, null, 2);
  $("[data-contract-result]").textContent = JSON.stringify(result ?? {}, null, 2);
  $("[data-contract-manifest]").textContent = JSON.stringify(manifest ?? {}, null, 2);
  const validation = state.contractValidations.get(job.id);
  const badge = $("[data-contract-validation]");
  const errorElement = $("[data-contract-error]");
  if (!validation) {
    badge.textContent = "VALIDATING";
    badge.className = "contract-validation-badge pending";
    errorElement.classList.add("is-hidden");
    return;
  }
  if (validation.error) {
    badge.textContent = "UNAVAILABLE";
    badge.className = "contract-validation-badge invalid";
    errorElement.textContent = validation.error;
    errorElement.classList.remove("is-hidden");
    return;
  }
  const invalid = Object.values(validation.items).filter((item) => !item.valid);
  badge.textContent = invalid.length ? "INVALID" : "VALID v1";
  badge.className = `contract-validation-badge ${invalid.length ? "invalid" : "valid"}`;
  if (invalid.length) {
    errorElement.textContent = invalid.flatMap((item) => item.errors ?? []).join("; ");
    errorElement.classList.remove("is-hidden");
  } else {
    errorElement.classList.add("is-hidden");
  }
}

function renderJob() {
  const job = currentJob();
  const empty = $("[data-empty-state]");
  const view = $("[data-job-view]");
  if (!job) {
    empty.classList.remove("is-hidden");
    view.classList.add("is-hidden");
    return;
  }
  empty.classList.add("is-hidden");
  view.classList.remove("is-hidden");
  const title = job.prompt || job.inputImage?.name || modeLabels[job.mode];
  const statusBadge = $("[data-job-status]");
  statusBadge.textContent = statusLabels[job.status] ?? job.status.toUpperCase();
  statusBadge.className = `job-status-badge ${job.status}`;
  $("[data-job-title]").textContent = title;
  $("[data-job-meta]").textContent = `${job.id} · attempt ${job.attempt} · ${modeLabels[job.mode]}`;
  $("[data-job-progress]").textContent = `${job.progress}%`;
  $("[data-progress-value]").style.width = `${job.progress}%`;
  $("[data-action=cancel]").classList.toggle("is-hidden", !["queued", "running"].includes(job.status));
  $("[data-action=retry]").classList.toggle("is-hidden", !["cancelled", "failed"].includes(job.status));
  renderStages(job);
  renderContract(job);
  renderArtifacts(job);
}

async function validateJobContracts(job) {
  if (!job?.job_request || !job?.job_result || !job?.asset_manifest) return;
  const key = `${canonicalStatus(job)}:${job.job_result.artifacts?.length ?? 0}:${job.asset_manifest.stage}`;
  const existing = state.contractValidations.get(job.id);
  if (existing?.key === key || state.contractValidationInFlight.has(job.id)) return;
  state.contractValidationInFlight.add(job.id);
  try {
    const documents = {
      job_request: job.job_request,
      job_result: job.job_result,
      asset_manifest: job.asset_manifest
    };
    const entries = await Promise.all(Object.entries(documents).map(async ([schema_name, document]) => {
      const result = await request("/validate_pipeline_contract", {
        method: "POST",
        body: JSON.stringify({ schema_name, payload_json: JSON.stringify(document) })
      });
      return [schema_name, result];
    }));
    state.contractValidations.set(job.id, { key, items: Object.fromEntries(entries) });
  } catch (error) {
    state.contractValidations.set(job.id, { key, error: error.message });
  } finally {
    state.contractValidationInFlight.delete(job.id);
    if (currentJob()?.id === job.id) renderJob();
  }
}

function schedulePoll() {
  window.clearTimeout(state.pollTimer);
  const job = currentJob();
  if (!job || !["queued", "running"].includes(job.status)) return;
  state.pollTimer = window.setTimeout(async () => {
    try {
      const { job: freshJob } = await request(`/jobs/${encodeURIComponent(job.id)}`);
      replaceJob(freshJob);
      renderHistory();
      renderJob();
      void validateJobContracts(freshJob);
      schedulePoll();
    } catch (error) {
      setConnection(false);
      toast(`ジョブの更新に失敗しました: ${error.message}`, "error");
    }
  }, 450);
}

async function loadJobs() {
  try {
    const [health, contractInfo] = await Promise.all([request("/health"), request("/pipeline_contract_info")]);
    let jobs = [];
    try {
      ({ jobs } = await request("/jobs"));
    } catch (error) {
      if (error.code !== "real_pipeline_not_implemented") throw error;
    }
    state.contractInfo = contractInfo;
    config.backend = health.backend;
    state.jobs = jobs;
    if (!state.selectedJobId && state.jobs[0]) state.selectedJobId = state.jobs[0].id;
    if (state.selectedJobId && !state.jobs.some((job) => job.id === state.selectedJobId)) state.selectedJobId = state.jobs[0]?.id ?? null;
    $("[data-contract-chip]").textContent = `v${contractInfo.schema_version}`;
    setConnection(health.status === "ok", `${health.backend} · v${contractInfo.schema_version}`);
    renderHistory();
    renderJob();
    if (state.jobs[0]) void validateJobContracts(state.jobs[0]);
    schedulePoll();
  } catch (error) {
    setConnection(false);
    toast(`MCPへ接続できません: ${error.message}`, "error");
  }
}

function buildV1JobRequest(mode, prompt, file) {
  const jobId = `ui_${crypto.randomUUID().replaceAll("-", "").slice(0, 12)}`;
  const contract = {
    image_to_3d: { worker: "shape", operation: "generate_shape_single" },
    text_to_image: { worker: "image", operation: "generate_reference_single" },
    text_to_multiview: { worker: "image", operation: "generate_reference_multiview" }
  }[mode];
  const input = mode === "image_to_3d"
    ? { image: { name: file.name, type: file.type, size: file.size } }
    : mode === "text_to_multiview"
      ? { prompt, views: ["front", "left", "back", "right"] }
      : { prompt };
  return {
    schema_version: state.contractInfo?.schema_version ?? "1.0.0",
    job_id: jobId,
    worker: contract.worker,
    operation: contract.operation,
    input,
    options: { profile: "balanced" },
    output: { format: "glb" },
    metadata: { source: "hunyuan3d-webui", backend: config.backend }
  };
}

async function createJob(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const mode = new FormData(form).get("mode");
  const prompt = String($("#prompt-input").value || "").trim();
  if (mode === "image_to_3d" && !state.selectedFile) return toast("入力画像を選択してください", "error");
  if (mode !== "image_to_3d" && !prompt) return toast("プロンプトを入力してください", "error");

  const button = $("[data-testid=generate-button]");
  button.disabled = true;
  button.classList.add("is-loading");
  try {
    const v1Request = buildV1JobRequest(mode, prompt, state.selectedFile);
    const { job } = await request("/jobs", {
      method: "POST",
      body: JSON.stringify(v1Request)
    });
    replaceJob(job);
    state.selectedJobId = job.id;
    renderHistory();
    renderJob();
    void validateJobContracts(job);
    schedulePoll();
    toast("ジョブをMCPへ送信しました");
  } catch (error) {
    toast(`ジョブ作成に失敗しました: ${error.message}`, "error");
  } finally {
    button.disabled = false;
    button.classList.remove("is-loading");
  }
}

async function cancelJob() {
  const job = currentJob();
  if (!job) return;
  try {
    const { job: cancelled } = await request(`/jobs/${encodeURIComponent(job.id)}/cancel`, { method: "POST", body: "{}" });
    replaceJob(cancelled);
    renderHistory();
    renderJob();
    void validateJobContracts(cancelled);
    toast("ジョブをキャンセルしました");
  } catch (error) { toast(`キャンセルに失敗しました: ${error.message}`, "error"); }
}

async function retryJob() {
  const job = currentJob();
  if (!job) return;
  try {
    const { job: retried } = await request(`/jobs/${encodeURIComponent(job.id)}/retry`, { method: "POST", body: "{}" });
    replaceJob(retried);
    renderHistory();
    renderJob();
    void validateJobContracts(retried);
    schedulePoll();
    toast("失敗した工程以降を再試行します");
  } catch (error) { toast(`再試行に失敗しました: ${error.message}`, "error"); }
}

async function downloadArtifact(button) {
  const url = button.dataset.artifactUrl;
  const filename = button.dataset.filename || "hunyuan3d-artifact";
  button.disabled = true;
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = filename;
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(objectUrl);
    toast(`${filename} をダウンロードしました`);
  } catch (error) { toast(`ダウンロードに失敗しました: ${error.message}`, "error"); }
  finally { button.disabled = false; }
}

function setSelectedFile(file) {
  if (!file) return;
  state.selectedFile = file;
  $("[data-file-name]").textContent = file.name;
  $("#dropzone").classList.remove("is-dragover");
}

function updateMode(mode) {
  $$('[data-mode-card]').forEach((card) => card.classList.toggle("is-selected", card.dataset.modeCard === mode));
  $("[data-image-field]").classList.toggle("is-hidden", mode !== "image_to_3d");
}

$("#generation-form").addEventListener("submit", createJob);
$("#image-input").addEventListener("change", (event) => setSelectedFile(event.target.files[0]));
$$('input[name="mode"]').forEach((input) => input.addEventListener("change", () => updateMode(input.value)));
$("#dropzone").addEventListener("dragover", (event) => { event.preventDefault(); $("#dropzone").classList.add("is-dragover"); });
$("#dropzone").addEventListener("dragleave", () => $("#dropzone").classList.remove("is-dragover"));
$("#dropzone").addEventListener("drop", (event) => { event.preventDefault(); setSelectedFile(event.dataTransfer.files[0]); });

document.addEventListener("click", async (event) => {
  const historyItem = event.target.closest("[data-job-id]");
  if (historyItem) {
    state.selectedJobId = historyItem.dataset.jobId;
    renderHistory();
    renderJob();
    schedulePoll();
    return;
  }
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (action === "refresh") return loadJobs();
  if (action === "cancel") return cancelJob();
  if (action === "retry") return retryJob();
  if (action === "download") return downloadArtifact(event.target.closest("[data-action=download]"));
});

updateMode("image_to_3d");
loadJobs();
