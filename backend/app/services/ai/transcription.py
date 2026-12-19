from pathlib import Path
from typing import Any, Dict, List, Optional
import wave
import numpy as np
from app.core.config import get_settings
from app.core.exceptions import ConfigurationRequirementError
from app.services.ai.language_utils import (
    DEVANAGARI_RE,
    detect_spoken_language,
    roman_hindi_to_devanagari,
    sanitize_no_urdu_script,
    URDU_SCRIPT_RE,
)
from app.services.ai.provider_registry import detect_compute_device


_WHISPER_MODEL_CACHE: Dict[str, Any] = {}
_URDU_SUPPRESS_CACHE: Dict[str, List[int]] = {}


def _load_wav_as_float32_array(wav_path: Path) -> np.ndarray:
    """Load PCM16 WAV into mono float32 array [-1.0, 1.0] so faster-whisper bypasses PyAV av.open."""
    with wave.open(str(wav_path), "rb") as wf:
        channels = wf.getnchannels()
        sample_rate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if not raw:
        return np.zeros(0, dtype=np.float32)

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)

    if sample_rate != 16000 and len(samples) > 0:
        target_len = max(1, int(round(len(samples) * 16000.0 / sample_rate)))
        old_idx = np.linspace(0, len(samples) - 1, num=len(samples))
        new_idx = np.linspace(0, len(samples) - 1, num=target_len)
        samples = np.interp(new_idx, old_idx, samples).astype(np.float32)

    return samples


def _get_faster_whisper_model(model_size: str, device: str, compute_type: str):
    key = f"{model_size}:{device}:{compute_type}"
    if key not in _WHISPER_MODEL_CACHE:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ConfigurationRequirementError(
                provider="faster-whisper",
                requirement="Install faster-whisper package locally",
                stage="Stage A (Local Speech Transcription)",
            ) from exc
        _WHISPER_MODEL_CACHE[key] = WhisperModel(model_size, device=device, compute_type=compute_type)
    return _WHISPER_MODEL_CACHE[key]


def _get_urdu_suppress_token_ids(model, cache_key: str) -> List[int]:
    """Find all Perso-Arabic/Urdu token IDs so Whisper never emits Urdu script."""
    if cache_key not in _URDU_SUPPRESS_CACHE:
        tok = getattr(model, "hf_tokenizer", None)
        if tok is None:
            _URDU_SUPPRESS_CACHE[cache_key] = []
        else:
            vocab_size = tok.get_vocab_size()
            urdu_ids = [
                tid
                for tid in range(vocab_size)
                if URDU_SCRIPT_RE.search(tok.decode([tid]))
            ]
            _URDU_SUPPRESS_CACHE[cache_key] = urdu_ids
    return _URDU_SUPPRESS_CACHE[cache_key]


def _normalize_language_hint(language: Optional[str]) -> Optional[str]:
    if not language:
        return None
    low = language.strip().lower()
    if low in ("auto", "hi-en", "hinglish"):
        return None
    if low in ("hi", "hindi", "ur", "urdu"):
        return "hi"
    if low in ("en", "english"):
        return "en"
    return low


