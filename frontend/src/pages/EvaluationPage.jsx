import React, { useState } from "react";
import { Target, PlayCircle, AlertCircle } from "lucide-react";
import { api } from "../api/client";
import { StatCard } from "../components/StatCard";

export function EvaluationPage() {
  const [tolerance, setTolerance] = useState(5.0);
  const [gtJson, setGtJson] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadSample50 = async () => {
    setError("");
    try {
      const data = await api.getSampleEvaluationDataset();
      setGtJson(JSON.stringify(data, null, 2));
    } catch (err) {
      setError(err.message);
    }
  };

  const runEval = async () => {
    setError("");
    setBusy(true);
    try {
      const parsed = JSON.parse(gtJson);
      const res = await api.runEvaluation({
        ground_truth: parsed,
        tolerance_seconds: Number(tolerance),
        use_database_predictions: true,
      });
      setResult(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-navy-900">Accuracy Evaluation Benchmark</h2>
        <p className="text-sm text-slate-500">
          Validate intro, main content, outro, and topic-wise timestamp accuracy against 50+ manually verified videos before running full 19,000-video batches.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm flex items-center gap-2">
          <AlertCircle className="w-4 h-4" />
          <span>{error}</span>
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              onClick={loadSample50}
              className="px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-navy-900 hover:bg-slate-50"
            >
              Load 50-Video Ground Truth Dataset
            </button>
            <label className="text-xs text-slate-600 flex items-center gap-2">
              Tolerance (sec):
              <input
                type="number"
                step="0.5"
                value={tolerance}
                onChange={(e) => setTolerance(e.target.value)}
                className="w-20 border border-slate-300 rounded px-2 py-1 text-sm"
              />
            </label>
          </div>
          <button
            disabled={!gtJson.trim() || busy}
            onClick={runEval}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-50"
          >
            <PlayCircle className="w-4 h-4" />
            {busy ? "Evaluating..." : "Run Accuracy Evaluation"}
          </button>
        </div>

        <textarea
          rows={10}
          placeholder="Paste ground-truth JSON array (50+ manually verified videos across EN/HI/Hinglish and edge cases) or click 'Load 50-Video Ground Truth Dataset'..."
          value={gtJson}
          onChange={(e) => setGtJson(e.target.value)}
          className="w-full font-mono text-xs border border-slate-300 rounded-lg p-3 bg-slate-50"
        />
      </div>

      {result && (
        <div className="space-y-4">
          <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 text-xs">
            <strong>Important:</strong> {result.disclaimer}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
            <StatCard
              title="Evaluated Videos"
              value={`${result.evaluated_videos} / ${result.total_ground_truth_videos}`}
              subtitle={result.minimum_50_videos_met ? "50+ benchmark met" : "Below 50 videos matched"}
              icon={Target}
              tone={result.minimum_50_videos_met ? "green" : "amber"}
            />
            <StatCard
              title="Intro Error (Mean)"
              value={result.metrics.mean_intro_boundary_error_sec !== null ? `${result.metrics.mean_intro_boundary_error_sec}s` : "—"}
              tone="blue"
            />
            <StatCard
              title="Main Error (Mean)"
              value={result.metrics.mean_main_content_boundary_error_sec !== null ? `${result.metrics.mean_main_content_boundary_error_sec}s` : "—"}
              tone="blue"
            />
            <StatCard
              title="Outro Error (Mean)"
              value={result.metrics.mean_outro_boundary_error_sec !== null ? `${result.metrics.mean_outro_boundary_error_sec}s` : "—"}
              tone="blue"
            />
            <StatCard
              title="Topic Accuracy"
              value={`${result.metrics.topic_boundary_accuracy_percent}%`}
              subtitle={`${result.metrics.manual_review_percent}% flagged for review`}
              tone="green"
            />
          </div>
        </div>
      )}
    </div>
  );
}
