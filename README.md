# EduStamp AI — 100% Local Educational Video Timestamp Generator

EduStamp AI is a **100% local, zero-paid-API** Windows 10/11 application engineered to independently analyze large educational video libraries (19,000+ videos) across varying durations, subjects, and languages (English, Hindi, Hinglish) and generate accurate, editable, and exportable timestamps.

**Zero Cloud / Zero Paid API Dependencies:**
- No Gemini API, OpenAI API, Anthropic API, or AWS S3 required.
- All video processing, audio transcription, scene detection, boundary calculation, and reports run strictly on your local computer.

---

## Local Architecture

1. **Media & Audio (`FFmpeg` + `VAD`)**: Probes actual duration/FPS/resolution, extracts 16 kHz mono WAV audio, and detects speech/silence boundaries.
2. **Local Speech Transcription (`faster-whisper`, optional `WhisperX`)**: Generates segment- and word-level timestamps locally on CPU (`int8`) or NVIDIA CUDA GPU (`float16`), caching transcripts to disk & SQLite so interrupted jobs resume without re-transcribing.
3. **Contextual Content Classification (`Ollama` optional + Rule-Based Fallback)**:
   - Uses local **Ollama** (if running at `http://127.0.0.1:11434`) to classify segments into 12 educational categories (`greeting`, `welcome_message`, `teacher_introduction`, `learning_objectives`, `lesson_introduction`, `main_explanation`, `examples`, `questions`, `revision`, `summary`, `conclusion`, `outro`).
   - If Ollama is unavailable, automatically uses the **local rule-based engine** (EN/HI/Hinglish), transparently logs fallback mode, and flags uncertain boundaries for manual review.
4. **Visual Scene & Keyframe Analysis (`PySceneDetect` + `OpenCV` + optional `Ollama Vision`)**: Detects scene cuts and analyzes frame edge density, motion, and brightness locally.
5. **Boundary Detection, Topics & Validation**: Fuses transcript timings, VAD pauses, and visual scene cuts independently per video; validates `start < end`, no overlaps/gaps, and A/V sync.
6. **Database & Scale**: Defaults to **SQLite** (`edustamp_dev.db`) with optional **PostgreSQL** upgrade via `DATABASE_URL`; bounded local worker pool (`worker_concurrency`) processes 19,000+ videos in controlled batches without loading all videos into RAM.
7. **Local Storage Folders** (configurable via `.env`):
   - `VIDEOS_DIR` (`./storage/videos`) — Original videos
   - `AUDIO_DIR` (`./storage/audio`) — Extracted WAV audio
   - `TRANSCRIPTS_DIR` (`./storage/transcripts`) — Cached transcript JSONs
   - `REPORTS_DIR` (`./storage/reports`) — Per-video JSON reports
   - `LOGS_DIR` (`./storage/logs`) — Processing logs
   - `FRAMES_DIR` (`./storage/frames`) — Extracted keyframes
   - `EXPORTS_DIR` (`./storage/exports`) — Batch exports

---

## Windows 10/11 Installation & Setup

### Prerequisites
- **Python 3.10+** (tested on Python 3.14)
- **Node.js 18+** & npm
- **FFmpeg**: Automatically bundled via `imageio-ffmpeg` in `requirements.txt` (or install system FFmpeg via `winget install Gyan.FFmpeg` and leave `FFMPEG_PATH` blank).
- *(Optional for NVIDIA GPU acceleration)*: Install NVIDIA CUDA Toolkit / cuDNN compatible with `ctranslate2`; EduStamp AI auto-detects CUDA when `WHISPER_DEVICE=auto`.
- *(Optional for Local LLM)*: Install [Ollama](https://ollama.com/download/windows) and pull a model:
  ```powershell
  ollama pull qwen2.5:7b
  ```
  If Ollama is not installed, EduStamp AI automatically continues with the rule-based engine and flags uncertain boundaries for review.

### One-Click Local Startup (Windows)
Double-click or run from PowerShell / Command Prompt:
```cmd
start_edustamp.bat
```
This creates `.env` (from `.env.example`), runs Alembic database migrations, launches the FastAPI backend (`http://127.0.0.1:8000`) and Vite React UI (`http://localhost:5173/`), and opens the dashboard in your browser.

### Pre-Downloading `faster-whisper` Models (Optional Offline Prep)
Models download automatically on first transcription, or you can pre-download `base` / `small` before offline batch runs:
```powershell
cd backend
.\.venv\Scripts\python.exe -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
```

---

## Pilot Verification (20-Video Test Before Scaling to 19,000)

Before queuing all 19,000 videos:
1. Import a 20-video representative folder/CSV covering short/long intros, immediate teaching at `00:00`, English, Hindi, and Hinglish videos.
2. Click **Analyze All Pending/Failed** on **Videos & Timestamps** and monitor speed & ETA on the **Dashboard**.
3. Use **Accuracy Evaluation** (`samples/sample_ground_truth_50.json` or your 20-video ground truth) to inspect boundary error in seconds and manual review percentage.
4. Export consolidated **3-Sheet Excel**, **CSV**, **JSON**, or **YouTube Chapter** reports.
