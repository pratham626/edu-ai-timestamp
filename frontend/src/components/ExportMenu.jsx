import React, { useState } from "react";
import { Download, ChevronDown } from "lucide-react";
import { api } from "../api/client";

export function ExportMenu({ selectedIds = [] }) {
  const [open, setOpen] = useState(false);

  const triggerDownload = (url) => {
    window.open(url, "_blank");
    setOpen(false);
  };

  return (
    <div className="relative inline-block text-left">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-navy-900 text-white text-sm font-medium hover:bg-navy-800 transition-colors"
      >
        <Download className="w-4 h-4" />
        Export Reports
        <ChevronDown className="w-4 h-4" />
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-64 bg-white border border-slate-200 rounded-xl shadow-lg z-30 py-1.5">
          <div className="px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Excel Workbooks (3-Sheet)
          </div>
          <button
            onClick={() => triggerDownload(api.getExportUrl("excel", "completed"))}
            className="w-full text-left px-3 py-2 text-sm text-navy-900 hover:bg-slate-50"
          >
            Export All Completed Videos
          </button>
          <button
            disabled={selectedIds.length === 0}
            onClick={() => triggerDownload(api.getExportUrl("excel", "selected", selectedIds))}
            className="w-full text-left px-3 py-2 text-sm text-navy-900 hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed"
          >
            Export Selected Videos ({selectedIds.length})
          </button>
          <button
            onClick={() => triggerDownload(api.getExportUrl("excel", "topics"))}
            className="w-full text-left px-3 py-2 text-sm text-navy-900 hover:bg-slate-50"
          >
            Export Topic Timestamps
          </button>
          <button
            onClick={() => triggerDownload(api.getExportUrl("excel", "failed"))}
            className="w-full text-left px-3 py-2 text-sm text-red-600 hover:bg-red-50"
          >
            Export Failed Videos
          </button>

          <div className="border-t border-slate-100 my-1" />
          <div className="px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Other Formats
          </div>
          <button
            onClick={() => triggerDownload(api.getExportUrl("csv", "completed"))}
            className="w-full text-left px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
          >
            Download Summary CSV
          </button>
          <button
            onClick={() => triggerDownload(api.getExportUrl("json", "completed"))}
            className="w-full text-left px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
          >
            Download Full JSON
          </button>
        </div>
      )}
    </div>
  );
}
