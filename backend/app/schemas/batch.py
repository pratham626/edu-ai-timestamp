from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class BatchCreateRequest(BaseModel):
    name: str
    description: Optional[str] = None
    video_ids: List[int] = Field(default_factory=list)
    batch_size: int = Field(default=25, ge=1, le=500)
    worker_concurrency: int = Field(default=4, ge=1, le=32)


class BatchControlRequest(BaseModel):
    batch_size: Optional[int] = Field(default=None, ge=1, le=500)
    worker_concurrency: Optional[int] = Field(default=None, ge=1, le=32)


class BatchOut(BaseModel):
    id: int
    batch_uid: str
    name: str
    description: Optional[str] = None
    source_type: str
    status: str
    batch_size: int
    worker_concurrency: int
    total_videos: int
    completed_videos: int
    failed_videos: int
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
