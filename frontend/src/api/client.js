const API_BASE = "/api/v1";

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      msg = data.detail || data.message || msg;
    } catch {
      const text = await res.text();
      if (text) msg = text;
    }
    throw new Error(msg);
  }
  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    return res.json();
  }
  return res;
}

export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) {
    return "—";
  }
  const total = Math.max(0, Math.round(Number(seconds)));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) {
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function formatAdaptiveTimestamp(seconds, videoDurationSeconds = 0, { emptyText = "" } = {}) {
  if (seconds === null || seconds === undefined || seconds === "" || Number.isNaN(Number(seconds))) {
    return emptyText;
  }
  const total = Math.max(0, Math.round(Number(seconds)));
  const useHours = Number(videoDurationSeconds || 0) >= 3600 || total >= 3600;
  if (useHours) {
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function formatSecondsToMMSS(seconds) {
  if (seconds === null || seconds === undefined || seconds === "" || Number.isNaN(Number(seconds))) {
    return "";
  }
  const total = Math.max(0, Math.round(Number(seconds)));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

const MMSS_PATTERN = /^\d{1,3}:[0-5]\d(\.\d{1,3})?$/;
const HHMMSS_PATTERN = /^\d{1,3}:[0-5]\d:[0-5]\d(\.\d{1,3})?$/;

export function isValidFlexibleTimestampOrEmpty(value) {
  if (value === null || value === undefined) return true;
  const trimmed = String(value).trim();
  return trimmed === "" || MMSS_PATTERN.test(trimmed) || HHMMSS_PATTERN.test(trimmed);
}

export function parseFlexibleTimestampToSeconds(value, fieldLabel = "Timestamp") {
  if (value === null || value === undefined) return null;
  const trimmed = String(value).trim();
  if (trimmed === "") return null;
  if (HHMMSS_PATTERN.test(trimmed)) {
    const [hStr, mStr, sStr] = trimmed.split(":");
    return Number(hStr) * 3600 + Number(mStr) * 60 + Number(sStr);
  }
  if (MMSS_PATTERN.test(trimmed)) {
    const [mStr, sStr] = trimmed.split(":");
    return Number(mStr) * 60 + Number(sStr);
  }
  throw new Error(
    `Invalid ${fieldLabel} "${trimmed}". Use MM:SS (e.g. 05:20) or HH:MM:SS (e.g. 01:05:00) with minutes/seconds in 00–59.`
  );
}

export function parseMMSSToSeconds(value, fieldLabel = "Timestamp") {
  return parseFlexibleTimestampToSeconds(value, fieldLabel);
}

export function isValidMMSSOrEmpty(value) {
  return isValidFlexibleTimestampOrEmpty(value);
}

export const api = {
  getDashboardStats: () => request("/dashboard/stats"),

  listVideos: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") {
        qs.set(k, String(v));
      }
    });
    return request(`/videos?${qs.toString()}`);
  },

  getVideoReport: (videoId) => request(`/videos/${videoId}/report`),

  processVideo: (videoId, { sync = false, forceRetranscribe = false } = {}) =>
    request(`/videos/${videoId}/process?sync=${sync}&force_retranscribe=${forceRetranscribe}`, {
      method: "POST",
    }),

  processBulk: (payload) =>
    request("/videos/process-bulk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteVideo: (videoId, { deleteSourceFile = false } = {}) =>
    request(`/videos/${videoId}?delete_source_file=${deleteSourceFile}`, { method: "DELETE" }),

  deleteBulkVideos: (videoIds, { deleteSourceFiles = false } = {}) =>
    request("/videos/delete-bulk", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ video_ids: videoIds, delete_source_files: deleteSourceFiles }),
    }),

  uploadVideos: (formData) =>
    request("/imports/upload", {
      method: "POST",
      body: formData,
    }),

  importSpreadsheet: (formData) =>
    request("/imports/spreadsheet", {
      method: "POST",
      body: formData,
    }),

  importFolder: (payload) =>
    request("/imports/folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  submitReview: (videoId, payload) =>
    request(`/reviews/videos/${videoId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listBatches: () => request("/batches"),

  createBatch: (payload) =>
    request("/batches", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  controlBatch: (batchId, action, body = null) =>
    request(`/batches/${batchId}/${action}`, {
      method: "POST",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    }),

  getLogs: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
    });
    return request(`/batches/logs?${qs.toString()}`);
  },

  getSettings: () => request("/settings/providers"),

  updateSettings: (payload) =>
    request("/settings/providers", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getSampleEvaluationDataset: () => request("/evaluation/sample-dataset"),

  runEvaluation: (payload) =>
    request("/evaluation/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getExportUrl: (type, mode = "completed", videoIds = []) => {
    const ids = videoIds.length ? `&video_ids=${videoIds.join(",")}` : "";
    return `${API_BASE}/exports/${type}?mode=${mode}${ids}`;
  },

  getSingleExcelUrl: (videoId) => `${API_BASE}/exports/videos/${videoId}/excel`,
  getYoutubeTimestamps: (videoId) =>
    fetch(`${API_BASE}/exports/videos/${videoId}/youtube`).then((r) => r.text()),

  // Continuous Feedback Learning & Optional LoRA Dataset Prep
  getFeedbackSummary: () => request("/feedback/summary"),

  listCorrections: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "" && v !== false) {
        qs.set(k, String(v));
      }
    });
    return request(`/feedback/corrections?${qs.toString()}`);
  },

  updateCorrection: (correctionId, payload) =>
    request(`/feedback/corrections/${correctionId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  validateCorrection: (correctionId) =>
    request(`/feedback/corrections/${correctionId}/validate`, { method: "POST" }),

  rejectCorrection: (correctionId, reason = "") =>
    request(`/feedback/corrections/${correctionId}/reject${reason ? `?reason=${encodeURIComponent(reason)}` : ""}`, {
      method: "POST",
    }),

  scanContradictions: () =>
    request("/feedback/corrections/detect-contradictions", { method: "POST" }),

  updateFeedbackConfig: (payload) =>
    request("/feedback/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  previewFeedbackRetrieval: (payload) =>
    request("/feedback/preview-retrieval", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  runFeedbackEvaluation: (payload) =>
    request("/feedback/evaluation/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  autoSplitHoldout: (holdoutRatio = 0.2) =>
    request(`/feedback/evaluation/auto-split?holdout_ratio=${holdoutRatio}`, { method: "POST" }),

  getHardwareCompatibility: () => request("/feedback/lora/hardware-check"),

  prepareLoraPreview: (includePending = false) =>
    request(`/feedback/lora/prepare-preview?include_pending=${includePending}`, { method: "POST" }),

  exportLoraDataset: (payload) =>
    request("/feedback/lora/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listLoraDatasets: () => request("/feedback/lora/datasets"),

  getLoraDownloadUrl: (datasetUid, split) =>
    `${API_BASE}/feedback/lora/datasets/${datasetUid}/download/${split}`,

  triggerLoraTraining: () =>
    request("/feedback/lora/train", { method: "POST" }),
};
