from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from sqlalchemy.orm import Session
from app.models.feedback import FeedbackApplication, UserCorrection


STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "in", "on", "at", "to", "for", "from", "of", "by", "with", "as", "and",
    "or", "not", "this", "that", "these", "those", "it", "its", "we", "you",
    "he", "she", "they", "our", "your", "their", "what", "which", "who",
    "how", "when", "where", "why", "will", "can", "could", "would", "should",
    "do", "does", "did", "have", "has", "had", "into", "about", "today",
    "video", "lesson", "class", "topic", "chapter", "hello", "welcome",
    "hai", "hain", "ka", "ki", "ke", "ko", "se", "mein", "me", "par",
    "aur", "yah", "yeh", "woh", "hum", "aap", "is", "us", "ek", "kya",
    "है", "हैं", "था", "थे", "का", "की", "के", "को", "से", "में", "पर",
    "और", "यह", "वह", "हम", "आप", "इस", "उस", "एक", "क्या", "हूँ", "हो",
}

TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F]{2,}")
GRADE_NUM_RE = re.compile(r"(\d{1,2})")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_text(val: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (val or "").strip().lower())


def normalize_language(lang: Optional[str]) -> str:
    low = normalize_text(lang)
    if low in ("hi", "hindi", "हिन्दी", "हिंदी"):
        return "hindi"
    if low in ("en", "english", "eng"):
        return "english"
    if low in ("hi-en", "hinglish", "bilingual"):
        return "hinglish"
    return low


def normalize_class_name(cls_name: Optional[str]) -> str:
    raw = normalize_text(cls_name)
    if not raw:
        return ""
    m = GRADE_NUM_RE.search(raw)
    if m:
        return m.group(1)
    return raw


def extract_keywords(text: Optional[str]) -> Set[str]:
    if not text:
        return set()
    tokens = TOKEN_RE.findall(text.lower())
    return {t for t in tokens if t not in STOPWORDS and len(t) >= 2}


def _jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    union = len(a | b)
    return inter / union if union > 0 else 0.0


def _normalized_value_signature(corr: UserCorrection) -> str:
    val = corr.corrected_value
    if isinstance(val, dict):
        if "label" in val:
            return normalize_text(str(val["label"]))
        if "classification_label" in val:
            return normalize_text(str(val["classification_label"]))
        if "title" in val:
            return normalize_text(str(val["title"]))
    if isinstance(val, str):
        return normalize_text(val)
    if corr.corrected_start_time is not None or corr.corrected_end_time is not None:
        return f"time:{corr.corrected_start_time}:{corr.corrected_end_time}"
    return str(val or "").strip().lower()


