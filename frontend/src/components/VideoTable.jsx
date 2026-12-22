import React from "react";
import {
  Eye,
  Edit3,
  CheckCircle,
  RefreshCw,
  Download,
  Trash2,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { api, formatDuration } from "../api/client";
import { StatusBadge } from "./StatusBadge";

export function VideoTable({
  data,
  selectedIds,
  onToggleSelect,
  onToggleSelectAll,
  onViewReport,
  onApprove,
  onReprocess,
  onDelete,
  onPageChange,
}) {
  const items = data?.items || [];
  const allSelected = items.length > 0 && items.every((row) => selectedIds.includes(row.id));

  return (
    <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="bg-slate-50 border-b border-slate-200 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <th className="py-3 px-4 w-10">
                <input
                  type="checkbox"
                  checked={allSelected}
                  onChange={() => onToggleSelectAll(items.map((i) => i.id))}
                />
              </th>
              <th className="py-3 px-4">Video ID</th>
              <th className="py-3 px-4">Video Name</th>
              <th className="py-3 px-4">Duration</th>
              <th className="py-3 px-4">Intro Duration</th>
              <th className="py-3 px-4">Main Content Duration</th>
              <th className="py-3 px-4">Outro Duration</th>
              <th className="py-3 px-4">Status</th>
              <th className="py-3 px-4 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-sm">
            {items.length === 0 ? (
              <tr>
                <td colSpan={9} className="py-10 text-center text-slate-500">
                  No videos match your current filters. Import videos or adjust filters.
                </td>
              </tr>
            ) : (
              items.map((row) => (
                <tr key={row.id} className="hover:bg-slate-50/70 transition-colors">
                  <td className="py-3 px-4">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(row.id)}
                      onChange={() => onToggleSelect(row.id)}
                    />
                  </td>
                  <td className="py-3 px-4 font-mono text-xs text-slate-700">
                    <div>{row.external_id || row.video_uid}</div>
                    {row.external_id && <div className="text-[10px] text-slate-400">{row.video_uid}</div>}
                  </td>
                  <td className="py-3 px-4">
                    <button
                      onClick={() => onViewReport(row.id)}
                      className="font-medium text-navy-900 hover:text-blue-600 text-left"
                    >
                      {row.title || row.filename}
                    </button>
                    <div className="text-xs text-slate-500">
                      {[row.class_name, row.subject, row.language].filter(Boolean).join(" • ") || row.filename}
                    </div>
                  </td>
                  <td className="py-3 px-4 font-mono text-xs">{formatDuration(row.duration_seconds)}</td>
                  <td className="py-3 px-4 font-mono text-xs">
                    {row.processing_status === "completed" && (!row.intro_duration || row.intro_duration <= 0)
                      ? "Not Present"
                      : formatDuration(row.intro_duration)}
                  </td>
                  <td className="py-3 px-4 font-mono text-xs">{formatDuration(row.main_content_duration)}</td>
                  <td className="py-3 px-4 font-mono text-xs">
                    {row.processing_status === "completed" && (!row.outro_duration || row.outro_duration <= 0)
                      ? "Not Present"
                      : formatDuration(row.outro_duration)}
                  </td>
                  <td className="py-3 px-4">
                    <div className="flex flex-col gap-1 items-start">
                      <StatusBadge status={row.processing_status} />
                      <StatusBadge status={row.review_status} />
                    </div>
                  </td>
                  <td className="py-3 px-4">
                    <div className="flex items-center justify-end gap-1">
                      <button
                        title="View Report"
                        onClick={() => onViewReport(row.id)}
                        className="p-1.5 rounded-lg text-slate-600 hover:text-blue-600 hover:bg-blue-50"
                      >
                        <Eye className="w-4 h-4" />
                      </button>
                      <button
                        title="Edit Timestamps"
                        onClick={() => onViewReport(row.id, true)}
                        className="p-1.5 rounded-lg text-slate-600 hover:text-blue-600 hover:bg-blue-50"
                      >
                        <Edit3 className="w-4 h-4" />
                      </button>
                      <button
                        title="Approve"
                        disabled={row.processing_status !== "completed"}
                        onClick={() => onApprove(row.id)}
                        className="p-1.5 rounded-lg text-emerald-600 hover:bg-emerald-50 disabled:opacity-30"
                      >
                        <CheckCircle className="w-4 h-4" />
                      </button>
                      <button
                        title="Reprocess"
                        onClick={() => onReprocess(row.id)}
                        className="p-1.5 rounded-lg text-slate-600 hover:text-navy-900 hover:bg-slate-100"
                      >
                        <RefreshCw className="w-4 h-4" />
                      </button>
                      <a
                        title="Download Excel Report"
                        href={api.getSingleExcelUrl(row.id)}
                        className="p-1.5 rounded-lg text-slate-600 hover:text-navy-900 hover:bg-slate-100"
                      >
                        <Download className="w-4 h-4" />
                      </a>
                      {onDelete && (
                        <button
                          title="Delete from Catalog"
                          onClick={() => onDelete(row)}
                          className="p-1.5 rounded-lg text-red-600 hover:text-red-700 hover:bg-red-50"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {data && (
        <div className="flex items-center justify-between px-4 py-3 border-t border-slate-200 bg-slate-50 text-xs text-slate-600">
          <span>
            Showing page <strong>{data.page}</strong> of <strong>{data.total_pages}</strong> ({data.total} total videos)
          </span>
          <div className="flex items-center gap-2">
            <button
              disabled={data.page <= 1}
              onClick={() => onPageChange(data.page - 1)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white disabled:opacity-40"
            >
              <ChevronLeft className="w-3.5 h-3.5" /> Prev
            </button>
            <button
              disabled={data.page >= data.total_pages}
              onClick={() => onPageChange(data.page + 1)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white disabled:opacity-40"
            >
              Next <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
