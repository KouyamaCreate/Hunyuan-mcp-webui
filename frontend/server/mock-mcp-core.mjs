import http from "node:http";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  buildAssetManifest,
  buildJobResult,
  canonicalArtifact,
  CONTRACT_VERSION,
  contractInfo,
  createV1JobRequest,
  inferModeFromRequest,
  validatePayload
} from "./pipeline-contract.mjs";

const projectRoot = fileURLToPath(new URL("..", import.meta.url));
const publicRoot = join(projectRoot, "public");

const VALID_MODES = new Set(["image_to_3d", "text_to_image", "text_to_multiview"]);

const STAGE_DEFINITIONS = {
  image_to_3d: [
    { id: "reference_images_generated", label: "参照画像を確認", detail: "入力画像をMCP契約へ受け渡し" },
    { id: "shape_generated", label: "Shapeを生成", detail: "形状生成Workerを実行" },
    { id: "processed", label: "成果物を整形", detail: "GLBを書き出し、QA情報を付与" }
  ],
  text_to_image: [
    { id: "reference_images_generated", label: "正面画像を生成", detail: "テキストから基準画像を作成" },
    { id: "shape_generated", label: "Shapeを生成", detail: "単一画像経路でGLBを作成" },
    { id: "processed", label: "成果物を整形", detail: "GLBを書き出し、QA情報を付与" }
  ],
  text_to_multiview: [
    { id: "reference_images_generated", label: "多方向画像を生成", detail: "front / left / back / rightを作成" },
    { id: "shape_generated", label: "Multi-view Shapeを生成", detail: "多方向入力でGLBを作成" },
    { id: "processed", label: "成果物を整形", detail: "GLBを書き出し、QA情報を付与" }
  ]
};

function now() {
  return new Date().toISOString();
}

export function json(res, statusCode, body, headers = {}) {
  const payload = Buffer.from(JSON.stringify(body));
  res.writeHead(statusCode, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": payload.length,
    "Cache-Control": "no-store",
    ...headers
  });
  res.end(payload);
}

export function error(res, statusCode, message, code = "bad_request") {
  json(res, statusCode, { error: { code, message } });
}

function escapeXml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&apos;");
}

function directionForIndex(index) {
  return ["front", "left", "back", "right"][index] ?? "front";
}

function artifactSvg(job, direction = "front") {
  const directionLabel = direction === "front" ? "FRONT" : direction.toUpperCase();
  const prompt = escapeXml(job.prompt || job.inputImage?.name || "Hunyuan3D asset");
  const accent = direction === "left" || direction === "right" ? "#8b5cf6" : "#2563eb";
  return `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="720" viewBox="0 0 960 720">
  <defs><linearGradient id="bg" x1="0" x2="1" y1="0" y2="1"><stop stop-color="#f8fafc"/><stop offset="1" stop-color="#eef2ff"/></linearGradient><linearGradient id="body" x1="0" x2="1"><stop stop-color="${accent}"/><stop offset="1" stop-color="#0f172a"/></linearGradient></defs>
  <rect width="960" height="720" rx="36" fill="url(#bg)"/>
  <ellipse cx="480" cy="594" rx="230" ry="34" fill="#cbd5e1" opacity=".6"/>
  <path d="M325 248 Q480 145 635 248 L600 500 Q480 570 360 500Z" fill="url(#body)"/>
  <circle cx="420" cy="335" r="28" fill="#fff"/><circle cx="540" cy="335" r="28" fill="#fff"/>
  <circle cx="420" cy="335" r="10" fill="#0f172a"/><circle cx="540" cy="335" r="10" fill="#0f172a"/>
  <path d="M420 415 Q480 450 540 415" stroke="#fff" stroke-width="16" fill="none" stroke-linecap="round"/>
  <path d="M345 265 L300 210 M615 265 L660 210" stroke="#0f172a" stroke-width="18" stroke-linecap="round"/>
  <text x="64" y="88" fill="#0f172a" font-family="ui-sans-serif,system-ui" font-size="24" font-weight="700">MOCK REFERENCE • ${directionLabel}</text>
  <text x="64" y="650" fill="#475569" font-family="ui-sans-serif,system-ui" font-size="20">${prompt}</text>
</svg>`;
}

function mockGlb(job) {
  const manifest = {
    mock: true,
    format: "glb",
    contractVersion: CONTRACT_VERSION,
    jobId: job.id,
    prompt: job.prompt,
    note: "This is a download-safe placeholder. Replace with MCP Worker output."
  };
  return Buffer.from(`MOCK_GLTF_BINARY\n${JSON.stringify(manifest)}\n`, "utf8");
}

