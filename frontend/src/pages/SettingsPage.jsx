import React, { useEffect, useState } from "react";
import { Save, ShieldCheck, AlertTriangle, Cpu, Folder } from "lucide-react";
import { api } from "../api/client";

export function SettingsPage() {
  const [cfg, setCfg] = useState(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => {
    api.getSettings().then(setCfg).catch((e) => setErr(e.message));
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    setMsg("");
    setErr("");
    try {
      const updated = await api.updateSettings({
        transcription_provider: cfg.transcription_provider,
        transcription_model: cfg.transcription_model,
        llm_provider: cfg.llm_provider,
        llm_model: cfg.llm_model,
        vision_provider: cfg.vision_provider,
        vision_model: cfg.vision_model,
        default_language: cfg.default_language,
        processing_params: cfg.processing_params,
      });
      setCfg(updated);
      setMsg("Local AI pipeline configuration saved.");
    } catch (e2) {
      setErr(e2.message);
    }
  };

  if (!cfg) {
    return <div className="p-6 text-slate-500">{err || "Loading local AI configuration..."}</div>;
  }

  const rt = cfg.local_runtime || {};

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h2 className="text-2xl font-bold text-navy-900">100% Local AI & Storage Configuration</h2>
        <p className="text-sm text-slate-500">
          Zero paid APIs or cloud dependencies. All media processing and AI inference run locally on your Windows computer.
        </p>
      </div>

      {err && <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm">{err}</div>}
      {msg && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-700 text-sm">{msg}</div>}

      {/* Local Runtime Status */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
        <h3 className="text-sm font-semibold text-navy-900 flex items-center gap-2">
          <Cpu className="w-4 h-4 text-blue-600" /> Local Machine Runtime Status
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className={`p-3 rounded-lg border text-xs flex items-center gap-2 ${rt.ffmpeg_available ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-red-50 border-red-200 text-red-800"}`}>
            {rt.ffmpeg_available ? <ShieldCheck className="w-4 h-4 text-emerald-600" /> : <AlertTriangle className="w-4 h-4 text-red-600" />}
            <div>
              <div className="font-bold">FFmpeg Media Engine</div>
              <div>{rt.ffmpeg_available ? "Ready (Local Binary)" : "Not Found"}</div>
            </div>
          </div>

          <div className={`p-3 rounded-lg border text-xs flex items-center gap-2 ${rt.faster_whisper_available ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-red-50 border-red-200 text-red-800"}`}>
            {rt.faster_whisper_available ? <ShieldCheck className="w-4 h-4 text-emerald-600" /> : <AlertTriangle className="w-4 h-4 text-red-600" />}
            <div>
              <div className="font-bold">faster-whisper Speech AI</div>
              <div>
                {rt.faster_whisper_available
                  ? `Ready (${(rt.compute_device || "cpu").toUpperCase()} / ${rt.compute_type})`
                  : "Not Installed"}
              </div>
            </div>
          </div>

          <div className={`p-3 rounded-lg border text-xs flex items-center gap-2 ${rt.ollama_available ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-amber-50 border-amber-200 text-amber-800"}`}>
            {rt.ollama_available ? <ShieldCheck className="w-4 h-4 text-emerald-600" /> : <AlertTriangle className="w-4 h-4 text-amber-600" />}
            <div>
              <div className="font-bold">Optional Ollama Local LLM</div>
              <div>
                {rt.ollama_available
                  ? `Running (${(rt.ollama_models || []).length} model(s))`
                  : "Not Running — Rule-Based Fallback Active"}
              </div>
            </div>
          </div>
        </div>

        {rt.storage_paths && (
          <div className="pt-2 border-t border-slate-100">
            <p className="text-xs font-semibold text-slate-600 mb-2 flex items-center gap-1.5">
              <Folder className="w-3.5 h-3.5" /> Local Storage Folders (Configurable in .env)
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
          <label className="block">
            <span className="text-xs font-semibold text-slate-600">Local Transcription Provider</span>
            <select
              value={cfg.transcription_provider}
              onChange={(e) => setCfg({ ...cfg, transcription_provider: e.target.value })}
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 bg-white"
            >
              <option value="faster-whisper">faster-whisper (Local CPU / NVIDIA GPU)</option>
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
              <option value="small">small (Better Hindi/Hinglish accuracy)</option>
              <option value="medium">medium (High accuracy)</option>
              <option value="large-v3">large-v3 (Best accuracy, GPU recommended)</option>
            </select>
          </label>

          <label className="block">
            <span className="text-xs font-semibold text-slate-600">Local Classification & Topic Engine</span>
            <select
              value={cfg.llm_provider}
              onChange={(e) => setCfg({ ...cfg, llm_provider: e.target.value })}
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 bg-white"
            >
              <option value="ollama">Ollama Local LLM (Auto-fallback to Rule-Based)</option>
              <option value="rule_based">Pure Rule-Based Engine (Zero LLM)</option>
            </select>
          </label>
          <label className="block">
            <span className="text-xs font-semibold text-slate-600">Ollama Model Name</span>
            <input
              value={cfg.llm_model}
              onChange={(e) => setCfg({ ...cfg, llm_model: e.target.value })}
              placeholder="e.g. qwen2.5:7b or llama3.1:8b"
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2"
            />
          </label>

          <label className="block">
            <span className="text-xs font-semibold text-slate-600">Local Visual Analysis Provider</span>
            <select
              value={cfg.vision_provider}
              onChange={(e) => setCfg({ ...cfg, vision_provider: e.target.value })}
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 bg-white"
            >
              <option value="opencv_local">OpenCV + PySceneDetect (Fast Local Heuristics)</option>
              <option value="ollama">Ollama Local Vision (llava / llama3.2-vision + Fallback)</option>
            </select>
          </label>
          <label className="block">
            <span className="text-xs font-semibold text-slate-600">Compute Device Preference</span>
            <select
              value={cfg.processing_params?.whisper_device || "auto"}
              onChange={(e) =>
                setCfg({
                  ...cfg,
                  processing_params: { ...cfg.processing_params, whisper_device: e.target.value },
                })
              }
              className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 bg-white"
            >
              <option value="auto">Auto-detect (NVIDIA CUDA if available, else CPU)</option>
              <option value="cpu">CPU (int8)</option>
              <option value="cuda">NVIDIA CUDA GPU (float16)</option>
            </select>
          </label>
        </div>

        <div className="border-t border-slate-200 pt-4">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">
            Pipeline & Batch Parameters
          </h4>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            {[
              { key: "vad_silence_threshold_db", label: "VAD Silence (dB)" },
              { key: "min_silence_duration_sec", label: "Min Silence (sec)" },
              { key: "scene_threshold", label: "PySceneDetect Threshold" },
              { key: "max_vision_frames_per_video", label: "Max Vision Keyframes" },
              { key: "confidence_review_threshold", label: "Review Confidence Threshold" },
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
              <span className="text-slate-600 font-medium">Ollama URL (Localhost)</span>
              <input
                value={cfg.processing_params?.ollama_base_url || "http://127.0.0.1:11434"}
                onChange={(e) =>
                  setCfg({
                    ...cfg,
                    processing_params: { ...cfg.processing_params, ollama_base_url: e.target.value },
                  })
                }
                className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5 font-mono"
              />
            </label>
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700"
          >
            <Save className="w-4 h-4" /> Save Local Configuration
          </button>
        </div>
      </form>
    </div>
  );
}
