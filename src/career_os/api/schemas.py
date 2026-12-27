"""Pydantic schemas for CareerOS FastAPI endpoints."""

from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field


class ContactCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    email: str = Field(..., min_length=3, max_length=320)
    company: str = ""
    role: str = ""
    contact_type: str = "recruiter"
    notes: str = ""


class ContactOut(BaseModel):
    id: int
    name: str
    email: str
    company: str
    role: str
    contact_type: str
    status: str
    mx_valid: bool
    notes: str
    created_at: datetime

    model_config = {"from_attributes": True}


class OpportunityCreate(BaseModel):
    source: str = Field(..., min_length=1, max_length=64)
    external_id: str = Field(..., min_length=1, max_length=255)
    title: str = Field(..., min_length=1, max_length=255)
    company: str = Field(..., min_length=1, max_length=200)
    location: str = ""
    location_tier: str = "pune"
    compensation_lpa: float = 0.0
    fit_score: float = 0.0
    url: str = ""
    evidence_json: str = "{}"


class OpportunityTransition(BaseModel):
    target_status: str
    actor: str = "system"
    reason: str = ""


class OpportunityOut(BaseModel):
    id: int
    source: str
    external_id: str
    title: str
    company: str
    location: str
    location_tier: str
    compensation_lpa: float
    fit_score: float
    url: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ApprovalCreate(BaseModel):
    entity_type: str
    entity_id: int
    title: str
    summary: str = ""


class ApprovalDecision(BaseModel):
    decision: str = Field(..., pattern="^(APPROVED|REJECTED)$")
    reviewer: str = "pratham"
    reason: str = ""


class ApprovalOut(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    title: str
    summary: str
    status: str
    reviewer: str
    reason: str
    created_at: datetime
    decided_at: datetime | None

    model_config = {"from_attributes": True}


class AuditEventOut(BaseModel):
    id: int
    event_type: str
    actor: str
    entity_type: str
    entity_id: str
    payload_json: str
    created_at: datetime

    model_config = {"from_attributes": True}


class StopRequest(BaseModel):
    reason: str = "Emergency stop triggered from dashboard"


class OpportunityRankRequest(BaseModel):
    technical_suitability: float = Field(..., ge=0.0, le=100.0)
    company_and_growth: float = Field(..., ge=0.0, le=100.0)
    role_quality: float = Field(default=75.0, ge=0.0, le=100.0)
    work_arrangement: float = Field(default=80.0, ge=0.0, le=100.0)
    relocation_support_offered: bool = False
    office_attendance: str = "hybrid"


class EmailDraftOut(BaseModel):
    id: int
    contact_id: int
    campaign_step: str
    channel: str
    subject: str
    body: str
    status: str
    checker_passed: bool
    checker_notes: str
    provider_message_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class JobIngestItem(BaseModel):
    source: str
    external_id: str
    title: str
    company: str
    location: str = ""
    url: str = ""
    description: str = ""
    compensation_lpa: float = 0.0
    is_remote: bool = False
    india_remote_eligible: bool = False


class InterviewPrepRequest(BaseModel):
    company: str
    role: str
    description: str = ""


class XDraftRequest(BaseModel):
    recipient_name: str
    company: str
    topic: str
    is_public_reply: bool = False


class ATSBoardTarget(BaseModel):
    ats: str = Field(..., pattern="^(greenhouse|lever|ashby)$")
    board_token: str
    company: str


class ContactFileImportRequest(BaseModel):
    filename: str
    content_base64: str