def detect_contradictions(db: Session, commit: bool = True) -> List[Dict[str, Any]]:
    """
    Scan non-rejected corrections in user_corrections to detect conflicting labels or
    incompatible corrected boundaries on equivalent inputs. Flags contradictory rows so
    unresolved conflicts do not pollute Qwen3 prompts or LoRA exports.
    """
    rows = (
        db.query(UserCorrection)
        .filter(UserCorrection.validation_status != "rejected")
        .order_by(UserCorrection.created_at.asc(), UserCorrection.id.asc())
        .all()
    )

    conflicts_by_id: Dict[int, str] = {}

    for i in range(len(rows)):
        a = rows[i]
        kw_a = extract_keywords(a.transcript_excerpt or a.related_transcript)
        sig_a = _normalized_value_signature(a)
        lang_a = normalize_language(a.language)
        subj_a = normalize_text(a.corrected_subject or a.original_subject)

        for j in range(i + 1, len(rows)):
            b = rows[j]
            if a.field_name != b.field_name:
                continue

            conflict_reason: Optional[str] = None
            sig_b = _normalized_value_signature(b)

            # Same video & same field with conflicting target labels/boundaries (separate rows)
            if a.video_id == b.video_id and sig_a != sig_b:
                if a.corrected_start_time is not None and b.corrected_start_time is not None:
                    diff_s = abs((a.corrected_start_time or 0.0) - (b.corrected_start_time or 0.0))
                    diff_e = abs((a.corrected_end_time or 0.0) - (b.corrected_end_time or 0.0))
                    if max(diff_s, diff_e) > 5.0:
                        conflict_reason = (
                            f"Conflicting timestamp bounds on same video ({a.correction_id} vs {b.correction_id})"
                        )
                elif a.correction_type == b.correction_type and sig_a and sig_b and sig_a != sig_b:
                    # Only if same segment/topic or metadata field
                    if a.field_name in ("class_name", "subject", "language", "medium") or (
                        extract_keywords(a.transcript_excerpt) == extract_keywords(b.transcript_excerpt)
                    ):
                        conflict_reason = (
                            f"Conflicting value for '{a.field_name}' on same video ({a.correction_id}: {sig_a} vs {b.correction_id}: {sig_b})"
                        )

            # Cross-video equivalent transcript excerpt & domain metadata with opposite category classification
            if conflict_reason is None and a.video_id != b.video_id:
                kw_b = extract_keywords(b.transcript_excerpt or b.related_transcript)
                sim = _jaccard(kw_a, kw_b)
                lang_b = normalize_language(b.language)
                subj_b = normalize_text(b.corrected_subject or b.original_subject)
                if (
                    sim >= 0.65
                    and len(kw_a) >= 3
                    and (not lang_a or not lang_b or lang_a == lang_b)
                    and (not subj_a or not subj_b or subj_a == subj_b)
                ):
                    if a.correction_type == "category_classification" and sig_a != sig_b:
                        conflict_reason = (
                            f"Contradictory category labels on similar transcript (Jaccard={sim:.2f}): "
                            f"{a.correction_id}='{sig_a}' vs {b.correction_id}='{sig_b}'"
                        )
                    elif (
                        a.correction_type in ("intro_boundary", "outro_boundary")
                        and a.corrected_start_time is not None
                        and b.corrected_start_time is not None
                    ):
                        dur_a = (a.corrected_end_time or 0.0) - (a.corrected_start_time or 0.0)
                        dur_b = (b.corrected_end_time or 0.0) - (b.corrected_start_time or 0.0)
                        if abs(dur_a - dur_b) > 25.0:
                            conflict_reason = (
                                f"Divergent {a.correction_type} correction on similar opening/closing transcript "
                                f"({a.correction_id}={dur_a:.1f}s vs {b.correction_id}={dur_b:.1f}s)"
                            )

            if conflict_reason:
                conflicts_by_id[a.id] = conflict_reason
                conflicts_by_id[b.id] = conflict_reason

    detected: List[Dict[str, Any]] = []
    for row in rows:
        if row.id in conflicts_by_id:
            row.is_contradictory = True
            row.conflict_details = conflicts_by_id[row.id]
            detected.append({
                "correction_id": row.correction_id,
                "field_name": row.field_name,
                "reason": conflicts_by_id[row.id],
            })
        else:
            row.is_contradictory = False
            row.conflict_details = None

    if commit:
        db.commit()
    return detected


