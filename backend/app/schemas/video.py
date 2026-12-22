from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field


class VideoBase(BaseModel):
    external_id: Optional[str] = None
    title: Optional[str] = None
    class_name: Optional[str] = None
    subject: Optional[str] = None
    chapter: Optional[str] = None
    language: Optional[str] = "en"
    medium: Optional[str] = None


class VideoCreate(VideoBase):
    filename: str
    storage_path: str
    storage_backend: str = "local"
    duration_seconds: Optional[float] = None


class VideoUpdate(VideoBase):
    pass


class VideoSummaryRow(BaseModel):
    id: int
    video_uid: str
    external_id: Optional[str] = None
    filename: str
    title: Optional[str] = None
    class_name: Optional[str] = None
    subject: Optional[str] = None
    chapter: Optional[str] = None
    language: Optional[str] = None
    medium: Optional[str] = None
    duration_seconds: Optional[float] = None
    intro_duration: Optional[float] = None
    main_content_duration: Optional[float] = None
    outro_duration: Optional[float] = None
    overall_confidence: Optional[float] = None
    processing_status: str
    review_status: str
    requires_review: bool
    error_message: Optional[str] = None
    created_at: datetime
    processed_at: Optional[datetime] = None


class PaginatedVideosResponse(BaseModel):
    items: List[VideoSummaryRow]
    total: int
    page: int
    page_size: int
    total_pages: int


class DashboardStats(BaseModel):
    total_videos: int
    completed_videos: int
    pending_videos: int
    processing_videos: int
    failed_videos: int
    videos_requiring_review: int
    approved_videos: int
    processing_success_rate: float
    overall_progress_percent: float
    avg_processing_time_seconds: float = 0.0
    processing_speed_videos_per_hour: float = 0.0
    estimated_remaining_seconds: Optional[float] = None
    recent_activity: List[dict[str, Any]]
    processing_history: List[dict[str, Any]]
    batch_summary: List[dict[str, Any]]
    error_statistics: List[dict[str, Any]]
    filter_options: dict[str, List[str]]


class FolderImportRequest(BaseModel):
    folder_path: str
    recursive: bool = True
    batch_name: Optional[str] = None
    default_class_name: Optional[str] = None
    default_subject: Optional[str] = None
    default_language: str = "auto"
    auto_process: bool = False


class BulkProcessRequest(BaseModel):
    video_ids: Optional[List[int]] = None
    include_pending: bool = True
    include_failed: bool = False
    force_retranscribe: bool = False
    batch_size: int = Field(default=25, ge=1, le=500)
    worker_concurrency: int = Field(default=2, ge=1, le=16)


class BulkDeleteRequest(BaseModel):
    video_ids: List[int] = Field(..., min_length=1)
    delete_source_files: bool = False
