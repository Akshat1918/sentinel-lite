from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint

from .db import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String(200), nullable=False, unique=True, index=True)
    name = Column(String(120), nullable=False, default="")
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False)


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("org_id", "user_id", name="uq_membership_org_user"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String(16), nullable=False)  # admin|member|viewer
    created_at = Column(DateTime(timezone=True), nullable=False)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_project_org_name"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)


class Service(Base):
    __tablename__ = "services"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_service_project_name"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    key_prefix = Column(String(24), nullable=False, index=True)
    key_hash = Column(String(128), nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)


class ProjectSettings(Base):
    __tablename__ = "project_settings"

    project_id = Column(Integer, ForeignKey("projects.id"), primary_key=True)
    z_flag = Column(Float, nullable=False)
    z_strong_single = Column(Float, nullable=False)
    z_corroborate = Column(Float, nullable=False)
    if_min_corroborate = Column(Integer, nullable=False)
    z_strong = Column(Float, nullable=False)
    cooldown_seconds = Column(Integer, nullable=False)
    merge_seconds = Column(Integer, nullable=False)
    resolve_seconds = Column(Integer, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    action = Column(String(80), nullable=False)
    target_type = Column(String(40), nullable=True)
    target_id = Column(String(64), nullable=True)
    details_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)


class Metric(Base):
    __tablename__ = "metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    service_name = Column(String(64), nullable=False, index=True)
    requests = Column(Integer, nullable=False)
    requests_per_min = Column(Float, nullable=False)
    error_rate_pct = Column(Float, nullable=False)
    latency_ms = Column(Float, nullable=False)
    cpu_pct = Column(Float, nullable=False)
    memory_pct = Column(Float, nullable=False)
    source = Column(String(32), default="agent")
    # Phase 3/4 context
    namespace = Column(String(120), nullable=True)
    pod_name = Column(String(160), nullable=True)
    node_name = Column(String(160), nullable=True)
    cluster = Column(String(120), nullable=True)
    trace_id = Column(String(120), nullable=True, index=True)
    request_id = Column(String(120), nullable=True, index=True)


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    service_name = Column(String(64), nullable=False, index=True)
    cause_type = Column(String(48), nullable=False)
    status = Column(String(16), default="open")  # open | ack | resolved
    started_at = Column(DateTime(timezone=True), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    severity = Column(String(16), nullable=False)
    title = Column(String(200), nullable=False)
    summary = Column(Text, nullable=False)
    alert_count = Column(Integer, default=0)
    namespace = Column(String(120), nullable=True)
    pod_name = Column(String(160), nullable=True)
    node_name = Column(String(160), nullable=True)
    cluster = Column(String(120), nullable=True)
    confidence = Column(Float, nullable=True)
    remediation_json = Column(Text, nullable=True)
    correlation_json = Column(Text, nullable=True)


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    event_ts = Column(DateTime(timezone=True), nullable=False)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    service_name = Column(String(64), nullable=False, index=True)
    severity = Column(String(16), nullable=False)
    anomaly_score = Column(Float, nullable=False)
    cause_type = Column(String(48), nullable=False)
    metric_snapshot = Column(Text, nullable=False)
    top_reasons = Column(Text, nullable=False)
    likely_cause = Column(Text, nullable=False)
    suggested_action = Column(Text, nullable=False)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=True, index=True)
    acknowledged = Column(Boolean, default=False)
    namespace = Column(String(120), nullable=True)
    pod_name = Column(String(160), nullable=True)
    node_name = Column(String(160), nullable=True)
    cluster = Column(String(120), nullable=True)
    trace_id = Column(String(120), nullable=True)
    request_id = Column(String(120), nullable=True)
    confidence = Column(Float, nullable=True)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=False)
    scenario = Column(String(64), nullable=False)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=True, index=True)
    results = Column(Text, nullable=False)


class LogEvent(Base):
    __tablename__ = "logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=True, index=True)
    service_name = Column(String(120), nullable=False, index=True)
    level = Column(String(16), nullable=False, default="info")
    message = Column(Text, nullable=False)
    trace_id = Column(String(120), nullable=True, index=True)
    request_id = Column(String(120), nullable=True, index=True)
    namespace = Column(String(120), nullable=True)
    pod_name = Column(String(160), nullable=True)
    attributes_json = Column(Text, nullable=True)


class TraceSpan(Base):
    __tablename__ = "traces"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=True, index=True)
    service_name = Column(String(120), nullable=False, index=True)
    trace_id = Column(String(120), nullable=False, index=True)
    span_id = Column(String(120), nullable=True)
    parent_span_id = Column(String(120), nullable=True)
    name = Column(String(200), nullable=False)
    status = Column(String(32), nullable=False, default="ok")
    duration_ms = Column(Float, nullable=False, default=0.0)
    request_id = Column(String(120), nullable=True, index=True)
    attributes_json = Column(Text, nullable=True)


class ServiceDependency(Base):
    __tablename__ = "service_dependencies"
    __table_args__ = (UniqueConstraint("project_id", "source_service_id", "target_service_id", name="uq_dep"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    source_service_id = Column(Integer, ForeignKey("services.id"), nullable=False, index=True)
    target_service_id = Column(Integer, ForeignKey("services.id"), nullable=False, index=True)
    kind = Column(String(40), nullable=False, default="http")
    created_at = Column(DateTime(timezone=True), nullable=False)


class HealthSignal(Base):
    __tablename__ = "health_signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True, index=True)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=True, index=True)
    service_name = Column(String(120), nullable=False, index=True)
    pod_name = Column(String(160), nullable=True)
    namespace = Column(String(120), nullable=True)
    signal_type = Column(String(40), nullable=False)  # restart, oom_killed, cpu_throttling, pod_down
    value = Column(Float, nullable=True)
    details_json = Column(Text, nullable=True)


class IncidentFeedback(Base):
    __tablename__ = "incident_feedback"

    id = Column(Integer, primary_key=True, autoincrement=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    helpful = Column(Boolean, nullable=False, default=True)
    correct_cause = Column(Boolean, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
