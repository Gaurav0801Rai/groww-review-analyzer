"""
Pydantic models for the Run Ledger.
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class RunRecord(BaseModel):
    run_id: str
    product: str
    iso_week: str
    status: str = "pending"           # pending | completed | failed
    review_count: int = 0
    window_weeks: int = 0
    started_at: str = ""
    completed_at: Optional[str] = None
    error_message: Optional[str] = None


class DeliveryRecord(BaseModel):
    run_id: str
    channel: str                       # google_doc | gmail
    external_id: str                   # heading_id, message_id, or draft_id
    url: Optional[str] = None
    idempotency_key: Optional[str] = None
