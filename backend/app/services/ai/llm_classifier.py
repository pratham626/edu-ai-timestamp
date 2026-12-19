import json
import re
from typing import Any, Dict, List, Optional, Tuple
import httpx
from app.core.config import get_settings
from app.services.ai.language_utils import (
    DEVANAGARI_RE,
    detect_spoken_language,
    get_localized_section_labels,
    roman_hindi_to_devanagari,
    sanitize_no_urdu_script,
)
from app.services.ai.provider_registry import check_ollama_status


EDUCATIONAL_LABELS = [
    "greeting",
    "welcome_message",
    "teacher_introduction",
    "learning_objectives",
    "lesson_introduction",
    "main_explanation",
    "examples",
    "questions",
    "revision",
    "summary",
    "conclusion",
    "outro",
]

# Multilingual cues (English + Devanagari Hindi + Romanized Hinglish + Urdu-script Hindi from Whisper)
GREETING_PATTERNS = re.compile(
    r"\b(hello|hi everyone|good morning|good afternoon|good evening|namaste|namaskar|pranam|sat sri akal|assalam)\b"
    r"|नमस्ते|नमस्कार|प्रणाम|हेलो",
    re.IGNORECASE,
)
WELCOME_PATTERNS = re.compile(
    r"\b(welcome to|welcome back|swagat hai|aapka swagat|channel|academy|classes)\b"
    r"|स्वागत|चैनल",
    re.IGNORECASE,
)
TEACHER_INTRO_PATTERNS = re.compile(
    r"\b(my name is|i am your|this is .* sir|this is .* ma'?am|mera naam|main hoon)\b"
    r"|मेरा नाम|मैं हूँ",
    re.IGNORECASE,
)
OBJECTIVE_PATTERNS = re.compile(
    r"\b(today we will learn|in this video we|in this session|today'?s topic|learning objectives?|agenda|aaj hum padhenge|aaj ka topic|aaj ke is video|is lesson mein)\b"
    r"|आज हम|आज के इस|इस वीडियो में|सीखेंगे|पढ़ेंगे|उद्देश्य",
    re.IGNORECASE,
)
TEACHING_DEFINITIONAL_PATTERNS = re.compile(
    r"\b(is defined as|refers to|is called|is known as|means|consists of|process by which|equation|formula|definition|theorem|law of|classification|kingdom|phylum|class|genus|species|varg|warg|sangh|sangha|jagat|paribhasha|kehte hain|kethi hai|hota hai|hoti hai|samuh|samoha|samanata|samanta|nikatta|sambandhit|vibhajan)\b"
    r"|परिभाषा|कहते हैं|होता है|होती है|प्रक्रिया|समीकरण|सूत्र|समूह|लक्षण|वर्ग|समानता|निकटता|संबंधित|संघ|जगत",
    re.IGNORECASE,
)
EXAMPLE_PATTERNS = re.compile(
    r"\b(for example|for instance|let us take|suppose|consider|such as|e\.g\.|udaaharan|jaise ki|maan lijiye)\b"
    r"|उदाहरण|जैसे कि|मान लीजिए",
    re.IGNORECASE,
)
QUESTION_PATTERNS = re.compile(
    r"(\?|\b(what is|why does|how do|which of the following|question|quiz|solve this|prashn|sawaal|bataiye)\b)"
    r"|प्रश्न|सवाल|बताइए",
    re.IGNORECASE,
)
REVISION_PATTERNS = re.compile(
    r"\b(revise|revision|recap|quick review|let'?s recall|dohrate|dobara dekh)\b"
    r"|दोहराते|पुनरावृत्ति",
    re.IGNORECASE,
)
SUMMARY_PATTERNS = re.compile(
    r"\b(in summary|to summarize|summary of|overall we learned|key takeaways?|saransh|mukhya bindu)\b"
    r"|सारांश|संक्षेप में|निष्कर्ष",
    re.IGNORECASE,
)
CONCLUSION_OUTRO_PATTERNS = re.compile(
    r"\b(thank you|thanks for watching|subscribe|like and share|hit the bell|see you in the next|bye bye|goodbye|dhanyavaad|shukriya|agli video mein|milte hain)\b"
    r"|धन्यवाद|शुक्रिया|सब्सक्राइब|लाइक|शेयर|अगली वीडियो|अगले भाग|मिलते हैं",
    re.IGNORECASE,
)
TOPIC_SHIFT_PATTERNS = re.compile(
    r"\b(now let us|next|moving on|secondly|thirdly|another type|types of|properties of|role of|ab hum|iske baad|agla|dusra|prakar)\b"
    r"|अब हम|इसके बाद|अगला|दूसरा|प्रकार|भूमिका|महत्व",
    re.IGNORECASE,
)


