import json
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import MomentumEvent, User, get_db
from ..matching import parse_json_list
from ..schemas import (
    CandidateRegisterRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RecruiterRegisterRequest,
)
from ..security import (
    create_access_token,
    get_current_user,
    hash_password,
    log_audit,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def serialize_user(user: User, include_keys: bool = True) -> dict:
    data = {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "headline": user.headline,
        "company": user.company,
        "location": user.location,
        "work_mode": user.work_mode,
        "salary_min": user.salary_min,
        "salary_max": user.salary_max,
        "skills": parse_json_list(user.skills_json),
        "experience_years": user.experience_years,
        "bio": user.bio,
        "avatar_color": user.avatar_color,
        "is_verified": user.is_verified,
        "is_active": user.is_active,
        "momentum_xp": user.momentum_xp,
        "streak_days": user.streak_days,
        "weekly_goal": user.weekly_goal,
        "public_key_jwk": user.public_key_jwk,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }
    if include_keys:
        data["encrypted_private_key"] = user.encrypted_private_key
        data["encrypted_vault_key"] = user.encrypted_vault_key
        data["key_salt"] = user.key_salt
        data["encrypted_vault_notes"] = user.encrypted_vault_notes
    return data


def _perform_role_login(email: str, password: str, expected_role: str, db: Session) -> dict:
    user = db.query(User).filter(User.email == email.strip().lower()).first()
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if user.role != expected_role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"This login portal is strictly for {expected_role} accounts. Please use your {user.role} portal.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been suspended by an administrator.",
        )

    token = create_access_token(user)
    log_audit(db, user.id, user.role, "USER_LOGIN", user.email, f"Authenticated via {expected_role} portal")
    return {"access_token": token, "token_type": "bearer", "user": serialize_user(user)}


@router.post("/candidate/register")
def register_candidate(payload: CandidateRegisterRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists")

    user = User(
        email=email,
        name=payload.name.strip(),
        role="candidate",
        password_hash=hash_password(payload.password),
        headline=payload.headline or "Software & Product Builder",
        location=payload.location,
        work_mode=payload.work_mode,
        salary_min=payload.salary_min,
        salary_max=payload.salary_max,
        skills_json=json.dumps(payload.skills),
        experience_years=payload.experience_years,
        bio=payload.bio,
        avatar_color="#00f0ff",
        public_key_jwk=payload.public_key_jwk,
        encrypted_private_key=payload.encrypted_private_key,
        encrypted_vault_key=payload.encrypted_vault_key,
        key_salt=payload.key_salt,
        is_verified=True,
        is_active=True,
        momentum_xp=50,
        streak_days=1,
        weekly_goal=6,
    )
    db.add(user)
    db.flush()
    db.add(
        MomentumEvent(
            user_id=user.id,
            event_type="account_created",
            points=50,
            summary="Initialized encrypted Momentum Profile (+50 XP)",
        )
    )
    db.commit()
    db.refresh(user)
    log_audit(db, user.id, "candidate", "CANDIDATE_REGISTERED", user.email, "Created candidate profile with E2EE keys")
    token = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": serialize_user(user)}


@router.post("/recruiter/register")
def register_recruiter(payload: RecruiterRegisterRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists")

    user = User(
        email=email,
        name=payload.name.strip(),
        role="recruiter",
        password_hash=hash_password(payload.password),
        company=payload.company.strip(),
        headline=payload.headline or "Technical Recruiter",
        location=payload.location,
        work_mode=payload.work_mode,
        skills_json=json.dumps(payload.skills),
        bio=payload.bio,
        avatar_color="#ff2bd6",
        public_key_jwk=payload.public_key_jwk,
        encrypted_private_key=payload.encrypted_private_key,
        encrypted_vault_key=payload.encrypted_vault_key,
        key_salt=payload.key_salt,
        is_verified=True,  # Immediately usable, admin can toggle verification badge
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_audit(db, user.id, "recruiter", "RECRUITER_REGISTERED", user.email, f"Company: {user.company}")
    token = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": serialize_user(user)}


@router.post("/candidate/login")
def login_candidate(payload: LoginRequest, db: Session = Depends(get_db)):
    return _perform_role_login(payload.email, payload.password, "candidate", db)


@router.post("/recruiter/login")
def login_recruiter(payload: LoginRequest, db: Session = Depends(get_db)):
    return _perform_role_login(payload.email, payload.password, "recruiter", db)


@router.post("/admin/login")
def login_admin(payload: LoginRequest, db: Session = Depends(get_db)):
    return _perform_role_login(payload.email, payload.password, "admin", db)


@router.get("/me")
def get_me(user: User = Depends(get_current_user)):
    return {"user": serialize_user(user)}


@router.put("/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.headline is not None:
        user.headline = payload.headline.strip()
    if payload.company is not None:
        user.company = payload.company.strip()
    if payload.location is not None:
        user.location = payload.location.strip()
    if payload.work_mode is not None:
        user.work_mode = payload.work_mode
    if payload.salary_min is not None:
        user.salary_min = payload.salary_min
    if payload.salary_max is not None:
        user.salary_max = payload.salary_max
    if payload.skills is not None:
        user.skills_json = json.dumps([s.strip() for s in payload.skills if s.strip()])
    if payload.experience_years is not None:
        user.experience_years = payload.experience_years
    if payload.bio is not None:
        user.bio = payload.bio
    if payload.weekly_goal is not None:
        user.weekly_goal = max(1, min(30, payload.weekly_goal))
    if payload.encrypted_vault_notes is not None:
        user.encrypted_vault_notes = payload.encrypted_vault_notes

    if user.role == "candidate":
        user.momentum_xp += 10
        db.add(
            MomentumEvent(
                user_id=user.id,
                event_type="profile_updated",
                points=10,
                summary="Calibrated profile & E2EE vault (+10 XP)",
            )
        )

    db.commit()
    db.refresh(user)
    return {"user": serialize_user(user)}