function createStages(mode) {
  return STAGE_DEFINITIONS[mode].map((definition) => ({
    ...definition,
    status: "pending",
    progress: 0,
    startedAt: null,
    completedAt: null
  }));
}

function artifactUrl(jobId, artifactId) {
  return `/api/v1/jobs/${jobId}/artifacts/${artifactId}`;
}

function publicJob(job) {
  const v1Artifacts = job.artifacts.map(canonicalArtifact);
  const legacyArtifacts = job.artifacts.map((artifact) => ({
    id: artifact.id,
    label: artifact.label,
    filename: artifact.filename,
    mimeType: artifact.media_type,
    kind: artifact.kind === "mesh" ? "glb" : artifact.kind,
    direction: artifact.view === "single" ? "front" : artifact.view,
    stage: artifact.stage,
    sizeBytes: artifact.metadata?.size_bytes ?? 0,
    createdAt: artifact.created_at,
    downloadUrl: artifactUrl(job.id, artifact.id)
  }));
  return {
    id: job.id,
    status: job.status,
    mode: job.mode,
    prompt: job.prompt,
    inputImage: job.inputImage,
    directionCount: job.directionCount,
    attempt: job.attempt,
    createdAt: job.createdAt,
    updatedAt: job.updatedAt,
    currentStage: job.currentStage,
    progress: job.progress,
    stages: job.stages,
    // Legacy UI façade. Canonical consumers should use job_request/job_result/asset_manifest.
    artifacts: legacyArtifacts,
    error: job.error,
    schema_version: CONTRACT_VERSION,
    job_request: job.request_v1,
    job_result: buildJobResult(job, v1Artifacts),
    asset_manifest: buildAssetManifest(job, v1Artifacts)
  };
}

function addArtifact(job, { id, label, filename, mimeType, kind, direction, stage, payload }) {
  if (job.artifacts.some((artifact) => artifact.id === id)) return;
  const canonicalKind = kind === "glb" ? "mesh" : kind;
  const view = direction ? (job.mode === "text_to_multiview" ? direction : "single") : undefined;
  const relativePath = canonicalKind === "image"
    ? `jobs/${job.id}/references/${filename}`
    : `jobs/${job.id}/${filename}`;
  job.artifacts.push({
    id,
    label,
    filename,
    kind: canonicalKind,
    role: canonicalKind === "image" ? "reference_image" : "mesh",
    path: relativePath,
    media_type: mimeType,
    view,
    metadata: { filename, size_bytes: payload.length, mock: true },
    direction,
    stage,
    created_at: now(),
    payload
  });
}

function addReferenceArtifacts(job) {
  const directions = job.mode === "text_to_multiview" ? ["front", "left", "back", "right"] : ["front"];
  directions.forEach((direction, index) => {
    const id = `reference-${direction}`;
    const payload = Buffer.from(artifactSvg(job, direction), "utf8");
    addArtifact(job, {
      id,
      direction,
      label: job.mode === "text_to_multiview" ? direction : "reference",
      filename: `${job.id}-${direction}.svg`,
      mimeType: "image/svg+xml",
      kind: "image",
      stage: "reference_images_generated",
      payload
    });
  });
}

function addGlbArtifact(job) {
  const payload = mockGlb(job);
  addArtifact(job, {
    id: "model-glb",
    label: "Preview model",
    filename: `${job.id}.glb`,
    mimeType: "model/gltf-binary",
      kind: "mesh",
      stage: "processed",
      payload
  });
}

function updateProgress(job) {
  const completed = job.stages.filter((stage) => stage.status === "completed").length;
  const running = job.stages.find((stage) => stage.status === "running");
  const runningProgress = running ? running.progress / job.stages.length : 0;
  job.progress = Math.min(100, Math.round((completed / job.stages.length) * 100 + runningProgress));
}

