import React, { useEffect, useState } from "react";
import {
  Film,
  CheckCircle2,
  Clock,
  Loader2,
  AlertTriangle,
  XCircle,
  TrendingUp,
  RefreshCw,
  Gauge,
  Hourglass,
  Brain,
} from "lucide-react";
import { api, formatDuration } from "../api/client";
import { StatCard } from "../components/StatCard";
import { StatusBadge } from "../components/StatusBadge";
import { ExportMenu } from "../components/ExportMenu";

export function DashboardPage({ onNavigate }) {
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadStats = async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.getDashboardStats();
      setStats(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadStats();
  }, []);

  useEffect(() => {
    if (!stats || (stats.processing_videos || 0) === 0) return undefined;
    const timer = setInterval(loadStats, 4000);
    return () => clearInterval(timer);
  }, [stats]);

  const etaLabel = () => {
    if (!stats) return "—";
    if (stats.estimated_remaining_seconds === 0) return "Done";
    if (stats.estimated_remaining_seconds === null || stats.estimated_remaining_seconds === undefined) {
      return "Calculating...";
    }
    return formatDuration(stats.estimated_remaining_seconds);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-navy-900">Processing Overview (100% Local)</h2>
          <p className="text-sm text-slate-500">
            Zero-Cost Local-Only Pipeline • FFmpeg + Silero VAD + faster-whisper + PySceneDetect + OpenCV + LM Studio / llama.cpp
          </p>
        </div>
        <div className="flex items-center gap-3">
          <button
            onClick={loadStats}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-navy-900 hover:bg-slate-50"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
          <ExportMenu />
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 border border-red-200 text-red-700 text-sm">
          {error}
        </div>
      )}

      {stats && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
            <StatCard title="Total Videos" value={stats.total_videos.toLocaleString()} icon={Film} tone="navy" />
            <StatCard title="Completed Videos" value={stats.completed_videos.toLocaleString()} icon={CheckCircle2} tone="green" />
            <StatCard title="Pending Videos" value={stats.pending_videos.toLocaleString()} icon={Clock} tone="blue" />
            <StatCard title="Processing Now" value={stats.processing_videos.toLocaleString()} icon={Loader2} tone="blue" />
            <StatCard title="Failed Videos" value={stats.failed_videos.toLocaleString()} icon={XCircle} tone="red" />
            <StatCard
              title="Requiring Review"
              value={stats.videos_requiring_review.toLocaleString()}
              icon={AlertTriangle}
              tone="amber"
            />
            <StatCard
              title="Success Rate"
              value={`${stats.processing_success_rate}%`}
              subtitle={`${stats.approved_videos} approved/corrected`}
              icon={TrendingUp}
              tone="green"
            />
            <StatCard
              title="Overall Progress"
              value={`${stats.overall_progress_percent}%`}
              subtitle="Completed + Failed / Total"
              icon={CheckCircle2}
              tone="blue"
            />
            <StatCard
              title="Processing Speed"
              value={stats.processing_speed_videos_per_hour ? `${stats.processing_speed_videos_per_hour}/hr` : "—"}
              subtitle={stats.avg_processing_time_seconds ? `${stats.avg_processing_time_seconds}s avg/video` : "No completed jobs yet"}
              icon={Gauge}
              tone="navy"
            />
            <StatCard
              title="Estimated Remaining"
              value={etaLabel()}
              subtitle={`${stats.pending_videos + stats.processing_videos} video(s) remaining`}
              icon={Hourglass}
              tone="blue"
            />
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
            <div className="flex items-center justify-between text-sm font-semibold text-navy-900 mb-2">
              <span>Overall Catalog Processing Progress</span>
              <span>{stats.overall_progress_percent}%</span>
            </div>
            <div className="h-3 w-full bg-slate-100 rounded-full overflow-hidden">
              <div
                className="h-full bg-blue-600 transition-all duration-300"
                style={{ width: `${Math.min(100, stats.overall_progress_percent)}%` }}
              />
            </div>
          </div>

          <div className="bg-blue-50/70 border border-blue-200 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-start gap-3">
              <div className="p-2 rounded-lg bg-blue-600 text-white shrink-0">
                <Brain className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-navy-900">Feedback & Learning Centre</h3>
                <p className="text-xs text-slate-600 mt-0.5">
                  Manual corrections are stored permanently in SQLite and retrieved as local contextual examples for Qwen3 without modifying base model weights.
                </p>
              </div>
            </div>
            <button
              onClick={() => onNavigate("feedback")}
              className="px-4 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold hover:bg-blue-700 shrink-0"
            >
              Open Feedback & Learning Centre
            </button>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-base font-semibold text-navy-900">Batch Status</h3>
                <button
                  onClick={() => onNavigate("batches")}
                  className="text-xs font-medium text-blue-600 hover:underline"
                >
                  Manage Batches
                </button>
              </div>
              {stats.batch_summary.length === 0 ? (
                <p className="text-sm text-slate-500">No batches created yet.</p>
              ) : (
                <div className="space-y-3">
                  {stats.batch_summary.map((b) => (
                    <div key={b.id} className="flex items-center justify-between p-3 rounded-lg bg-slate-50 border border-slate-100">
                      <div>
                        <p className="text-sm font-medium text-navy-900">{b.name}</p>
                        <p className="text-xs text-slate-500">
                          {b.batch_uid} • {b.completed_videos}/{b.total_videos} completed • {b.failed_videos} failed
                        </p>
                      </div>
                      <StatusBadge status={b.status} />
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
              <h3 className="text-base font-semibold text-navy-900 mb-4">Error Statistics</h3>
              {stats.error_statistics.length === 0 ? (
                <p className="text-sm text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg p-3">
                  No active processing errors recorded.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {stats.error_statistics.map((e, i) => (
                    <div key={i} className="flex items-start justify-between gap-3 p-3 rounded-lg bg-red-50 border border-red-100 text-xs">
                      <span className="text-red-800">{e.error}</span>
                      <span className="font-bold text-red-700 shrink-0">{e.count}x</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
              <h3 className="text-base font-semibold text-navy-900 mb-4">Recent Activity</h3>
              {stats.recent_activity.length === 0 ? (
                <p className="text-sm text-slate-500">No processing logs yet.</p>
              ) : (
                <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
                  {stats.recent_activity.map((act) => (
                    <div key={act.id} className="text-xs border-l-2 border-blue-500 pl-3 py-1">
                      <div className="flex items-center justify-between text-slate-500">
                        <span className="font-semibold text-navy-900 uppercase">{act.stage}</span>
                        <span>{new Date(act.created_at).toLocaleString()}</span>
                      </div>
                      <p className={act.level === "ERROR" ? "text-red-600 mt-0.5" : "text-slate-700 mt-0.5"}>
                        {act.message}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
              <h3 className="text-base font-semibold text-navy-900 mb-4">Processing History</h3>
              {stats.processing_history.length === 0 ? (
                <p className="text-sm text-slate-500">No completed or queued jobs yet.</p>
              ) : (
                <div className="space-y-2 max-h-72 overflow-y-auto">
                  {stats.processing_history.map((job) => (
                    <div key={job.job_id} className="flex items-center justify-between text-xs p-2.5 rounded-lg border border-slate-100 bg-slate-50">
                      <div>
                        <span className="font-semibold text-navy-900">Job #{job.job_id}</span>
                        <span className="text-slate-500 ml-2">Video #{job.video_id} • {job.stage}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        {job.processing_time_seconds && (
                          <span className="font-mono text-slate-500">{job.processing_time_seconds}s</span>
                        )}
                        <StatusBadge status={job.status} />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
