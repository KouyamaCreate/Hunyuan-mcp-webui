// The canonical JSON Schemas live in Hunyuan-mcp-webui. This mock only exposes
// the MCP discovery/validation boundary and does not copy those schemas here.

export const CONTRACT_VERSION = "1.0.0";

const SCHEMA_IDS = {
  job_request: "urn:hunyuan3d:pipeline:job-request:1.0.0",
  job_result: "urn:hunyuan3d:pipeline:job-result:1.0.0",
  asset_manifest: "urn:hunyuan3d:pipeline:asset-manifest:1.0.0"
};

const WORKERS = new Set(["image", "shape", "texture", "blender", "threejs", "unity"]);
const OPERATIONS = new Set([
  "generate_reference_single",
  "generate_reference_multiview",
  "generate_shape_single",
  "generate_shape_multiview",
  "generate_texture",
  "process_static_asset",
  "rig_humanoid",
  "import_threejs",
  "import_unity"
]);
const RESULT_STATUSES = new Set(["queued", "running", "succeeded", "failed", "cancelled"]);
const MANIFEST_STAGES = new Set([
  "requested",
  "reference_images_generated",
  "shape_generated",
  "textured",
  "processed",
  "rigged",
  "game_imported",
  "qa_passed",
  "failed"
]);
const ARTIFACT_KINDS = new Set(["image", "mesh", "texture", "manifest", "qa_report", "collider", "animation", "log", "other"]);
const ARTIFACT_VIEWS = new Set(["single", "front", "left", "back", "right"]);

export function contractInfo() {
  return {
    schema_version: CONTRACT_VERSION,
    schemas: SCHEMA_IDS,
    tools: {
      pipeline_contract_info: "/api/v1/pipeline_contract_info",
      validate_pipeline_contract: "/api/v1/validate_pipeline_contract"
    }
  };
}

function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function required(errors, payload, fields) {
  for (const field of fields) {
    if (!(field in payload)) errors.push(`${field}: is a required property`);
  }
}

function validateArtifact(errors, artifact, index) {
  const prefix = `artifacts/${index}`;
  if (!isObject(artifact)) {
    errors.push(`${prefix}: must be an object`);
    return;
  }
  required(errors, artifact, ["id", "kind", "role", "path"]);
  if (typeof artifact.id !== "string" || !artifact.id) errors.push(`${prefix}/id: must be a non-empty string`);
  if (!ARTIFACT_KINDS.has(artifact.kind)) errors.push(`${prefix}/kind: unsupported artifact kind`);
  if (typeof artifact.role !== "string" || !artifact.role) errors.push(`${prefix}/role: must be a non-empty string`);
  if (typeof artifact.path !== "string" || !artifact.path || artifact.path.startsWith("/") || artifact.path.includes("..")) {
    errors.push(`${prefix}/path: must be a relative workspace path`);
  }
  if (artifact.view !== undefined && !ARTIFACT_VIEWS.has(artifact.view)) errors.push(`${prefix}/view: unsupported view`);
}

function validateRequest(payload) {
  const errors = [];
  required(errors, payload, ["schema_version", "job_id", "worker", "operation", "input"]);
  if (payload.schema_version !== CONTRACT_VERSION) errors.push("schema_version: must be 1.0.0");
  if (typeof payload.job_id !== "string" || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(payload.job_id || "")) errors.push("job_id: invalid job id");
  if (!WORKERS.has(payload.worker)) errors.push("worker: unsupported worker");
  if (!OPERATIONS.has(payload.operation)) errors.push("operation: unsupported operation");
  if (!isObject(payload.input)) errors.push("input: must be an object");
  return errors;
}

function validateResult(payload) {
  const errors = [];
  required(errors, payload, ["schema_version", "job_id", "worker", "operation", "status", "artifacts", "warnings", "errors"]);
  if (payload.schema_version !== CONTRACT_VERSION) errors.push("schema_version: must be 1.0.0");
  if (typeof payload.job_id !== "string" || !payload.job_id) errors.push("job_id: must be a non-empty string");
  if (!WORKERS.has(payload.worker)) errors.push("worker: unsupported worker");
  if (typeof payload.operation !== "string" || !payload.operation) errors.push("operation: must be a non-empty string");
  if (!RESULT_STATUSES.has(payload.status)) errors.push("status: unsupported result status");
  if (!Array.isArray(payload.artifacts)) errors.push("artifacts: must be an array");
  else payload.artifacts.forEach((artifact, index) => validateArtifact(errors, artifact, index));
  if (!Array.isArray(payload.warnings)) errors.push("warnings: must be an array");
  if (!Array.isArray(payload.errors)) errors.push("errors: must be an array");
  return errors;
}

