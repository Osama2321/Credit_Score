import uuid
import hashlib
from datetime import datetime
from enum import Enum
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, field_validator

class LoanPurpose(str, Enum):
    HOME = "HOME"
    BUSINESS = "BUSINESS"
    AUTO = "AUTO"
    PERSONAL = "PERSONAL"
    EDUCATION = "EDUCATION"

class AgentType(str, Enum):
    INTAKE = "INTAKE"
    CREDIT_RISK = "CREDIT_RISK"
    FRAUD_DETECTION = "FRAUD_DETECTION"
    COMPLIANCE = "COMPLIANCE"
    ORCHESTRATOR = "ORCHESTRATOR"

class AgentStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETE = "COMPLETE"
    BLOCKED = "BLOCKED"
    ESCALATED = "ESCALATED"

class Recommendation(str, Enum):
    APPROVE = "APPROVE"
    DECLINE = "DECLINE"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    ESCALATE = "ESCALATE"

class ActorType(str, Enum):
    AGENT = "AGENT"
    HUMAN = "HUMAN"
    SYSTEM = "SYSTEM"

class RoomStatus(str, Enum):
    ACTIVE = "ACTIVE"
    SEALED = "SEALED"
    ARCHIVED = "ARCHIVED"

class MessageType(str, Enum):
    AGENT_UPDATE = "AGENT_UPDATE"
    BAND_MESSAGE = "BAND_MESSAGE"
    DECISION = "DECISION"
    ERROR = "ERROR"
    AUDIT_APPEND = "AUDIT_APPEND"

class LoanApplication(BaseModel):
    applicant_id: str = Field(default_with=lambda: str(uuid.uuid4()))
    full_name: str
    annual_income: float = Field(..., gt=0)
    loan_amount: float = Field(..., gt=0)
    loan_term_years: int = Field(..., ge=5, le=30)
    credit_score: int = Field(..., ge=300, le=850)
    employment_years: float = Field(..., ge=0)
    debt_to_income_ratio: float = Field(..., ge=0, le=1)
    purpose: LoanPurpose
    documents_submitted: List[str]
    kyc_completeness: float = Field(..., ge=0, le=1)
    submitted_at: datetime = Field(default_factory=datetime.utcnow)

class AgentReport(BaseModel):
    agent_id: str
    agent_name: str
    agent_type: AgentType
    status: AgentStatus
    findings: Dict[str, Any] = Field(default_factory=dict)
    risk_score: float = Field(..., ge=0, le=100)
    confidence: float = Field(..., ge=0, le=1)
    flags: List[str] = Field(default_factory=list)
    recommendation: Recommendation
    reasoning: str
    band_message_id: Optional[str] = None
    completed_at: Optional[datetime] = None

class BandRoom(BaseModel):
    room_id: str
    application_id: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    status: RoomStatus = RoomStatus.ACTIVE
    participants: List[str] = Field(default_factory=list)
    message_count: int = 0

class AuditEntry(BaseModel):
    entry_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    actor: str
    actor_type: ActorType
    action: str
    payload: Dict[str, Any]
    band_message_id: str
    hash: str

class DecisionDossier(BaseModel):
    application_id: str
    band_room_id: str
    agent_reports: List[AgentReport]
    composite_score: float
    overall_recommendation: Recommendation
    confidence: float
    audit_chain: List[AuditEntry]
    human_decision: Optional[str] = None
    final_status: str
    processing_time_seconds: float

class WebSocketMessage(BaseModel):
    type: MessageType
    agent_id: Optional[str] = None
    data: Dict[str, Any]
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class CompositeScorer:
    @staticmethod
    def calculate(reports: List[AgentReport]) -> tuple[float, Recommendation]:
        credit_rep = next((r for r in reports if r.agent_type == AgentType.CREDIT_RISK), None)
        fraud_rep = next((r for r in reports if r.agent_type == AgentType.FRAUD_DETECTION), None)
        comp_rep = next((r for r in reports if r.agent_type == AgentType.COMPLIANCE), None)

        # Handle hard stops first
        if fraud_rep and fraud_rep.risk_score > 75:
            return (fraud_rep.risk_score, Recommendation.DECLINE)
        if comp_rep and comp_rep.risk_score < 30:
            return (comp_rep.risk_score, Recommendation.ESCALATE)

        c_score = credit_rep.risk_score if credit_rep else 50.0
        f_score = fraud_rep.risk_score if fraud_rep else 50.0
        co_score = comp_rep.risk_score if comp_rep else 50.0

        # Weighted calculation (Credit: 40%, Fraud: 35%, Compliance: 25%)
        composite = (c_score * 0.40) + (f_score * 0.35) + (co_score * 0.25)

        if composite >= 65:
            rec = Recommendation.APPROVE
        elif composite >= 40:
            rec = Recommendation.MANUAL_REVIEW
        else:
            rec = Recommendation.DECLINE

        return (round(composite, 2), rec)