def compute_relevance_score(
    correction: UserCorrection,
    *,
    video_metadata: Dict[str, Any],
    transcript_keywords: Set[str],
    duration_seconds: float = 0.0,
    prefer_validated_bonus: float = 0.25,
) -> Tuple[float, List[str]]:
    """
    Compute context similarity score between a historical UserCorrection and the current video.
    Requires genuine domain or keyword grounding so unrelated corrections are excluded.
    """
    score = 0.0
    reasons: List[str] = []
    grounding_signals = 0

    cur_lang = normalize_language(video_metadata.get("detected_language") or video_metadata.get("language"))
    cor_lang = normalize_language(correction.language)
    if cur_lang and cor_lang:
        if cur_lang == cor_lang:
            score += 0.24
            reasons.append(f"language:{correction.language}")
            grounding_signals += 1
        elif {cur_lang, cor_lang} == {"hindi", "hinglish"}:
            score += 0.10
            reasons.append("language_family:hindi_hinglish")
        else:
            score -= 0.18

    cur_med = normalize_text(video_metadata.get("medium"))
    cor_med = normalize_text(correction.medium)
    if cur_med and cor_med:
        if cur_med == cor_med:
            score += 0.10
            reasons.append(f"medium:{correction.medium}")
        else:
            score -= 0.08

    cur_cls = normalize_class_name(video_metadata.get("class_name"))
    cor_cls = normalize_class_name(correction.corrected_class or correction.original_class)
    if cur_cls and cor_cls:
        if cur_cls == cor_cls:
            score += 0.22
            reasons.append(f"class:{cor_cls}")
            grounding_signals += 1
        elif cur_cls.isdigit() and cor_cls.isdigit():
            diff = abs(int(cur_cls) - int(cor_cls))
            if diff <= 1:
                score += 0.08
                reasons.append(f"adjacent_class:{cor_cls}")
            elif diff >= 3:
                score -= 0.10

    cur_subj = normalize_text(video_metadata.get("subject"))
    cor_subj = normalize_text(correction.corrected_subject or correction.original_subject)
    if cur_subj and cor_subj:
        if cur_subj == cor_subj or cur_subj in cor_subj or cor_subj in cur_subj:
            score += 0.26
            reasons.append(f"subject:{cor_subj}")
            grounding_signals += 1
        else:
            score -= 0.14

    # Topic / chapter alignment
    target_topic_kw = extract_keywords(
        f"{video_metadata.get('title') or ''} {video_metadata.get('chapter') or ''}"
    ) | transcript_keywords
    cor_topic_kw = extract_keywords(
        f"{correction.topic_name or ''} {correction.corrected_topic or ''} {correction.original_topic or ''}"
    )
    topic_sim = _jaccard(target_topic_kw, cor_topic_kw)
    if topic_sim > 0:
        pts = min(0.25, topic_sim * 0.6)
        score += pts
        reasons.append(f"topic_overlap:{topic_sim:.2f}")
        grounding_signals += 1

    # Transcript keyword overlap
    cor_tx_kw = extract_keywords(correction.transcript_excerpt or correction.related_transcript)
    overlap_kw = transcript_keywords & cor_tx_kw
    if overlap_kw and cor_tx_kw:
        tx_ratio = len(overlap_kw) / max(min(len(cor_tx_kw), 12), 1)
        pts = min(0.36, tx_ratio * 0.45)
        score += pts
        reasons.append(f"transcript_keywords:{','.join(sorted(overlap_kw)[:4])}")
        grounding_signals += 1

    # Structural duration similarity
    if duration_seconds > 0 and correction.video_duration and correction.video_duration > 0:
        dur_ratio = min(duration_seconds, correction.video_duration) / max(duration_seconds, correction.video_duration)
        if dur_ratio >= 0.55:
            score += 0.08
            reasons.append(f"duration_match:{dur_ratio:.2f}")

    # Zero domain grounding (neither class, subject, language, topic nor transcript overlap) -> exclude
    if grounding_signals == 0:
        return 0.0, []

    # If neither subject/class/topic nor transcript keywords match (language alone is NOT enough for cross-subject)
    has_semantic_anchor = (
        (cur_subj and cor_subj and (cur_subj == cor_subj or cur_subj in cor_subj or cor_subj in cur_subj))
        or (cur_cls and cor_cls and cur_cls == cor_cls)
        or topic_sim >= 0.12
        or bool(overlap_kw)
    )
    if not has_semantic_anchor:
        return 0.0, []

    # Strongly prefer validated corrections over pending ones
    if correction.validation_status == "validated":
        score += prefer_validated_bonus
        reasons.append("validated_feedback")
    elif correction.validation_status == "pending_validation":
        reasons.append("pending_validation")

    return round(max(0.0, score), 4), reasons


