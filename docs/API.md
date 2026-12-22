# EduStamp AI REST API Documentation

Base URL: `/api/v1` (Interactive OpenAPI docs available at `/docs` and `/redoc`)

## Health
- `GET /health` — Service health check.

## Dashboard
- `GET /api/v1/dashboard/stats` — Dynamic PostgreSQL/SQLAlchemy aggregates:
  - Total, completed, pending, processing, failed, requiring review, and approved counts
  - Processing success rate & overall progress percentage
  - Recent activity logs, processing history, batch summaries, error statistics, and filter options.

## Videos & Reports
- `GET /api/v1/videos` — Paginated, searchable, filterable video list (`page`, `page_size`, `search`, `class_name`, `subject`, `language`, `processing_status`, `review_status`).
- `GET /api/v1/videos/{video_id}/report` — Full individual video analysis report (AI baseline boundaries, effective boundaries, topic-wise timestamps, transcript with word/segment timings, visual analysis, AI evidence, confidence score, validation checks, review history, and logs).
- `GET /api/v1/videos/{video_id}/stream` — Streams the original video file for HTML5 playback.
- `PATCH /api/v1/videos/{video_id}` — Update video educational metadata.
- `POST /api/v1/videos/{video_id}/process?sync=false&force_retranscribe=false` — Run or reprocess the 5-stage AI pipeline.
- `DELETE /api/v1/videos/{video_id}` — Remove a video record.

## Video Import System
- `POST /api/v1/imports/upload` — Multipart individual or bulk video upload (`MP4`, `MOV`, `MKV`, `AVI`, `WEBM`) with metadata.
- `POST /api/v1/imports/spreadsheet` — CSV or Excel (`.csv`, `.xlsx`, `.xls`) bulk metadata import.
- `POST /api/v1/imports/folder` — Scan and import a local directory recursively or shallowly.

## Batch & Worker Management
- `GET /api/v1/batches` — List all processing batches.
- `POST /api/v1/batches` — Create a batch with configurable `batch_size` and `worker_concurrency`.
- `POST /api/v1/batches/{batch_id}/start` — Dispatch up to `batch_size` jobs to Celery workers.
- `POST /api/v1/batches/{batch_id}/pause` — Pause pending/queued jobs in the batch.
- `POST /api/v1/batches/{batch_id}/resume` — Resume paused jobs.
- `POST /api/v1/batches/{batch_id}/retry-failed` — Reset and re-queue failed videos in the batch.
- `POST /api/v1/batches/{batch_id}/cancel-pending` — Cancel pending/queued/paused jobs.
- `GET /api/v1/batches/logs` — Query processing logs (`video_id`, `level`, `limit`).

## Human Verification & Corrections
- `POST /api/v1/reviews/videos/{video_id}` — Submit reviewer decision (`approved`, `rejected`, `corrected`, `reprocess_requested`) and manual boundary/topic corrections while preserving the original AI baseline and revision history.

## Exports
- `GET /api/v1/exports/excel?mode=completed|selected|failed|topics|all&video_ids=1,2` — Consolidated 3-sheet Excel workbook (`Video Summary`, `Topic Timestamps`, `Processing Status`).
- `GET /api/v1/exports/videos/{video_id}/excel` — Individual video Excel report.
- `GET /api/v1/exports/csv?mode=...` — CSV export.
- `GET /api/v1/exports/json?mode=...` — JSON export.
- `GET /api/v1/exports/videos/{video_id}/youtube` — YouTube-ready chapter timestamp description.

## Local AI Settings
- `GET /api/v1/settings/providers` — Active local-only configuration (`lm_studio`, `llama_cpp`, `rule_based`), Faster-Whisper/Silero VAD/FFmpeg runtime status, and local storage paths.
- `PUT /api/v1/settings/providers` — Update local transcription, LM Studio/llama.cpp localhost URLs, GGUF paths, and pipeline parameters (external/cloud hosts and cloud providers are rejected with HTTP 400).

## Accuracy Evaluation
- `POST /api/v1/evaluation/run` — Compare AI predictions against ground truth (50+ videos) to measure intro/main/outro error in seconds, topic boundary accuracy, and manual review percentage.
- `GET /api/v1/evaluation/sample-dataset` — Retrieve the 50-video ground truth evaluation template.

## Continuous Feedback Learning & Optional LoRA Prep (`100% Local`)
- `GET /api/v1/feedback/summary` — Counts (total, validated, pending, reused, category breakdown), SQLite DB size, Qwen3 model/version info, holdout accuracy snapshot, and separate statuses A–D (distinguishing contextual feedback learning from actual model weight fine-tuning).
- `GET /api/v1/feedback/corrections` — Paginated/filterable `user_corrections` list preserving both original AI predictions and human corrections.
- `PATCH /api/v1/feedback/corrections/{correction_id}` — Edit corrected value, reason, validation status, or train/holdout split without modifying `original_ai_prediction` or history.
- `POST /api/v1/feedback/corrections/{correction_id}/validate` — Mark a correction as validated.
- `POST /api/v1/feedback/corrections/{correction_id}/reject` — Mark a correction as rejected while preserving audit history.
- `POST /api/v1/feedback/corrections/detect-contradictions` — Scan and flag conflicting feedback entries.
- `PUT /api/v1/feedback/config` — Configure contextual feedback retrieval (`feedback_learning_enabled`, `feedback_max_examples`, `feedback_require_validated`).
- `POST /api/v1/feedback/preview-retrieval` — Preview relevant feedback matches for a candidate transcript and metadata.
- `POST /api/v1/feedback/evaluation/run` & `POST /api/v1/feedback/evaluation/auto-split` — Holdout accuracy evaluation (Original AI vs Corrected Ground Truth vs Post-Feedback Predictions).
- `GET /api/v1/feedback/lora/hardware-check` — Local CPU/RAM/disk/CUDA compatibility check before LoRA training.
- `POST /api/v1/feedback/lora/prepare-preview` & `POST /api/v1/feedback/lora/export` — Deduplicate, filter conflicts/incomplete rows, preview, manually approve, and export ChatML JSONL (`train.jsonl` + `validation.jsonl`) locally.
- `POST /api/v1/feedback/lora/train` — Safety-gated optional LoRA launcher (refuses unsafe runs on CPU-only / low-RAM machines without touching Qwen3 weights).
