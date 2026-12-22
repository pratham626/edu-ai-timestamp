import React, { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  XCircle,
  RefreshCw,
  Save,
  Download,
  Copy,
  AlertTriangle,
  Play,
} from "lucide-react";
import {
  api,
  formatAdaptiveTimestamp,
  formatDuration,
  isValidFlexibleTimestampOrEmpty,
  parseFlexibleTimestampToSeconds,
} from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { TimelineEditor } from "../components/TimelineEditor";

export function VideoReportPage({ videoId, onBack, onNavigateSettings }) {
  const videoRef = useRef(null);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [currentTime, setCurrentTime] = useState(0);
  const [mediaDuration, setMediaDuration] = useState(null);
  const [ytText, setYtText] = useState("");

  // Editable review state
  const [reviewerName, setReviewerName] = useState("Academic Reviewer");
  const [notes, setNotes] = useState("");
  const [correctionReason, setCorrectionReason] = useState("");
  const [feedbackValidationStatus, setFeedbackValidationStatus] = useState("validated");
  const [datasetSplit, setDatasetSplit] = useState("train");
  const [metadataForm, setMetadataForm] = useState({
    class_name: "",
    subject: "",
    chapter: "",
    language: "",
    medium: "",
  });
  const [boundariesForm, setBoundariesForm] = useState({
    intro_start: "",
    intro_end: "",
    main_content_start: "",
    main_content_end: "",
    outro_start: "",
    outro_end: "",
  });
  const [boundaryErrors, setBoundaryErrors] = useState({});
  const [topicsForm, setTopicsForm] = useState([]);
  const [segmentEdits, setSegmentEdits] = useState({});

  const loadReport = async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.getVideoReport(videoId);
      setReport(data);
      if (data.video?.error_message && data.video?.processing_status === "failed") {
        setError(data.video.error_message);
      }
      const eff = data.effective_boundaries;
      const vidDur = data.video?.duration_seconds || 0;
      setMetadataForm({
        class_name: data.video?.class_name || "",
        subject: data.video?.subject || "",
        chapter: data.video?.chapter || "",
        language: data.video?.language || "",
        medium: data.video?.medium || "",
      });
      setSegmentEdits({});
      setBoundaryErrors({});
      setBoundariesForm({
        intro_start: formatAdaptiveTimestamp(eff.intro?.start_time, vidDur),
        intro_end: formatAdaptiveTimestamp(eff.intro?.end_time, vidDur),
        main_content_start: formatAdaptiveTimestamp(eff.main_content?.start_time, vidDur),
        main_content_end: formatAdaptiveTimestamp(eff.main_content?.end_time, vidDur),
        outro_start: formatAdaptiveTimestamp(eff.outro?.start_time, vidDur),
        outro_end: formatAdaptiveTimestamp(eff.outro?.end_time, vidDur),
      });
      setTopicsForm(
        (data.topics || []).map((t) => ({
          topic_number: t.topic_number,
          title: t.title,
          start_time: t.start_time,
          end_time: t.end_time,
          description: t.description || "",
        }))
      );
      const yt = await api.getYoutubeTimestamps(videoId);
      setYtText(yt);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadReport();
  }, [videoId]);

  useEffect(() => {
    const st = report?.video?.processing_status;
    if (st !== "queued" && st !== "processing") return undefined;
    const timer = setInterval(loadReport, 3000);
    return () => clearInterval(timer);
  }, [report?.video?.processing_status]);

  const seekTo = (sec) => {
    if (videoRef.current && typeof sec === "number") {
      videoRef.current.currentTime = sec;
      videoRef.current.play().catch(() => {});
    }
  };

  const handleProcessNow = async (forceRetranscribe = false) => {
    if (analyzing) return;
    setAnalyzing(true);
    setError("");
    setStatusMsg("Running 100% local 5-stage analysis (FFmpeg, faster-whisper, PySceneDetect, OpenCV, Local Classifier)...");
    try {
      await api.processVideo(videoId, { sync: true, forceRetranscribe });
      setStatusMsg("AI analysis completed successfully.");
      await loadReport();
    } catch (err) {
      setStatusMsg("");
      setError(err.message);
      await loadReport();
    } finally {
      setAnalyzing(false);
    }
  };

  const handleBoundaryChange = (key, rawValue) => {
    setBoundariesForm((prev) => ({ ...prev, [key]: rawValue }));
    setBoundaryErrors((prev) => {
      const next = { ...prev };
      if (!isValidFlexibleTimestampOrEmpty(rawValue)) {
        next[key] = "Use MM:SS or HH:MM:SS";
      } else {
        delete next[key];
      }
      return next;
    });
  };

  const handleReviewAction = async (decision) => {
    setError("");
    setStatusMsg("");
    try {
      const payload = {
        reviewer_name: reviewerName,
        decision,
        notes,
        correction_reason: correctionReason || notes || undefined,
        validation_status: feedbackValidationStatus,
        dataset_split: datasetSplit,
      };
      if (decision === "corrected") {
        const introStart = parseFlexibleTimestampToSeconds(boundariesForm.intro_start, "Intro Start");
        const introEnd = parseFlexibleTimestampToSeconds(boundariesForm.intro_end, "Intro End");
        const mainStart = parseFlexibleTimestampToSeconds(boundariesForm.main_content_start, "Main Start");
        const mainEnd = parseFlexibleTimestampToSeconds(boundariesForm.main_content_end, "Main End");
        const outroStart = parseFlexibleTimestampToSeconds(boundariesForm.outro_start, "Outro Start");
        const outroEnd = parseFlexibleTimestampToSeconds(boundariesForm.outro_end, "Outro End");

        if (introStart !== null && introEnd !== null && introEnd < introStart) {
          throw new Error("Intro End must be greater than or equal to Intro Start.");
        }
        if (mainStart !== null && mainEnd !== null && mainEnd <= mainStart) {
          throw new Error("Main End must be greater than Main Start.");
        }
        if (outroStart !== null && outroEnd !== null && outroEnd < outroStart) {
          throw new Error("Outro End must be greater than or equal to Outro Start.");
        }

        const maxDur = report?.video?.duration_seconds || mediaDuration;
        if (maxDur && Number.isFinite(maxDur)) {
          const checks = [
            ["Intro Start", introStart],
            ["Intro End", introEnd],
            ["Main Start", mainStart],
            ["Main End", mainEnd],
            ["Outro Start", outroStart],
            ["Outro End", outroEnd],
          ];
          for (const [label, sec] of checks) {
            if (sec !== null && sec > Math.ceil(maxDur) + 1) {
              throw new Error(
                `${label} (${formatAdaptiveTimestamp(sec, maxDur)}) exceeds video duration (${formatAdaptiveTimestamp(maxDur, maxDur)}).`
              );
            }
          }
        }

        payload.intro_start = introStart;
        payload.intro_end = introEnd;
        payload.main_content_start = mainStart;
        payload.main_content_end = mainEnd;
        payload.outro_start = outroStart;
        payload.outro_end = outroEnd;
        payload.class_name = metadataForm.class_name;
        payload.subject = metadataForm.subject;
        payload.chapter = metadataForm.chapter;
        payload.language = metadataForm.language;
        payload.medium = metadataForm.medium;
        payload.topics = topicsForm.map((t) => ({
          topic_number: Number(t.topic_number),
          title: t.title,
          start_time: Number(t.start_time),
          end_time: Number(t.end_time),
          description: t.description,
        }));
        const segEditList = Object.values(segmentEdits);
        if (segEditList.length > 0) {
          payload.segment_corrections = segEditList;
        }
      }
      const res = await api.submitReview(videoId, payload);
      setStatusMsg(res.feedback_message || `Saved review decision: ${decision}. Original AI baseline preserved in history.`);
      await loadReport();
    } catch (err) {
      setError(err.message);
    }
  };

  if (loading && !report) {
    return <div className="p-8 text-center text-slate-500">Loading video analysis report...</div>;
  }

  if (!report) {
    return (
      <div className="p-6 bg-red-50 border border-red-200 rounded-xl text-red-700">
        {error || "Report not found."}
      </div>
    );
  }

  const v = report.video;
  const eff = report.effective_boundaries;
  const ai = report.ai_boundaries;
  const effectiveDuration = v.duration_seconds || mediaDuration || 0;
  const isCompleted = v.processing_status === "completed";
  const isConfigError = (error || "").toLowerCase().includes("configuration required");

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="flex items-center gap-3">
          <button
            onClick={onBack}
            className="p-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-xl font-bold text-navy-900">{v.title || v.filename}</h2>
              <StatusBadge status={v.processing_status} />
              <StatusBadge status={v.review_status} />
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              ID: {v.external_id || v.video_uid} • {v.class_name || "—"} • {v.subject || "—"} • Detected Language:{" "}
              <span className="font-semibold text-navy-900">{report.detected_language || v.language}</span> • Duration:{" "}
              {formatDuration(effectiveDuration)}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            disabled={analyzing}
            onClick={() => handleProcessNow(false)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${analyzing ? "animate-spin" : ""}`} />
            {analyzing ? "Analyzing..." : "Analyze / Reprocess"}
          </button>
          <a
            href={api.getSingleExcelUrl(videoId)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-300 bg-white text-sm font-medium text-navy-900 hover:bg-slate-50"
          >
            <Download className="w-4 h-4" />
            Excel Report
          </a>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 border border-red-200 text-red-700 text-sm flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <span>{error}</span>
          {isConfigError && onNavigateSettings && (
            <button
              onClick={onNavigateSettings}
              className="px-3.5 py-2 rounded-lg bg-red-600 text-white text-xs font-semibold hover:bg-red-700 shrink-0"
            >
              Set API Key in AI Providers
            </button>
          )}
        </div>
      )}
      {statusMsg && (
        <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm">
          {statusMsg}
        </div>
      )}
      {report.requires_manual_review && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-sm flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
          <div>
            <p className="font-semibold">Flagged for Manual Review</p>
            <ul className="list-disc ml-4 mt-1 text-xs space-y-0.5">
              {(report.review_reasons || []).map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {/* Video Player + Structure Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 bg-white border border-slate-200 rounded-xl p-4 shadow-sm space-y-4">
          <video
            ref={videoRef}
            controls
            src={v.stream_url}
            onLoadedMetadata={(e) => {
              if (e.currentTarget.duration && !Number.isNaN(e.currentTarget.duration)) {
                setMediaDuration(e.currentTarget.duration);
              }
            }}
            onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
            className="w-full rounded-lg bg-slate-950 aspect-video"
          />
          <TimelineEditor
            duration={effectiveDuration}
            boundaries={eff}
            topics={report.topics}
            sectionLabels={report.section_labels}
            currentTime={currentTime}
            onSeek={seekTo}
          />
        </div>

        <div className="lg:col-span-5 space-y-4">
          {/* Detected Boundaries Summary */}
          <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-navy-900">Detected Video Structure</h3>
              <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-blue-50 text-blue-700">
                Signal Score: {(report.overall_confidence * 100).toFixed(1)}%
              </span>
            </div>
            <p className="text-[11px] text-slate-500">{report.confidence_disclaimer}</p>

            {[
              { key: "intro", label: report.section_labels?.intro || "Introduction", color: "border-amber-300 bg-amber-50/50" },
              { key: "main_content", label: report.section_labels?.main_content || "Main Content", color: "border-blue-300 bg-blue-50/50" },
              { key: "outro", label: report.section_labels?.outro || "Conclusion", color: "border-emerald-300 bg-emerald-50/50" },
            ].map((sec) => {
              const cur = eff[sec.key];
              const orig = ai[sec.key];
              const secConf = cur?.confidence;
              const secEv = cur?.evidence || [];
              return (
                <div key={sec.key} className={`p-3 rounded-lg border ${sec.color} space-y-1.5`}>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <p className="text-xs font-semibold text-navy-900">{sec.label}</p>
                        {secConf !== null && secConf !== undefined && (
                          <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-white/80 border border-slate-200 text-slate-700">
                            {(secConf * 100).toFixed(0)}% conf
                          </span>
                        )}
                        {cur?.uncertain && (
                          <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-amber-100 text-amber-900 border border-amber-300">
                            Uncertain — verify
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-slate-600 font-mono mt-0.5">
                        {cur?.duration > 0
                          ? `${formatAdaptiveTimestamp(cur.start_time, effectiveDuration)} → ${formatAdaptiveTimestamp(cur.end_time, effectiveDuration)} (${formatAdaptiveTimestamp(cur.duration, effectiveDuration)})`
                          : isCompleted
                          ? "Not detected"
                          : "Pending analysis"}
                      </p>
                      {orig && cur && (orig.start_time !== cur.start_time || orig.end_time !== cur.end_time) && (
                        <p className="text-[10px] text-slate-400 font-mono">
                          Original AI:{" "}
                          {orig.duration > 0
                            ? `${formatAdaptiveTimestamp(orig.start_time, effectiveDuration)} → ${formatAdaptiveTimestamp(orig.end_time, effectiveDuration)}`
                            : "Not detected"}
                        </p>
                      )}
                    </div>
                    {cur?.start_time !== null && cur?.start_time !== undefined && (
                      <button
                        onClick={() => seekTo(cur.start_time)}
                        className="p-1.5 rounded-lg bg-white border border-slate-200 text-blue-600 hover:bg-blue-50 shrink-0"
                        title="Jump to start"
                      >
                        <Play className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                  {secEv.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-0.5">
                      {secEv.map((item, i) => (
                        <span
                          key={i}
                          className="text-[10px] px-1.5 py-0.5 rounded bg-white/75 border border-slate-200 text-slate-600"
                        >
                          {item}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* YouTube Timestamps */}
          <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-2">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-navy-900">YouTube-Ready Description</h3>
              <button
                onClick={() => navigator.clipboard.writeText(ytText)}
                className="inline-flex items-center gap-1 text-xs text-blue-600 hover:underline"
              >
                <Copy className="w-3.5 h-3.5" /> Copy
              </button>
            </div>
            <pre className="text-xs font-mono bg-slate-50 border border-slate-200 rounded-lg p-3 whitespace-pre-wrap max-h-40 overflow-y-auto">
              {ytText}
            </pre>
          </div>
        </div>
      </div>

      {/* Topic-wise Timestamps & Human Correction Editor */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
          <h3 className="text-base font-semibold text-navy-900">Topic-Wise Educational Chapters</h3>
          {topicsForm.length === 0 ? (
            <p className="text-sm text-slate-500">No topics generated yet. Run AI analysis first.</p>
          ) : (
            <div className="space-y-3">
              {topicsForm.map((t, idx) => (
                <div key={idx} className="p-3 rounded-lg border border-slate-200 bg-slate-50/70 space-y-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-bold px-2 py-0.5 rounded bg-navy-900 text-white">
                      #{t.topic_number}
                    </span>
                    <input
                      value={t.title}
                      onChange={(e) => {
                        const copy = [...topicsForm];
                        copy[idx].title = e.target.value;
                        setTopicsForm(copy);
                      }}
                      className="flex-1 text-sm font-medium border border-slate-300 rounded px-2.5 py-1 bg-white"
                    />
                    <button
                      onClick={() => seekTo(Number(t.start_time))}
                      className="p-1.5 rounded bg-white border border-slate-300 text-blue-600 hover:bg-blue-50"
                      title="Play topic"
                    >
                      <Play className="w-3.5 h-3.5" />
                    </button>
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-xs">
                    <label className="block">
                      <span className="text-slate-500">Start (sec)</span>
                      <input
                        type="number"
                        step="0.1"
                        value={t.start_time}
                        onChange={(e) => {
                          const copy = [...topicsForm];
                          copy[idx].start_time = e.target.value;
                          setTopicsForm(copy);
                        }}
                        className="w-full mt-0.5 border border-slate-300 rounded px-2 py-1 font-mono bg-white"
                      />
                    </label>
                    <label className="block">
                      <span className="text-slate-500">End (sec)</span>
                      <input
                        type="number"
                        step="0.1"
                        value={t.end_time}
                        onChange={(e) => {
                          const copy = [...topicsForm];
                          copy[idx].end_time = e.target.value;
                          setTopicsForm(copy);
                        }}
                        className="w-full mt-0.5 border border-slate-300 rounded px-2 py-1 font-mono bg-white"
                      />
                    </label>
                    <div className="flex flex-col justify-end pb-1 font-mono text-slate-600">
                      Duration: {formatDuration(Number(t.end_time) - Number(t.start_time))}
                    </div>
                  </div>
                  {t.description && <p className="text-xs text-slate-600">{t.description}</p>}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Human Verification Form */}
        <div className="lg:col-span-5 bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
          <h3 className="text-base font-semibold text-navy-900">Human Verification & Corrections</h3>
          <p className="text-xs text-slate-500">
            Manual corrections are saved separately while preserving the original AI baseline and full revision history.
          </p>
          {!isCompleted && (
            <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-2.5">
              Complete AI analysis first before submitting approvals or boundary edits.
            </p>
          )}

          <div className="grid grid-cols-2 gap-3 text-xs">
            {[
              { key: "intro_start", label: `Intro Start (${effectiveDuration >= 3600 ? "HH:MM:SS" : "MM:SS"})` },
              { key: "intro_end", label: `Intro End (${effectiveDuration >= 3600 ? "HH:MM:SS" : "MM:SS"})` },
              { key: "main_content_start", label: `Main Start (${effectiveDuration >= 3600 ? "HH:MM:SS" : "MM:SS"})` },
              { key: "main_content_end", label: `Main End (${effectiveDuration >= 3600 ? "HH:MM:SS" : "MM:SS"})` },
              { key: "outro_start", label: `Outro Start (${effectiveDuration >= 3600 ? "HH:MM:SS" : "MM:SS"})` },
              { key: "outro_end", label: `Outro End (${effectiveDuration >= 3600 ? "HH:MM:SS" : "MM:SS"})` },
            ].map((f) => (
              <label key={f.key} className="block">
                <span className="text-slate-600 font-medium">{f.label}</span>
                <input
                  type="text"
                  inputMode="numeric"
                  placeholder={effectiveDuration >= 3600 ? "HH:MM:SS" : "MM:SS"}
                  value={boundariesForm[f.key]}
                  onChange={(e) => handleBoundaryChange(f.key, e.target.value)}
                  className={`w-full mt-1 border rounded-lg px-2.5 py-1.5 font-mono ${
                    boundaryErrors[f.key]
                      ? "border-red-400 bg-red-50 text-red-900 focus:outline-none focus:ring-1 focus:ring-red-400"
                      : "border-slate-300"
                  }`}
                />
                {boundaryErrors[f.key] && (
                  <span className="block text-[10px] text-red-600 mt-0.5">{boundaryErrors[f.key]}</span>
                )}
              </label>
            ))}
          </div>
          <p className="text-[11px] text-slate-400 -mt-2">
            Supports both <span className="font-mono">MM:SS</span> (e.g. <span className="font-mono">05:20</span>) and <span className="font-mono">HH:MM:SS</span> (e.g. <span className="font-mono">01:05:00</span>), with optional fractional seconds. Stored internally in numeric seconds.
          </p>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs border-t border-slate-100 pt-3">
            {[
              { key: "class_name", label: "Class" },
              { key: "subject", label: "Subject" },
              { key: "chapter", label: "Chapter" },
              { key: "language", label: "Language" },
              { key: "medium", label: "Medium" },
            ].map((mf) => (
              <label key={mf.key} className="block">
                <span className="text-slate-600 font-medium">{mf.label}</span>
                <input
                  value={metadataForm[mf.key]}
                  onChange={(e) => setMetadataForm((m) => ({ ...m, [mf.key]: e.target.value }))}
                  placeholder={`Correct ${mf.label}`}
                  className="w-full mt-0.5 border border-slate-300 rounded-lg px-2 py-1"
                />
              </label>
            ))}
          </div>

          <input
            placeholder="Reviewer Name"
            value={reviewerName}
            onChange={(e) => setReviewerName(e.target.value)}
            className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
          />
          <input
            placeholder="Correction Reason (helps Qwen3 feedback learning)..."
            value={correctionReason}
            onChange={(e) => setCorrectionReason(e.target.value)}
            className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
          />
          <div className="grid grid-cols-2 gap-2 text-xs">
            <label className="block">
              <span className="text-slate-600 font-medium">Feedback Validation</span>
              <select
                value={feedbackValidationStatus}
                onChange={(e) => setFeedbackValidationStatus(e.target.value)}
                className="w-full mt-0.5 border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
              >
                <option value="validated">Validated (Eligible for Learning)</option>
                <option value="pending_validation">Pending Validation</option>
              </select>
            </label>
            <label className="block">
              <span className="text-slate-600 font-medium">Evaluation Split</span>
              <select
                value={datasetSplit}
                onChange={(e) => setDatasetSplit(e.target.value)}
                className="w-full mt-0.5 border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
              >
                <option value="train">Training Feedback</option>
                <option value="holdout_validation">Holdout Validation</option>
              </select>
            </label>
          </div>
          <textarea
            rows={2}
            placeholder="Review notes..."
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2"
          />

          <div className="grid grid-cols-2 gap-2">
            <button
              disabled={!isCompleted || Object.keys(boundaryErrors).length > 0}
              onClick={() => handleReviewAction("corrected")}
              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-blue-600 text-white text-xs font-semibold hover:bg-blue-700 disabled:opacity-40"
            >
              <Save className="w-4 h-4" /> Save Corrections
            </button>
            <button
              disabled={!isCompleted}
              onClick={() => handleReviewAction("approved")}
              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-40"
            >
              <CheckCircle2 className="w-4 h-4" /> Approve Results
            </button>
            <button
              disabled={!isCompleted}
              onClick={() => handleReviewAction("rejected")}
              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-red-600 text-white text-xs font-semibold hover:bg-red-700 disabled:opacity-40"
            >
              <XCircle className="w-4 h-4" /> Reject
            </button>
            <button
              disabled={analyzing}
              onClick={() => handleProcessNow(false)}
              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 bg-white text-navy-900 text-xs font-semibold hover:bg-slate-50 disabled:opacity-40"
            >
              <RefreshCw className={`w-4 h-4 ${analyzing ? "animate-spin" : ""}`} /> Reprocess
            </button>
          </div>
        </div>
      </div>

      {/* Transcript Viewer & AI Evidence */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-3">
          <h3 className="text-base font-semibold text-navy-900">Transcript & Classification Viewer</h3>
          {!report.transcript ? (
            <p className="text-sm text-slate-500">No transcript available yet.</p>
          ) : (
            <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
              {report.transcript.segments.map((seg) => {
                const edit = segmentEdits[seg.segment_index] || {};
                const activeLabel = edit.classification_label ?? seg.human_corrected_label ?? seg.classification_label ?? "main_explanation";
                const activeTopicNum = edit.assigned_topic_number ?? seg.assigned_topic_number ?? "";
                return (
                  <div
                    key={seg.id}
                    className="p-2.5 rounded-lg border border-slate-100 hover:bg-blue-50/40 flex flex-col gap-2"
                  >
                    <div className="flex items-start gap-3 cursor-pointer" onClick={() => seekTo(seg.start_time)}>
                      <span className="font-mono text-xs text-blue-600 shrink-0 pt-0.5">
                        {formatDuration(seg.start_time)}
                      </span>
                      <div className="flex-1">
                        <p className="text-sm text-navy-900">{seg.text}</p>
                        {seg.human_corrected_label && seg.human_corrected_label !== seg.classification_label && (
                          <p className="text-[11px] text-emerald-700 font-medium mt-0.5">
                            Original AI: {seg.classification_label} → Human Corrected: {seg.human_corrected_label}
                          </p>
                        )}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 pl-12 text-[11px]">
                      <select
                        value={activeLabel}
                        onChange={(e) =>
                          setSegmentEdits((prev) => ({
                            ...prev,
                            [seg.segment_index]: {
                              ...(prev[seg.segment_index] || { segment_index: seg.segment_index }),
                              classification_label: e.target.value,
                            },
                          }))
                        }
                        className="border border-slate-300 rounded px-2 py-0.5 bg-white text-slate-700 font-semibold"
                      >
                        {[
                          "greeting",
                          "welcome_message",
                          "teacher_introduction",
                          "learning_objectives",
                          "lesson_introduction",
                          "main_explanation",
                          "diagram_explanation",
                          "examples",
                          "questions",
                          "revision",
                          "summary",
                          "conclusion",
                          "outro",
                        ].map((lbl) => (
                          <option key={lbl} value={lbl}>{lbl}</option>
                        ))}
                      </select>
                      {topicsForm.length > 0 && (
                        <select
                          value={activeTopicNum}
                          onChange={(e) =>
                            setSegmentEdits((prev) => ({
                              ...prev,
                              [seg.segment_index]: {
                                ...(prev[seg.segment_index] || { segment_index: seg.segment_index }),
                                assigned_topic_number: e.target.value ? Number(e.target.value) : null,
                              },
                            }))
                          }
                          className="border border-slate-300 rounded px-2 py-0.5 bg-white text-slate-700"
                        >
                          <option value="">Map to Topic...</option>
                          {topicsForm.map((t) => (
                            <option key={t.topic_number} value={t.topic_number}>
                              Topic #{t.topic_number}: {t.title.slice(0, 28)}
                            </option>
                          ))}
                        </select>
                      )}
                      {seg.classification_reason && (
                        <span className="text-slate-400 truncate max-w-xs">{seg.classification_reason}</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="lg:col-span-5 bg-white border border-slate-200 rounded-xl p-5 shadow-sm space-y-4">
          <h3 className="text-base font-semibold text-navy-900">AI Evidence, Feedback Context & History</h3>
          {report.ai_evidence && (
            <div className="text-xs space-y-1 p-3 rounded-lg bg-blue-50/70 border border-blue-200">
              <p className="font-semibold text-navy-900">
                Feedback Learning: {report.ai_evidence.feedback_learning_enabled === false ? "Disabled" : "Active"} ({report.ai_evidence.feedback_examples_used || 0} example(s) supplied)
              </p>
              <p className="text-slate-600">
                Qwen3 Weights Modified: <strong>{report.ai_evidence.model_weights_modified ? "Yes" : "No (Base Weights Unchanged)"}</strong>
              </p>
              {(report.ai_evidence.feedback_corrections_applied || []).length > 0 && (
                <div className="pt-1 flex flex-wrap gap-1">
                  {report.ai_evidence.feedback_corrections_applied.map((fc) => (
                    <span key={fc.correction_id} className="px-2 py-0.5 rounded bg-white border border-blue-200 font-mono text-[10px]">
                      {fc.correction_id} ({fc.field_name}, score={fc.relevance_score})
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
          {report.validation_report && (
            <div className="text-xs space-y-1 p-3 rounded-lg bg-slate-50 border border-slate-200">
              <p className="font-semibold text-navy-900">
                Timeline Validation: {report.validation_report.is_valid ? "PASSED" : "ISSUES FOUND"}
              </p>
              <p className="text-slate-600">
                A/V Sync: {report.validation_report.av_synchronized ? "Synchronized" : "Drift Detected"}
              </p>
            </div>
          )}
          {report.revision_history?.length > 0 && (
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {report.revision_history.map((rev) => (
                <div key={rev.version_number} className="text-xs p-2.5 rounded-lg border border-slate-100 bg-slate-50">
                  <div className="flex justify-between font-semibold text-navy-900">
                    <span>v{rev.version_number} ({rev.actor_type})</span>
                    <span>{rev.actor_name}</span>
                  </div>
                  <p className="text-slate-500 mt-0.5">{rev.reason}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