def retrieve_relevant_feedback(
    db: Session,
    *,
    video_metadata: Dict[str, Any],
    segments: List[Dict[str, Any]],
    exclude_video_id: Optional[int] = None,
    max_examples: int = 5,
    min_relevance: float = 0.20,
    require_validated: bool = False,
    include_contradictory: bool = False,
    allowed_splits: Tuple[str, ...] = ("train",),
) -> List[Dict[str, Any]]:
    """
    Retrieve top-K relevant historical corrections for the current video without ever loading
    or dumping the entire feedback database into the LLM prompt.
    Never retrieves holdout validation examples, rejected records, or unresolved contradictions.
    """
    if max_examples <= 0:
        return []

    query = db.query(UserCorrection).filter(
        UserCorrection.dataset_split.in_(list(allowed_splits)),
        UserCorrection.validation_status != "rejected",
    )
    if require_validated:
        query = query.filter(UserCorrection.validation_status == "validated")
    if not include_contradictory:
        query = query.filter(UserCorrection.is_contradictory == False)
    if exclude_video_id is not None:
        query = query.filter(UserCorrection.video_id != exclude_video_id)

    # Bounded candidate window so 19,000+ catalog / thousands of edits stay low-RAM on i7-5600U
    candidates = (
        query.order_by(
            (UserCorrection.validation_status == "validated").desc(),
            UserCorrection.created_at.desc(),
        )
        .limit(300)
        .all()
    )
    if not candidates:
        return []

    transcript_text = " ".join((s.get("text") or "").strip() for s in segments[:80])
    transcript_keywords = extract_keywords(transcript_text)
    duration_seconds = float(video_metadata.get("duration_seconds") or 0.0)

    scored: List[Tuple[bool, float, UserCorrection, List[str]]] = []
    for corr in candidates:
        rel_score, reasons = compute_relevance_score(
            corr,
            video_metadata=video_metadata,
            transcript_keywords=transcript_keywords,
            duration_seconds=duration_seconds,
        )
        if rel_score >= min_relevance and reasons:
            is_val = corr.validation_status == "validated"
            scored.append((is_val, rel_score, corr, reasons))

    # Strict ranking: validated first, then relevance score descending, then newest first
    scored.sort(key=lambda item: (item[0], item[1], item[2].created_at.timestamp() if item[2].created_at else 0.0), reverse=True)

    selected: List[Dict[str, Any]] = []
    for is_val, rel_score, corr, reasons in scored[:max_examples]:
        selected.append({
            "correction_pk": corr.id,
            "correction_id": corr.correction_id,
            "video_id": corr.video_id,
            "video_name": corr.video_name,
            "field_name": corr.field_name,
            "correction_type": corr.correction_type,
            "class_name": corr.corrected_class or corr.original_class,
            "subject": corr.corrected_subject or corr.original_subject,
            "topic_name": corr.corrected_topic or corr.topic_name or corr.original_topic,
            "language": corr.language,
            "medium": corr.medium,
            "original_ai_prediction": corr.original_ai_prediction,
            "corrected_value": corr.corrected_value,
            "original_start_time": corr.original_start_time,
            "original_end_time": corr.original_end_time,
            "corrected_start_time": corr.corrected_start_time,
            "corrected_end_time": corr.corrected_end_time,
            "transcript_excerpt": (corr.transcript_excerpt or "")[:240],
            "correction_reason": (corr.correction_reason or "")[:180],
            "validation_status": corr.validation_status,
            "confidence_before_correction": corr.confidence_before_correction,
            "relevance_score": rel_score,
            "match_reasons": reasons,
        })

    return selected


def format_feedback_examples_for_llm(
    examples: List[Dict[str, Any]],
    purpose: str = "classification",
    max_chars: int = 2400,
) -> str:
    """
    Format relevant historical reviewer feedback into a compact, strict prompt section for Qwen3.
    Explicitly separates past examples from current video evidence so timestamps are never copied.
    """
    if not examples:
        return ""

    header = (
        f"HISTORICAL VALIDATED FEEDBACK EXAMPLES FOR CONTEXT ONLY ({purpose.upper()}):\n"
        "IMPORTANT GUARDRAILS:\n"
        "- These are past human corrections from SIMILAR educational videos.\n"
        "- Analyze the CURRENT video's Whisper transcript & timeline INDEPENDENTLY.\n"
        "- NEVER copy timestamps from historical examples into the current video.\n"
        "- NEVER override stronger current transcript evidence with an old correction.\n"
        "- If current video evidence conflicts or is ambiguous, assign lower confidence so human review is triggered.\n"
    )
    lines = [header]
    used_chars = len(header)

    for idx, ex in enumerate(examples, start=1):
        block = (
            f"Example {idx} [{ex['correction_id']} | status={ex['validation_status']} | score={ex['relevance_score']}]:\n"
            f"  Metadata: class={ex.get('class_name') or '—'}, subject={ex.get('subject') or '—'}, "
            f"lang={ex.get('language') or '—'}, topic={ex.get('topic_name') or '—'}\n"
            f"  Type: {ex['correction_type']} ({ex['field_name']})\n"
            f"  Transcript Excerpt: {ex.get('transcript_excerpt') or '—'}\n"
            f"  Original AI Prediction: {ex.get('original_ai_prediction')}\n"
            f"  Reviewer Correction: {ex.get('corrected_value')}\n"
        )
        if ex.get("correction_reason"):
            block += f"  Reason: {ex['correction_reason']}\n"
        if used_chars + len(block) > max_chars:
            break
        lines.append(block)
        used_chars += len(block)

    return "\n".join(lines)