function runNextStage(job) {
  if (job.status !== "queued" && job.status !== "running") return;
  const nextIndex = job.stages.findIndex((stage) => stage.status === "pending");
  if (nextIndex === -1) {
    job.status = "completed";
    job.currentStage = null;
    job.progress = 100;
    job.manifest_stage = "processed";
    job.finished_at = now();
    job.updatedAt = now();
    addGlbArtifact(job);
    return;
  }

  job.status = "running";
  const stage = job.stages[nextIndex];
  if (!job.started_at) job.started_at = now();
  job.manifest_stage = stage.id;
  stage.status = "running";
  stage.startedAt = now();
  job.currentStage = stage.id;
  job.updatedAt = now();
  updateProgress(job);

  const tick = () => {
    if (job.status !== "running" || job.currentStage !== stage.id) return;
    stage.progress = Math.min(100, stage.progress + 25);
    job.updatedAt = now();
    updateProgress(job);
    if (stage.progress >= 100) {
      stage.status = "completed";
      stage.completedAt = now();
      if (stage.id === "reference_images_generated") addReferenceArtifacts(job);
      job.timer = setTimeout(() => runNextStage(job), 180);
    } else {
      job.timer = setTimeout(tick, 150);
    }
  };
  job.timer = setTimeout(tick, 150);
}

export async function readBody(req) {
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  if (!chunks.length) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    throw new Error("Request body must be valid JSON");
  }
}

function contentType(pathname) {
  const extension = extname(pathname);
  return {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml"
  }[extension] ?? "application/octet-stream";
}

export async function serveStatic(res, pathname) {
  const relativePath = pathname === "/" ? "index.html" : pathname.slice(1);
  if (relativePath.includes("..")) return false;
  try {
    const payload = await readFile(join(publicRoot, relativePath));
    res.writeHead(200, {
      "Content-Type": contentType(relativePath),
      "Content-Length": payload.length,
      "Cache-Control": "no-store"
    });
    res.end(payload);
    return true;
  } catch {
    return false;
  }
}

function contractRequestError(message, code = "invalid_contract") {
  const requestError = new Error(message);
  requestError.code = code;
  return requestError;
}

function normalizeCreateBody(body) {
  if (body.schema_version === CONTRACT_VERSION) {
    const errors = validatePayload("job_request", body);
    if (errors.length) throw contractRequestError(`Invalid v1 job request: ${errors.join("; ")}`);
    const mode = inferModeFromRequest(body);
    const prompt = String(body.input?.prompt || "").trim();
    const inputImage = body.input?.image || null;
    if (mode === "image_to_3d" && !inputImage) throw contractRequestError("An input image is required", "image_required");
    if (mode !== "image_to_3d" && !prompt) throw contractRequestError("Prompt is required for text generation", "prompt_required");
    return {
      mode,
      prompt,
      inputImage,
      directionCount: mode === "text_to_multiview" ? 4 : 1,
      request_v1: body
    };
  }

  const mode = body.mode;
  if (!VALID_MODES.has(mode)) throw contractRequestError("Unsupported generation mode", "invalid_mode");
  const prompt = String(body.prompt || "").trim();
  const inputImage = body.inputImage || null;
  if (mode === "image_to_3d" && !inputImage) throw contractRequestError("An input image is required", "image_required");
  if (mode !== "image_to_3d" && !prompt) throw contractRequestError("Prompt is required for text generation", "prompt_required");
  const jobId = body.job_id || `job_${randomUUID().replaceAll("-", "").slice(0, 12)}`;
  const request_v1 = createV1JobRequest({ jobId, mode, prompt, inputImage });
  const errors = validatePayload("job_request", request_v1);
  if (errors.length) throw contractRequestError(`Invalid generated v1 job request: ${errors.join("; ")}`);
  return { mode, prompt, inputImage, directionCount: mode === "text_to_multiview" ? 4 : 1, request_v1 };
}

