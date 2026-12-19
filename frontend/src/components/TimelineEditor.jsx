import React from "react";
import { formatDuration } from "../api/client";

export function TimelineEditor({ duration, boundaries, topics = [], sectionLabels = {}, currentTime = 0, onSeek }) {
  const total = Math.max(duration || 1, 1);
  const intro = boundaries?.intro;
  const main = boundaries?.main_content;
  const outro = boundaries?.outro;
  const introLabel = sectionLabels?.intro || "Introduction";
  const mainLabel = sectionLabels?.main_content || "Main Content";
  const outroLabel = sectionLabels?.outro || "Conclusion";

  const pct = (sec) => `${Math.min(100, Math.max(0, (sec / total) * 100))}%`;
  const widthPct = (s, e) => `${Math.min(100, Math.max(0, ((e - s) / total) * 100))}%`;

  const handleBarClick = (e) => {
    if (!onSeek) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    onSeek(ratio * total);
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between text-xs text-slate-600">
        <span className="font-semibold text-navy-900">Interactive Video Timeline</span>
        <span className="font-mono">
          Playhead: {formatDuration(currentTime)} / {formatDuration(total)}
        </span>
      </div>

      {/* Main structure bar */}
      <div
        onClick={handleBarClick}
        className="relative h-10 w-full bg-slate-100 rounded-lg border border-slate-200 overflow-hidden cursor-pointer select-none"
      >
        {intro && intro.duration > 0 && (
          <div
            style={{ left: pct(intro.start_time || 0), width: widthPct(intro.start_time || 0, intro.end_time || 0) }}
            title={`${introLabel}: ${formatDuration(intro.start_time)} - ${formatDuration(intro.end_time)}`}
            className="absolute top-0 bottom-0 bg-amber-400/80 border-r border-white flex items-center justify-center text-[11px] font-semibold text-amber-950 truncate px-1"
          >
            {introLabel}
          </div>
        )}
        {main && main.duration > 0 && (
          <div
            style={{ left: pct(main.start_time || 0), width: widthPct(main.start_time || 0, main.end_time || 0) }}
            title={`${mainLabel}: ${formatDuration(main.start_time)} - ${formatDuration(main.end_time)}`}
            className="absolute top-0 bottom-0 bg-blue-600/85 border-r border-white flex items-center justify-center text-[11px] font-semibold text-white truncate px-1"
          >
            {mainLabel}
          </div>
        )}
        {outro && outro.duration > 0 && (
          <div
            style={{ left: pct(outro.start_time || 0), width: widthPct(outro.start_time || 0, outro.end_time || 0) }}
            title={`${outroLabel}: ${formatDuration(outro.start_time)} - ${formatDuration(outro.end_time)}`}
            className="absolute top-0 bottom-0 bg-emerald-500/85 flex items-center justify-center text-[11px] font-semibold text-white truncate px-1"
          >
            {outroLabel}
          </div>
        )}

        {/* Topic markers */}
        {topics.map((t) => (
          <div
            key={t.topic_number}
            style={{ left: pct(t.start_time) }}
            title={`Topic ${t.topic_number}: ${t.title} (${formatDuration(t.start_time)})`}
            className="absolute top-0 bottom-0 w-0.5 bg-white/90 z-10"
          />
        ))}

        {/* Current Playhead */}
        <div
          style={{ left: pct(currentTime) }}
          className="absolute top-0 bottom-0 w-0.5 bg-red-600 z-20 pointer-events-none"
        />
      </div>

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-4 text-xs text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="w-3 h-3 rounded bg-amber-400 inline-block" /> {introLabel}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-3 h-3 rounded bg-blue-600 inline-block" /> {mainLabel}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-3 h-3 rounded bg-emerald-500 inline-block" /> {outroLabel}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-3 h-0.5 bg-red-600 inline-block" /> Playhead (click bar to seek)
        </span>
      </div>
    </div>
  );
}
