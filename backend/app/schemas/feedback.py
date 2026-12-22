from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class CorrectionUpdateRequest(BaseModel):
    corrected_value: Optional[Any] = None
    corrected_class: Optional[str] = None
    corrected_subject: Optional[str] = None
    corrected_topic: Optional[str] = None
    topic_name: Optional[str] = None
    corrected_start_time: Optional[float] = Field(default=None, ge=0.0)
    corrected_end_time: Optional[float] = Field(default=None, ge=0.0)
    language: Optional[str] = None
    medium: Optional[str] = None
    correction_reason: Optional[str] = None
    validation_status: Optional[str] = None  # validated, pending_validation, rejected
    dataset_split: Optional[str] = None  # train, holdout_validation
    reviewer_name: str = "Feedback Reviewer"


class FeedbackConfigUpdate(BaseModel):
    feedback_learning_enabled: Optional[bool] = None
    feedback_max_examples: Optional[int] = Field(default=None, ge=1, le=20)
    feedback_require_validated: Optional[bool] = None
    feedback_min_relevance: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    feedback_holdout_min_samples: Optional[int] = Field(default=None, ge=1, le=100)
    auto_lora_training_enabled: Optional[bool] = None
    model_version: Optional[str] = None


class RetrievalPreviewRequest(BaseModel):
    title: Optional[str] = None
    class_name: Optional[str] = None
    subject: Optional[str] = None
    chapter: Optional[str] = None
    language: Optional[str] = "English"
    medium: Optional[str] = None
    duration_seconds: float = 120.0
    transcript_text: str = ""
    max_examples: Optional[int] = None
    require_validated: Optional[bool] = None


class FeedbackEvaluationRequest(BaseModel):
    tolerance_seconds: float = Field(default=5.0, ge=0.5, le=60.0)
    min_samples: int = Field(default=5, ge=1, le=100)
    run_live_ab_comparison: bool = True


class LoraDatasetExportRequest(BaseModel):
    name: str = "EduStamp Validated Feedback Dataset"
    approved_by_user: bool = False
    include_pending: bool = False
    notes: str = ""