def transcribe_audio(
    wav_path: Path,
    provider: str = "faster-whisper",
    model_name: str = "base",
    language: Optional[str] = None,
    device_preference: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Stage A: 100% local speech transcription with word-level & segment-level timestamps.
    Detects Hindi / English / Hinglish and strictly suppresses/eliminates Urdu script.
    """
    settings = get_settings()
    lang_hint = _normalize_language_hint(language)
    device, auto_compute = detect_compute_device(device_preference or settings.WHISPER_DEVICE)
    compute_type = (
        auto_compute
        if settings.WHISPER_COMPUTE_TYPE in ("auto", "")
        else settings.WHISPER_COMPUTE_TYPE
    )

    if provider == "faster-whisper":
        chosen_model = model_name or settings.WHISPER_MODEL_SIZE
        model = _get_faster_whisper_model(
            model_size=chosen_model,
            device=device,
            compute_type=compute_type,
        )
        audio_input = _load_wav_as_float32_array(wav_path)
        urdu_ids = _get_urdu_suppress_token_ids(model, f"{chosen_model}:{device}:{compute_type}")
        suppress_list = [-1] + urdu_ids

        segments_iter, info = model.transcribe(
            audio_input,
            language=lang_hint,
            suppress_tokens=suppress_list,
            condition_on_previous_text=True,
            word_timestamps=True,
            vad_filter=True,
        )
        raw_lang = getattr(info, "language", lang_hint or "en")
        if raw_lang == "ur":
            # Re-run strictly forced to Hindi if Whisper guessed Urdu
            segments_iter, info = model.transcribe(
                audio_input,
                language="hi",
                suppress_tokens=suppress_list,
                condition_on_previous_text=True,
                word_timestamps=True,
                vad_filter=True,
            )
            raw_lang = "hi"

        segments: List[Dict[str, Any]] = []
        for idx, seg in enumerate(segments_iter):
            words = []
            if seg.words:
                for w in seg.words:
                    clean_w = sanitize_no_urdu_script(w.word.strip())
                    words.append({
                        "word": clean_w,
                        "start": round(float(w.start), 3),
                        "end": round(float(w.end), 3),
                        "probability": round(float(w.probability), 4),
                    })
            text = sanitize_no_urdu_script(seg.text.strip())
            segments.append({
                "segment_index": idx,
                "start_time": round(float(seg.start), 3),
                "end_time": round(float(seg.end), 3),
                "text": text,
                "words_json": words,
                "avg_logprob": round(float(seg.avg_logprob), 4) if seg.avg_logprob is not None else None,
                "no_speech_prob": round(float(seg.no_speech_prob), 4) if seg.no_speech_prob is not None else None,
            })

        detected_lang = detect_spoken_language(
            segments=segments,
            whisper_lang=raw_lang,
            metadata_language=language,
        )

        # For pure Hindi videos, ensure Devanagari script when Whisper output Romanized Hindi
        if detected_lang == "Hindi":
            for seg in segments:
                if seg["text"] and not DEVANAGARI_RE.search(seg["text"]):
                    seg["text"] = roman_hindi_to_devanagari(seg["text"])
                    for w in seg.get("words_json") or []:
                        if w.get("word") and not DEVANAGARI_RE.search(w["word"]):
                            w["word"] = roman_hindi_to_devanagari(w["word"])

        full_text = " ".join(s["text"] for s in segments if s["text"]).strip()
        word_count = sum(len(s.get("words_json") or []) or len(s["text"].split()) for s in segments)

        return {
            "provider": f"faster-whisper ({device})",
            "model_name": chosen_model,
            "detected_language": detected_lang,
            "whisper_raw_language": "hi" if raw_lang == "ur" else raw_lang,
            "full_text": full_text,
            "word_count": word_count,
            "segments": segments,
        }

    if provider == "whisperx":
        try:
            import whisperx
        except ImportError as exc:
            raise ConfigurationRequirementError(
                provider="whisperx",
                requirement="Install optional whisperx package locally or switch to faster-whisper",
                stage="Stage A (Local Speech Transcription)",
            ) from exc

        audio = whisperx.load_audio(str(wav_path))
        model = whisperx.load_model(model_name or "base", device, compute_type=compute_type)
        result = model.transcribe(audio, batch_size=8, language=lang_hint)
        raw_lang = result.get("language", lang_hint or "en")
        if raw_lang == "ur":
            raw_lang = "hi"
        try:
            align_model, metadata = whisperx.load_align_model(language_code=raw_lang, device=device)
            result = whisperx.align(result["segments"], align_model, metadata, audio, device, return_char_alignments=False)
        except Exception:
            pass

        segments = []
        for idx, seg in enumerate(result.get("segments", [])):
            words = [
                {
                    "word": sanitize_no_urdu_script(w.get("word", "").strip()),
                    "start": round(float(w.get("start", seg["start"])), 3),
                    "end": round(float(w.get("end", seg["end"])), 3),
                    "probability": round(float(w.get("score", 0.9)), 4),
                }
                for w in seg.get("words", [])
                if "start" in w and "end" in w
            ]
            text = sanitize_no_urdu_script(seg.get("text", "").strip())
            segments.append({
                "segment_index": idx,
                "start_time": round(float(seg["start"]), 3),
                "end_time": round(float(seg["end"]), 3),
                "text": text,
                "words_json": words,
                "avg_logprob": None,
                "no_speech_prob": None,
            })

        detected_lang = detect_spoken_language(segments=segments, whisper_lang=raw_lang, metadata_language=language)
        if detected_lang == "Hindi":
            for seg in segments:
                if seg["text"] and not DEVANAGARI_RE.search(seg["text"]):
                    seg["text"] = roman_hindi_to_devanagari(seg["text"])
        full_text = " ".join(s["text"] for s in segments if s["text"]).strip()
        word_count = sum(len(s.get("words_json") or []) or len(s["text"].split()) for s in segments)

        return {
            "provider": f"whisperx ({device})",
            "model_name": model_name or "base",
            "detected_language": detected_lang,
            "whisper_raw_language": raw_lang,
            "full_text": full_text,
            "word_count": word_count,
            "segments": segments,
        }

    raise ConfigurationRequirementError(
        provider=provider,
        requirement=f"Unsupported local transcription provider '{provider}'. Use faster-whisper or whisperx.",
        stage="Stage A (Local Speech Transcription)",
    )
