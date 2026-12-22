import React, { useCallback, useEffect, useState } from "react";
import { Search, Upload, RefreshCw, Play, AlertTriangle, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { VideoTable } from "../components/VideoTable";
import { ExportMenu } from "../components/ExportMenu";

export function VideosPage({ onViewReport, onOpenImport, onNavigateSettings }) {
  const [data, setData] = useState(null);
  const [stats, setStats] = useState(null);
  const [filterOpts, setFilterOpts] = useState({ classes: [], subjects: [], languages: [] });
  const [selectedIds, setSelectedIds] = useState([]);
  const [loading, setLoading] = useState(false);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [banner, setBanner] = useState("");
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [bulkDeleteOpen, setBulkDeleteOpen] = useState(false);
  const [deleteSourceFile, setDeleteSourceFile] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [configError, setConfigError] = useState("");

  const [filters, setFilters] = useState({
    page: 1,
    page_size: 25,
    search: "",
    class_name: "",
    subject: "",
    language: "",
    processing_status: "",
    review_status: "",
  });

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [listRes, statsRes] = await Promise.all([
        api.listVideos(filters),
        api.getDashboardStats(),
      ]);
      setData(listRes);
      setStats(statsRes);
      setFilterOpts(statsRes.filter_options || { classes: [], subjects: [], languages: [] });
      setConfigError("");
    } catch (err) {
      setBanner(err.message);
    } finally {
      setLoading(false);
    }
  }, [filters]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Auto-poll every 3 seconds when any video is queued or processing
  useEffect(() => {
    const hasInFlight =
      (data?.items || []).some((v) => v.processing_status === "queued" || v.processing_status === "processing") ||
      (stats?.processing_videos || 0) > 0;
    if (!hasInFlight) return undefined;
    const timer = setInterval(loadData, 3000);
    return () => clearInterval(timer);
  }, [data, stats, loadData]);

  const toggleSelect = (id) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const toggleSelectAll = (pageIds) => {
    const allSelected = pageIds.every((id) => selectedIds.includes(id));
    if (allSelected) {
      setSelectedIds((prev) => prev.filter((id) => !pageIds.includes(id)));
    } else {
      setSelectedIds((prev) => Array.from(new Set([...prev, ...pageIds])));
    }
  };

  const handleBulkAnalyze = async ({ onlySelected = false, includeFailed = false } = {}) => {
    setBulkBusy(true);
    setBanner("");
    try {
      const res = await api.processBulk({
        video_ids: onlySelected ? selectedIds : undefined,
        include_pending: true,
        include_failed: includeFailed,
        force_retranscribe: false,
        batch_size: 25,
        worker_concurrency: 2,
      });
      if (res.total_targeted === 0) {
        setBanner("No pending videos to analyze right now.");
      } else {
        setBanner(`Started background batch analysis for ${res.total_targeted} video(s) (${res.queued_jobs} queued immediately).`);
      }
      await loadData();
    } catch (err) {
      setBanner(err.message);
    } finally {
      setBulkBusy(false);
    }
  };

  const handleApprove = async (videoId) => {
    try {
      await api.submitReview(videoId, { decision: "approved", reviewer_name: "Dashboard Reviewer" });
      loadData();
    } catch (err) {
      setBanner(err.message);
    }
  };

  const handleReprocess = async (videoId) => {
    try {
      await api.processVideo(videoId, { sync: false });
      setBanner(`Queued video #${videoId} for background analysis.`);
      loadData();
    } catch (err) {
      setBanner(err.message);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await api.deleteVideo(deleteTarget.id, { deleteSourceFile });
      setSelectedIds((prev) => prev.filter((id) => id !== deleteTarget.id));
      setBanner(
        res.source_file_deleted
          ? `Deleted "${deleteTarget.title || deleteTarget.filename}" from catalog and removed source file.`
          : `Removed "${deleteTarget.title || deleteTarget.filename}" from catalog. Original source video file was preserved on disk.`
      );
      setDeleteTarget(null);
      setDeleteSourceFile(false);
      await loadData();
    } catch (err) {
      setBanner(`Delete failed: ${err.message}`);
    } finally {
      setDeleting(false);
    }
  };

  const handleConfirmBulkDelete = async () => {
    if (selectedIds.length === 0) return;
    setDeleting(true);
    try {
      const res = await api.deleteBulkVideos(selectedIds, { deleteSourceFiles: deleteSourceFile });
      setBanner(
        res.source_files_deleted > 0
          ? `Deleted ${res.deleted_count} video(s) from catalog (${res.source_files_deleted} source file(s) removed, ${res.source_files_preserved} preserved).`
          : `Removed ${res.deleted_count} video(s) from catalog. Original source video files were preserved on disk.`
      );
      setSelectedIds([]);
      setBulkDeleteOpen(false);
      setDeleteSourceFile(false);
      await loadData();
    } catch (err) {
      setBanner(`Bulk delete failed: ${err.message}`);
    } finally {
      setDeleting(false);
    }
  };

  const pendingPlusFailedCount = (stats?.pending_videos || 0) + (stats?.failed_videos || 0);

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-navy-900">Video Catalog & Timestamps</h2>
          <p className="text-sm text-slate-500">
            Server-side paginated table engineered for 19,000+ educational videos.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            disabled={bulkBusy || pendingPlusFailedCount === 0}
            onClick={() => handleBulkAnalyze({ onlySelected: false, includeFailed: true })}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-600 text-white text-sm font-medium hover:bg-emerald-700 disabled:opacity-40"
          >
            <Play className="w-4 h-4" />
            Analyze All Pending/Failed ({pendingPlusFailedCount})
          </button>
          {selectedIds.length > 0 && (
            <>
              <button
                disabled={bulkBusy}
                onClick={() => handleBulkAnalyze({ onlySelected: true, includeFailed: true })}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-navy-900 text-white text-sm font-medium hover:bg-navy-800 disabled:opacity-40"
              >
                <Play className="w-4 h-4" />
                Analyze Selected ({selectedIds.length})
              </button>
              <button
                disabled={deleting}
                onClick={() => {
                  setDeleteSourceFile(false);
                  setBulkDeleteOpen(true);
                }}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-red-600 text-white text-sm font-medium hover:bg-red-700 disabled:opacity-40"
              >
                <Trash2 className="w-4 h-4" />
                Delete Selected ({selectedIds.length})
              </button>
            </>
          )}
          <button
            onClick={onOpenImport}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700"
          >
            <Upload className="w-4 h-4" />
            Import
          </button>
          <ExportMenu selectedIds={selectedIds} />
        </div>
      </div>

      {configError && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">AI Provider Configuration Required</p>
              <p className="text-xs mt-0.5">{configError}</p>
            </div>
          </div>
          {onNavigateSettings && (
            <button
              onClick={onNavigateSettings}
              className="px-3.5 py-2 rounded-lg bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700 shrink-0"
            >
              Configure API Key in AI Providers
            </button>
          )}
        </div>
      )}

      {banner && (
        <div className="p-3 rounded-lg bg-blue-50 border border-blue-200 text-blue-800 text-sm flex justify-between">
          <span>{banner}</span>
          <button onClick={() => setBanner("")} className="font-bold">×</button>
        </div>
      )}

      {/* Search & Filters */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-3">
        <div className="lg:col-span-2 relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            placeholder="Search ID, title, filename, chapter..."
            value={filters.search}
            onChange={(e) => setFilters((f) => ({ ...f, page: 1, search: e.target.value }))}
            className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-lg"
          />
        </div>

        <select
          value={filters.class_name}
          onChange={(e) => setFilters((f) => ({ ...f, page: 1, class_name: e.target.value }))}
          className="text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white"
        >
          <option value="">All Classes</option>
          {filterOpts.classes.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>

        <select
          value={filters.subject}
          onChange={(e) => setFilters((f) => ({ ...f, page: 1, subject: e.target.value }))}
          className="text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white"
        >
          <option value="">All Subjects</option>
          {filterOpts.subjects.map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>

        <select
          value={filters.language}
          onChange={(e) => setFilters((f) => ({ ...f, page: 1, language: e.target.value }))}
          className="text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white"
        >
          <option value="">All Languages</option>
          {filterOpts.languages.map((lang) => (
            <option key={lang} value={lang}>{lang}</option>
          ))}
        </select>

        <select
          value={filters.processing_status}
          onChange={(e) => setFilters((f) => ({ ...f, page: 1, processing_status: e.target.value }))}
          className="text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white"
        >
          <option value="">Processing Status: All</option>
          <option value="pending">Pending</option>
          <option value="queued">Queued</option>
          <option value="processing">Processing</option>
          <option value="completed">Completed</option>
          <option value="failed">Failed</option>
        </select>

        <div className="flex gap-2">
          <select
            value={filters.review_status}
            onChange={(e) => setFilters((f) => ({ ...f, page: 1, review_status: e.target.value }))}
            className="flex-1 text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white"
          >
            <option value="">Review: All</option>
            <option value="not_reviewed">Not Reviewed</option>
            <option value="requires_review">Requires Review</option>
            <option value="approved">Approved</option>
            <option value="corrected">Corrected</option>
            <option value="rejected">Rejected</option>
          </select>
          <button
            onClick={loadData}
            title="Refresh"
            className="p-2 border border-slate-300 rounded-lg hover:bg-slate-50"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      <VideoTable
        data={data}
        selectedIds={selectedIds}
        onToggleSelect={toggleSelect}
        onToggleSelectAll={toggleSelectAll}
        onViewReport={onViewReport}
        onApprove={handleApprove}
        onReprocess={handleReprocess}
        onDelete={(row) => {
          setDeleteSourceFile(false);
          setDeleteTarget(row);
        }}
        onPageChange={(page) => setFilters((f) => ({ ...f, page }))}
      />

      {deleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="bg-white rounded-xl border border-slate-200 shadow-xl max-w-md w-full p-6 space-y-4">
            <h3 className="text-lg font-bold text-navy-900">Remove Video from Catalog?</h3>
            <p className="text-sm text-slate-600">
              You are about to remove <strong>{deleteTarget.title || deleteTarget.filename}</strong> (
              <span className="font-mono text-xs">{deleteTarget.external_id || deleteTarget.video_uid}</span>) and its
              associated timestamps, topics, and review records from the database catalog.
            </p>
            <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900 space-y-2">
              <p className="font-medium">Original source video files are preserved on disk by default.</p>
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={deleteSourceFile}
                  onChange={(e) => setDeleteSourceFile(e.target.checked)}
                  className="mt-0.5"
                />
                <span>Also permanently delete the original source video file from disk (cannot be undone).</span>
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                disabled={deleting}
                onClick={() => {
                  setDeleteTarget(null);
                  setDeleteSourceFile(false);
                }}
                className="px-4 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-navy-900 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                disabled={deleting}
                onClick={handleConfirmDelete}
                className="px-4 py-2 rounded-lg bg-red-600 text-white text-sm font-semibold hover:bg-red-700 disabled:opacity-50"
              >
                {deleting ? "Deleting..." : "Delete Video"}
              </button>
            </div>
          </div>
        </div>
      )}
      {bulkDeleteOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="bg-white rounded-xl border border-slate-200 shadow-xl max-w-md w-full p-6 space-y-4">
            <h3 className="text-lg font-bold text-navy-900">
              Delete {selectedIds.length} Selected Video(s)?
            </h3>
            <p className="text-sm text-slate-600">
              You are about to remove <strong>{selectedIds.length} selected video(s)</strong> and their associated
              timestamps, topics, and review records from the database catalog.
            </p>
            <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900 space-y-2">
              <p className="font-medium">Original source video files are preserved on disk by default.</p>
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={deleteSourceFile}
                  onChange={(e) => setDeleteSourceFile(e.target.checked)}
                  className="mt-0.5"
                />
                <span>Also permanently delete the original source video files from disk (cannot be undone).</span>
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                disabled={deleting}
                onClick={() => {
                  setBulkDeleteOpen(false);
                  setDeleteSourceFile(false);
                }}
                className="px-4 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-navy-900 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                disabled={deleting}
                onClick={handleConfirmBulkDelete}
                className="px-4 py-2 rounded-lg bg-red-600 text-white text-sm font-semibold hover:bg-red-700 disabled:opacity-50"
              >
                {deleting ? "Deleting..." : `Delete ${selectedIds.length} Video(s)`}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
