import os
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "pulsehire.db"
DATABASE_URL = os.environ.get("PULSEHIRE_DATABASE_URL") or f"sqlite:///{DB_PATH.as_posix()}"
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

_ENGINE_OPTIONS = {"echo": False}
if DATABASE_URL.startswith("sqlite"):
    _ENGINE_OPTIONS["connect_args"] = {"check_same_thread": False}
else:
    _ENGINE_OPTIONS.update(pool_pre_ping=True, pool_recycle=300, pool_size=2, max_overflow=3)

engine = create_engine(DATABASE_URL, **_ENGINE_OPTIONS)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    role = Column(String(32), nullable=False, index=True)  # candidate | recruiter | admin
    password_hash = Column(String(255), nullable=False)

    # Profile & Matching attributes
    headline = Column(String(200), default="")
    company = Column(String(150), default="")
    location = Column(String(120), default="Lahore / Remote")
    work_mode = Column(String(32), default="Remote")  # Remote | Hybrid | Onsite
    salary_min = Column(Integer, default=350000)
    salary_max = Column(Integer, default=650000)
    skills_json = Column(Text, default="[]")  # JSON list of skills
    experience_years = Column(Float, default=3.0)
    bio = Column(Text, default="")
    avatar_color = Column(String(32), default="#00f0ff")

    # End-to-End Encryption (zero-knowledge server storage)
    public_key_jwk = Column(Text, default="")
    encrypted_private_key = Column(Text, default="")  # JSON {iv, ciphertext}
    encrypted_vault_key = Column(Text, default="")  # JSON {iv, ciphertext}
    key_salt = Column(String(128), default="")
    encrypted_vault_notes = Column(Text, default="")  # JSON {iv, ciphertext}

    # Status & Momentum Gamification
    is_verified = Column(Boolean, default=True)
    is_active = Column(Boolean, default=True)
    momentum_xp = Column(Integer, default=0)
    streak_days = Column(Integer, default=1)
    weekly_goal = Column(Integer, default=8)
    created_at = Column(DateTime, default=utc_now)

    jobs = relationship("Job", back_populates="recruiter", cascade="all, delete-orphan")
    applications = relationship("Application", back_populates="candidate", cascade="all, delete-orphan")


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    recruiter_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(180), nullable=False)
    company = Column(String(150), nullable=False)
    location = Column(String(120), default="Lahore / Remote")
    work_mode = Column(String(32), default="Remote")
    salary_min = Column(Integer, default=350000)
    salary_max = Column(Integer, default=650000)
    required_skills_json = Column(Text, default="[]")
    nice_skills_json = Column(Text, default="[]")
    experience_min = Column(Float, default=2.0)
    description = Column(Text, default="")
    market_demand_tag = Column(String(64), default="High Demand")
    status = Column(String(32), default="active")  # active | paused | flagged
    featured = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)

    recruiter = relationship("User", back_populates="jobs")
    applications = relationship("Application", back_populates="job", cascade="all, delete-orphan")


class Application(Base):
    __tablename__ = "applications"

    id = Column(Integer, primary_key=True, index=True)
    candidate_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True, index=True)
    company = Column(String(150), nullable=False)
    role_title = Column(String(180), nullable=False)
    location = Column(String(120), default="Lahore / Remote")
    work_mode = Column(String(32), default="Remote")
    stage = Column(String(32), default="applied", index=True)
    fit_score = Column(Integer, default=75)
    salary_target = Column(Integer, default=450000)
    encrypted_notes = Column(Text, default="")  # E2EE {iv, ciphertext}
    momentum_points = Column(Integer, default=25)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    candidate = relationship("User", back_populates="applications")
    job = relationship("Job", back_populates="applications")
    timeline_events = relationship(
        "ApplicationEvent",
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="ApplicationEvent.created_at.desc()",
    )
    schedules = relationship(
        "JobSchedule",
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="JobSchedule.scheduled_at.asc()",
    )


class ApplicationEvent(Base):
    __tablename__ = "application_events"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id"), nullable=False, index=True)
    stage = Column(String(32), default="applied")
    event_type = Column(String(64), nullable=False)
    title = Column(String(180), nullable=False)
    details = Column(Text, default="")
    actor_role = Column(String(32), default="candidate")
    created_at = Column(DateTime, default=utc_now)

    application = relationship("Application", back_populates="timeline_events")


class JobSchedule(Base):
    __tablename__ = "job_schedules"

    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("applications.id"), nullable=False, index=True)
    candidate_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    recruiter_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    title = Column(String(180), nullable=False)
    schedule_type = Column(String(64), default="Technical Interview")
    scheduled_at = Column(DateTime, nullable=False, index=True)
    duration_mins = Column(Integer, default=45)
    meeting_mode = Column(String(64), default="Google Meet")
    meeting_link = Column(String(255), default="")
    status = Column(String(32), default="upcoming")  # upcoming | completed | cancelled
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=utc_now)

    application = relationship("Application", back_populates="schedules")


class EncryptedMessage(Base):
    __tablename__ = "encrypted_messages"

    id = Column(Integer, primary_key=True, index=True)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    recipient_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True)
    ciphertext_b64 = Column(Text, nullable=False)
    iv_b64 = Column(String(128), nullable=False)
    key_algo = Column(String(64), default="ECDH-P256-SHA256-AES-GCM")
    sender_public_key_jwk = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utc_now)
    read_at = Column(DateTime, nullable=True)


class MomentumEvent(Base):
    __tablename__ = "momentum_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    event_type = Column(String(64), nullable=False)
    points = Column(Integer, default=10)
    summary = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=utc_now)


class PlatformConfig(Base):
    __tablename__ = "platform_config"

    key = Column(String(64), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor_id = Column(Integer, nullable=True)
    actor_role = Column(String(32), default="system")
    action = Column(String(120), nullable=False)
    target = Column(String(180), default="")
    details = Column(Text, default="")
    created_at = Column(DateTime, default=utc_now)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