function validateManifest(payload) {
  const errors = [];
  required(errors, payload, ["schema_version", "asset_id", "revision", "category", "stage", "coordinate_system", "artifacts"]);
  if (payload.schema_version !== CONTRACT_VERSION) errors.push("schema_version: must be 1.0.0");
  if (typeof payload.asset_id !== "string" || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(payload.asset_id || "")) errors.push("asset_id: invalid asset id");
  if (!Number.isInteger(payload.revision) || payload.revision < 1) errors.push("revision: must be a positive integer");
  if (!MANIFEST_STAGES.has(payload.stage)) errors.push("stage: unsupported manifest stage");
  if (!isObject(payload.coordinate_system) || payload.coordinate_system.unit !== "meter") errors.push("coordinate_system: meter unit is required");
  if (!Array.isArray(payload.artifacts)) errors.push("artifacts: must be an array");
  else payload.artifacts.forEach((artifact, index) => validateArtifact(errors, artifact, index));
  return errors;
}

export function validatePayload(schemaName, payload) {
  if (!SCHEMA_IDS[schemaName]) return [`schema_name: unknown schema ${schemaName}`];
  if (!isObject(payload)) return ["<root>: must be an object"];
  if (schemaName === "job_request") return validateRequest(payload);
  if (schemaName === "job_result") return validateResult(payload);
  return validateManifest(payload);
}

export function modeContract(mode) {
  const contracts = {
    image_to_3d: { worker: "shape", operation: "generate_shape_single" },
    text_to_image: { worker: "image", operation: "generate_reference_single" },
    text_to_multiview: { worker: "image", operation: "generate_reference_multiview" }
  };
  return contracts[mode];
}

export function createV1JobRequest({ jobId, mode, prompt, inputImage }) {
  const contract = modeContract(mode);
  if (!contract) throw new Error(`Unsupported generation mode: ${mode}`);
  const input = mode === "image_to_3d"
    ? { image: inputImage }
    : mode === "text_to_multiview"
      ? { prompt, views: ["front", "left", "back", "right"] }
      : { prompt };
  return {
    schema_version: CONTRACT_VERSION,
    job_id: jobId,
    worker: contract.worker,
    operation: contract.operation,
    input,
    options: { profile: "balanced" },
    output: { format: "glb" },
    metadata: { source: "hunyuan3d-webui", backend: "mock-mcp" }
  };
}

export function inferModeFromRequest(request) {
  if (request.operation === "generate_reference_multiview") return "text_to_multiview";
  if (request.operation === "generate_reference_single") return "text_to_image";
  if (request.operation === "generate_shape_single") return "image_to_3d";
  throw new Error(`Unsupported v1 operation for Web UI: ${request.operation}`);
}

export function canonicalArtifact(artifact) {
  const { payload, label, filename, mimeType, direction, sizeBytes, downloadUrl, stage, created_at, ...canonical } = artifact;
  return canonical;
}

export function buildJobResult(job, artifacts) {
  const status = job.status === "completed" ? "succeeded" : job.status;
  return {
    schema_version: CONTRACT_VERSION,
    job_id: job.id,
    worker: job.request_v1.worker,
    operation: job.request_v1.operation,
    status,
    started_at: job.started_at,
    finished_at: job.finished_at,
    artifacts: artifacts.map(canonicalArtifact),
    metrics: { attempt: job.attempt, progress: job.progress },
    warnings: [],
    errors: job.error ? [{ code: "mock_job_error", message: job.error, retryable: true }] : []
  };
}

export function buildAssetManifest(job, artifacts) {
  const referenceArtifactIds = artifacts.filter((artifact) => artifact.kind === "image").map((artifact) => artifact.id);
  return {
    schema_version: CONTRACT_VERSION,
    asset_id: job.id,
    revision: job.attempt,
    category: "prop",
    stage: job.manifest_stage,
    source: {
      prompt: job.prompt,
      reference_artifact_ids: referenceArtifactIds,
      models: [{ name: "mock-mcp", version: "contract-test" }],
      licenses: []
    },
    coordinate_system: { unit: "meter", forward: "+Z", up: "+Y" },
    artifacts: artifacts.map(canonicalArtifact),
    mesh: { format: "glb" },
    materials: {},
    rigging: {},
    qa: { mock: true },
    consumer_overrides: {}
  };
}
