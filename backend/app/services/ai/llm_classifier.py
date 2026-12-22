import json
import re
from typing import Any, Dict, List, Optional, Tuple
from app.services.ai.language_utils import (
    DEVANAGARI_RE,
    detect_spoken_language,
    get_localized_section_labels,
    roman_hindi_to_devanagari,
    sanitize_no_urdu_script,
)
from app.services.ai.local_llm_manager import (
    DEFAULT_LOCAL_PRIORITY,
    assert_local_only_provider,
    call_local_llm_chain,
)


EDUCATIONAL_LABELS = [
    "greeting",
    "welcome_message",
    "teacher_introduction",
    "previous_recap",
    "learning_objectives",
    "topic_preview",
    "lesson_introduction",
    "main_explanation",
    "diagram_explanation",
    "examples",
    "questions",
    "revision",
    "summary",
    "homework",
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
PREVIOUS_RECAP_PATTERNS = re.compile(
    r"\b(in the last (class|video|lecture|session)|previous (class|lesson|video|chapter)|last time we learned|earlier we studied|recap of (the )?(previous|last)|pichli class|pichle video|pichle lecture|पिछली कक्षा|पिछले वीडियो|पिछले पाठ)\b",
    re.IGNORECASE,
)
COURSE_CHAPTER_INTRO_PATTERNS = re.compile(
    r"\b(this (course|chapter|unit|module) (is about|covers|introduces)|introduction to (the )?(chapter|course|lesson)|in this chapter|is adhyay mein|is paath mein|इस अध्याय में|इस पाठ में)\b",
    re.IGNORECASE,
)
TOPIC_PREVIEW_PATTERNS = re.compile(
    r"\b(topics? (we will|to be) cover(ed)?|agenda for today|outline of|we are going to discuss|in this (video|lecture|session) we will (cover|discuss|explore|study)|aaj ke (topic|vishay)|is video mein hum (dekhenge|samjhenge)|आज के विषय|इस वीडियो में हम देखेंगे)\b",
    re.IGNORECASE,
)
DEFINITION_PATTERNS = re.compile(
    r"\b(definition of|is defined as|means|refers to|is called|is known as|what is meant by|paribhasha|kehte hain|परिभाषा|कहते हैं)\b",
    re.IGNORECASE,
)
FORMULA_PATTERNS = re.compile(
    r"\b(formula|equation|law of|theorem|identity|expression for|sutra|samikaran|सूत्र|समीकरण|नियम)\b",
    re.IGNORECASE,
)
DERIVATION_PATTERNS = re.compile(
    r"\b(deriv(e|ation)|proof|prove that|let us prove|substitut(e|ing)|rearranging|integrating|differentiating|therefore|hence proved|siddh karen|व्युत्पत्ति|सिद्ध)\b",
    re.IGNORECASE,
)
NUMERICAL_PATTERNS = re.compile(
    r"\b(numerical|problem \d+|calculate|find the value|solve for|given that|step \d+|solution|answer is|equals to|substitute the values|ankik prashn|hal karen|उत्तर|आंकिक|हल)\b",
    re.IGNORECASE,
)
EXERCISE_PATTERNS = re.compile(
    r"\b(exercise|practice question|worksheet|quiz|try this|mcq|question \d+|abhyas|prashnavali|अभ्यास|प्रश्नावली)\b",
    re.IGNORECASE,
)
HOMEWORK_PATTERNS = re.compile(
    r"\b(homework|home work|assignment|home assignment|try (these|this) at home|solve (this|these) at home|write (this|it) down in your notebook|submit your|grihakarya|गृहकार्य|होमवर्क|असाइनमेंट|घर से करके)\b",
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
    r"\b(in summary|to summarize|summary of|overall we learned|key takeaways?|today we (covered|learned|studied)|let us conclude|that wraps up|brings us to the end|saransh|mukhya bindu|aaj humne seekha)\b"
    r"|सारांश|संक्षेप में|निष्कर्ष|आज हमने सीखा|मुख्य बिंदु",
    re.IGNORECASE,
)
CONCLUSION_OUTRO_PATTERNS = re.compile(
    r"\b(thank you|thanks for watching|subscribe|like and share|hit the bell|see you in the next|bye bye|goodbye|end of (the|this) (video|lecture|session)|hope you (understood|enjoyed)|dhanyavaad|shukriya|agli video mein|milte hain|aasha hai)\b"
    r"|धन्यवाद|शुक्रिया|सब्सक्राइब|लाइक|शेयर|अगली वीडियो|अगले भाग|मिलते हैं|आशा है",
    re.IGNORECASE,
)
TOPIC_SHIFT_PATTERNS = re.compile(
    r"\b(now let us|next|moving on|secondly|thirdly|another type|types of|properties of|role of|ab hum|iske baad|agla|dusra|prakar)\b"
    r"|अब हम|इसके बाद|अगला|दूसरा|प्रकार|भूमिका|महत्व",
    re.IGNORECASE,
)


def normalize_label(raw_label: str) -> str:
    cleaned = re.sub(r"[\s\-]+", "_", (raw_label or "").strip().lower())
    alias_map = {
        "introduction": "lesson_introduction",
        "intro": "lesson_introduction",
        "diagram": "diagram_explanation",
        "diagram_explanation": "diagram_explanation",
        "main_content": "main_explanation",
        "explanation": "main_explanation",
        "example": "examples",
        "question": "questions",
    }
    cleaned = alias_map.get(cleaned, cleaned)
    return cleaned if cleaned in EDUCATIONAL_LABELS else "main_explanation"


def _build_priority_for_call(provider: str, priority_chain: Optional[List[str]]) -> List[str]:
    if provider == "rule_based":
        return ["rule_based"]
    assert_local_only_provider(provider)
    if priority_chain:
        for p in priority_chain:
            assert_local_only_provider(p)
        return priority_chain
    if provider == "llama_cpp":
        return ["llama_cpp", "rule_based"]
    return list(DEFAULT_LOCAL_PRIORITY)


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
        has_prev_recap = bool(PREVIOUS_RECAP_PATTERNS.search(text))
        has_course_intro = bool(COURSE_CHAPTER_INTRO_PATTERNS.search(text))
        has_preview = bool(TOPIC_PREVIEW_PATTERNS.search(text))
        has_obj = bool(OBJECTIVE_PATTERNS.search(text))
        has_def = bool(TEACHING_DEFINITIONAL_PATTERNS.search(text))
        has_numerical = bool(NUMERICAL_PATTERNS.search(text))
        has_derivation = bool(DERIVATION_PATTERNS.search(text))
        has_example = bool(EXAMPLE_PATTERNS.search(text))
        has_question = bool(QUESTION_PATTERNS.search(text))
        has_revision = bool(REVISION_PATTERNS.search(text))
        has_summary = bool(SUMMARY_PATTERNS.search(text))
        has_homework = bool(HOMEWORK_PATTERNS.search(text))
        has_outro = bool(CONCLUSION_OUTRO_PATTERNS.search(text))

        label = "main_explanation"
        conf = 0.66
        reason = f"{reason_prefix}: instructional speech"

        # Trailing section checks (last 28% of video or final 3 segments)
        # Protect final worked numerical solutions / derivations from being misclassified as outro!
        is_tail = rel_pos >= 0.72 or idx >= max(0, total - 3)
        is_active_problem_solving = (has_numerical or has_derivation) and not (has_outro or has_homework)

        if has_outro and (is_tail or not has_def):
            label = "outro"
            conf = 0.86 if is_tail else 0.68
            reason = f"{reason_prefix}: closing/thanks/goodbye/CTA cue"
        elif has_homework and is_tail:
            label = "homework"
            conf = 0.84
            reason = f"{reason_prefix}: homework/assignment cue near end"
        elif has_summary and is_tail and not is_active_problem_solving:
            label = "summary"
            conf = 0.82
            reason = f"{reason_prefix}: summary/wrap-up cue near end"
        elif has_revision and is_tail and not is_active_problem_solving:
            label = "revision"
            conf = 0.78
            reason = f"{reason_prefix}: revision cue near end"
        # Adaptive opening checks BEFORE teaching begins (no fixed duration or hard 35% cap!)
        elif not teaching_started:
            has_intro_cue = (
                has_greeting
                or has_welcome
                or has_teacher
                or has_prev_recap
                or has_course_intro
                or has_preview
                or has_obj
            )
            if has_def and not (has_welcome or has_teacher or has_prev_recap or has_course_intro or has_preview or has_obj):
                teaching_started = True
                label = "main_explanation"
                conf = 0.80 if not has_greeting else 0.74
                reason = (
                    f"{reason_prefix}: brief greeting followed immediately by concept explanation"
                    if has_greeting
                    else f"{reason_prefix}: direct concept explanation at opening"
                )
            elif has_intro_cue:
                is_extended = rel_pos > 0.50
                if has_greeting:
                    label = "greeting"
                    conf = 0.84 if not is_extended else 0.60
                    reason = f"{reason_prefix}: greeting phrase detected"
                elif has_welcome:
                    label = "welcome_message"
                    conf = 0.82 if not is_extended else 0.60
                    reason = f"{reason_prefix}: welcome phrase detected"
                elif has_teacher:
                    label = "teacher_introduction"
                    conf = 0.82 if not is_extended else 0.60
                    reason = f"{reason_prefix}: instructor introduction detected"
                elif has_prev_recap:
                    label = "previous_recap"
                    conf = 0.80 if not is_extended else 0.60
                    reason = f"{reason_prefix}: previous lesson recap detected"
                elif has_preview:
                    label = "topic_preview"
                    conf = 0.80 if not is_extended else 0.60
                    reason = f"{reason_prefix}: topic preview/outline detected"
                elif has_course_intro:
                    label = "lesson_introduction"
                    conf = 0.80 if not is_extended else 0.60
                    reason = f"{reason_prefix}: course/chapter introduction detected"
                else:
                    label = "learning_objectives"
                    conf = 0.78 if not is_extended else 0.60
                    reason = f"{reason_prefix}: lesson agenda/objective phrase detected"
                if is_extended:
                    reason += " (extended intro — flagged for review)"
            elif idx == 0 and len(text.split()) <= 4 and not has_def:
                label = "lesson_introduction"
                conf = 0.62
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
    provider: str = "lm_studio",
    model_name: str = "qwen3-4b",
    *,
    priority_chain: Optional[List[str]] = None,
    lm_studio_base_url: str = "http://127.0.0.1:1234",
    llama_cpp_model: str = "qwen3-4b-instruct-q4_k_m.gguf",
    llama_cpp_base_url: str = "http://127.0.0.1:8080",
    llama_cpp_model_path: str = "",
    feedback_examples: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Stage B: 100% local transcript classification following exact priority:
      LM Studio (Qwen3 4B GGUF) -> llama.cpp -> Built-in Rule-Based Local Engine.
    Optionally receives curated contextual feedback examples retrieved from SQLite.
    """
    if not segments:
        return [], {"analysis_mode": "no_speech", "fallback_used": True, "fallback_reason": "No speech segments transcribed."}

    assert_local_only_provider(provider)
    duration = float(video_metadata.get("duration_seconds") or 0.0)
    chain = _build_priority_for_call(provider, priority_chain)
    feedback_block = ""
    if feedback_examples:
        from app.services.ai.feedback_learning_engine import (
            apply_rule_based_feedback_adjustments,
            format_feedback_examples_for_llm,
        )
        feedback_block = format_feedback_examples_for_llm(feedback_examples, purpose="classification")

    if chain == ["rule_based"]:
        rb_segments = _rule_based_classify_segments(segments, duration)
        fb_meta = {"adjusted_segments": 0, "applied_correction_ids": []}
        if feedback_examples:
            rb_segments, fb_meta = apply_rule_based_feedback_adjustments(rb_segments, feedback_examples, video_metadata)
        return rb_segments, {
            "analysis_mode": "rule_based_local",
            "provider_used": "rule_based",
            "fallback_used": True,
            "fallback_reason": "Configured for built-in rule-based local engine; uncertain boundaries flagged for review.",
            "feedback_examples_provided": len(feedback_examples or []),
            "feedback_rule_adjustments": fb_meta,
        }

    system_prompt = (
        "You are an expert educational video structure analyzer. "
        "Classify each transcript segment into EXACTLY ONE of these labels:\n"
        f"{', '.join(EDUCATIONAL_LABELS)}.\n\n"
        "CRITICAL RULES:\n"
        "1. If a teacher immediately begins defining or explaining a concept or diagram (even at 00:00), classify as 'main_explanation' or 'diagram_explanation'.\n"
        "2. Do NOT assume a fixed introduction duration (3s, 10s, 30s, 60s, or extended intros are all valid when supported by transcript evidence).\n"
        "3. Opening greetings, welcome statements, course/class/chapter introductions, teacher intros, learning objectives, and previous lesson recaps ('previous_recap') belong to the introduction until actual teaching begins.\n"
        "4. Do NOT classify every greeting or opening sentence as an introduction automatically if substantive teaching begins immediately.\n"
        "5. Current video transcript evidence ALWAYS takes priority over historical examples.\n"
        "6. If confidence is below 0.70, report honest lower confidence for manual review.\n"
        "7. Return strict JSON: {\"classifications\": [{\"segment_index\": int, \"label\": str, \"confidence\": float, \"reason\": str}]}.\n"
        "8. Never modify or invent timestamps."
    )
    if feedback_block:
        system_prompt = f"{system_prompt}\n\n{feedback_block}"
    chunk_size = 50
    results_by_idx: Dict[int, Dict[str, Any]] = {}
    last_chain_meta: Dict[str, Any] = {}

    for start in range(0, len(segments), chunk_size):
        chunk = segments[start : start + chunk_size]
        payload = {
            "video_metadata": {
                "title": video_metadata.get("title"),
                "class_name": video_metadata.get("class_name"),
                "subject": video_metadata.get("subject"),
                "language": video_metadata.get("detected_language") or video_metadata.get("language"),
                "medium": video_metadata.get("medium"),
                "duration_seconds": video_metadata.get("duration_seconds"),
            },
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
        parsed, chain_meta = call_local_llm_chain(
            system_prompt=system_prompt,
            user_prompt=json.dumps(payload, ensure_ascii=False),
            priority_chain=chain,
            lm_studio_model=model_name,
            lm_studio_base_url=lm_studio_base_url,
            llama_cpp_model=llama_cpp_model,
            llama_cpp_base_url=llama_cpp_base_url,
            llama_cpp_model_path=llama_cpp_model_path,
        )
        last_chain_meta = chain_meta
        if parsed is None:
            rb_segments = _rule_based_classify_segments(segments, duration)
            if feedback_examples:
                from app.services.ai.feedback_learning_engine import apply_rule_based_feedback_adjustments
                rb_segments, fb_meta = apply_rule_based_feedback_adjustments(rb_segments, feedback_examples, video_metadata)
                chain_meta["feedback_rule_adjustments"] = fb_meta
            chain_meta["feedback_examples_provided"] = len(feedback_examples or [])
            return rb_segments, chain_meta

        for item in parsed.get("classifications", []):
            idx = int(item["segment_index"])
            label = normalize_label(str(item.get("label", "main_explanation")))
            results_by_idx[idx] = {
                "classification_label": label,
                "classification_confidence": round(min(1.0, max(0.0, float(item.get("confidence", 0.8)))), 3),
                "classification_reason": sanitize_no_urdu_script(
                    str(item.get("reason", f"{chain_meta.get('provider_used')} local classification"))[:500]
                ),
            }

    last_chain_meta["feedback_examples_provided"] = len(feedback_examples or [])

    enriched = [
        {
            **seg,
            **results_by_idx.get(
                seg["segment_index"],
                {
                    "classification_label": "main_explanation",
                    "classification_confidence": 0.6,
                    "classification_reason": "Defaulted when omitted by local classifier",
                },
            ),
        }
        for seg in segments
    ]
    return enriched, last_chain_meta


def _detect_segment_content_kind(seg: Dict[str, Any]) -> str:
    text = (seg.get("text") or "").strip()
    label = seg.get("classification_label") or ""
    if EXERCISE_PATTERNS.search(text) or label == "questions":
        return "exercise"
    if NUMERICAL_PATTERNS.search(text):
        return "numerical"
    if DERIVATION_PATTERNS.search(text):
        return "derivation"
    if FORMULA_PATTERNS.search(text):
        return "formula"
    if EXAMPLE_PATTERNS.search(text) or label == "examples":
        return "example"
    if DEFINITION_PATTERNS.search(text):
        return "definition"
    return "concept"


def _build_descriptive_topic_title(
    group: List[Dict[str, Any]],
    fallback_num: int,
    detected_language: str = "English",
) -> str:
    labels = get_localized_section_labels(detected_language)
    prefix = labels["topic_prefix"]
    kind = _detect_segment_content_kind(group[0])

    # Friendly localized descriptor for educational content type
    kind_labels_en = {
        "definition": "Definition",
        "formula": "Formula",
        "derivation": "Derivation",
        "numerical": "Numerical Problem",
        "example": "Example",
        "exercise": "Exercise / Questions",
        "concept": "Concept",
    }
    kind_labels_hi = {
        "definition": "परिभाषा",
        "formula": "सूत्र",
        "derivation": "व्युत्पत्ति",
        "numerical": "आंकिक प्रश्न",
        "example": "उदाहरण",
        "exercise": "अभ्यास / प्रश्न",
        "concept": "मुख्य अवधारणा",
    }
    kind_text = kind_labels_hi[kind] if detected_language == "Hindi" else kind_labels_en[kind]

    # Pick the most informative sentence snippet from the first 2 segments (skip filler openers)
    raw = " ".join((s.get("text") or "").strip() for s in group[:2]).strip()
    cleaned = sanitize_no_urdu_script(re.sub(r"\s+", " ", raw))
    cleaned = re.sub(
        r"^(now let us|let us|next|moving on|so|okay|well|i think|ab hum|iske baad)\b[,:\s]*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()
    if detected_language == "Hindi" and cleaned and not DEVANAGARI_RE.search(cleaned):
        cleaned = roman_hindi_to_devanagari(cleaned)
    if not cleaned:
        return f"{prefix} {fallback_num}: {kind_text}"
    words = cleaned.split()
    snippet = " ".join(words[:7])
    if len(words) > 7:
        snippet += "..."
    return f"{prefix} {fallback_num}: {kind_text} — {snippet}"[:140]


def _rule_based_generate_topics(
    main_segments: List[Dict[str, Any]],
    main_start: float,
    main_end: float,
    detected_language: str = "English",
    scenes: Optional[List[Dict[str, Any]]] = None,
    silence_intervals: Optional[List[List[float]]] = None,
) -> List[Dict[str, Any]]:
    """
    Generate meaningful, contiguous, non-overlapping educational subdivisions anchored strictly
    to Whisper transcript boundaries. Splits on semantic content transitions (concepts, definitions,
    formulas, derivations, examples, numerical problems, exercises) — never arbitrary fixed chunks.
    """
    if not main_segments:
        return []

    total_main_dur = max(1.0, main_end - main_start)
    # Adaptive minimum span prevents excessive tiny fragments while staying short for brief videos
    min_topic_duration = max(8.0, min(45.0, total_main_dur * 0.08))

    scene_cuts = sorted(float(sc["start_time"]) for sc in (scenes or []) if sc.get("start_time", 0) > main_start + 5.0)
    long_pauses = [
        (s_start, s_end)
        for s_start, s_end in (silence_intervals or [])
        if (s_end - s_start) >= 1.2
    ]

    groups: List[List[Dict[str, Any]]] = [[main_segments[0]]]
    prev_kind = _detect_segment_content_kind(main_segments[0])

    for seg in main_segments[1:]:
        cur_group = groups[-1]
        cur_start = float(cur_group[0]["start_time"])
        seg_start = float(seg["start_time"])
        prev_end = float(cur_group[-1]["end_time"])

        elapsed_in_group = seg_start - cur_start
        cur_kind = _detect_segment_content_kind(seg)

        has_kind_transition = cur_kind != prev_kind and cur_kind in (
            "definition", "formula", "derivation", "numerical", "example", "exercise"
        )
        has_cue_shift = bool(TOPIC_SHIFT_PATTERNS.search(seg.get("text") or ""))
        has_scene_cut = any(prev_end - 1.2 <= cut <= seg_start + 1.2 for cut in scene_cuts)
        has_pause_gap = (seg_start - prev_end) >= 1.2 or any(
            prev_end - 0.5 <= ps <= seg_start + 0.5 for ps, _ in long_pauses
        )

        # Require genuine semantic transition (kind change or linguistic topic shift),
        # or BOTH a visual cut and pause — never split on an isolated scene cut alone!
        strong_boundary = (
            has_kind_transition
            or has_cue_shift
            or (has_scene_cut and has_pause_gap)
        )

        if elapsed_in_group >= min_topic_duration and strong_boundary:
            groups.append([seg])
            prev_kind = cur_kind
        else:
            cur_group.append(seg)

    # Merge tiny trailing fragment (< 5s) into previous topic unless it's a distinct exercise/numerical
    if len(groups) > 1:
        last_dur = float(main_end) - float(groups[-1][0]["start_time"])
        last_kind = _detect_segment_content_kind(groups[-1][0])
        if last_dur < 5.0 and last_kind not in ("exercise", "numerical"):
            groups[-2].extend(groups.pop())

    # Build strictly contiguous, gap-free, overlap-free topic timestamps covering [main_start, main_end]
    topics: List[Dict[str, Any]] = []
    for idx, grp in enumerate(groups, start=1):
        t_start = main_start if idx == 1 else float(grp[0]["start_time"])
        if idx < len(groups):
            # Seamless handoff to next topic's start_time (zero gap, zero overlap!)
            t_end = float(groups[idx][0]["start_time"])
        else:
            t_end = main_end
        if t_end <= t_start:
            continue
        combined_text = sanitize_no_urdu_script(" ".join((s.get("text") or "").strip() for s in grp[:2]).strip())
        if detected_language == "Hindi" and combined_text and not DEVANAGARI_RE.search(combined_text):
            combined_text = roman_hindi_to_devanagari(combined_text)
        kind = _detect_segment_content_kind(grp[0])
        topics.append({
            "topic_number": len(topics) + 1,
            "title": _build_descriptive_topic_title(grp, idx, detected_language=detected_language),
            "start_time": round(t_start, 3),
            "end_time": round(t_end, 3),
            "duration": round(t_end - t_start, 3),
            "description": combined_text[:260],
            "confidence": 0.72 if kind != "concept" else 0.66,
            "evidence": {
                "content_kind": kind,
                "start_segment_index": grp[0]["segment_index"],
                "end_segment_index": grp[-1]["segment_index"],
                "anchor_source": "rule_based_semantic_boundaries",
                "language": detected_language,
            },
        })

    return topics


def generate_topics_from_segments(
    main_segments: List[Dict[str, Any]],
    main_start: float,
    main_end: float,
    video_metadata: Dict[str, Any],
    provider: str = "lm_studio",
    model_name: str = "qwen3-4b",
    scenes: Optional[List[Dict[str, Any]]] = None,
    silence_intervals: Optional[List[List[float]]] = None,
    *,
    priority_chain: Optional[List[str]] = None,
    lm_studio_base_url: str = "http://127.0.0.1:1234",
    llama_cpp_model: str = "qwen3-4b-instruct-q4_k_m.gguf",
    llama_cpp_base_url: str = "http://127.0.0.1:8080",
    llama_cpp_model_path: str = "",
    feedback_examples: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Generate language-aware topic-wise educational chapters strictly anchored to real
    transcript segment indices via LM Studio -> llama.cpp -> Rule-Based Local Engine.
    """
    if not main_segments:
        return []

    assert_local_only_provider(provider)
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

    chain = _build_priority_for_call(provider, priority_chain)
    if chain != ["rule_based"]:
        feedback_block = ""
        if feedback_examples:
            from app.services.ai.feedback_learning_engine import format_feedback_examples_for_llm
            feedback_block = format_feedback_examples_for_llm(feedback_examples, purpose="topic_alignment")
        system_prompt = (
            "You are an expert curriculum designer generating meaningful topic and subtopic chapters for an educational video.\n"
            "Group the provided transcript segments into contiguous, non-overlapping educational subdivisions.\n"
            f"LANGUAGE REQUIREMENT: {lang_instruction}\n"
            "CRITICAL RULES:\n"
            "1. Identify genuine shifts in concepts, definitions, formulas, derivations, examples, numerical problems, and exercises.\n"
            "2. Write concise, descriptive academic topic titles (e.g. 'Definition of Photosynthesis', 'Derivation of Force Equation', 'Numerical Problem: Momentum'). Never use filler speech as a title.\n"
            "3. Do NOT split into arbitrary fixed-duration chunks and avoid excessive tiny subdivisions.\n"
            "4. Select ONLY 'start_segment_index' and 'end_segment_index' from the provided segments; NEVER invent timestamps or copy times from historical examples.\n"
            "5. Cover every segment in chronological order without gaps or overlaps.\n"
            "6. Return strict JSON: {\"topics\": [{\"start_segment_index\": int, \"end_segment_index\": int, \"title\": str, \"description\": str, \"confidence\": float}]}."
        )
        if feedback_block:
            system_prompt = f"{system_prompt}\n\n{feedback_block}"
        # Overlapping sliding window for very long / multi-hour transcripts so topics are not cut at window boundaries
        chunk_size = 100
        overlap = 8
        topics: List[Dict[str, Any]] = []
        c_start = 0
        while c_start < len(main_segments):
            context_start = max(0, c_start - overlap)
            seg_chunk = main_segments[context_start : c_start + chunk_size]
            core_start_idx = main_segments[c_start]["segment_index"]
            is_first_chunk = c_start == 0
            is_last_chunk = (c_start + chunk_size) >= len(main_segments)
            payload = {
                "video_metadata": {
                    "title": video_metadata.get("title"),
                    "class_name": video_metadata.get("class_name"),
                    "subject": video_metadata.get("subject"),
                    "language": detected_lang,
                    "medium": video_metadata.get("medium"),
                },
                "context_note": (
                    "Leading overlapping segments are context from the previous window; "
                    f"begin emitting new topics starting from segment_index >= {core_start_idx} unless continuing."
                    if not is_first_chunk
                    else None
                ),
                "segments": [
                    {
                        "segment_index": s["segment_index"],
                        "start_time": s["start_time"],
                        "end_time": s["end_time"],
                        "label": s.get("classification_label"),
                        "text": s["text"],
                    }
                    for s in seg_chunk
                ],
            }
            parsed, chain_meta = call_local_llm_chain(
                system_prompt=system_prompt,
                user_prompt=json.dumps(payload, ensure_ascii=False),
                priority_chain=chain,
                lm_studio_model=model_name,
                lm_studio_base_url=lm_studio_base_url,
                llama_cpp_model=llama_cpp_model,
                llama_cpp_base_url=llama_cpp_base_url,
                llama_cpp_model_path=llama_cpp_model_path,
            )
            if not parsed:
                topics = []
                break
            seg_by_idx = {s["segment_index"]: s for s in seg_chunk}
            ordered_indices = [s["segment_index"] for s in seg_chunk]
            min_idx, max_idx = ordered_indices[0], ordered_indices[-1]
            raw_topics = sorted(parsed.get("topics", []), key=lambda x: int(x.get("start_segment_index", min_idx)))
            for t_num, raw in enumerate(raw_topics, start=1):
                s_idx = max(min_idx, min(max_idx, int(raw["start_segment_index"])))
                e_idx = max(s_idx, min(max_idx, int(raw["end_segment_index"])))
                if not is_first_chunk and e_idx < core_start_idx:
                    continue
                if s_idx not in seg_by_idx or e_idx not in seg_by_idx:
                    continue
                start_t = main_start if (is_first_chunk and t_num == 1) else max(main_start, float(seg_by_idx[s_idx]["start_time"]))
                if t_num < len(raw_topics):
                    nxt_s_idx = max(min_idx, min(max_idx, int(raw_topics[t_num]["start_segment_index"])))
                    end_t = float(seg_by_idx[nxt_s_idx]["start_time"]) if nxt_s_idx in seg_by_idx else float(seg_by_idx[e_idx]["end_time"])
                elif is_last_chunk:
                    end_t = main_end
                else:
                    end_t = float(main_segments[c_start + chunk_size]["start_time"])
                end_t = min(main_end, end_t)
                if end_t <= start_t:
                    continue
                raw_title = sanitize_no_urdu_script(str(raw.get("title") or f"Topic {len(topics) + 1}").strip()[:500])
                raw_desc = sanitize_no_urdu_script(str(raw.get("description") or "").strip())
                if detected_lang == "Hindi":
                    if raw_title and not DEVANAGARI_RE.search(raw_title):
                        raw_title = roman_hindi_to_devanagari(raw_title)
                    if raw_desc and not DEVANAGARI_RE.search(raw_desc):
                        raw_desc = roman_hindi_to_devanagari(raw_desc)
                # Merge identical/continued topic across overlapping window boundary
                if (
                    topics
                    and not is_first_chunk
                    and raw_title.strip().lower() == topics[-1]["title"].strip().lower()
                ):
                    topics[-1]["end_time"] = round(end_t, 3)
                    topics[-1]["duration"] = round(max(0.0, topics[-1]["end_time"] - topics[-1]["start_time"]), 3)
                    topics[-1]["evidence"]["end_segment_index"] = e_idx
                    continue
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
                        "anchor_source": f"{chain_meta.get('provider_used')}_transcript_segments",
                        "language": detected_lang,
                    },
                })
            c_start += chunk_size
        if topics:
            # Final strict contiguity stitch across all chunks
            topics[0]["start_time"] = round(main_start, 3)
            for i in range(len(topics) - 1):
                topics[i]["end_time"] = topics[i + 1]["start_time"]
                topics[i]["duration"] = round(max(0.0, topics[i]["end_time"] - topics[i]["start_time"]), 3)
            topics[-1]["end_time"] = round(main_end, 3)
            topics[-1]["duration"] = round(max(0.0, topics[-1]["end_time"] - topics[-1]["start_time"]), 3)
            return [t for t in topics if t["duration"] > 0]

    return _rule_based_generate_topics(
        main_segments=main_segments,
        main_start=main_start,
        main_end=main_end,
        detected_language=detected_lang,
        scenes=scenes,
        silence_intervals=silence_intervals,
    )
