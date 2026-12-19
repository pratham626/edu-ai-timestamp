import React from "react";

export function StatusBadge({ status }) {
  const styles = {
    completed: "bg-emerald-50 text-emerald-700 border-emerald-200",
    approved: "bg-emerald-50 text-emerald-700 border-emerald-200",
    corrected: "bg-blue-50 text-blue-700 border-blue-200",
    processing: "bg-blue-50 text-blue-700 border-blue-200",
    running: "bg-blue-50 text-blue-700 border-blue-200",
    queued: "bg-sky-50 text-sky-700 border-sky-200",
    pending: "bg-slate-100 text-slate-700 border-slate-200",
    not_reviewed: "bg-slate-100 text-slate-700 border-slate-200",
    paused: "bg-amber-50 text-amber-700 border-amber-200",
    requires_review: "bg-amber-50 text-amber-800 border-amber-200",
    partial_failure: "bg-amber-50 text-amber-800 border-amber-200",
    failed: "bg-red-50 text-red-700 border-red-200",
    rejected: "bg-red-50 text-red-700 border-red-200",
    cancelled: "bg-slate-100 text-slate-500 border-slate-200",
  };
  const cls = styles[status] || "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${cls}`}>
      {(status || "unknown").replace(/_/g, " ")}
    </span>
  );
}
