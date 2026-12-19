import React, { useEffect, useState } from "react";
import { Play, Pause, RotateCcw, Ban, Plus, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";

export function BatchesPage() {
  const [batches, setBatches] = useState([]);
  const [logs, setLogs] = useState([]);
  const [name, setName] = useState("");
  const [batchSize, setBatchSize] = useState(25);
  const [concurrency, setConcurrency] = useState(4);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const loadAll = async () => {
    try {
      const [b, l] = await Promise.all([api.listBatches(), api.getLogs({ limit: 40 })]);
      setBatches(b);
      setLogs(l);
    } catch (e) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    try {
      await api.createBatch({
        name: name.trim() || `Batch ${new Date().toLocaleTimeString()}`,
        batch_size: Number(batchSize),
        worker_concurrency: Number(concurrency),
      });
      setName("");
      setMsg("Batch created from unassigned pending videos.");
      loadAll();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const runAction = async (batchId, action) => {
    setErr("");
    setMsg("");
    try {
      const res = await api.controlBatch(batchId, action);
      setMsg(`Batch #${batchId} ${action}: ${JSON.stringify(res)}`);
      loadAll();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-2xl font-bold text-navy-900">Batch Processing & Queue Control</h2>
          <p className="text-sm text-slate-500">
            Process 19,000+ videos safely with controlled batch sizes, concurrency, pause/resume, and retries.
          </p>
        </div>
        <button
          onClick={loadAll}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium"
        >
          <RefreshCw className="w-4 h-4" /> Refresh
        </button>
      </div>

      {err && <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm">{err}</div>}
      {msg && <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-700 text-sm">{msg}</div>}

      {/* Create batch */}
      <form onSubmit={handleCreate} className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
        <div>
          <label className="block text-xs font-semibold text-slate-600 mb-1">Batch Name</label>
          <input
            placeholder="e.g., Science Grade 8 - Part 1"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-600 mb-1">Batch Size</label>
          <input
            type="number"
            min={1}
            max={500}
            value={batchSize}
            onChange={(e) => setBatchSize(e.target.value)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="block text-xs font-semibold text-slate-600 mb-1">Worker Concurrency</label>
          <input
            type="number"
            min={1}
            max={32}
            value={concurrency}
            onChange={(e) => setConcurrency(e.target.value)}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
          />
        </div>
        <button
          type="submit"
          className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700"
        >
          <Plus className="w-4 h-4" /> Create Batch
        </button>
      </form>

      {/* Batch List */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold uppercase text-slate-500">
              <th className="py-3 px-4">Batch</th>
              <th className="py-3 px-4">Batch Size / Workers</th>
              <th className="py-3 px-4">Progress</th>
              <th className="py-3 px-4">Status</th>
              <th className="py-3 px-4 text-right">Controls</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-sm">
            {batches.length === 0 ? (
              <tr>
                <td colSpan={5} className="py-8 text-center text-slate-500">No batches created yet.</td>
              </tr>
            ) : (
              batches.map((b) => (
                <tr key={b.id}>
                  <td className="py-3 px-4">
                    <div className="font-semibold text-navy-900">{b.name}</div>
                    <div className="text-xs text-slate-500 font-mono">{b.batch_uid} • {b.source_type}</div>
                  </td>
                  <td className="py-3 px-4 text-xs text-slate-600">
                    {b.batch_size} videos/dispatch • {b.worker_concurrency} workers
                  </td>
                  <td className="py-3 px-4 text-xs">
                    <span className="font-semibold text-emerald-600">{b.completed_videos}</span> / {b.total_videos} done
                    {b.failed_videos > 0 && <span className="text-red-600 ml-2">({b.failed_videos} failed)</span>}
                  </td>
                  <td className="py-3 px-4">
                    <StatusBadge status={b.status} />
                  </td>
                  <td className="py-3 px-4">
                    <div className="flex justify-end gap-1.5">
                      <button
                        onClick={() => runAction(b.id, "start")}
                        title="Start Processing"
                        className="p-1.5 rounded-lg bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
                      >
                        <Play className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => runAction(b.id, "pause")}
                        title="Pause"
                        className="p-1.5 rounded-lg bg-amber-50 text-amber-700 hover:bg-amber-100"
                      >
                        <Pause className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => runAction(b.id, "resume")}
                        title="Resume"
                        className="p-1.5 rounded-lg bg-blue-50 text-blue-700 hover:bg-blue-100"
                      >
                        <Play className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => runAction(b.id, "retry-failed")}
                        title="Retry Failed"
                        className="p-1.5 rounded-lg bg-slate-100 text-navy-900 hover:bg-slate-200"
                      >
                        <RotateCcw className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => runAction(b.id, "cancel-pending")}
                        title="Cancel Pending"
                        className="p-1.5 rounded-lg bg-red-50 text-red-700 hover:bg-red-100"
                      >
                        <Ban className="w-4 h-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Processing Logs */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm">
        <h3 className="text-base font-semibold text-navy-900 mb-3">Recent Processing Logs</h3>
        <div className="space-y-2 max-h-72 overflow-y-auto text-xs font-mono">
          {logs.length === 0 ? (
            <p className="text-slate-500">No logs recorded yet.</p>
          ) : (
            logs.map((l) => (
              <div key={l.id} className="p-2 rounded bg-slate-50 border border-slate-100 flex gap-3">
                <span className={l.level === "ERROR" ? "text-red-600 font-bold" : "text-blue-600 font-semibold"}>
                  [{l.level}]
                </span>
                <span className="text-slate-500">Video #{l.video_id ?? "—"} ({l.stage})</span>
                <span className="text-navy-900 flex-1">{l.message}</span>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
