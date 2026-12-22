import React, { useCallback, useEffect, useState } from "react";
import {
  Brain,
  CheckCircle2,
  Database,
  Download,
  FileJson,
  HardDrive,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Target,
  XCircle,
  AlertTriangle,
  Edit3,
  Cpu,
} from "lucide-react";
import { api } from "../api/client";
import { StatCard } from "../components/StatCard";

export function FeedbackLearningPage() {
  const [summary, setSummary] = useState(null);
  const [corrections, setCorrections] = useState(null);
  const [evalResult, setEvalResult] = useState(null);
  const [loraPreview, setLoraPreview] = useState(null);
  const [loraDatasets, setLoraDatasets] = useState([]);
  const [activeTab, setActiveTab] = useState("corrections");

  const [filters, setFilters] = useState({
    page: 1,
    page_size: 15,
    validation_status: "",
    correction_type: "",
    dataset_split: "",
    contradictory_only: false,
    search: "",
  });

  const [editingId, setEditingId] = useState(null);
  const [editForm, setEditForm] = useState({
    corrected_value_text: "",
    correction_reason: "",
    validation_status: "validated",
    dataset_split: "train",
  });

  const [datasetName, setDatasetName] = useState("EduStamp Validated Feedback Dataset");
  const [approvedExport, setApprovedExport] = useState(false);
  const [loraNotice, setLoraNotice] = useState("");
  const [banner, setBanner] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadAll = useCallback(async () => {
    setError("");
    try {
      const [sumRes, corrRes, dsRes] = await Promise.all([
        api.getFeedbackSummary(),
        api.listCorrections(filters),
        api.listLoraDatasets(),
      ]);
      setSummary(sumRes);
      setCorrections(corrRes);
      setLoraDatasets(dsRes);
      setEvalResult(sumRes.evaluation_snapshot || null);
    } catch (err) {
      setError(err.message);
    }
  }, [filters]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleToggleLearning = async (patch) => {
    setError("");
    try {
      await api.updateFeedbackConfig(patch);
      setBanner("Feedback learning configuration saved.");
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleValidate = async (cid) => {
    setError("");
    try {
      await api.validateCorrection(cid);
      setBanner(`Validated correction ${cid}. Now eligible and prioritized for future analysis.`);
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleReject = async (cid) => {
    setError("");
    try {
      await api.rejectCorrection(cid, "Marked rejected via Feedback & Learning Centre");
      setBanner(`Rejected correction ${cid}. Historical record preserved.`);
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const openEditModal = (row) => {
    setEditingId(row.correction_id);
    setEditForm({
      corrected_value_text:
        typeof row.corrected_value === "string"
          ? row.corrected_value
          : JSON.stringify(row.corrected_value),
      correction_reason: row.correction_reason || "",
      validation_status: row.validation_status,
      dataset_split: row.dataset_split,
    });
  };

  const saveCorrectionEdit = async () => {
    if (!editingId) return;
    setError("");
    try {
      let parsedVal = editForm.corrected_value_text;
      try {
        parsedVal = JSON.parse(editForm.corrected_value_text);
      } catch {
        // Keep string if plain text
      }
      await api.updateCorrection(editingId, {
        corrected_value: parsedVal,
        correction_reason: editForm.correction_reason,
        validation_status: editForm.validation_status,
        dataset_split: editForm.dataset_split,
      });
      setBanner(`Updated correction ${editingId} while preserving original AI prediction and edit history.`);
      setEditingId(null);
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleScanContradictions = async () => {
    setError("");
    try {
      const res = await api.scanContradictions();
      setBanner(`Contradiction scan finished: ${res.contradictions_count} conflict(s) detected.`);
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleRunEvaluation = async (runLive = true) => {
    setBusy(true);
    setError("");
    try {
      const res = await api.runFeedbackEvaluation({
        tolerance_seconds: 5.0,
        min_samples: summary?.learning_config?.feedback_holdout_min_samples || 5,
        run_live_ab_comparison: runLive,
      });
      setEvalResult(res);
      setBanner(res.display_message);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleAutoSplit = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await api.autoSplitHoldout(0.2);
      setBanner(`Updated dataset split: ${res.train_videos} training video(s), ${res.holdout_videos} isolated holdout video(s).`);
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePrepareLora = async () => {
    setBusy(true);
    setError("");
    setLoraNotice("");
    try {
      const prep = await api.prepareLoraPreview(false);
      setLoraPreview(prep);
      setApprovedExport(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleExportLora = async () => {
    if (!approvedExport) {
      setError("Please review the preview and check the manual approval box before exporting.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const res = await api.exportLoraDataset({
        name: datasetName,
        approved_by_user: true,
        include_pending: false,
        notes: "Manually reviewed & approved from Feedback & Learning Centre",
      });
      setBanner(`Exported JSONL dataset ${res.dataset_uid} (${res.train_sample_count} train / ${res.validation_sample_count} validation). Qwen3 weights remain unchanged.`);
      await loadAll();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleAttemptTraining = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await api.triggerLoraTraining();
      setLoraNotice(res.message || res.reason);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const counts = summary?.counts || {};
  const statuses = summary?.statuses || {};
  const modelInfo = summary?.model_info || {};
  const config = summary?.learning_config || {};
  const hw = summary?.hardware_summary || {};

  const renderAccuracyValue = (val) => {
    if (!evalResult?.sufficient_data) return "Not enough data";
    if (val === null || val === undefined) return "Not enough data";
    return `${val}%`;
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-navy-900">Feedback & Learning Centre</h2>
          <p className="text-sm text-slate-500">
            100% Local Continuous Improvement • SQLite Feedback Retrieval for Qwen3 ({modelInfo.model_name || "qwen3-4b"}) • Zero Cloud Calls
          </p>
        </div>
        <button
          onClick={loadAll}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-navy-900 hover:bg-slate-50"
        >
          <RefreshCw className="w-4 h-4" /> Refresh
        </button>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-sm flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError("")} className="font-bold">×</button>
        </div>
      )}
      {banner && (
        <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm flex items-center justify-between">
          <span>{banner}</span>
          <button onClick={() => setBanner("")} className="font-bold">×</button>
        </div>
      )}

      {/* Explicit Distinction Callout */}
      <div className="bg-amber-50/70 border border-amber-200 rounded-xl p-4 grid grid-cols-1 md:grid-cols-2 gap-4 text-xs text-amber-950">
        <div>
          <p className="font-bold text-navy-900">A. Feedback Learning (Contextual Retrieval — Active)</p>
          <p className="mt-1 text-slate-700">
            Saves manual corrections in local SQLite (`user_corrections`) and passes top matching validated examples into Qwen3 prompts at runtime. Model weights are NEVER modified when saving feedback.
          </p>
        </div>
        <div>
          <p className="font-bold text-navy-900">B. Model Fine-Tuning (Weight Update — Optional & Disabled)</p>
          <p className="mt-1 text-slate-700">
            Modifies actual neural network weights only via an explicit, separate offline LoRA training run. Never triggered automatically by saving corrections.
          </p>
        </div>
      </div>

      {/* 4 Explicit Lifecycle Status Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {[
          { code: "A", title: "Feedback Saved", s: statuses.A_feedback_saved, doneColor: "border-emerald-200 bg-emerald-50/50" },
          { code: "B", title: "Feedback Used in Analysis", s: statuses.B_feedback_used_in_future_analysis, doneColor: "border-blue-200 bg-blue-50/50" },
          { code: "C", title: "Fine-Tuning Dataset Prepared", s: statuses.C_fine_tuning_dataset_prepared, doneColor: "border-sky-200 bg-sky-50/50" },
          { code: "D", title: "Actual Model Fine-Tuning Completed", s: statuses.D_actual_model_fine_tuning_completed, doneColor: "border-emerald-300 bg-emerald-50" },
        ].map((card) => (
          <div
            key={card.code}
            className={`rounded-xl border p-4 shadow-sm ${card.s?.completed ? card.doneColor : "bg-white border-slate-200"}`}
          >
            <div className="flex items-center justify-between mb-1.5">
              <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                Status {card.code}
              </span>
              {card.s?.completed ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                  {card.code === "D" ? "Not Trained" : "Pending"}
                </span>
              )}
            </div>
            <p className="text-sm font-bold text-navy-900">{card.title}</p>
            <p className="text-xs font-medium text-blue-700 mt-1">{card.s?.label || "—"}</p>
            <p className="text-[11px] text-slate-500 mt-1">{card.s?.description}</p>
          </div>
        ))}
      </div>

      {/* Main KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <StatCard title="Total Corrections Saved" value={counts.total_corrections || 0} icon={Database} tone="navy" />
        <StatCard title="Validated Corrections" value={counts.validated_corrections || 0} subtitle={`${counts.pending_validation || 0} awaiting validation`} icon={CheckCircle2} tone="green" />
        <StatCard title="Reused in Analyses" value={counts.reused_in_future_analyses || 0} subtitle={`${counts.unique_corrections_reused || 0} unique example(s)`} icon={Brain} tone="blue" />
        <StatCard
          title="Evaluated Accuracy"
          value={evalResult?.sufficient_data ? `${evalResult?.after_feedback_metrics?.timestamp_boundary_accuracy ?? evalResult?.original_ai_metrics?.timestamp_boundary_accuracy ?? "—"}%` : "Not enough data"}
          subtitle={evalResult?.sufficient_data ? `Orig: ${evalResult?.original_ai_metrics?.timestamp_boundary_accuracy ?? "—"}%` : `${evalResult?.holdout_sample_count || 0} holdout samples`}
          icon={Target}
          tone={evalResult?.sufficient_data ? "green" : "amber"}
        />
        <StatCard
          title="Local Feedback DB"
          value={`${summary?.database_size_kb ?? 0} KB`}
          subtitle={`${modelInfo.model_name || "qwen3-4b"} (${modelInfo.model_version || "v1"})`}
          icon={HardDrive}
          tone="navy"
        />
      </div>

      {/* Category Breakdown & Retrieval Settings */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
          <h3 className="text-base font-semibold text-navy-900">Correction Breakdown & Top Fields</h3>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
              <p className="text-slate-500">Introduction</p>
              <p className="text-lg font-bold text-navy-900">{counts.introduction_corrections || 0}</p>
            </div>
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
              <p className="text-slate-500">Outro / Closing</p>
              <p className="text-lg font-bold text-navy-900">{counts.outro_corrections || 0}</p>
            </div>
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
              <p className="text-slate-500">Topic Alignment</p>
              <p className="text-lg font-bold text-navy-900">{counts.topic_alignment_corrections || 0}</p>
            </div>
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
              <p className="text-slate-500">Category / Metadata</p>
              <p className="text-lg font-bold text-navy-900">{counts.category_corrections || 0}</p>
            </div>
          </div>

          <div>
            <p className="text-xs font-semibold text-slate-600 mb-2">Most Frequently Corrected Fields</p>
            {(summary?.most_frequently_corrected_fields || []).length === 0 ? (
              <p className="text-xs text-slate-400">No corrections recorded yet. Edit any video report to begin saving feedback.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {summary.most_frequently_corrected_fields.map((item) => (
                  <span key={item.field_name} className="px-2.5 py-1 rounded-full bg-blue-50 border border-blue-200 text-xs font-medium text-blue-800">
                    {item.field_name}: <strong>{item.count}</strong>
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="lg:col-span-5 bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-semibold text-navy-900 flex items-center gap-2">
              <Sliders className="w-4 h-4 text-blue-600" /> Contextual Learning Settings
            </h3>
            <label className="inline-flex items-center gap-2 text-xs font-semibold cursor-pointer">
              <input
                type="checkbox"
                checked={Boolean(config.feedback_learning_enabled)}
                onChange={(e) => handleToggleLearning({ feedback_learning_enabled: e.target.checked })}
              />
              {config.feedback_learning_enabled ? "Enabled" : "Disabled"}
            </label>
          </div>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <label className="block">
              <span className="text-slate-600 font-medium">Max Examples / Prompt</span>
              <input
                type="number"
                min={1}
                max={20}
                value={config.feedback_max_examples ?? 5}
                onChange={(e) => handleToggleLearning({ feedback_max_examples: Number(e.target.value) })}
                className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5"
              />
            </label>
            <label className="block">
              <span className="text-slate-600 font-medium">Model Version Label</span>
              <input
                value={config.model_version ?? "qwen3-4b-local-v1"}
                onChange={(e) => handleToggleLearning({ model_version: e.target.value })}
                className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5 font-mono"
              />
            </label>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-700 pt-1">
            <input
              type="checkbox"
              checked={Boolean(config.feedback_require_validated)}
              onChange={(e) => handleToggleLearning({ feedback_require_validated: e.target.checked })}
            />
            Require explicitly validated corrections only (exclude pending_validation from prompts)
          </label>
          <p className="text-[11px] text-slate-500">
            Active Model Weights: <strong>{modelInfo.model_weights_modified ? "Fine-Tuned" : "Original Base Weights (Unchanged)"}</strong>
          </p>
        </div>
      </div>

      {/* Sub-navigation Tabs */}
      <div className="flex border-b border-slate-200 gap-2">
        {[
          { id: "corrections", label: "Corrections & Validation Queue" },
          { id: "evaluation", label: "Holdout Accuracy Evaluation" },
          { id: "lora", label: "Optional LoRA Dataset Prep" },
        ].map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors ${
              activeTab === tab.id
                ? "border-blue-600 text-blue-700"
                : "border-transparent text-slate-500 hover:text-navy-900"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* TAB 1: Corrections Queue */}
      {activeTab === "corrections" && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm flex flex-wrap items-center gap-3">
            <input
              placeholder="Search transcript, topic, video, ID..."
              value={filters.search}
              onChange={(e) => setFilters((f) => ({ ...f, page: 1, search: e.target.value }))}
              className="flex-1 min-w-[200px] text-sm border border-slate-300 rounded-lg px-3 py-2"
            />
            <select
              value={filters.validation_status}
              onChange={(e) => setFilters((f) => ({ ...f, page: 1, validation_status: e.target.value }))}
              className="text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white"
            >
              <option value="">All Statuses</option>
              <option value="validated">Validated</option>
              <option value="pending_validation">Pending Validation</option>
              <option value="rejected">Rejected</option>
            </select>
            <select
              value={filters.dataset_split}
              onChange={(e) => setFilters((f) => ({ ...f, page: 1, dataset_split: e.target.value }))}
              className="text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white"
            >
              <option value="">All Splits</option>
              <option value="train">Training Feedback</option>
              <option value="holdout_validation">Holdout Validation</option>
            </select>
            <label className="inline-flex items-center gap-1.5 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={filters.contradictory_only}
                onChange={(e) => setFilters((f) => ({ ...f, page: 1, contradictory_only: e.target.checked }))}
              />
              Conflicts Only ({counts.contradictory_corrections || 0})
            </label>
            <button
              onClick={handleScanContradictions}
              className="px-3 py-2 rounded-lg border border-slate-300 text-xs font-semibold text-navy-900 hover:bg-slate-50"
            >
              Scan Contradictions
            </button>
          </div>

          {editingId && (
            <div className="bg-blue-50 border border-blue-200 rounded-xl p-4 space-y-3">
              <p className="text-sm font-bold text-navy-900">
                Edit Correction {editingId} (Original AI Prediction Remains Preserved)
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                <label className="block">
                  <span className="font-semibold text-slate-700">Corrected Value (JSON or Text)</span>
                  <input
                    value={editForm.corrected_value_text}
                    onChange={(e) => setEditForm((f) => ({ ...f, corrected_value_text: e.target.value }))}
                    className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5 font-mono bg-white"
                  />
                </label>
                <label className="block">
                  <span className="font-semibold text-slate-700">Correction Reason</span>
                  <input
                    value={editForm.correction_reason}
                    onChange={(e) => setEditForm((f) => ({ ...f, correction_reason: e.target.value }))}
                    className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
                  />
                </label>
                <label className="block">
                  <span className="font-semibold text-slate-700">Validation Status</span>
                  <select
                    value={editForm.validation_status}
                    onChange={(e) => setEditForm((f) => ({ ...f, validation_status: e.target.value }))}
                    className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
                  >
                    <option value="validated">validated</option>
                    <option value="pending_validation">pending_validation</option>
                    <option value="rejected">rejected</option>
                  </select>
                </label>
                <label className="block">
                  <span className="font-semibold text-slate-700">Evaluation Split</span>
                  <select
                    value={editForm.dataset_split}
                    onChange={(e) => setEditForm((f) => ({ ...f, dataset_split: e.target.value }))}
                    className="w-full mt-1 border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white"
                  >
                    <option value="train">train (eligible for prompt retrieval)</option>
                    <option value="holdout_validation">holdout_validation (isolated benchmark)</option>
                  </select>
                </label>
              </div>
              <div className="flex gap-2">
                <button onClick={saveCorrectionEdit} className="px-4 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-semibold">
                  Save Changes
                </button>
                <button onClick={() => setEditingId(null)} className="px-4 py-1.5 rounded-lg border border-slate-300 bg-white text-xs">
                  Cancel
                </button>
              </div>
            </div>
          )}

          <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                  <th className="py-3 px-4">ID / Video</th>
                  <th className="py-3 px-4">Field / Type</th>
                  <th className="py-3 px-4">Original AI Prediction</th>
                  <th className="py-3 px-4">User Correction</th>
                  <th className="py-3 px-4">Status / Reuse</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(corrections?.items || []).length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-10 text-center text-slate-500">
                      No saved corrections match your filters. Open any video report and submit corrections to populate feedback learning.
                    </td>
                  </tr>
                ) : (
                  corrections.items.map((c) => (
                    <tr key={c.correction_id} className="hover:bg-slate-50/70 align-top">
                      <td className="py-3 px-4">
                        <div className="font-mono font-bold text-navy-900">{c.correction_id}</div>
                        <div className="text-slate-700 font-medium">{c.video_name}</div>
                        <div className="text-[11px] text-slate-400">
                          {[c.corrected_class || c.original_class, c.corrected_subject || c.original_subject, c.language, c.medium].filter(Boolean).join(" • ")}
                        </div>
                      </td>
                      <td className="py-3 px-4">
                        <span className="px-2 py-0.5 rounded bg-slate-100 text-navy-900 font-semibold">{c.field_name}</span>
                        <div className="text-[11px] text-slate-500 mt-1">{c.correction_type}</div>
                        <div className="text-[11px] text-slate-400 mt-0.5 line-clamp-2 max-w-xs">{c.transcript_excerpt}</div>
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px] text-slate-600 max-w-[200px] break-words">
                        {JSON.stringify(c.original_ai_prediction)}
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px] text-blue-700 font-semibold max-w-[200px] break-words">
                        {JSON.stringify(c.corrected_value)}
                        {c.correction_reason && (
                          <div className="font-sans font-normal text-slate-500 mt-1">Reason: {c.correction_reason}</div>
                        )}
                      </td>
                      <td className="py-3 px-4 space-y-1">
                        <div>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                              c.validation_status === "validated"
                                ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                                : c.validation_status === "rejected"
                                ? "bg-red-50 text-red-700 border-red-200"
                                : "bg-amber-50 text-amber-800 border-amber-200"
                            }`}
                          >
                            {c.validation_status}
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-500">
                          Split: <strong>{c.dataset_split}</strong> • Reused: <strong>{c.reuse_count}x</strong>
                        </div>
                        {c.is_contradictory && (
                          <div className="inline-flex items-center gap-1 text-[11px] text-red-600 font-semibold">
                            <ShieldAlert className="w-3.5 h-3.5" /> Conflict
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap space-x-1">
                        {c.validation_status !== "validated" && (
                          <button
                            onClick={() => handleValidate(c.correction_id)}
                            className="p-1.5 rounded bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
                            title="Validate Correction"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                        <button
                          onClick={() => openEditModal(c)}
                          className="p-1.5 rounded bg-blue-50 text-blue-700 hover:bg-blue-100"
                          title="Edit Correction"
                        >
                          <Edit3 className="w-3.5 h-3.5" />
                        </button>
                        {c.validation_status !== "rejected" && (
                          <button
                            onClick={() => handleReject(c.correction_id)}
                            className="p-1.5 rounded bg-red-50 text-red-700 hover:bg-red-100"
                            title="Reject Correction (Keeps History)"
                          >
                            <XCircle className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 2: Holdout Accuracy Evaluation */}
      {activeTab === "evaluation" && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-base font-semibold text-navy-900">Holdout Accuracy Comparison</h3>
              <p className="text-xs text-slate-500">
                Strictly separates training feedback from isolated holdout videos. Never evaluates a correction against its own training prompt.
              </p>
            </div>
            <div className="flex gap-2">
              <button
                disabled={busy}
                onClick={handleAutoSplit}
                className="px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-xs font-semibold text-navy-900 hover:bg-slate-50 disabled:opacity-50"
              >
                Auto-Split 80/20 Train/Holdout
              </button>
              <button
                disabled={busy}
                onClick={() => handleRunEvaluation(true)}
                className="px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold hover:bg-blue-700 disabled:opacity-50"
              >
                {busy ? "Evaluating..." : "Run Holdout A/B Evaluation"}
              </button>
            </div>
          </div>

          {evalResult && (
            <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <span className={`px-3 py-1 rounded-full text-xs font-bold ${evalResult.sufficient_data ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-800"}`}>
                  Status: {evalResult.status} ({evalResult.holdout_sample_count} holdout / {evalResult.train_feedback_count} train)
                </span>
                <span className="text-xs text-slate-600">
                  Leakage Check: <strong>{evalResult.leakage_free ? "Isolated (Zero Leakage)" : "Warnings Present"}</strong>
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                {[
                  { title: "Original AI Predictions (Baseline)", metrics: evalResult.original_ai_metrics },
                  { title: "Predictions With Feedback Learning", metrics: evalResult.after_feedback_metrics },
                ].map((col) => (
                  <div key={col.title} className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2">
                    <p className="font-bold text-sm text-navy-900">{col.title}</p>
                    {!col.metrics ? (
                      <p className="text-slate-500">Not enough data</p>
                    ) : (
                      <div className="grid grid-cols-2 gap-2">
                        <div>Class Accuracy: <strong>{renderAccuracyValue(col.metrics.class_classification_accuracy)}</strong></div>
                        <div>Subject Accuracy: <strong>{renderAccuracyValue(col.metrics.subject_classification_accuracy)}</strong></div>
                        <div>Topic Alignment Acc: <strong>{renderAccuracyValue(col.metrics.topic_classification_accuracy)}</strong></div>
                        <div>Language / Medium: <strong>{renderAccuracyValue(col.metrics.language_accuracy)}</strong> / <strong>{renderAccuracyValue(col.metrics.medium_accuracy)}</strong></div>
                        <div>Intro Detection Acc: <strong>{renderAccuracyValue(col.metrics.intro_detection_accuracy)}</strong></div>
                        <div>Outro Detection Acc: <strong>{renderAccuracyValue(col.metrics.outro_detection_accuracy)}</strong></div>
                        <div>Intro Error (s): <strong>{col.metrics.mean_intro_boundary_error_sec ?? "Not enough data"}</strong></div>
                        <div>Outro Error (s): <strong>{col.metrics.mean_outro_boundary_error_sec ?? "Not enough data"}</strong></div>
                        <div>Boundary Accuracy: <strong>{renderAccuracyValue(col.metrics.timestamp_boundary_accuracy)}</strong></div>
                        <div>Precision / Recall / F1: <strong>{col.metrics.precision ?? "—"} / {col.metrics.recall ?? "—"} / {col.metrics.f1_score ?? "—"}</strong></div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 3: Optional LoRA Preparation */}
      {activeTab === "lora" && (
        <div className="space-y-4">
          {/* Hardware Check Card */}
          <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-3">
            <h3 className="text-base font-semibold text-navy-900 flex items-center gap-2">
              <Cpu className="w-4 h-4 text-blue-600" /> Hardware Compatibility Check (LoRA Fine-Tuning Safety)
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                <span className="text-slate-500">CPU Cores</span>
                <p className="font-bold text-navy-900">{hw.cpu_logical_cores} logical threads</p>
              </div>
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                <span className="text-slate-500">Physical RAM</span>
                <p className="font-bold text-navy-900">{hw.total_ram_gb} GB ({hw.available_ram_gb} GB free)</p>
              </div>
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                <span className="text-slate-500">GPU Accelerator</span>
                <p className="font-bold text-navy-900">{hw.gpu_summary}</p>
              </div>
              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
                <span className="text-slate-500">Local LoRA Feasibility</span>
                <p className={`font-bold ${hw.can_train_locally ? "text-emerald-700" : "text-amber-700"}`}>
                  {hw.can_train_locally ? "Supported" : "Dataset Export Only (Recommended)"}
                </p>
              </div>
            </div>
            {(hw.blockers || []).length > 0 && (
              <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900 space-y-1">
                <p className="font-bold flex items-center gap-1.5">
                  <AlertTriangle className="w-4 h-4 text-amber-600" /> Why Local LoRA Training Is Paused Automatically:
                </p>
                <ul className="list-disc ml-5 space-y-0.5">
                  {hw.blockers.map((b, i) => <li key={i}>{b}</li>)}
                </ul>
                <p className="pt-1 font-medium text-navy-900">{hw.recommendation}</p>
              </div>
            )}
          </div>

          {/* Prepare & Approve Dataset */}
          <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-navy-900 flex items-center gap-2">
                  <FileJson className="w-4 h-4 text-blue-600" /> Clean & Preview Validated JSONL Dataset
                </h3>
                <p className="text-xs text-slate-500">
                  Deduplicates examples, excludes unresolved contradictions and incomplete records, and preserves holdout validation split.
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  disabled={busy}
                  onClick={handlePrepareLora}
                  className="px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold hover:bg-blue-700 disabled:opacity-50"
                >
                  Prepare Dataset Preview
                </button>
                <button
                  disabled={busy}
                  onClick={handleAttemptTraining}
                  className="px-4 py-2 rounded-lg border border-slate-300 bg-white text-xs font-semibold text-navy-900 hover:bg-slate-50 disabled:opacity-50"
                >
                  Verify LoRA Training Guardrail
                </button>
              </div>
            </div>

            {loraNotice && (
              <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900">
                {loraNotice}
              </div>
            )}

            {loraPreview && (
              <div className="space-y-4 border-t border-slate-200 pt-4">
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
                  <div className="p-2.5 rounded bg-emerald-50 border border-emerald-200">
                    Train Samples: <strong>{loraPreview.train_sample_count}</strong>
                  </div>
                  <div className="p-2.5 rounded bg-blue-50 border border-blue-200">
                    Validation Split: <strong>{loraPreview.validation_sample_count}</strong>
                  </div>
                  <div className="p-2.5 rounded bg-slate-50 border border-slate-200">
                    Duplicates Removed: <strong>{loraPreview.duplicates_removed}</strong>
                  </div>
                  <div className="p-2.5 rounded bg-red-50 border border-red-200">
                    Conflicts Excluded: <strong>{loraPreview.conflicts_excluded}</strong>
                  </div>
                  <div className="p-2.5 rounded bg-amber-50 border border-amber-200">
                    Incomplete Skipped: <strong>{loraPreview.incomplete_excluded}</strong>
                  </div>
                </div>

                {loraPreview.train_preview?.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-slate-600 mb-1.5">JSONL Sample Preview (First {loraPreview.train_preview.length})</p>
                    <pre className="text-[11px] font-mono bg-slate-50 border border-slate-200 rounded-lg p-3 max-h-52 overflow-y-auto">
                      {loraPreview.train_preview.map((item) => JSON.stringify(item)).join("\n")}
                    </pre>
                  </div>
                )}

                <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-3">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                    <label className="block">
                      <span className="font-semibold text-slate-700">Export Dataset Name</span>
                      <input
                        value={datasetName}
                        onChange={(e) => setDatasetName(e.target.value)}
                        className="w-full mt-1 border border-slate-300 rounded-lg px-3 py-1.5 bg-white"
                      />
                    </label>
                  </div>
                  <label className="flex items-center gap-2 text-xs text-navy-900 font-medium">
                    <input
                      type="checkbox"
                      checked={approvedExport}
                      onChange={(e) => setApprovedExport(e.target.checked)}
                    />
                    I manually approve exporting this deduplicated JSONL dataset (base Qwen3 model weights will remain unchanged).
                  </label>
                  <button
                    disabled={!approvedExport || !loraPreview.ready_for_approval || busy}
                    onClick={handleExportLora}
                    className="px-4 py-2 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-40"
                  >
                    Approve & Export Local JSONL Files
                  </button>
                </div>
              </div>
            )}

            {loraDatasets.length > 0 && (
              <div className="border-t border-slate-200 pt-4 space-y-2">
                <p className="text-xs font-semibold text-slate-600">Prepared & Exported Local Datasets</p>
                {loraDatasets.map((ds) => (
                  <div key={ds.dataset_uid} className="p-3 rounded-lg border border-slate-200 bg-slate-50 flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div>
                      <span className="font-mono font-bold text-navy-900">{ds.dataset_uid}</span> • <strong>{ds.name}</strong>
                      <div className="text-[11px] text-slate-500">
                        Train: {ds.train_sample_count} • Val: {ds.validation_sample_count} • Fine-Tuning Completed:{" "}
                        <strong>{ds.actual_fine_tuning_completed ? "Yes" : "No (Weights Unchanged)"}</strong>
                      </div>
                    </div>
                    <div className="flex gap-2">
                      <a
                        href={api.getLoraDownloadUrl(ds.dataset_uid, "train")}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-300 bg-white text-navy-900 hover:bg-slate-100"
                      >
                        <Download className="w-3.5 h-3.5" /> train.jsonl
                      </a>
                      <a
                        href={api.getLoraDownloadUrl(ds.dataset_uid, "validation")}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-300 bg-white text-navy-900 hover:bg-slate-100"
                      >
                        <Download className="w-3.5 h-3.5" /> validation.jsonl
                      </a>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
