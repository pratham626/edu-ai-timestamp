import React, { useState } from "react";
import { Upload, FileSpreadsheet, FolderOpen, X, CheckCircle2, AlertCircle } from "lucide-react";
import { api } from "../api/client";

export function ImportModal({ open, onClose, onImported }) {
  const [tab, setTab] = useState("upload");
  const [files, setFiles] = useState([]);
  const [className, setClassName] = useState("");
  const [subject, setSubject] = useState("");
  const [chapter, setChapter] = useState("");
  const [language, setLanguage] = useState("auto");
  const [externalId, setExternalId] = useState("");
  const [batchName, setBatchName] = useState("");

  const [sheetFile, setSheetFile] = useState(null);
  const [folderPath, setFolderPath] = useState("");
  const [recursive, setRecursive] = useState(true);
  const [autoProcess, setAutoProcess] = useState(true);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [resultMsg, setResultMsg] = useState("");

  if (!open) return null;

  const handleUploadSubmit = async (e) => {
    e.preventDefault();
    if (!files.length) return setError("Select at least one video file.");
    setBusy(true);
    setError("");
    setResultMsg("");
    try {
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f));
      if (className) fd.append("class_name", className);
      if (subject) fd.append("subject", subject);
      if (chapter) fd.append("chapter", chapter);
      fd.append("language", language);
      if (externalId) fd.append("external_id", externalId);
      if (batchName) fd.append("batch_name", batchName);
      fd.append("auto_process", String(autoProcess));

      const res = await api.uploadVideos(fd);
      setResultMsg(
        `Uploaded ${res.uploaded_count} video(s) successfully.${
          res.queued_jobs ? ` Auto-started processing for ${res.queued_jobs} video(s).` : ""
        }`
      );
      onImported?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleSheetSubmit = async (e) => {
    e.preventDefault();
    if (!sheetFile) return setError("Select a CSV or Excel file.");
    setBusy(true);
    setError("");
    setResultMsg("");
    try {
      const fd = new FormData();
      fd.append("file", sheetFile);
      if (batchName) fd.append("batch_name", batchName);
      fd.append("auto_process", String(autoProcess));
      const res = await api.importSpreadsheet(fd);
      setResultMsg(
        `Imported ${res.imported_count} videos (skipped ${res.skipped_count}).${
          res.queued_jobs ? ` Auto-started ${res.queued_jobs} job(s).` : ""
        }`
      );
      onImported?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleFolderSubmit = async (e) => {
    e.preventDefault();
    if (!folderPath.trim()) return setError("Enter a local folder path on the server.");
    setBusy(true);
    setError("");
    setResultMsg("");
    try {
      const res = await api.importFolder({
        folder_path: folderPath.trim(),
        recursive,
        batch_name: batchName || undefined,
        default_class_name: className || undefined,
        default_subject: subject || undefined,
        default_language: language,
        auto_process: autoProcess,
      });
      setResultMsg(
        `Discovered ${res.discovered_files} files, imported ${res.imported_count} new videos.${
          res.queued_jobs ? ` Auto-started ${res.queued_jobs} job(s).` : ""
        }`
      );
      onImported?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-slate-900/40 z-50 flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-xl w-full max-w-xl overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200">
          <h3 className="text-lg font-semibold text-navy-900">Import Educational Videos</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="flex border-b border-slate-200 bg-slate-50 px-6 gap-4">
          {[
            { id: "upload", label: "Upload Files", icon: Upload },
            { id: "sheet", label: "CSV / Excel Import", icon: FileSpreadsheet },
            { id: "folder", label: "Local Folder Scan", icon: FolderOpen },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                setTab(t.id);
                setError("");
                setResultMsg("");
              }}
              className={`flex items-center gap-2 py-3 text-sm font-medium border-b-2 transition-colors ${
                tab === t.id
                  ? "border-blue-600 text-blue-600"
                  : "border-transparent text-slate-600 hover:text-navy-900"
              }`}
            >
              <t.icon className="w-4 h-4" />
              {t.label}
            </button>
          ))}
        </div>

        <div className="p-6 space-y-4">
          {error && (
            <div className="flex items-center gap-2 p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}
          {resultMsg && (
            <div className="flex items-center gap-2 p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-700 text-sm">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{resultMsg}</span>
            </div>
          )}

          {tab === "upload" && (
            <form onSubmit={handleUploadSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Video Files (MP4, MOV, MKV, AVI, WEBM)
                </label>
                <input
                  type="file"
                  multiple
                  accept=".mp4,.mov,.mkv,.avi,.webm"
                  onChange={(e) => setFiles(Array.from(e.target.files || []))}
                  className="w-full text-sm text-slate-700 border border-slate-300 rounded-lg p-2"
                />
                {files.length > 0 && (
                  <p className="text-xs text-slate-500 mt-1">{files.length} file(s) selected</p>
                )}
              </div>

              <div className="grid grid-cols-2 gap-3">
                <input
                  placeholder="Class (e.g., Class 8)"
                  value={className}
                  onChange={(e) => setClassName(e.target.value)}
                  className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
                <input
                  placeholder="Subject (e.g., Science)"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
                <input
                  placeholder="Chapter"
                  value={chapter}
                  onChange={(e) => setChapter(e.target.value)}
                  className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
                <select
                  value={language}
                  onChange={(e) => setLanguage(e.target.value)}
                  className="border border-slate-300 rounded-lg px-3 py-2 text-sm bg-white"
                >
                  <option value="auto">Language: Auto-detect</option>
                  <option value="Hindi">Hindi</option>
                  <option value="English">English</option>
                  <option value="Hinglish">Hinglish</option>
                </select>
                {files.length <= 1 && (
                  <input
                    placeholder="External Video ID (optional)"
                    value={externalId}
                    onChange={(e) => setExternalId(e.target.value)}
                    className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
                  />
                )}
                <input
                  placeholder="Batch Name (optional)"
                  value={batchName}
                  onChange={(e) => setBatchName(e.target.value)}
                  className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
              </div>

              <label className="flex items-center gap-2 text-sm text-navy-900 font-medium">
                <input
                  type="checkbox"
                  checked={autoProcess}
                  onChange={(e) => setAutoProcess(e.target.checked)}
                />
                Automatically analyze and generate timestamps right after upload
              </label>

              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={onClose} className="px-4 py-2 text-sm text-slate-600 hover:bg-slate-100 rounded-lg">
                  Close
                </button>
                <button
                  type="submit"
                  disabled={busy}
                  className="px-4 py-2 text-sm font-medium bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
                >
                  {busy ? "Uploading..." : "Upload Videos"}
                </button>
              </div>
            </form>
          )}

          {tab === "sheet" && (
            <form onSubmit={handleSheetSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Metadata CSV / Excel File (.csv, .xlsx)
                </label>
                <input
                  type="file"
                  accept=".csv,.xlsx,.xls"
                  onChange={(e) => setSheetFile(e.target.files?.[0] || null)}
                  className="w-full text-sm text-slate-700 border border-slate-300 rounded-lg p-2"
                />
                <p className="text-xs text-slate-500 mt-1">
                  Columns supported: Video ID, Video Filename, Class, Subject, Chapter, Language, Video Duration, storage_path.
                </p>
              </div>
              <input
                placeholder="Batch Name (optional)"
                value={batchName}
                onChange={(e) => setBatchName(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
              />
              <label className="flex items-center gap-2 text-sm text-navy-900 font-medium">
                <input
                  type="checkbox"
                  checked={autoProcess}
                  onChange={(e) => setAutoProcess(e.target.checked)}
                />
                Automatically start batch processing after import
              </label>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={onClose} className="px-4 py-2 text-sm text-slate-600 hover:bg-slate-100 rounded-lg">
                  Close
                </button>
                <button
                  type="submit"
                  disabled={busy}
                  className="px-4 py-2 text-sm font-medium bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
                >
                  {busy ? "Importing..." : "Import Spreadsheet"}
                </button>
              </div>
            </form>
          )}

          {tab === "folder" && (
            <form onSubmit={handleFolderSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  Server Folder Path (for bulk 19,000+ video directories)
                </label>
                <input
                  placeholder="e.g. D:\EducationalVideos\Class8"
                  value={folderPath}
                  onChange={(e) => setFolderPath(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <input
                  placeholder="Default Class"
                  value={className}
                  onChange={(e) => setClassName(e.target.value)}
                  className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
                <input
                  placeholder="Default Subject"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  className="border border-slate-300 rounded-lg px-3 py-2 text-sm"
                />
              </div>
              <label className="flex items-center gap-2 text-sm text-slate-700">
                <input type="checkbox" checked={recursive} onChange={(e) => setRecursive(e.target.checked)} />
                Scan subdirectories recursively
              </label>
              <label className="flex items-center gap-2 text-sm text-navy-900 font-medium">
                <input
                  type="checkbox"
                  checked={autoProcess}
                  onChange={(e) => setAutoProcess(e.target.checked)}
                />
                Automatically start batch processing after scan
              </label>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={onClose} className="px-4 py-2 text-sm text-slate-600 hover:bg-slate-100 rounded-lg">
                  Close
                </button>
                <button
                  type="submit"
                  disabled={busy}
                  className="px-4 py-2 text-sm font-medium bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
                >
                  {busy ? "Scanning..." : "Scan & Import Folder"}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
