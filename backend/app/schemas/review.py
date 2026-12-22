from typing import List, Optional
from pydantic import BaseModel, Field


class TopicEditItem(BaseModel):
    topic_number: int
    title: str
    start_time: float = Field(..., ge=0.0)
    end_time: float = Field(..., ge=0.0)
    description: Optional[str] = None


class SegmentCorrectionItem(BaseModel):
    segment_index: int
    classification_label: Optional[str] = None
    start_time: Optional[float] = Field(default=None, ge=0.0)
    end_time: Optional[float] = Field(default=None, ge=0.0)
    assigned_topic_number: Optional[int] = None
    topic_name: Optional[str] = None
    correction_reason: Optional[str] = None


class ReviewSubmission(BaseModel):
    reviewer_name: str = "Admin Reviewer"
    decision: str  # approved, rejected, corrected, reprocess_requested
    notes: Optional[str] = None
    correction_reason: Optional[str] = None
    validation_status: str = "validated"  # validated or pending_validation
    dataset_split: str = "train"  # train or holdout_validation

    intro_start: Optional[float] = None
    intro_end: Optional[float] = None
    main_content_start: Optional[float] = None
    main_content_end: Optional[float] = None
    outro_start: Optional[float] = None
    outro_end: Optional[float] = None
    topics: Optional[List[TopicEditItem]] = None

    # Metadata & segment/topic-mapping corrections
    class_name: Optional[str] = None
    subject: Optional[str] = None
    chapter: Optional[str] = None
    language: Optional[str] = None
    medium: Optional[str] = None
    segment_corrections: Optional[List[SegmentCorrectionItem]] = None