def _extract_json_block(raw_text: str) -> Any:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


def _call_ollama_json(
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    base_url: Optional[str] = None,
) -> Any:
    status = check_ollama_status(base_url, timeout_sec=0.8)
    if not status["available"]:
        raise ConnectionError(f"Ollama local server is not reachable at {status['url']}")

    chosen_model = model_name
    installed = status.get("models", [])
    if installed and chosen_model not in installed:
        # Match prefix (e.g., qwen2.5:7b vs qwen2.5:latest) or pick first available local model
        prefix = chosen_model.split(":")[0]
        match = next((m for m in installed if m.startswith(prefix)), installed[0])
        chosen_model = match

    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            f"{status['url']}/api/chat",
            json={
                "model": chosen_model,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.1},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            },
        )
        resp.raise_for_status()
        content = resp.json().get("message", {}).get("content", "{}")
        return _extract_json_block(content)


def _rule_based_classify_segments(
    segments: List[Dict[str, Any]],
    duration_seconds: float,
    reason_prefix: str = "Rule-based local classification",
) -> List[Dict[str, Any]]:
    """
    Context-aware deterministic educational classifier supporting English, Hindi, and Hinglish.
    Never treats opening sentences as introduction if they immediately explain a concept.
    """
    total = len(segments)
    dur = max(duration_seconds, segments[-1]["end_time"] if segments else 1.0)
    enriched: List[Dict[str, Any]] = []
    teaching_started = False

    for idx, seg in enumerate(segments):
        text = (seg.get("text") or "").strip()
        start_t = float(seg["start_time"])
        end_t = float(seg["end_time"])
        rel_pos = start_t / dur if dur > 0 else 0.0

        has_greeting = bool(GREETING_PATTERNS.search(text))
        has_welcome = bool(WELCOME_PATTERNS.search(text))
        has_teacher = bool(TEACHER_INTRO_PATTERNS.search(text))
        has_obj = bool(OBJECTIVE_PATTERNS.search(text))
        has_def = bool(TEACHING_DEFINITIONAL_PATTERNS.search(text))
        has_example = bool(EXAMPLE_PATTERNS.search(text))
        has_question = bool(QUESTION_PATTERNS.search(text))
        has_revision = bool(REVISION_PATTERNS.search(text))
        has_summary = bool(SUMMARY_PATTERNS.search(text))
        has_outro = bool(CONCLUSION_OUTRO_PATTERNS.search(text))

        label = "main_explanation"
        conf = 0.66
        reason = f"{reason_prefix}: instructional speech"

        # Trailing section checks (last 25% of video or final 3 segments)
        is_tail = rel_pos >= 0.72 or idx >= max(0, total - 3)
        if has_outro and (is_tail or not has_def):
            label = "outro"
            conf = 0.84 if is_tail else 0.68
            reason = f"{reason_prefix}: closing/thanks/CTA cue"
        elif has_summary and is_tail:
            label = "summary"
            conf = 0.82
            reason = f"{reason_prefix}: summary cue near end"
        elif has_revision and is_tail:
            label = "revision"
            conf = 0.78
            reason = f"{reason_prefix}: revision cue"
        # Opening checks BEFORE teaching begins (never assume fixed seconds!)
        elif not teaching_started and rel_pos <= 0.35:
            if has_def and not (has_greeting or has_welcome or has_teacher):
                # Direct conceptual teaching at start -> do NOT misclassify as intro!
                teaching_started = True
                label = "main_explanation"
                conf = 0.82
                reason = f"{reason_prefix}: direct concept explanation at opening"
            elif has_greeting:
                label = "greeting"
                conf = 0.84
                reason = f"{reason_prefix}: greeting phrase detected"
            elif has_welcome:
                label = "welcome_message"
                conf = 0.82
                reason = f"{reason_prefix}: welcome phrase detected"
            elif has_teacher:
                label = "teacher_introduction"
                conf = 0.82
                reason = f"{reason_prefix}: instructor introduction detected"
            elif has_obj:
                label = "learning_objectives"
                conf = 0.78
                reason = f"{reason_prefix}: lesson agenda/objective phrase detected"
            elif idx == 0 and len(text.split()) <= 4 and not has_def:
                # Very short title announcement like "Class 8 Science" or "VARG" before explanation
                label = "lesson_introduction"
                conf = 0.64
                reason = f"{reason_prefix}: brief opening title phrase (uncertain — marked for review)"
            else:
                teaching_started = True
                label = "main_explanation"
                conf = 0.68
                reason = f"{reason_prefix}: core instructional content"
        else:
            teaching_started = True
            if has_example:
                label = "examples"
                conf = 0.79
                reason = f"{reason_prefix}: example marker detected"
            elif has_question:
                label = "questions"
                conf = 0.77
                reason = f"{reason_prefix}: question/prompt marker detected"
            else:
                label = "main_explanation"
                conf = 0.72 if has_def else 0.65
                reason = f"{reason_prefix}: core explanation"

        enriched.append({
            **seg,
            "classification_label": label,
            "classification_confidence": round(conf, 3),
            "classification_reason": reason,
        })

    return enriched


