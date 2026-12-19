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

  deleteVideo: (videoId) => request(`/videos/${videoId}`, { method: "DELETE" }),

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
};