export function createMockMcpServer({ logger = () => {} } = {}) {
  const jobs = new Map();

  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url, `http://${req.headers.host || "127.0.0.1"}`);
    res.setHeader("Access-Control-Allow-Origin", "*");
    res.setHeader("Access-Control-Allow-Headers", "Content-Type");
    res.setHeader("Access-Control-Allow-Methods", "GET,POST,OPTIONS");
    if (req.method === "OPTIONS") return json(res, 204, {});

    if (req.method === "GET" && (await serveStatic(res, url.pathname))) return;
    if (!url.pathname.startsWith("/api/v1")) return error(res, 404, "Not found", "not_found");

    if (req.method === "GET" && url.pathname === "/api/v1/pipeline_contract_info") {
      return json(res, 200, contractInfo());
    }

    if (req.method === "POST" && url.pathname === "/api/v1/validate_pipeline_contract") {
      try {
        const body = await readBody(req);
        if (!body.schema_name || typeof body.payload_json !== "string") {
          return error(res, 400, "schema_name and payload_json are required", "validation_input_required");
        }
        let payload;
        try {
          payload = JSON.parse(body.payload_json);
        } catch {
          return error(res, 400, "payload_json must contain valid JSON", "invalid_payload_json");
        }
        const errors = validatePayload(body.schema_name, payload);
        return json(res, 200, {
          schema_name: body.schema_name,
          schema_version: CONTRACT_VERSION,
          valid: errors.length === 0,
          errors
        });
      } catch (requestError) {
        return error(res, 400, requestError.message, "invalid_json");
      }
    }

    if (req.method === "GET" && url.pathname === "/api/v1/health") {
      return json(res, 200, {
        status: "ok",
        backend: "mock-mcp",
        schema_version: CONTRACT_VERSION,
        contract_version: CONTRACT_VERSION,
        contractVersion: CONTRACT_VERSION,
        active_jobs: jobs.size,
        activeJobs: jobs.size
      });
    }

    if (req.method === "POST" && url.pathname === "/api/v1/jobs") {
      try {
        const body = await readBody(req);
        const normalized = normalizeCreateBody(body);
        const id = normalized.request_v1.job_id;
        const job = {
          id,
          status: "queued",
          mode: normalized.mode,
          prompt: normalized.prompt,
          inputImage: normalized.inputImage,
          directionCount: normalized.directionCount,
          attempt: 1,
          createdAt: now(),
          updatedAt: now(),
          started_at: null,
          finished_at: null,
          manifest_stage: "requested",
          currentStage: null,
          progress: 0,
          stages: createStages(normalized.mode),
          artifacts: [],
          error: null,
          timer: null,
          request_v1: normalized.request_v1
        };
        jobs.set(id, job);
        logger(`created ${id} (${job.mode})`);
        runNextStage(job);
        return json(res, 202, { job: publicJob(job) });
      } catch (requestError) {
        return error(res, 400, requestError.message, requestError.code || "invalid_json");
      }
    }

    if (req.method === "GET" && url.pathname === "/api/v1/jobs") {
      return json(res, 200, { jobs: [...jobs.values()].sort((a, b) => b.createdAt.localeCompare(a.createdAt)).map(publicJob) });
    }

    const jobMatch = url.pathname.match(/^\/api\/v1\/jobs\/([^/]+)(?:\/(.*))?$/);
    if (!jobMatch) return error(res, 404, "Not found", "not_found");
    const [, jobId, action] = jobMatch;
    const job = jobs.get(jobId);

    if (action?.startsWith("artifacts/")) {
      const artifactId = action.slice("artifacts/".length);
      const artifact = job?.artifacts.find((item) => item.id === artifactId);
      if (!artifact) return error(res, 404, "Artifact not found", "artifact_not_found");
      res.writeHead(200, {
        "Content-Type": artifact.media_type,
        "Content-Length": artifact.payload.length,
        "Content-Disposition": `attachment; filename="${artifact.filename}"`,
        "Cache-Control": "no-store"
      });
      return res.end(artifact.payload);
    }

    if (!job) return error(res, 404, "Job not found", "job_not_found");

    if (req.method === "GET" && !action) return json(res, 200, { job: publicJob(job) });

    if (req.method === "POST" && action === "cancel") {
      if (["completed", "failed", "cancelled"].includes(job.status)) {
        return json(res, 200, { job: publicJob(job) });
      }
      clearTimeout(job.timer);
      job.status = "cancelled";
      job.currentStage = null;
      job.finished_at = now();
      job.stages.forEach((stage) => {
        if (stage.status === "running") stage.status = "cancelled";
      });
      job.updatedAt = now();
      return json(res, 200, { job: publicJob(job) });
    }

    if (req.method === "POST" && action === "retry") {
      if (!["failed", "cancelled"].includes(job.status)) {
        return error(res, 409, "Only failed or cancelled jobs can be retried", "job_not_retryable");
      }
      clearTimeout(job.timer);
      job.status = "queued";
      job.attempt += 1;
      job.error = null;
      job.currentStage = null;
      job.progress = 0;
      job.started_at = null;
      job.finished_at = null;
      job.manifest_stage = "requested";
      job.stages = createStages(job.mode);
      job.updatedAt = now();
      runNextStage(job);
      return json(res, 202, { job: publicJob(job) });
    }

    return error(res, 404, "Not found", "not_found");
  });

  return server;
}