def classify_transcript_segments(
    segments: List[Dict[str, Any]],
    video_metadata: Dict[str, Any],
    provider: str = "ollama",
    model_name: str = "qwen2.5:7b",
    ollama_base_url: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Stage B: Classify transcript segments locally.
    Uses local Ollama when configured and available; otherwise falls back cleanly
    to the rule-based engine and flags the result transparently.
    """
    if not segments:
        return [], {"analysis_mode": "no_speech", "fallback_used": True, "fallback_reason": "No speech segments transcribed."}

    duration = float(video_metadata.get("duration_seconds") or 0.0)
    if provider == "ollama":
        try:
            system_prompt = (
                "You are an expert educational video structure analyzer. "
                "Classify each transcript segment into EXACTLY ONE of these labels:\n"
                f"{', '.join(EDUCATIONAL_LABELS)}.\n\n"
                "CRITICAL RULES:\n"
                "1. If a teacher immediately begins defining a concept (even at 00:00), classify as 'main_explanation'.\n"
                "2. Do NOT classify every opening sentence as an introduction.\n"
                "3. Return strict JSON: {\"classifications\": [{\"segment_index\": int, \"label\": str, \"confidence\": float, \"reason\": str}]}.\n"
                "4. Never modify or invent timestamps."
            )
            chunk_size = 50
            results_by_idx: Dict[int, Dict[str, Any]] = {}
            for start in range(0, len(segments), chunk_size):
                chunk = segments[start : start + chunk_size]
                payload = {
                    "video_metadata": video_metadata,
                    "segments": [
                        {
                            "segment_index": s["segment_index"],
                            "start_time": s["start_time"],
                            "end_time": s["end_time"],
                            "text": s["text"],
                        }
                        for s in chunk
                    ],
                }
                parsed = _call_ollama_json(
                    model_name=model_name,
                    system_prompt=system_prompt,
                    user_prompt=json.dumps(payload, ensure_ascii=False),
                    base_url=ollama_base_url,
                )
                for item in parsed.get("classifications", []):
                    idx = int(item["segment_index"])
                    label = str(item.get("label", "main_explanation")).strip()
                    if label not in EDUCATIONAL_LABELS:
                        label = "main_explanation"
                    results_by_idx[idx] = {
                        "classification_label": label,
                        "classification_confidence": round(min(1.0, max(0.0, float(item.get("confidence", 0.8)))), 3),
                        "classification_reason": str(item.get("reason", "Ollama local classification"))[:500],
                    }

            enriched = [
                {
                    **seg,
                    **results_by_idx.get(
                        seg["segment_index"],
                        {
                            "classification_label": "main_explanation",
                            "classification_confidence": 0.6,
                            "classification_reason": "Defaulted when omitted by local LLM",
                        },
                    ),
                }
                for seg in segments
            ]
            return enriched, {"analysis_mode": "ollama_local", "fallback_used": False, "fallback_reason": None}
        except Exception as exc:
            fallback_reason = f"Ollama unavailable ({exc}); used rule-based local fallback."
            return _rule_based_classify_segments(segments, duration), {
                "analysis_mode": "rule_based_fallback",
                "fallback_used": True,
                "fallback_reason": fallback_reason,
            }

    return _rule_based_classify_segments(segments, duration), {
        "analysis_mode": "rule_based_local",
        "fallback_used": True,
        "fallback_reason": "Configured for rule-based local classification (no LLM active); uncertain boundaries flagged for review.",
    }


def _clean_topic_title_from_text(text: str, fallback_num: int, detected_language: str = "English") -> str:
    labels = get_localized_section_labels(detected_language)
    prefix = labels["topic_prefix"]
    cleaned = sanitize_no_urdu_script(re.sub(r"\s+", " ", text or "").strip())
    if detected_language == "Hindi" and cleaned and not DEVANAGARI_RE.search(cleaned):
        cleaned = roman_hindi_to_devanagari(cleaned)
    if not cleaned:
        return f"{prefix} {fallback_num}"
    words = cleaned.split()
    snippet = " ".join(words[:6])
    if len(words) > 6:
        snippet += "..."
    return f"{prefix} {fallback_num}: {snippet}"[:140]


def _rule_based_generate_topics(
    main_segments: List[Dict[str, Any]],
    main_start: float,
    main_end: float,
    detected_language: str = "English",
    scenes: Optional[List[Dict[str, Any]]] = None,
    silence_intervals: Optional[List[List[float]]] = None,
) -> List[Dict[str, Any]]:
    """
    Generate language-aware topic chapters strictly anchored to real transcript segment boundaries,
    splitting at visual scene cuts, VAD pauses (>= 1.1s), or linguistic topic transitions.
    """
    if not main_segments:
        return []

    scene_cuts = sorted(float(sc["start_time"]) for sc in (scenes or []) if sc.get("start_time", 0) > main_start + 5.0)
    long_pauses = [
        (s_start, s_end)
        for s_start, s_end in (silence_intervals or [])
        if (s_end - s_start) >= 1.1
    ]

    groups: List[List[Dict[str, Any]]] = [[main_segments[0]]]
    min_topic_duration = max(12.0, (main_end - main_start) * 0.12)

    for seg in main_segments[1:]:
        cur_group = groups[-1]
        cur_start = float(cur_group[0]["start_time"])
        seg_start = float(seg["start_time"])
        prev_end = float(cur_group[-1]["end_time"])

        elapsed_in_group = seg_start - cur_start
        has_scene_cut = any(prev_end - 1.5 <= cut <= seg_start + 1.5 for cut in scene_cuts)
        has_pause_gap = (seg_start - prev_end) >= 1.1 or any(
            prev_end - 0.5 <= ps <= seg_start + 0.5 for ps, _ in long_pauses
        )
        has_cue_shift = bool(TOPIC_SHIFT_PATTERNS.search(seg.get("text") or ""))
        label_changed = (
            seg.get("classification_label") in ("examples", "questions")
            and cur_group[-1].get("classification_label") == "main_explanation"
        )

        if elapsed_in_group >= min_topic_duration and (has_scene_cut or (has_pause_gap and (has_cue_shift or label_changed)) or (has_cue_shift and elapsed_in_group >= 20.0)):
            groups.append([seg])
        else:
            cur_group.append(seg)

    topics: List[Dict[str, Any]] = []
    for idx, grp in enumerate(groups, start=1):
        t_start = main_start if idx == 1 else float(grp[0]["start_time"])
        t_end = main_end if idx == len(groups) else float(grp[-1]["end_time"])
        if t_end <= t_start:
            continue
        combined_text = sanitize_no_urdu_script(" ".join((s.get("text") or "").strip() for s in grp[:2]).strip())
        if detected_language == "Hindi" and combined_text and not DEVANAGARI_RE.search(combined_text):
            combined_text = roman_hindi_to_devanagari(combined_text)
        topics.append({
            "topic_number": len(topics) + 1,
            "title": _clean_topic_title_from_text(grp[0].get("text", ""), idx, detected_language=detected_language),
            "start_time": round(t_start, 3),
            "end_time": round(t_end, 3),
            "duration": round(t_end - t_start, 3),
            "description": combined_text[:260],
            "confidence": 0.68,
            "evidence": {
                "start_segment_index": grp[0]["segment_index"],
                "end_segment_index": grp[-1]["segment_index"],
                "anchor_source": "rule_based_segment_and_scene_boundaries",
                "language": detected_language,
            },
        })

    return topics


def generate_topics_from_segments(
    main_segments: List[Dict[str, Any]],
    main_start: float,
    main_end: float,
    video_metadata: Dict[str, Any],
    provider: str = "ollama",
    model_name: str = "qwen2.5:7b",
    ollama_base_url: Optional[str] = None,
    scenes: Optional[List[Dict[str, Any]]] = None,
    silence_intervals: Optional[List[List[float]]] = None,
) -> List[Dict[str, Any]]:
    """
    Generate language-aware topic-wise educational chapters strictly anchored to real
    transcript segment indices using local Ollama (with automatic rule-based fallback).
    """
    if not main_segments:
        return []

    detected_lang = video_metadata.get("detected_language") or detect_spoken_language(
        main_segments, metadata_language=video_metadata.get("language")
    )
    if detected_lang == "Hindi":
        lang_instruction = (
            "The video is in Hindi. Write ALL topic titles and descriptions strictly in Hindi (Devanagari script only, NEVER Urdu script). "
            "Use labels like 'विषय 1: ...', 'विषय 2: ...'."
        )
    elif detected_lang == "Hinglish":
        lang_instruction = (
            "The video is in Hinglish (Hindi + English). Write topic titles and descriptions naturally in Hinglish using English and/or Devanagari script (NEVER Urdu script)."
        )
    else:
        lang_instruction = "The video is in English. Write ALL topic titles and descriptions in clear academic English."

    if provider == "ollama":
        try:
            system_prompt = (
                "You are an expert curriculum designer generating chapter timestamps for an educational video.\n"
                "Group the provided transcript segments into contiguous, non-overlapping educational topics.\n"
                f"LANGUAGE REQUIREMENT: {lang_instruction}\n"
                "CRITICAL RULES:\n"
                "1. Select ONLY 'start_segment_index' and 'end_segment_index' from the provided segments.\n"
                "2. Do NOT output raw timestamps or invent times.\n"
                "3. Cover every segment in order without gaps or overlaps.\n"
                "4. Return strict JSON: {\"topics\": [{\"start_segment_index\": int, \"end_segment_index\": int, \"title\": str, \"description\": str, \"confidence\": float}]}."
            )
            payload = {
                "video_metadata": video_metadata,
                "segments": [
                    {
                        "segment_index": s["segment_index"],
                        "start_time": s["start_time"],
                        "end_time": s["end_time"],
                        "label": s.get("classification_label"),
                        "text": s["text"],
                    }
                    for s in main_segments
                ],
            }
            parsed = _call_ollama_json(
                model_name=model_name,
                system_prompt=system_prompt,
                user_prompt=json.dumps(payload, ensure_ascii=False),
                base_url=ollama_base_url,
            )
            seg_by_idx = {s["segment_index"]: s for s in main_segments}
            ordered_indices = [s["segment_index"] for s in main_segments]
            min_idx, max_idx = ordered_indices[0], ordered_indices[-1]
            raw_topics = parsed.get("topics", [])
            topics: List[Dict[str, Any]] = []
            for t_num, raw in enumerate(raw_topics, start=1):
                s_idx = max(min_idx, min(max_idx, int(raw["start_segment_index"])))
                e_idx = max(s_idx, min(max_idx, int(raw["end_segment_index"])))
                if s_idx not in seg_by_idx or e_idx not in seg_by_idx:
                    continue
                start_t = main_start if t_num == 1 else max(main_start, float(seg_by_idx[s_idx]["start_time"]))
                end_t = main_end if t_num == len(raw_topics) else min(main_end, float(seg_by_idx[e_idx]["end_time"]))
                if end_t <= start_t:
                    continue
                raw_title = sanitize_no_urdu_script(str(raw.get("title") or f"Topic {len(topics) + 1}").strip()[:500])
                raw_desc = sanitize_no_urdu_script(str(raw.get("description") or "").strip())
                if detected_lang == "Hindi":
                    if raw_title and not DEVANAGARI_RE.search(raw_title):
                        raw_title = roman_hindi_to_devanagari(raw_title)
                    if raw_desc and not DEVANAGARI_RE.search(raw_desc):
                        raw_desc = roman_hindi_to_devanagari(raw_desc)
                topics.append({
                    "topic_number": len(topics) + 1,
                    "title": raw_title,
                    "start_time": round(start_t, 3),
                    "end_time": round(end_t, 3),
                    "duration": round(end_t - start_t, 3),
                    "description": raw_desc,
                    "confidence": round(min(1.0, max(0.0, float(raw.get("confidence", 0.78)))), 3),
                    "evidence": {
                        "start_segment_index": s_idx,
                        "end_segment_index": e_idx,
                        "anchor_source": "ollama_transcript_segments",
                        "language": detected_lang,
                    },
                })
            if topics:
                return topics
        except Exception:
            pass

    return _rule_based_generate_topics(
        main_segments=main_segments,
        main_start=main_start,
        main_end=main_end,
        detected_language=detected_lang,
        scenes=scenes,
        silence_intervals=silence_intervals,
    )