def apply_rule_based_feedback_adjustments(
    segments: List[Dict[str, Any]],
    feedback_examples: List[Dict[str, Any]],
    video_metadata: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Lightweight, evidence-safe contextual adjustment used ONLY in built-in rule-based fallback
    when no local LLM server is active. Never alters timestamps; only nudges borderline segments
    when validated feedback shares strong domain keyword overlap.
    """
    if not segments or not feedback_examples:
        return segments, {"adjusted_segments": 0, "applied_correction_ids": []}

    cat_examples = [
        ex for ex in feedback_examples
        if ex.get("correction_type") in ("category_classification", "intro_boundary", "outro_boundary")
        and ex.get("validation_status") == "validated"
    ]
    if not cat_examples:
        return segments, {"adjusted_segments": 0, "applied_correction_ids": []}

    adjusted = 0
    applied_ids: Set[str] = set()
    updated_segments: List[Dict[str, Any]] = []

    for seg in segments:
        seg_copy = dict(seg)
        cur_label = seg_copy.get("classification_label")
        cur_conf = float(seg_copy.get("classification_confidence") or 0.7)
        seg_kw = extract_keywords(seg_copy.get("text"))

        # Only consider adjustment if current evidence is borderline (< 0.75) and transcript overlap is strong
        if cur_conf < 0.75 and len(seg_kw) >= 2:
            for ex in cat_examples:
                ex_kw = extract_keywords(ex.get("transcript_excerpt"))
                sim = _jaccard(seg_kw, ex_kw)
                if sim < 0.30:
                    continue

                target_label: Optional[str] = None
                cval = ex.get("corrected_value")
                if ex.get("correction_type") == "category_classification":
                    if isinstance(cval, dict) and cval.get("label"):
                        target_label = str(cval["label"])
                    elif isinstance(cval, str):
                        target_label = cval
                elif ex.get("correction_type") == "intro_boundary" and ex.get("corrected_end_time") == 0.0:
                    if cur_label in ("greeting", "lesson_introduction", "welcome_message"):
                        target_label = "main_explanation"

                if target_label and target_label != cur_label:
                    seg_copy["classification_label"] = target_label
                    seg_copy["classification_confidence"] = round(min(0.79, cur_conf + 0.08), 3)
                    seg_copy["classification_reason"] = (
                        f"Adjusted using validated feedback {ex['correction_id']} (overlap={sim:.2f}): "
                        f"{seg_copy.get('classification_reason', '')}"
                    )[:480]
                    adjusted += 1
                    applied_ids.add(ex["correction_id"])
                    break

        updated_segments.append(seg_copy)

    return updated_segments, {
        "adjusted_segments": adjusted,
        "applied_correction_ids": sorted(applied_ids),
    }


def record_feedback_applications(
    db: Session,
    *,
    video_id: int,
    job_id: Optional[int],
    examples: List[Dict[str, Any]],
    provider_used: str,
    applied_stage: str = "classification",
) -> int:
    """Persist audit records linking retrieved feedback examples to this analysis run and update reuse counters."""
    if not examples:
        return 0

    count = 0
    now = utcnow()
    for ex in examples:
        corr = db.query(UserCorrection).filter(UserCorrection.id == ex["correction_pk"]).first()
        if not corr:
            continue
        db.add(
            FeedbackApplication(
                video_id=video_id,
                job_id=job_id,
                correction_pk=corr.id,
                correction_id=corr.correction_id,
                relevance_score=float(ex.get("relevance_score", 0.0)),
                match_reasons=ex.get("match_reasons") or [],
                provider_used=provider_used,
                applied_stage=applied_stage,
            )
        )
        corr.reuse_count = int(corr.reuse_count or 0) + 1
        corr.last_reused_at = now
        count += 1

    db.commit()
    return count
