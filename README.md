# EduStamp AI

**100% Local-Only Educational Video Timestamp Generator**

EduStamp AI is a **zero-cost, offline-capable Windows 10/11 application** built to analyze large educational video libraries (19,000+ videos) across **Hindi**, **English**, and **Hinglish** without cloud AI providers, paid APIs, or external subscriptions.

It independently probes each video, transcribes speech with word-level timestamps, classifies educational content, detects adaptive **Introduction**, **Main Content subdivisions (topics and subtopics)**, and **Outro** boundaries, supports human review with persistent SQLite feedback learning, and exports structured **Excel**, **CSV**, **JSON**, and **YouTube-ready** reports.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Problem Statement](#2-problem-statement)
3. [Key Features](#3-key-features)
4. [How EduStamp AI Works (Processing Pipeline)](#4-how-edustamp-ai-works-processing-pipeline)
5. [System Architecture](#5-system-architecture)
6. [Technology Stack](#6-technology-stack)
7. [Local AI Architecture](#7-local-ai-architecture)
8. [Primary AI — LM Studio + Qwen3 4B GGUF](#8-primary-ai--lm-studio--qwen3-4b-gguf)
9. [Secondary AI — llama.cpp](#9-secondary-ai--llamacpp)
10. [Fallback — Rule-Based Local Engine](#10-fallback--rule-based-local-engine)
11. [Speech Recognition & Multilingual Support](#11-speech-recognition--multilingual-support)
12. [Intro, Main Content Subdivisions & Outro Detection](#12-intro-main-content-subdivisions--outro-detection)
13. [Human Verification & Correction System](#13-human-verification--correction-system)
14. [Feedback Learning & Revision History](#14-feedback-learning--revision-history)
15. [Optional LoRA Dataset Preparation](#15-optional-lora-dataset-preparation)
16. [Database Architecture](#16-database-architecture)
17. [Excel & JSON Export System](#17-excel--json-export-system)
18. [Complete Project Folder Structure](#18-complete-project-folder-structure)
19. [Hardware & Software Requirements](#19-hardware--software-requirements)
20. [Installation on a New Windows 10/11 Machine](#20-installation-on-a-new-windows-1011-machine)
21. [Environment Configuration](#21-environment-configuration)
22. [Database Initialization & Migrations](#22-database-initialization--migrations)
23. [One-Click Application Startup](#23-one-click-application-startup)
24. [How to Use the Application](#24-how-to-use-the-application)
25. [Local Storage Structure](#25-local-storage-structure)
26. [Testing & Verification](#26-testing--verification)
27. [Troubleshooting](#27-troubleshooting)
28. [Privacy & Local-Only Security Policy](#28-privacy--local-only-security-policy)
29. [Known Limitations](#29-known-limitations)
30. [Future Development Goals](#30-future-development-goals)
31. [License](#31-license)

---

## 1. Project Overview

EduStamp AI combines a **FastAPI** backend, a **React + Vite + Tailwind CSS** dashboard, local media/speech processing (**FFmpeg**, **Silero VAD**, **Faster-Whisper**, **PySceneDetect**, **OpenCV**), and a strictly local LLM priority chain (**LM Studio + Qwen3 4B GGUF** → **llama.cpp** → **Rule-Based Local Engine**).

All videos, extracted audio, cached transcripts, analysis reports, logs, feedback records, and Excel exports stay on your local computer inside SQLite and configurable local folders.

---

## 2. Problem Statement

Large educational video catalogs contain thousands of lectures with varying lengths (from under a minute to multi-hour classes) and inconsistent structure:

- Opening intros vary from 0 seconds (direct teaching) to several minutes (greetings, teacher intro, recap, objectives, topic preview).
- Fixed timestamp rules (e.g., "skip first 30 seconds") misclassify teaching content or leave gaps.
- Cloud transcription/LLM APIs add recurring cost and require uploading private video content externally.
- Manual timestamping at 19,000-video scale is slow, inconsistent, and error-prone.

EduStamp AI solves this by analyzing each video **independently and locally** using transcript timestamps as the primary temporal anchor, combining semantic classification with supporting audio/visual cues, and capturing human corrections in SQLite to improve future analyses without paid APIs.

---

## 3. Key Features

| Area | Capabilities |
| :--- | :--- |
| **Video Import** | Individual/bulk uploads (`MP4`, `MOV`, `MKV`, `AVI`, `WEBM`), CSV/Excel metadata import, and local folder scanning. |
| **Catalog Management** | Server-side paginated table (built for 19,000+ records), search & filters (`class`, `subject`, `language`, `processing_status`, `review_status`), single and **bulk delete** (preserving original source files on disk by default). |
| **Multilingual Speech AI** | Local **Faster-Whisper** transcription with word-level timestamps, automatic **Hindi**, **English**, and **Hinglish** detection, and Urdu script suppression. |
| **Adaptive Segmentation** | Independent detection of **Introduction**, contiguous **Main Content topic subdivisions**, and **Outro** without fixed duration rules. |
| **Flexible Timestamps** | Adaptive `MM:SS` (`< 1 hour`) and `HH:MM:SS` (`>= 1 hour`) display and editing, supporting optional fractional seconds while storing numeric seconds internally. |
| **Human Verification** | Side-by-side original AI vs. effective corrected boundaries, per-boundary confidence & evidence chips, interactive timeline, metadata & segment label editing, and immutable revision history. |
| **Feedback Learning Centre** | Persistent `user_corrections` table, contextual top-K retrieval for Qwen3 prompts, contradiction detection, validation queue, holdout A/B evaluation (`"Not enough data"` guard), and 4 explicit lifecycle statuses distinguishing feedback learning from actual model weight training. |
| **Optional LoRA Prep** | Hardware compatibility check, deduplication, conflict/incomplete filtering, JSONL preview, manual approval, and local `train.jsonl` / `validation.jsonl` export. |
| **Exports** | 4-sheet Excel workbook (`Video Summary`, `Section Breakdown`, `Topic Timestamps`, `Processing Status`), CSV, JSON, individual video Excel report, and YouTube-ready chapter descriptions. |
| **Batch Processing** | Batch creation, start/pause/resume/retry-failed/cancel-pending controls, background job tracking, speed & ETA metrics, and persisted processing logs. |

---

## 4. How EduStamp AI Works (Processing Pipeline)

Every video is processed independently through the pipeline implemented in `backend/app/services/pipeline/orchestrator.py`:

```mermaid
flowchart TD
    A["Video Input (Upload / CSV / Excel / Local Folder)"] --> B["Media Metadata Probe (FFmpeg / ffprobe)"]
    B --> C["FFmpeg Audio Extraction (16 kHz Mono WAV)"]
    C --> D["Silero VAD Speech & Silence Detection"]
    D --> E["Faster-Whisper Transcription (Word-Level Timestamps + Language Detection)"]
    E --> F{"Cached Transcript Valid?"}
    F -- "Yes" --> G["Load Persisted Transcript"]
    F -- "No" --> H["Save Transcript JSON & SQLite Segments"]
    G --> I["Feedback Learning Retrieval (Top-K Relevant Local Corrections)"]
    H --> I
    I --> J["Transcript Classification (LM Studio -> llama.cpp -> Rule-Based)"]
    J --> K["PySceneDetect + OpenCV Keyframe Analysis (Supporting Visual Evidence)"]
    K --> L["Adaptive Boundary Detection (Intro / Main Content / Outro)"]
    L --> M["Main Content Topic/Subtopic Segmentation (Overlapping Windows)"]
    M --> N["Timeline Validation (Bounds, Ordering, Contiguity, A/V Sync)"]
    N --> O["SQLite Storage + Local JSON Report + Logs"]
    O --> P["Excel / CSV / JSON / YouTube Exports"]
    O --> Q["Human Verification & Corrections (Preserves AI Baseline)"]
    Q --> R["user_corrections Table (Contextual Feedback Learning)"]
    R -. "Retrieved in Future Analyses" .-> I
```

### Stage-by-Stage Roles

1. **Media Metadata & Audio Extraction (`ffmpeg_service.py`)**: Probes actual duration, FPS, resolution, and audio track, then extracts mono 16 kHz WAV locally via FFmpeg (bundled via `imageio-ffmpeg` or system FFmpeg).
2. **Silero Voice Activity Detection (`vad_service.py`)**: Runs local neural Silero VAD (via Faster-Whisper's ONNX model) supplemented by FFmpeg `silencedetect` to measure speech/silence intervals.
3. **Speech Transcription (`transcription.py`)**: Loads WAV via Python `wave` + NumPy (avoiding PyAV metadata errors), runs Faster-Whisper locally with word-level timestamps, detects Hindi/English/Hinglish, and suppresses Perso-Arabic/Urdu token IDs. Completed transcripts are cached in SQLite and `storage/transcripts/`.
4. **Feedback Retrieval (`feedback_learning_engine.py`)**: When enabled, retrieves up to `feedback_max_examples` (default `5`) relevant non-rejected, non-contradictory `train` corrections matching language, medium, class, subject, topic, duration, and transcript keywords—never loading the whole database into prompts.
5. **Semantic Classification (`llm_classifier.py`)**: Classifies segments via the local LLM priority chain (**LM Studio** → **llama.cpp** → **Rule-Based**) using low temperature (`0.05`) and automatic JSON retry (`max_retries=2`).
6. **Visual Analysis (`scene_service.py`, `vision_analyzer.py`)**: Extracts scene cuts and keyframes using PySceneDetect + OpenCV brightness/contrast/edge-density/motion metrics strictly as supporting evidence.
7. **Boundary & Topic Detection (`boundary_detector.py`, `llm_classifier.py`)**: Anchors boundaries primarily to Faster-Whisper word/segment timestamps, handles multi-section/extended intros and absent intros/outros, divides Main Content into contiguous topics (with overlapping sliding windows for long lectures), and computes per-boundary confidence + evidence.
8. **Validation (`validator.py`)**: Verifies `start < end`, bounds within measured duration, zero overlaps, zero gaps, and audio/video synchronization. Uncertain results are flagged for manual review.
9. **Persistence & Review (`orchestrator.py`, `review_service.py`)**: Saves immutable AI baselines, effective active boundaries, revision history, JSON report artifacts, and processing logs.

---

## 5. System Architecture

```mermaid
flowchart LR
    subgraph UI["Frontend (React 18 + Vite + Tailwind CSS, Port 5173)"]
        Dash["Dashboard & KPIs"]
        Cat["Video Catalog & Bulk Actions"]
        Rep["Video Report & MM:SS / HH:MM:SS Editor"]
        Bat["Batch Processing"]
        Eval["Accuracy Evaluation"]
        FBC["Feedback & Learning Centre"]
        Set["Local AI Settings"]
    end

    subgraph API["Backend (FastAPI + Uvicorn, Port 8000)"]
        Routes["REST API (/api/v1/*)"]
        Orch["5-Stage Pipeline Orchestrator"]
        FBE["Feedback Learning & LoRA Prep"]
        Exp["Pandas + OpenPyXL Exporter"]
    end

    subgraph LocalAI["100% Local Inference & Media Tools"]
        FF["FFmpeg + imageio-ffmpeg"]
        VAD["Silero VAD"]
        FW["Faster-Whisper (CPU / CUDA)"]
        CV["PySceneDetect + OpenCV"]
        LMS["1. LM Studio (127.0.0.1:1234)"]
        LCPP["2. llama.cpp (127.0.0.1:8080)"]
        RB["3. Rule-Based Engine (Built-In)"]
    end

    subgraph Storage["Local Persistence"]
        DB["SQLite (edustamp_dev.db) / Optional PostgreSQL"]
        FS["./storage (videos, audio, transcripts, frames, reports, logs, exports, training_datasets)"]
    end

    UI <-->|"HTTP Proxy /api/v1"| Routes
    Routes --> Orch
    Routes --> FBE
    Routes --> Exp
    Orch --> FF
    Orch --> VAD
    Orch --> FW
    Orch --> CV
    Orch --> LMS
    LMS -. "if unavailable" .-> LCPP
    LCPP -. "if unavailable" .-> RB
    Orch --> DB
    Orch --> FS
    FBE --> DB
    Exp --> DB
```

---

## 6. Technology Stack

All dependencies below are verified directly against `backend/requirements.txt` and `frontend/package.json`:

| Layer | Technology | Role in EduStamp AI |
| :--- | :--- | :--- |
| **Backend Framework** | Python 3.10+, FastAPI, Uvicorn | REST API, pipeline orchestration, background execution, OpenAPI `/docs` |
| **Validation / Settings** | Pydantic, pydantic-settings, HTTPX | Request/response schemas, `.env` loading, localhost LLM HTTP calls |
| **Frontend** | React 18.3.1, Vite, JavaScript, Tailwind CSS 3.4.15, Lucide React 0.460.0 | Responsive SPA dashboard, video player, timeline editor, Feedback Centre |
| **Media & Vision** | FFmpeg (`imageio-ffmpeg`), OpenCV (`opencv-python-headless`), PySceneDetect (`scenedetect`), NumPy | Media probing, WAV extraction, scene detection, keyframe analysis |
| **Audio & Speech AI** | Silero VAD (bundled via `faster-whisper`), Faster-Whisper (optional commented `whisperx`) | Neural speech/silence detection, local transcription, word-level timestamps |
| **Local LLM** | LM Studio + Qwen3 4B GGUF (primary), `llama.cpp` (secondary), built-in Rule-Based engine (fallback) | Transcript classification, semantic topic/subtopic generation |
| **Database & Migrations** | SQLite (default), SQLAlchemy 2.0, Alembic (optional commented `psycopg[binary]` for PostgreSQL) | Persistent catalog, AI baselines, corrections, logs, versioned migrations |
| **Exports & Data** | Pandas, OpenPyXL | 4-sheet Excel workbooks, CSV/JSON/YouTube exports, spreadsheet imports |
| **Optional Queue** | Optional commented `celery` + `redis` in `requirements.txt` | Distributed worker option; local runner handles execution without Redis |
| **Testing** | Pytest, pytest-asyncio | Automated unit, integration, migration, and pilot tests |

---

## 7. Local AI Architecture

EduStamp AI enforces a strict **zero-cloud, localhost-only** LLM chain configured via `LOCAL_AI_PRIORITY` (default: `lm_studio,llama_cpp,rule_based`) and editable in **Local AI Settings**:

1. **Primary:** `lm_studio` (`http://127.0.0.1:1234`, default model `qwen3-4b`)
2. **Secondary:** `llama_cpp` (`http://127.0.0.1:8080`, default model `qwen3-4b-instruct-q4_k_m.gguf`, or optional `LLAMA_CPP_MODEL_PATH`)
3. **Fallback:** `rule_based` (built-in deterministic multilingual engine; requires zero extra servers or downloads)

All LLM calls pass through `backend/app/services/ai/local_llm_manager.py`, which strips Qwen3 `<think>...</think>` blocks, parses strict JSON, runs **low-temperature (`0.05`)** inference, and performs **up to 2 automatic retries** if a local model outputs malformed JSON.

---

## 8. Primary AI — LM Studio + Qwen3 4B GGUF

- Runs via LM Studio's local OpenAI-compatible HTTP endpoint (`/v1/models`, `/v1/chat/completions`) on `http://127.0.0.1:1234` (URLs ending with `/v1` are normalized automatically).
- Auto-selects a loaded Qwen model matching `llm_model` if multiple models are available.
- Model name is configurable in **Local AI Settings** (e.g., `qwen3-4b` on 12 GB RAM CPU laptops; larger local models like `qwen3-8b` or `qwen3-14b` can be configured on higher-RAM/GPU machines).

---

## 9. Secondary AI — llama.cpp

- Activates automatically when LM Studio is unreachable and `llama_cpp` is in `LOCAL_AI_PRIORITY`.
- Supports either a running `llama-server` on `http://127.0.0.1:8080` or an optional direct local GGUF file path (`LLAMA_CPP_MODEL_PATH`) if `llama-cpp-python` is installed separately.

---

## 10. Fallback — Rule-Based Local Engine

- Always ready locally with zero setup.
- Activates automatically if neither LM Studio nor `llama.cpp` is running, or when explicitly selected in **Local AI Settings**.
- Uses multilingual regex patterns (English, Hindi Devanagari, and Hinglish) for intro/teaching/topic/outro detection and flags uncertain boundaries for manual review rather than pretending an LLM ran.

---

## 11. Speech Recognition & Multilingual Support

- **Engine:** Faster-Whisper (`WHISPER_MODEL_SIZE=base` default; selectable `tiny`, `base`, `small`, `medium`, `large-v3` in UI).
- **Compute:** Auto-detects NVIDIA CUDA (`float16`) via `ctranslate2`; falls back cleanly to CPU (`int8`).
- **Supported Languages:** **Hindi** (Devanagari), **English**, and **Hinglish** (mixed Hindi + English).
- **Anti-Urdu Protection:** Identifies and suppresses Perso-Arabic/Urdu token IDs inside Whisper (`_get_urdu_suppress_token_ids`) and normalizes labels/titles via `language_utils.py`.
- **Localized Section Labels:** Outputs Hindi (`परिचय`, `मुख्य विषय`, `निष्कर्ष`, `विषय 1`) or English (`Introduction`, `Main Content`, `Conclusion`, `Topic 1`) labels matching each video's detected language.

---

## 12. Intro, Main Content Subdivisions & Outro Detection

- **Introduction Detection (`llm_classifier.py`, `boundary_detector.py`):**
  - Recognizes `greeting`, `welcome_message`, `teacher_introduction`, `previous_recap`, `learning_objectives`, `topic_preview`, and `lesson_introduction`.
  - No fixed 15s/30s/60s rule: supports very short intros (including word-level splits after brief opening greetings `>= 1.0s`), multi-section intros, extended intros (`> 50%` flagged `uncertain` for review), and direct teaching (`Not detected`).
- **Main Content Subdivision (`llm_classifier.py`):**
  - Identifies transitions across definitions, formulas, derivations, examples, numerical problems, exercises, and linguistic topic shifts—never arbitrary fixed chunks or isolated scene cuts.
  - Uses **overlapping sliding windows** (`chunk_size = 100`, `overlap = 8` segments) for long/multi-hour lectures so topics are not cut at window boundaries.
  - Guarantees contiguous, gap-free, overlap-free timestamps (`topics[i].end_time == topics[i+1].start_time`) and deduplicates active topic inserts in `orchestrator.py`.
- **Outro Detection (`llm_classifier.py`, `boundary_detector.py`):**
  - Detects `summary`, `homework`, trailing `revision`, `conclusion`, and `outro` (goodbyes, next-lecture notes, CTAs).
  - Protects final numerical solutions and derivations (`is_active_problem_solving`) from being misclassified as outro.
  - Marks absent outros as `Not detected` (`None`) instead of inventing trailing timestamps.
- **Per-Boundary Diagnostics:** Every section returns `detection_status`, `confidence`, `uncertain`, and supporting `evidence` chips displayed on the video report page.

---

## 13. Human Verification & Correction System

Open any video report (`Videos & Timestamps` → `View Report`) to:

- Play the original video alongside an interactive seekable timeline.
- Inspect **Detected Video Structure** cards (Intro, Main Content, Outro) with confidence percentages, `Uncertain — verify` tags, and supporting evidence.
- Edit all 6 boundary timestamps using **adaptive `MM:SS` (`< 1 hr`) or `HH:MM:SS` (`>= 1 hr`)** format (optional fractional seconds allowed), validated against video duration and start/end order before saving as numeric seconds.
- Edit topic titles, start/end times, metadata (`class`, `subject`, `chapter`, `language`, `medium`), transcript segment classification labels, and transcript-to-topic mappings.
- Save as **Corrected**, **Approved**, **Rejected**, or **Reprocess** without ever overwriting the original AI baseline (`AnalysisReport.intro_*`, `main_content_*`, `outro_*`, and AI `Timestamp`/`Topic` rows remain preserved).

---

## 14. Feedback Learning & Revision History

Implemented in `backend/app/services/ai/feedback_learning_engine.py`, `backend/app/services/review_service.py`, `backend/app/services/evaluation/feedback_evaluator.py`, and `frontend/src/pages/FeedbackLearningPage.jsx`:

- **Automatic Capture:** Every dashboard correction writes structured rows directly into SQLite `user_corrections` (no Excel edit required), preserving `original_ai_prediction`, `corrected_value`, timestamps, metadata, transcript excerpt, reason, model name/version, `validation_status`, `dataset_split`, and `edit_history`.
- **Contextual Retrieval:** Future analyses retrieve up to `feedback_max_examples` relevant `train` corrections ranked by language, medium, class, subject, topic keywords, transcript keyword overlap, duration similarity, and validation status (`validated` prioritized over `pending_validation`; rejected/contradictory/holdout rows excluded).
- **Prompt Guardrails:** Curated examples instruct Qwen3 to analyze the current Whisper transcript independently and never blindly copy timestamps from past videos.
- **Holdout Evaluation:** Isolates `holdout_validation` from `train` feedback, verifies zero leakage, compares Original AI vs. Post-Feedback metrics (class, subject, topic, language, medium, boundary error, intro/outro detection, P/R/F1), and displays `"Not enough data"` when holdout sample count is below `min_samples`.
- **Clear Lifecycle Statuses (`A–D`):**
  - **A. Feedback Saved**
  - **B. Feedback Used in Future Analysis**
  - **C. Fine-Tuning Dataset Prepared**
  - **D. Actual Model Fine-Tuning Completed** (explicitly displays `"Not Trained — Base Qwen3 Weights Unchanged"` unless a verified fine-tuning run completes).

---

## 15. Optional LoRA Dataset Preparation

Implemented in `backend/app/services/ai/lora_training_prep.py`:

- **Hardware Compatibility Check:** Inspects real CPU cores, physical/available RAM (via Windows `GlobalMemoryStatusEx`), free disk space, NVIDIA CUDA availability, and optional libraries (`torch`, `transformers`, `peft`, `datasets`, `accelerate`, `bitsandbytes`).
- **Dataset Cleaning & Preview:** Deduplicates validated records, excludes unresolved conflicts and incomplete rows, separates `train` vs. `holdout_validation`, and previews ChatML JSONL records.
- **Manual Approval Required:** Export (`train.jsonl`, `validation.jsonl`, `manifest.json`) into `storage/training_datasets/` is blocked unless `approved_by_user=true`.
- **Safety Guardrail:** Automatic training is disabled by default; on CPU-only / `< 16 GB RAM` / non-CUDA machines, `POST /api/v1/feedback/lora/train` safely blocks local training and recommends exporting JSONL for future GPU training without modifying active Qwen3 weights.

---

## 16. Database Architecture

Default database: **SQLite** (`backend/edustamp_dev.db`). Optional local PostgreSQL upgrade via `DATABASE_URL`.

Managed with **SQLAlchemy 2.0** and **Alembic** migrations:

- `0001_initial_schema.py` — Core catalog, jobs, logs, transcripts, timestamps, topics, reports, reviews, revision history, provider settings.
- `0002_local_only_lmstudio.py` — Local-only LM Studio and `llama.cpp` configuration columns.
- `0003_feedback_learning_system.py` — `videos.medium`, `transcript_segments.human_corrected_label`, `transcript_segments.assigned_topic_number`, and tables `user_corrections`, `feedback_applications`, `fine_tuning_datasets`.

| Table | Purpose |
| :--- | :--- |
| `video_batches` | Batch processing groups and concurrency settings |
| `videos` | Video catalog, metadata, duration, status, review state |
| `processing_jobs` | Per-video job lifecycle, stage progress, retries, runtime |
| `processing_logs` | Timestamped stage logs and errors |
| `transcripts` | Cached Whisper transcripts, language, VAD silence intervals |
| `transcript_segments` | Segment/word timestamps, AI labels, `human_corrected_label`, topic assignment |
| `timestamps` | Boundary rows (`ai` vs. `human_corrected`, active flag) |
| `topics` | Main Content topic/subtopic chapters (`ai` vs. `human_corrected`) |
| `analysis_reports` | Immutable AI baseline + effective boundaries, validation & AI evidence JSON |
| `reviews` | Human review decisions and snapshots |
| `timestamp_revision_history` | Immutable versioned history of AI & human timestamp changes |
| `ai_provider_configurations` | Local inference priority, localhost URLs, model names, pipeline parameters |
| `user_corrections` | Structured persistent feedback corrections preserving original AI outputs |
| `feedback_applications` | Audit log of which past corrections were injected into which analyses |
| `fine_tuning_datasets` | Metadata & status of manually approved LoRA JSONL exports |

---

## 17. Excel & JSON Export System

Implemented in `backend/app/services/exports/exporter.py`:

- **4-Sheet Excel Workbook** (`/api/v1/exports/excel?mode=completed|selected|failed|all` and per-video `/api/v1/exports/videos/{video_id}/excel`):
  1. **`Video Summary`** — One row per video with effective (human-corrected if edited) Intro, Main Content, Outro boundaries, duration, language, confidence, and review status (`Not Present` when absent).
  2. **`Section Breakdown`** — Separate row per section with columns: `Video Name`, `Video ID`, `Section Type` (`INTRO` / `MAIN CONTENT` / `OUTRO`), `Topic Title`, `Start Time`, `End Time`, `Duration`, `AI Confidence`.
  3. **`Topic Timestamps`** — Deduplicated Main Content subdivisions (`Video ID`, `Video Name`, `Topic Number`, `Topic Title`, `Start Time`, `End Time`, `Duration`, `Description`).
  4. **`Processing Status`** — Job status, date, duration, error message, and review flag.
- **Additional Formats:** CSV (`/api/v1/exports/csv`), JSON (`/api/v1/exports/json`), and YouTube-ready chapter descriptions (`/api/v1/exports/videos/{video_id}/youtube`).
- Adaptive timestamp formatting outputs `MM:SS` for `< 1 hour` and `HH:MM:SS` for `>= 1 hour`.

---

## 18. Complete Project Folder Structure

Generated from the actual repository (excluding generated folders such as `node_modules`, `.venv`, `__pycache__`, `dist`, and `storage` contents):

```text
timestamp tool/
├── .env.example                      # Sample local-only environment configuration
├── .gitattributes
├── .gitignore
├── README.md                         # Project documentation
├── docker-compose.yml                # Optional Docker setup
├── start_edustamp.bat                # One-click Windows setup, migration & startup script
├── docs/
│   └── API.md                        # REST API endpoint reference
├── samples/
│   ├── sample_export_output.xlsx     # Sample Excel export
│   ├── sample_ground_truth_50.json   # 50-video ground-truth evaluation template
│   ├── sample_videos_import.csv      # Sample CSV bulk import
│   └── sample_videos_import.xlsx     # Sample Excel bulk import
├── backend/
│   ├── Dockerfile
│   ├── alembic.ini
│   ├── requirements.txt              # Python dependencies
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   │       ├── 0001_initial_schema.py
│   │       ├── 0002_local_only_lmstudio.py
│   │       └── 0003_feedback_learning_system.py
│   ├── app/
│   │   ├── main.py                   # FastAPI entry point & startup recovery
│   │   ├── api/routes/
│   │   │   ├── dashboard.py          # KPI stats, speed, ETA, logs
│   │   │   ├── evaluation.py         # 50-video accuracy evaluation API
│   │   │   ├── exports.py            # Excel / CSV / JSON / YouTube export API
│   │   │   ├── feedback.py           # Feedback & Learning Centre + LoRA prep API
│   │   │   ├── imports.py            # Upload, CSV/Excel & folder import API
│   │   │   ├── jobs.py               # Batch control & logs API
│   │   │   ├── reviews.py            # Human verification & correction API
│   │   │   ├── settings.py           # Local AI settings API
│   │   │   └── videos.py             # Catalog, report, stream, process, delete & bulk delete
│   │   ├── core/
│   │   │   ├── config.py             # Pydantic settings & local storage paths
│   │   │   ├── database.py           # SQLAlchemy engine & SQLite foreign key setup
│   │   │   ├── exceptions.py         # LocalOnlyPolicyError & custom exceptions
│   │   │   └── security.py           # Extension checks, hashing, filename sanitization
│   │   ├── models/
│   │   │   ├── analysis.py           # Transcript, Segment, Timestamp, Topic, AnalysisReport
│   │   │   ├── feedback.py           # UserCorrection, FeedbackApplication, FineTuningDatasetRecord
│   │   │   ├── review.py             # Review, TimestampRevisionHistory
│   │   │   ├── settings.py           # AIProviderConfiguration
│   │   │   └── video.py              # Video, VideoBatch, ProcessingJob, ProcessingLog
│   │   ├── schemas/                  # Pydantic request/response schemas
│   │   ├── services/
│   │   │   ├── importer.py
│   │   │   ├── review_service.py     # Baseline-preserving review & auto feedback capture
│   │   │   ├── storage.py            # Local filesystem storage adapter
│   │   │   ├── ai/
│   │   │   │   ├── feedback_learning_engine.py
│   │   │   │   ├── language_utils.py
│   │   │   │   ├── llm_classifier.py
│   │   │   │   ├── local_llm_manager.py
│   │   │   │   ├── lora_training_prep.py
│   │   │   │   ├── provider_registry.py
│   │   │   │   ├── transcription.py
│   │   │   │   └── vision_analyzer.py
│   │   │   ├── evaluation/
│   │   │   │   ├── evaluator.py
│   │   │   │   └── feedback_evaluator.py
│   │   │   ├── exports/
│   │   │   │   └── exporter.py
│   │   │   ├── media/
│   │   │   │   ├── ffmpeg_service.py
│   │   │   │   ├── scene_service.py
│   │   │   │   └── vad_service.py
│   │   │   └── pipeline/
│   │   │       ├── boundary_detector.py
│   │   │       ├── orchestrator.py
│   │   │       └── validator.py
│   │   └── workers/
│   │       ├── celery_app.py         # Optional Celery/Redis integration
│   │       ├── local_runner.py       # Built-in local background runner
│   │       └── tasks.py
│   ├── scripts/
│   │   └── generate_samples.py
│   └── tests/
│       ├── conftest.py
│       ├── test_20_video_local_pilot.py
│       ├── test_adaptive_intro_and_timestamps.py
│       ├── test_e2e_pipeline_and_migrations.py
│       ├── test_feedback_learning_system.py
│       ├── test_language_timestamps.py
│       ├── test_local_only_policy.py
│       ├── test_phase1_2_models_imports.py
│       ├── test_phase3_ffmpeg_media.py
│       ├── test_phase4_5_6_ai_pipeline.py
│       ├── test_phase7_8_boundaries_topics.py
│       ├── test_phase9_10_reviews_exports.py
│       ├── test_phase11_12_batches_eval.py
│       └── test_segmentation_engine_v2.py
└── frontend/
    ├── Dockerfile
    ├── index.html
    ├── package.json
    ├── postcss.config.js
    ├── tailwind.config.js
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── index.css
        ├── main.jsx
        ├── api/client.js             # REST client & adaptive MM:SS / HH:MM:SS helpers
        ├── components/
        │   ├── ExportMenu.jsx
        │   ├── ImportModal.jsx
        │   ├── Layout.jsx
        │   ├── StatCard.jsx
        │   ├── StatusBadge.jsx
        │   ├── TimelineEditor.jsx
        │   └── VideoTable.jsx
        └── pages/
            ├── BatchesPage.jsx
            ├── DashboardPage.jsx
            ├── EvaluationPage.jsx
            ├── FeedbackLearningPage.jsx
            ├── SettingsPage.jsx
            ├── VideoReportPage.jsx
            └── VideosPage.jsx
```

---

## 19. Hardware & Software Requirements

### Minimum (CPU-Only Operation — Mandatory Components + Rule-Based or Qwen3 4B)
- **OS:** Windows 10 or Windows 11 (64-bit)
- **CPU:** 4 logical cores (e.g., Intel Core i5/i7)
- **RAM:** 8–12 GB minimum (8 GB works with Faster-Whisper `base` + Rule-Based; 12 GB can run Qwen3 4B Q4 lightly depending on free RAM)
- **Disk:** 10+ GB free (more required for video libraries, audio WAVs, and local LLM GGUF weights)

### Recommended (Faster Local LLM & Batch Throughput)
- **RAM:** 16–32 GB (required for comfortable Qwen3 8B/14B or local LoRA training)
- **GPU:** NVIDIA CUDA GPU (8 GB+ VRAM for `faster-whisper` `float16` and faster Qwen3 inference; 16 GB+ VRAM for practical LoRA fine-tuning)

---

## 20. Installation on a New Windows 10/11 Machine

> **Internet Note:** Initial software installation (`Python`, `Node.js`, `Git`, pip/npm packages) and one-time model downloads (`Faster-Whisper`, optional `Qwen3 4B GGUF`) require internet access. Once prepared, actual video processing runs offline.

### Step 1–4: Mandatory Prerequisites (PowerShell)

```powershell
# Install Python, Node.js LTS, and Git (or download official installers)
winget install Python.Python.3.12
winget install OpenJS.NodeJS.LTS
winget install Git.Git

# Optional: system FFmpeg (note: imageio-ffmpeg is already bundled via requirements.txt)
winget install Gyan.FFmpeg
```

Restart PowerShell after installation, then verify:

```powershell
python --version
node --version
npm --version
git --version
```

### Step 5: Clone the Repository

```powershell
git clone https://github.com/pratham626/edu-ai-timestamp.git
cd edu-ai-timestamp
```

### Step 6–8: Python Backend Setup *(Mandatory)*

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
cd ..
```

### Step 9: React Frontend Setup *(Mandatory)*

```powershell
cd frontend
npm install
cd ..
```

### Step 10–11: Create `.env` & Configure SQLite *(Mandatory)*

```powershell
Copy-Item .env.example .env
```

Default `DATABASE_URL` in `.env.example` uses local SQLite (`sqlite:///./edustamp_dev.db`).

### Step 12: Pre-Download Faster-Whisper Model *(Recommended for Offline Prep)*

```powershell
cd backend
.\.venv\Scripts\python.exe -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
cd ..
```

### Step 13–15: LM Studio + Qwen3 4B GGUF Setup *(Optional — Primary Local LLM)*

1. Download and install **LM Studio** for Windows.
2. Search for and download a **Qwen3 4B GGUF** model (e.g., Q4 quantized).
3. Open **Local Server** in LM Studio, select the downloaded model, and start the server on port **`1234`** (`http://127.0.0.1:1234`).
4. Confirm EduStamp AI detects it under **Local AI Settings** → **Refresh Local Status**.

### Step 16: llama.cpp Setup *(Optional — Secondary Local LLM)*

Run `llama-server` pointing to a local GGUF model on port **`8080`**:

```powershell
llama-server -m C:\Models\qwen3-4b-instruct-q4_k_m.gguf --port 8080
```

Alternatively, install `llama-cpp-python` separately and set `LLAMA_CPP_MODEL_PATH` in `.env` or **Local AI Settings**.

### Step 17: Run Database Migrations *(Mandatory)*

```powershell
cd backend
.\.venv\Scripts\alembic.exe upgrade head
cd ..
```

### Step 18: Start the Application *(One-Click or Manual)*

**One-click:**

```cmd
start_edustamp.bat
```

**Manual (two PowerShell terminals):**

```powershell
# Terminal 1 — Backend (http://127.0.0.1:8000)
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

```powershell
# Terminal 2 — Frontend (http://localhost:5173)
cd frontend
npm run dev -- --port 5173
```

### Step 19–20: Run Tests & Build Frontend

```powershell
# Backend tests
cd backend
.\.venv\Scripts\pytest.exe -v

# Frontend production build
cd ..\frontend
npm run build
```

---

## 21. Environment Configuration

Key variables from `.env.example`:

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `LOCAL_AI_PRIORITY` | `lm_studio,llama_cpp,rule_based` | Local inference priority order |
| `LM_STUDIO_BASE_URL` | `http://127.0.0.1:1234` | LM Studio localhost URL |
| `LM_STUDIO_MODEL` | `qwen3-4b` | Preferred LM Studio model ID |
| `LLAMA_CPP_BASE_URL` | `http://127.0.0.1:8080` | `llama.cpp` server localhost URL |
| `LLAMA_CPP_MODEL` | `qwen3-4b-instruct-q4_k_m.gguf` | Preferred `llama.cpp` model name |
| `LLAMA_CPP_MODEL_PATH` | *(empty)* | Optional direct local `.gguf` file path |
| `DATABASE_URL` | `sqlite:///./edustamp_dev.db` | SQLite path or optional PostgreSQL URI |
| `LOCAL_STORAGE_PATH` | `./storage` | Root folder for local artifacts |
| `VIDEOS_DIR`, `AUDIO_DIR`, `TRANSCRIPTS_DIR`, `REPORTS_DIR`, `LOGS_DIR`, `FRAMES_DIR`, `EXPORTS_DIR`, `TRAINING_DATASETS_DIR` | Subfolders under `./storage` | Custom per-artifact local folder overrides |
| `TRANSCRIPTION_PROVIDER` | `faster-whisper` | Local speech engine |
| `WHISPER_MODEL_SIZE` | `base` | `tiny` / `base` / `small` / `medium` / `large-v3` |
| `WHISPER_DEVICE` | `auto` | `auto` / `cpu` / `cuda` |
| `WHISPER_COMPUTE_TYPE` | `auto` | Whisper compute precision |
| `DEFAULT_BATCH_SIZE` | `25` | Videos dispatched per batch |
| `DEFAULT_WORKER_CONCURRENCY` | `2` | Parallel local workers |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins |

---

## 22. Database Initialization & Migrations

- `start_edustamp.bat` automatically runs `.\.venv\Scripts\alembic.exe upgrade head` inside `backend/`.
- On startup, FastAPI's lifespan hook (`backend/app/main.py`) also runs `Base.metadata.create_all`, recovers any orphaned `queued`/`running` jobs back to `pending`, and applies safe column checks on existing SQLite databases.

---

## 23. One-Click Application Startup

Double-click **`start_edustamp.bat`** or run it from Command Prompt. It:

1. Copies `.env.example` to `.env` if missing.
2. Creates `backend\.venv` and installs `backend\requirements.txt` if missing.
3. Runs `npm install` in `frontend\` if `node_modules` is missing.
4. Runs `alembic upgrade head`.
5. Starts FastAPI on **`http://127.0.0.1:8000`** (Swagger docs at `/docs`).
6. Starts Vite React on **`http://localhost:5173/`** and opens it in your browser.

---

## 24. How to Use the Application

1. **Import Videos:** Click **Import Videos** to upload individual/bulk files, import a CSV/Excel catalog, or scan a local folder.
2. **Analyze Videos:** Open **Videos & Timestamps** and click **Analyze All Pending/Failed**, select specific rows for **Analyze Selected**, or open a report and click **Analyze / Reprocess**.
3. **Review & Correct:** Open **View Report**, inspect confidence & evidence chips, play segments, edit boundaries in `MM:SS` / `HH:MM:SS` format, adjust topic titles/segment labels/metadata, add a `Correction Reason`, and click **Save Corrections**.
4. **Track Feedback Learning:** Open **Feedback & Learning** to view Statuses `A–D`, validate/edit/reject saved corrections, scan contradictions, run holdout A/B accuracy evaluation, and prepare/export optional LoRA JSONL datasets.
5. **Export Results:** Use **Export** (Dashboard/Catalog) for 4-sheet Excel workbooks (`Video Summary`, `Section Breakdown`, `Topic Timestamps`, `Processing Status`), CSV, JSON, or per-video YouTube chapters.
6. **Manage Catalog:** Use the **trash icon** on a row or select checkboxes → **Delete Selected (N)** to remove catalog entries while preserving source video files by default.

---

## 25. Local Storage Structure

All runtime artifacts stay inside `LOCAL_STORAGE_PATH` (default `backend/storage/`):

| Folder | Contents |
| :--- | :--- |
| `storage/videos/` | Uploaded original video files |
| `storage/audio/` | Extracted 16 kHz mono WAV files (`<VIDEO_UID>.wav`) |
| `storage/transcripts/` | Cached Faster-Whisper transcript JSONs (`<VIDEO_UID>.json`) |
| `storage/frames/` | Extracted PySceneDetect/OpenCV keyframes per video |
| `storage/reports/` | Per-video JSON analysis reports (`<VIDEO_UID>.json`) |
| `storage/logs/` | Per-video plain-text processing logs (`<VIDEO_UID>.log`) |
| `storage/exports/` | Generated batch export files |
| `storage/training_datasets/` | Manually approved LoRA JSONL exports (`train.jsonl`, `validation.jsonl`, `manifest.json`) |

---

## 26. Testing & Verification

Run tests locally (from `backend/`):

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

Targeted test files in `backend/tests/`:

- `test_local_only_policy.py` — Blocks cloud providers/external URLs; checks Silero VAD, LM Studio, `llama.cpp`, and `<think>` block extraction.
- `test_language_timestamps.py` — Hindi/English/Hinglish detection, anti-Urdu sanitization, localized labels, `"Not Present"` Excel checks.
- `test_adaptive_intro_and_timestamps.py` — Word-level greeting splits, multi-section intros, extended intros, direct teaching, multi-hour videos.
- `test_segmentation_engine_v2.py` — Topic previews/recaps, contiguous semantic subdivisions, numerical protection from outro, Qwen3 chunk stitching.
- `test_feedback_learning_system.py` — Restart persistence, relevance filtering, contradictions, Qwen3 prompt injection, disabled mode, holdout evaluation, LoRA hardware guardrail & export.
- `test_phase9_10_reviews_exports.py` — Baseline-preserving human edits, 4-sheet Excel export (`Section Breakdown`), safe single & bulk video deletion.
- `test_e2e_pipeline_and_migrations.py`, `test_20_video_local_pilot.py`, `test_phase1_2_models_imports.py`, `test_phase3_ffmpeg_media.py`, `test_phase4_5_6_ai_pipeline.py`, `test_phase7_8_boundaries_topics.py`, `test_phase11_12_batches_eval.py`.

Frontend build verification:

```powershell
cd frontend
npm run build
```

---

## 27. Troubleshooting

| Issue | Likely Cause | Fix |
| :--- | :--- | :--- |
| `LM Studio local server is not running` | LM Studio server not started on port `1234` | Start LM Studio **Local Server** on `127.0.0.1:1234`, or continue with `rule_based` fallback. |
| `External host '...' is blocked` | Non-localhost LLM URL entered in Settings | Use `http://127.0.0.1:1234` (LM Studio) or `http://127.0.0.1:8080` (`llama.cpp`). |
| `alembic upgrade head` fails on an already-populated unstamped SQLite DB | Database tables were created previously without `alembic_version` | Inspect existing columns first; if `0001`/`0002` columns already exist, stamp `0002_local_only_lmstudio` then run `alembic upgrade head`. |
| Slow transcription / LLM responses | CPU-only hardware or large Whisper/LLM model | Use `WHISPER_MODEL_SIZE=base` or `tiny`, keep `qwen3-4b` quantized, or run `rule_based` mode for faster bulk runs. |
| LoRA training blocked | No NVIDIA CUDA GPU, `< 16 GB RAM`, or missing `torch`/`peft` | Export validated JSONL datasets locally and train on CUDA GPU hardware later. |
| `"Not enough data"` in Feedback Evaluation | Fewer isolated `holdout_validation` samples than `min_samples` | Tag additional validated videos as `holdout_validation` (or run **Auto-Split 80/20 Train/Holdout**). |

---

## 28. Privacy & Local-Only Security Policy

- **`LocalOnlyPolicyError` (`backend/app/core/exceptions.py`, `local_llm_manager.py`):**
  - Only `lm_studio`, `llama_cpp`, and `rule_based` providers are permitted.
  - Only `127.0.0.1`, `localhost`, and `::1` inference URLs are permitted—any external host raises `LocalOnlyPolicyError` and is rejected with HTTP `400` in Settings.
- **No Paid API Keys:** No cloud LLM keys, accounts, or telemetry are used.
- **Model Weight Safety:** Saving manual corrections never modifies Qwen3 model weights. Original AI predictions are always preserved separately.
- **Offline Operation:** Initial tool/model downloads require internet; after setup, video processing, transcription, classification, feedback retrieval, and exports operate offline.

---

## 29. Known Limitations

- **Hardware-Dependent LLM Speed:** On CPU-only 12 GB RAM laptops without CUDA, larger models (Qwen3 8B/14B) are impractical and local LoRA fine-tuning is blocked safely by hardware checks.
- **Rule-Based Fallback:** When no local LLM server is running, semantic classification relies on heuristic multilingual rules and flags uncertain boundaries for manual verification.
- **Visual Analysis:** Current keyframe classification uses local OpenCV image statistics (brightness, contrast, edge density, motion) rather than a multimodal vision-language model.
- **Optional Distributed Queue:** Celery/Redis worker modules exist in `backend/app/workers/`, while `celery` and `redis` packages are optional (commented out in `requirements.txt`); default execution uses the built-in local runner.

---

## 30. Future Development Goals *(Planned)*

- Optional higher-capacity local multimodal vision analysis for slide/diagram OCR.
- Automated GPU worker script for executing offline LoRA adapters from exported `train.jsonl` / `validation.jsonl` datasets.
- Optional PostgreSQL production deployment guide for multi-user 19,000+ video teams.

---

## 31. License

No `LICENSE` file is currently present in the repository. Add a license file to define usage and redistribution terms before public distribution.
