from pydantic import BaseModel, Field


class CandidateRegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    name: str = Field(min_length=2)
    headline: str = ""
    location: str = "Lahore / Remote"
    work_mode: str = "Remote"
    salary_min: int = 350000
    salary_max: int = 600000
    skills: list[str] = []
    experience_years: float = 3.0
    bio: str = ""
    public_key_jwk: str = ""
    encrypted_private_key: str = ""
    encrypted_vault_key: str = ""
    key_salt: str = ""


class RecruiterRegisterRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    name: str = Field(min_length=2)
    company: str = Field(min_length=2)
    headline: str = "Technical Recruiter"
    location: str = "Remote"
    work_mode: str = "Remote"
    skills: list[str] = []
    bio: str = ""
    public_key_jwk: str = ""
    encrypted_private_key: str = ""
    encrypted_vault_key: str = ""
    key_salt: str = ""


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    headline: str | None = None
    company: str | None = None
    location: str | None = None
    work_mode: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    skills: list[str] | None = None
    experience_years: float | None = None
    bio: str | None = None
    weekly_goal: int | None = None
    encrypted_vault_notes: str | None = None


class JobCreateRequest(BaseModel):
    title: str = Field(min_length=3)
    company: str = Field(min_length=2)
    location: str = "Lahore / Remote"
    work_mode: str = "Remote"
    salary_min: int = 350000
    salary_max: int = 600000
    required_skills: list[str] = []
    nice_skills: list[str] = []
    experience_min: float = 2.0
    description: str = ""
    market_demand_tag: str = "High Demand"


class JobUpdateRequest(BaseModel):
    title: str | None = None
    location: str | None = None
    work_mode: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    required_skills: list[str] | None = None
    nice_skills: list[str] | None = None
    experience_min: float | None = None
    description: str | None = None
    status: str | None = None
    featured: bool | None = None


class ApplicationCreateRequest(BaseModel):
    job_id: int | None = None
    company: str
    role_title: str
    location: str = "Lahore / Remote"
    work_mode: str = "Remote"
    stage: str = "applied"
    salary_target: int = 450000
    encrypted_notes: str = ""


class ApplicationUpdateRequest(BaseModel):
    stage: str | None = None
    salary_target: int | None = None
    encrypted_notes: str | None = None


class JobScheduleCreateRequest(BaseModel):
    application_id: int
    title: str = Field(min_length=2)
    schedule_type: str = "Technical Interview"
    scheduled_at: str  # ISO 8601 datetime string
    duration_mins: int = Field(default=45, ge=10, le=240)
    meeting_mode: str = "Google Meet"
    meeting_link: str = ""
    notes: str = ""


class JobScheduleUpdateRequest(BaseModel):
    status: str | None = None
    scheduled_at: str | None = None
    title: str | None = None
    meeting_mode: str | None = None
    meeting_link: str | None = None
    notes: str | None = None


class SendMessageRequest(BaseModel):
    recipient_id: int
    job_id: int | None = None
    ciphertext_b64: str
    iv_b64: str
    key_algo: str = "ECDH-P256-SHA256-AES-GCM"
    sender_public_key_jwk: str


class FitWeightsRequest(BaseModel):
    skills: int = Field(ge=0, le=100)
    salary: int = Field(ge=0, le=100)
    work_mode: int = Field(ge=0, le=100)
    experience: int = Field(ge=0, le=100)


class AdminUserUpdateRequest(BaseModel):
    is_verified: bool | None = None
    is_active: bool | None = None


class AdminJobUpdateRequest(BaseModel):
    status: str | None = None
    featured: bool | None = None
