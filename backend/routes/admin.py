import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import Application, AuditLog, EncryptedMessage, Job, PlatformConfig, User, get_db
from ..matching import get_fit_weights, parse_json_list
from ..schemas import AdminJobUpdateRequest, AdminUserUpdateRequest, FitWeightsRequest
from ..security import log_audit, require_role

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
def admin_overview(
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.created_at.desc()).all()
    jobs = db.query(Job).order_by(Job.created_at.desc()).all()
    apps = db.query(Application).all()
    messages = db.query(EncryptedMessage).order_by(EncryptedMessage.created_at.desc()).limit(15).all()
    audits = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(25).all()
    weights = get_fit_weights(db)

    stage_counts: dict[str, int] = {}
    for a in apps:
        stage_counts[a.stage] = stage_counts.get(a.stage, 0) + 1

    user_map = {u.id: u for u in users}

    return {
        "kpis": {
            "total_users": len(users),
            "candidates": sum(1 for u in users if u.role == "candidate"),
            "recruiters": sum(1 for u in users if u.role == "recruiter"),
            "pending_verifications": sum(1 for u in users if u.role == "recruiter" and not u.is_verified),
            "active_jobs": sum(1 for j in jobs if j.status == "active"),
            "total_applications": len(apps),
            "encrypted_messages": db.query(EncryptedMessage).count(),
            "avg_fit_score": round(sum(a.fit_score for a in apps) / max(1, len(apps))) if apps else 0,
        },
        "stage_funnel": stage_counts,
        "fit_weights": weights,
        "users": [
            {
                "id": u.id,
                "name": u.name,
                "email": u.email,
                "role": u.role,
                "company": u.company,
                "location": u.location,
                "is_verified": u.is_verified,
                "is_active": u.is_active,
                "momentum_xp": u.momentum_xp,
                "has_e2ee_keys": bool(u.public_key_jwk),
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in users
        ],
        "jobs": [
            {
                "id": j.id,
                "title": j.title,
                "company": j.company,
                "work_mode": j.work_mode,
                "salary_min": j.salary_min,
                "salary_max": j.salary_max,
                "status": j.status,
                "featured": j.featured,
                "required_skills": parse_json_list(j.required_skills_json),
                "recruiter_name": user_map[j.recruiter_id].name if j.recruiter_id in user_map else "Unknown",
                "applicants_count": sum(1 for a in apps if a.job_id == j.id),
            }
            for j in jobs
        ],
        "e2ee_ciphertext_audit": [
            {
                "id": m.id,
                "sender_email": user_map[m.sender_id].email if m.sender_id in user_map else str(m.sender_id),
                "recipient_email": user_map[m.recipient_id].email if m.recipient_id in user_map else str(m.recipient_id),
                "key_algo": m.key_algo,
                "iv_b64": m.iv_b64,
                "ciphertext_preview": m.ciphertext_b64[:42] + "..." if len(m.ciphertext_b64) > 42 else m.ciphertext_b64,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ],
        "audit_logs": [
            {
                "id": l.id,
                "actor_role": l.actor_role,
                "action": l.action,
                "target": l.target,
                "details": l.details,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in audits
        ],
    }


@router.put("/users/{user_id}")
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdateRequest,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="Admin cannot suspend their own active session")

    changes = []
    if payload.is_verified is not None:
        target.is_verified = payload.is_verified
        changes.append(f"verified={payload.is_verified}")
    if payload.is_active is not None:
        target.is_active = payload.is_active
        changes.append(f"active={payload.is_active}")

    db.commit()
    log_audit(db, admin.id, "admin", "ADMIN_USER_UPDATED", target.email, ", ".join(changes))
    return {"updated": True, "id": target.id, "is_verified": target.is_verified, "is_active": target.is_active}


@router.put("/jobs/{job_id}")
def admin_update_job(
    job_id: int,
    payload: AdminJobUpdateRequest,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if payload.status is not None:
        job.status = payload.status
    if payload.featured is not None:
        job.featured = payload.featured

    db.commit()
    log_audit(db, admin.id, "admin", "ADMIN_JOB_MODERATED", job.title, f"status={job.status}, featured={job.featured}")
    return {"updated": True, "id": job.id, "status": job.status, "featured": job.featured}


@router.delete("/jobs/{job_id}")
def admin_delete_job(
    job_id: int,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    title = job.title
    db.delete(job)
    db.commit()
    log_audit(db, admin.id, "admin", "ADMIN_JOB_REMOVED", title, f"Removed Job ID {job_id}")
    return {"deleted": True}


@router.put("/fit-weights")
def admin_update_fit_weights(
    payload: FitWeightsRequest,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    total = payload.skills + payload.salary + payload.work_mode + payload.experience
    if total == 0:
        raise HTTPException(status_code=400, detail="Weights sum must be greater than 0")

    weights_dict = {
        "skills": payload.skills,
        "salary": payload.salary,
        "work_mode": payload.work_mode,
        "experience": payload.experience,
    }
    row = db.query(PlatformConfig).filter(PlatformConfig.key == "fit_weights").first()
    if row:
        row.value = json.dumps(weights_dict)
    else:
        db.add(PlatformConfig(key="fit_weights", value=json.dumps(weights_dict)))
    db.commit()
    log_audit(db, admin.id, "admin", "FIT_WEIGHTS_TUNED", "PlatformConfig", json.dumps(weights_dict))
    return {"fit_weights": weights_dict}
