from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from .config import DEFAULT_SERVICE


class MetricIn(BaseModel):
    timestamp: Optional[datetime] = None
    service_name: Optional[str] = None
    requests: int = Field(ge=0)
    error_rate_pct: float = Field(ge=0, le=100)
    latency_ms: float = Field(ge=0)
    cpu_pct: float = Field(ge=0, le=100)
    memory_pct: float = Field(ge=0, le=100)
    source: str = "agent"
    namespace: Optional[str] = None
    pod_name: Optional[str] = None
    node_name: Optional[str] = None
    cluster: Optional[str] = None
    trace_id: Optional[str] = None
    request_id: Optional[str] = None


class SimStartIn(BaseModel):
    service_id: Optional[int] = None
    service_name: str = DEFAULT_SERVICE
    seed: Optional[int] = None


class InjectIn(BaseModel):
    service_id: Optional[int] = None
    type: str
    duration_s: Optional[float] = None
    magnitude: Optional[float] = None


class EvalIn(BaseModel):
    service_id: Optional[int] = None
    project_id: Optional[int] = None
    seed: Optional[int] = None


# Auth
class SignupIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=6, max_length=128)
    org_name: str = Field(default="My Org", min_length=1, max_length=120)


class LoginIn(BaseModel):
    email: str
    password: str


class PasswordResetRequestIn(BaseModel):
    email: str


class PasswordResetConfirmIn(BaseModel):
    token: str
    new_password: str = Field(min_length=6, max_length=128)


class ProjectCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ServiceCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class MembershipIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    role: str = Field(pattern="^(admin|member|viewer)$")
    name: Optional[str] = None


class RoleUpdateIn(BaseModel):
    role: str = Field(pattern="^(admin|member|viewer)$")


class ApiKeyCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ProjectSettingsIn(BaseModel):
    z_flag: float = Field(gt=0)
    z_strong_single: float = Field(gt=0)
    z_corroborate: float = Field(gt=0)
    if_min_corroborate: int = Field(ge=1, le=10)
    z_strong: float = Field(gt=0)
    cooldown_seconds: int = Field(ge=0, le=3600)
    merge_seconds: int = Field(ge=0, le=86400)
    resolve_seconds: int = Field(ge=10, le=86400)


# Phase 3/4/5
class LogIn(BaseModel):
    timestamp: Optional[datetime] = None
    service_name: Optional[str] = None
    level: str = "info"
    message: str = Field(min_length=1)
    trace_id: Optional[str] = None
    request_id: Optional[str] = None
    namespace: Optional[str] = None
    pod_name: Optional[str] = None
    attributes: Optional[dict] = None


class TraceIn(BaseModel):
    timestamp: Optional[datetime] = None
    service_name: Optional[str] = None
    trace_id: str
    span_id: Optional[str] = None
    parent_span_id: Optional[str] = None
    name: str = "span"
    status: str = "ok"
    duration_ms: float = 0.0
    request_id: Optional[str] = None
    attributes: Optional[dict] = None


class DependencyIn(BaseModel):
    source_service_id: int
    target_service_id: int
    kind: str = "http"


class HealthSignalIn(BaseModel):
    timestamp: Optional[datetime] = None
    service_name: Optional[str] = None
    pod_name: Optional[str] = None
    namespace: Optional[str] = None
    node_name: Optional[str] = None
    cluster: Optional[str] = None
    signal_type: str
    value: Optional[float] = None
    details: Optional[dict] = None


class LogBatchIn(BaseModel):
    items: list[LogIn] = Field(min_length=1, max_length=500)


class TraceBatchIn(BaseModel):
    items: list[TraceIn] = Field(min_length=1, max_length=500)


class PrometheusSampleIn(BaseModel):
    timestamp: Optional[datetime] = None
    service_name: Optional[str] = None
    namespace: Optional[str] = None
    pod_name: Optional[str] = None
    node_name: Optional[str] = None
    cluster: Optional[str] = None
    requests: int = Field(default=50, ge=0)
    error_rate_pct: float = Field(default=0.0, ge=0, le=100)
    latency_ms: float = Field(default=100.0, ge=0)
    cpu_pct: float = Field(default=30.0, ge=0, le=100)
    memory_pct: float = Field(default=40.0, ge=0, le=100)


class PrometheusIngestIn(BaseModel):
    samples: list[PrometheusSampleIn] = Field(min_length=1, max_length=200)


class PrometheusSyncIn(BaseModel):
    prometheus_url: str = Field(min_length=5)
    service_id: int
    namespace: str = "production"
    cluster: str = "k8s-prod"


class FeedbackIn(BaseModel):
    helpful: bool = True
    correct_cause: Optional[bool] = None
    notes: Optional[str] = None
