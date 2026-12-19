from typing import List, Optional
from pydantic import BaseModel, Field


class TopicEditItem(BaseModel):
    topic_number: int
    title: str
    start_time: float = Field(..., ge=0.0)
    end_time: float = Field(..., ge=0.0)
    description: Optional[str] = None


class ReviewSubmission(BaseModel):
    reviewer_name: str = "Admin Reviewer"
    decision: str  # approved, rejected, corrected, reprocess_requested
    notes: Optional[str] = None

    intro_start: Optional[float] = None
    intro_end: Optional[float] = None
    main_content_start: Optional[float] = None
    main_content_end: Optional[float] = None
    outro_start: Optional[float] = None
    outro_end: Optional[float] = None
    topics: Optional[List[TopicEditItem]] = None
