from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field


class TranscriptSegmentOut(BaseModel):
    id: int
    segment_index: int
    start_time: float
    end_time: float
    text: str
    words_json: Optional[List[dict[str, Any]]] = None
    classification_label: Optional[str] = None
    classification_confidence: Optional[float] = None
    classification_reason: Optional[str] = None
    human_corrected_label: Optional[str] = None
    assigned_topic_number: Optional[int] = None


class TranscriptOut(BaseModel):
    id: int
    provider: str
    model_name: str
    detected_language: Optional[str] = None
    full_text: str
    word_count: int
    vad_silence_intervals: Optional[List[List[float]]] = None
    segments: List[TranscriptSegmentOut] = []


class TopicOut(BaseModel):
    id: int
    topic_number: int
    title: str
    start_time: float
    end_time: float
    duration: float
    description: Optional[str] = None
    source: str
    confidence: Optional[float] = None
    evidence: Optional[dict[str, Any]] = None


class BoundarySection(BaseModel):
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    duration: float = 0.0
    present: bool = True
    label: Optional[str] = None
    detection_status: str = "not_detected"
    confidence: Optional[float] = None
    uncertain: bool = False
    evidence: List[str] = []


class VideoReportResponse(BaseModel):
    video: dict[str, Any]
    detected_language: str = "English"
    section_labels: dict[str, str] = {}
    ai_boundaries: dict[str, BoundarySection]
    effective_boundaries: dict[str, BoundarySection]
    topics: List[TopicOut]
    transcript: Optional[TranscriptOut] = None
    overall_confidence: float
    confidence_disclaimer: str = (
        "Confidence scores reflect signal agreement across audio, transcript, and visual cues; "
        "they are not a guarantee of timestamp accuracy."
    )
    requires_manual_review: bool
    review_reasons: List[str] = []
    validation_report: Optional[dict[str, Any]] = None
    visual_analysis: Optional[dict[str, Any]] = None
    ai_evidence: Optional[dict[str, Any]] = None
    reviews: List[dict[str, Any]] = []
    revision_history: List[dict[str, Any]] = []
    logs: List[dict[str, Any]] = []
