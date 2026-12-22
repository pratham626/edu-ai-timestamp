import React, { useEffect, useState } from "react";
import { Save, ShieldCheck, AlertTriangle, Cpu, Folder, RefreshCw } from "lucide-react";
import { api } from "../api/client";

export function SettingsPage() {
  const [cfg, setCfg] = useState(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const loadSettings = () => {
    setErr("");
    api.getSettings().then(setCfg).catch((e) => setErr(e.message));
  };

  useEffect(() => {
    loadSettings();
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    setMsg("");
    setErr("");
    try {
      const updated = await api.updateSettings({
        local_provider_priority: cfg.local_provider_priority,
        lm_studio_base_url: cfg.lm_studio_base_url,
        llama_cpp_base_url: cfg.llama_cpp_base_url,
        llama_cpp_model: cfg.llama_cpp_model,
        llama_cpp_model_path: cfg.llama_cpp_model_path,
        transcription_provider: cfg.transcription_provider,
        transcription_model: cfg.transcription_model,
        llm_provider: cfg.llm_provider,
        llm_model: cfg.llm_model,
        default_language: cfg.default_language,
        processing_params: cfg.processing_params,
      });
      setCfg(updated);
      setMsg("Local AI settings saved.");
    } catch (e2) {
      setErr(e2.message);
    }
  };

  if (!cfg) {
    return <div className="p-6 text-slate-500">{err || "Loading local AI settings..."}</div>;
  }

  const rt = cfg.local_runtime || {};
  const lm = rt.lm_studio || {};
  const lcpp = rt.llama_cpp || {};

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold text-navy-900">Local AI Settings</h2>
          <p className="text-sm text-slate-500">
            100% offline-capable local pipeline. No cloud providers, no API keys, and zero external LLM calls.
          </p>
        </div>
        <button
          type="button"
          onClick={loadSettings}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-navy-900 hover:bg-slate-50 shrink-0"
        >
          <RefreshCw className="w-4 h-4" /> Refresh Local Status
        </button>
      </div>

      {err && <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm">{err}</div>}
      {msg && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-700 text-sm">{msg}</div>}

      {/* Local Runtime Status */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
        <h3 className="text-sm font-semibold text-navy-900 flex items-center gap-2">
          <Cpu className="w-4 h-4 text-blue-600" /> Local Processing Stack Status
        </h3>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div className={`p-3 rounded-lg border text-xs flex items-center gap-2 ${rt.ffmpeg_available ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-red-50 border-red-200 text-red-800"}`}>
            {rt.ffmpeg_available ? <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" /> : <AlertTriangle className="w-4 h-4 text-red-600 shrink-0" />}
            <div>
              <div className="font-bold">FFmpeg + OpenCV + PySceneDetect</div>
              <div>{rt.ffmpeg_available ? "Ready (Local Media)" : "FFmpeg Missing"}</div>
            </div>
          </div>

          <div className={`p-3 rounded-lg border text-xs flex items-center gap-2 ${rt.faster_whisper_available ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-red-50 border-red-200 text-red-800"}`}>
            {rt.faster_whisper_available ? <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" /> : <AlertTriangle className="w-4 h-4 text-red-600 shrink-0" />}
            <div>
              <div className="font-bold">Faster-Whisper + Silero VAD</div>
              <div>
                {rt.faster_whisper_available
                  ? `Ready (${(rt.compute_device || "cpu").toUpperCase()} / ${rt.compute_type})`
                  : "Not Installed"}
              </div>
            </div>
          </div>

          <div className={`p-3 rounded-lg border text-xs flex items-center gap-2 ${lm.available ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-amber-50 border-amber-200 text-amber-800"}`}>
            {lm.available ? <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" /> : <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />}
            <div>
              <div className="font-bold">1. LM Studio (Primary)</div>
              <div>
                {lm.available
                  ? `Running (${(lm.models || []).length} model(s))`
                  : "Not Running (127.0.0.1:1234)"}
              </div>
            </div>
          </div>

          <div className={`p-3 rounded-lg border text-xs flex items-center gap-2 ${lcpp.available ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-amber-50 border-amber-200 text-amber-800"}`}>
            {lcpp.available ? <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" /> : <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />}
            <div>
              <div className="font-bold">2. llama.cpp (Secondary)</div>
              <div>
                {lcpp.available
                  ? "Ready (Local GGUF)"
                  : "Not Running — Rule-Based Ready"}
              </div>
            </div>
          </div>
        </div>

        <div className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg p-3">
          <strong>3. Rule-Based Engine (Built-in Fallback):</strong> Always ready locally. If neither LM Studio nor llama.cpp is running, processing continues offline with the rule-based engine and marks uncertain boundaries for review.
        </div>

        {rt.storage_paths && (
          <div className="pt-2 border-t border-slate-100">
            <p className="text-xs font-semibold text-slate-600 mb-2 flex items-center gap-1.5">
              <Folder className="w-3.5 h-3.5" /> Local Storage Directories
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-[11px] font-mono text-slate-600">
              {Object.entries(rt.storage_paths).map(([k, p]) => (
                <div key={k} className="bg-slate-50 border border-slate-200 rounded px-2.5 py-1 truncate" title={p}>
                  <span className="font-bold text-navy-900">{k}:</span> {p}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      <form onSubmit={handleSave} className="bg-white border border-slate-200 rounded-xl p-6 shadow-sm space-y-5">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
          <label className="block sm:col-span-2">
            <span className="text-xs font-semibold text-slate-600">Local AI Inference Priority Order</span>
            <select
              value={(cfg.local_provider_priority || []).join(",")}
              onChange={(e) => setCfg({ ...cfg, local_provider_priority: e.target.value.split(",") })}
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 bg-white"
            >
              <option value="lm_studio,llama_cpp,rule_based">LM Studio (Qwen3 4B) → llama.cpp → Rule-Based Engine (Recommended)</option>
              <option value="llama_cpp,lm_studio,rule_based">llama.cpp → LM Studio (Qwen3 4B) → Rule-Based Engine</option>
              <option value="rule_based">Built-In Rule-Based Engine Only (Fastest Offline)</option>
            </select>
          </label>

          <label className="block">
            <span className="text-xs font-semibold text-slate-600">LM Studio Local URL (localhost only)</span>
            <input
              value={cfg.lm_studio_base_url}
              onChange={(e) => setCfg({ ...cfg, lm_studio_base_url: e.target.value })}
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 font-mono text-xs"
            />
          </label>
          <label className="block">
            <span className="text-xs font-semibold text-slate-600">LM Studio Model (Qwen3 4B GGUF)</span>
            <input
              value={cfg.llm_model}
              onChange={(e) => setCfg({ ...cfg, llm_model: e.target.value })}
              placeholder="qwen3-4b"
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2"
            />
          </label>

          <label className="block">
            <span className="text-xs font-semibold text-slate-600">llama.cpp Server URL (localhost only)</span>
            <input
              value={cfg.llama_cpp_base_url}
              onChange={(e) => setCfg({ ...cfg, llama_cpp_base_url: e.target.value })}
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 font-mono text-xs"
            />
          </label>
          <label className="block">
            <span className="text-xs font-semibold text-slate-600">llama.cpp Model Name</span>
            <input
              value={cfg.llama_cpp_model}
              onChange={(e) => setCfg({ ...cfg, llama_cpp_model: e.target.value })}
              placeholder="qwen3-4b-instruct-q4_k_m.gguf"
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2"
            />
          </label>

          <label className="block sm:col-span-2">
            <span className="text-xs font-semibold text-slate-600">Optional Direct GGUF File Path (if using llama-cpp-python)</span>
            <input
              value={cfg.llama_cpp_model_path || ""}
              onChange={(e) => setCfg({ ...cfg, llama_cpp_model_path: e.target.value })}
              placeholder="e.g. C:\Models\qwen3-4b-instruct-q4_k_m.gguf"
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 font-mono text-xs"
            />
          </label>

          <label className="block">
            <span className="text-xs font-semibold text-slate-600">Local Speech Transcription Engine</span>
            <select
              value={cfg.transcription_provider}
              onChange={(e) => setCfg({ ...cfg, transcription_provider: e.target.value })}
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 bg-white"
            >
              <option value="faster-whisper">Faster-Whisper (CPU / NVIDIA CUDA)</option>
              <option value="whisperx">WhisperX (Optional Local Alignment)</option>
            </select>
          </label>
          <label className="block">
            <span className="text-xs font-semibold text-slate-600">Whisper Model Size</span>
            <select
              value={cfg.transcription_model}
              onChange={(e) => setCfg({ ...cfg, transcription_model: e.target.value })}
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 bg-white"
            >
              <option value="tiny">tiny (Fastest)</option>
              <option value="base">base (Balanced)</option>
              <option value="small">small (Better Hindi/Hinglish)</option>
              <option value="medium">medium (High accuracy)</option>
              <option value="large-v3">large-v3 (GPU recommended)</option>
            </select>
          </label>
        </div>

        <div className="border-t border-slate-200 pt-4">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">
            Silero VAD, PySceneDetect & Batch Parameters
          </h4>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            {[
              { key: "vad_silence_threshold_db", label: "Silence Threshold (dB)" },
              { key: "min_silence_duration_sec", label: "Min Silence (sec)" },
              { key: "scene_threshold", label: "PySceneDetect Threshold" },
              { key: "max_vision_frames_per_video", label: "Max Keyframes" },
              { key: "confidence_review_threshold", label: "Review Threshold" },
              { key: "batch_size", label: "Default Batch Size" },
              { key: "worker_concurrency", label: "Worker Concurrency" },
            ].map((p) => (
              <label key={p.key} className="block">
                <span className="text-slate-600 font-medium">{p.label}</span>
                <input
                  type="number"
                  step="any"
                  value={cfg.processing_params?.[p.key] ?? ""}
                  onChange={(e) =>
                    setCfg({
                      ...cfg,
                      processing_params: {
                        ...cfg.processing_params,
                        [p.key]: Number(e.target.value),
                      },
                    })
                  }
                  className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5"
                />
              </label>
            ))}
            <label className="block">
              <span className="text-slate-600 font-medium">Compute Device</span>
              <select
                value={cfg.processing_params?.whisper_device || "auto"}
                onChange={(e) =>
                  setCfg({
                    ...cfg,
                    processing_params: { ...cfg.processing_params, whisper_device: e.target.value },
                  })
                }
                className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
              >
                <option value="auto">Auto (CUDA/CPU)</option>
                <option value="cpu">CPU (int8)</option>
                <option value="cuda">NVIDIA CUDA</option>
              </select>
            </label>
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700"
          >
            <Save className="w-4 h-4" /> Save Local AI Settings
          </button>
        </div>
      </form>
    </div>
  );
}
