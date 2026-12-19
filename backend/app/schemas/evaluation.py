from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class GroundTruthTopic(BaseModel):
    title: str
    start_time: float
    end_time: float


class GroundTruthVideoItem(BaseModel):
    video_uid: Optional[str] = None
    external_id: Optional[str] = None
    filename: str
    language: str
    subject: str
    duration_seconds: float
    scenario: Optional[str] = None  # e.g., no_intro, direct_teaching, long_intro, animated_intro, no_spoken_outro
    intro_start: Optional[float] = None
    intro_end: Optional[float] = None
    main_content_start: Optional[float] = None
    main_content_end: Optional[float] = None
    outro_start: Optional[float] = None
    outro_end: Optional[float] = None
    topics: List[GroundTruthTopic] = []


class EvaluationRequest(BaseModel):
    ground_truth: List[GroundTruthVideoItem]
    tolerance_seconds: float = 5.0
    use_database_predictions: bool = True
    predictions: Optional[List[Dict[str, Any]]] = None
