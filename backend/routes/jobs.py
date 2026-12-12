import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import Application, EncryptedMessage, Job, User, get_db
from ..matching import compute_fit, get_fit_weights, parse_json_list
from ..schemas import JobCreateRequest, JobUpdateRequest
from ..security import get_current_user, log_audit, require_role

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def serialize_job(job: Job, fit: dict | None = None, applicants_count: int = 0) -> dict:
    recruiter = job.recruiter
    return {
        "id": job.id,
        "recruiter_id": job.recruiter_id,
        "recruiter_name": recruiter.name if recruiter else "Hiring Team",
        "recruiter_verified": bool(recruiter.is_verified) if recruiter else False,
        "recruiter_public_key_jwk": recruiter.public_key_jwk if recruiter else "",
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "work_mode": job.work_mode,
        "salary_min": job.salary_min,
        "salary_max": job.salary_max,
        "required_skills": parse_json_list(job.required_skills_json),
        "nice_skills": parse_json_list(job.nice_skills_json),
        "experience_min": job.experience_min,
        "description": job.description,
        "market_demand_tag": job.market_demand_tag,
        "status": job.status,
        "featured": job.featured,
        "applicants_count": applicants_count,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "fit": fit,
    }


@router.get("/public/market-pulse")
def public_market_pulse(db: Session = Depends(get_db)):
    active_jobs = db.query(Job).filter(Job.status == "active").all()
    candidates_count = db.query(User).filter(User.role == "candidate", User.is_active.is_(True)).count()
    recruiters_count = db.query(User).filter(User.role == "recruiter", User.is_verified.is_(True)).count()
    encrypted_msgs = db.query(EncryptedMessage).count()

    skill_counts: dict[str, int] = {}
    salaries = []
    for j in active_jobs:
        salaries.append((j.salary_min + j.salary_max) / 2)
        for s in parse_json_list(j.required_skills_json):
            skill_counts[s] = skill_counts.get(s, 0) + 1

    top_skills = sorted(skill_counts.items(), key=lambda x: x[1], reverse=True)[:8]
    avg_salary = round(sum(salaries) / max(1, len(salaries))) if salaries else 155000

    sample_jobs = [serialize_job(j) for j in active_jobs[:4]]
    return {
        "active_jobs": len(active_jobs),
        "candidates_count": candidates_count,
        "verified_recruiters": recruiters_count,
        "encrypted_messages": encrypted_msgs,
        "avg_salary": avg_salary,
        "top_skills": [{"skill": k, "demand": v} for k, v in top_skills],
        "featured_jobs": sample_jobs,
    }


@router.get("")
def list_jobs(
    q: str = "",
    work_mode: str = "",
    min_fit: int = 0,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Job)
    if user.role == "candidate":
        query = query.filter(Job.status == "active")
    elif user.role == "recruiter":
        query = query.filter(Job.recruiter_id == user.id)

    jobs = query.order_by(Job.featured.desc(), Job.created_at.desc()).all()
    weights = get_fit_weights(db)

    results = []
    q_lower = q.strip().lower()
    for job in jobs:
        if work_mode and job.work_mode.lower() != work_mode.lower():
            continue
        if q_lower:
            haystack = f"{job.title} {job.company} {job.description} {job.required_skills_json}".lower()
            if q_lower not in haystack:
                continue

        app_count = db.query(Application).filter(Application.job_id == job.id).count()
        fit = compute_fit(user, job, weights) if user.role == "candidate" else None
        if fit and fit["score"] < min_fit:
            continue
        results.append(serialize_job(job, fit=fit, applicants_count=app_count))

    if user.role == "candidate":
        results.sort(key=lambda item: (item["fit"]["score"] if item["fit"] else 0), reverse=True)

    return {"jobs": results, "weights": weights}


@router.post("")
def create_job(
    payload: JobCreateRequest,
    recruiter: User = Depends(require_role("recruiter", "admin")),
    db: Session = Depends(get_db),
):
    job = Job(
        recruiter_id=recruiter.id,
        title=payload.title.strip(),
        company=payload.company.strip(),
        location=payload.location.strip(),
        work_mode=payload.work_mode,
        salary_min=payload.salary_min,
        salary_max=max(payload.salary_min, payload.salary_max),
        required_skills_json=json.dumps([s.strip() for s in payload.required_skills if s.strip()]),
        nice_skills_json=json.dumps([s.strip() for s in payload.nice_skills if s.strip()]),
        experience_min=payload.experience_min,
        description=payload.description.strip(),
        market_demand_tag=payload.market_demand_tag.strip(),
        status="active",
        featured=False,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    log_audit(db, recruiter.id, recruiter.role, "JOB_CREATED", job.title, f"Company: {job.company}")
    return {"job": serialize_job(job)}


@router.put("/{job_id}")
def update_job(
    job_id: int,
    payload: JobUpdateRequest,
    user: User = Depends(require_role("recruiter", "admin")),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if user.role == "recruiter" and job.recruiter_id != user.id:
        raise HTTPException(status_code=403, detail="You can only edit your own job postings")

    if payload.title is not None:
        job.title = payload.title.strip()
    if payload.location is not None:
        job.location = payload.location.strip()
    if payload.work_mode is not None:
        job.work_mode = payload.work_mode
    if payload.salary_min is not None:
        job.salary_min = payload.salary_min
    if payload.salary_max is not None:
        job.salary_max = payload.salary_max
    if payload.required_skills is not None:
        job.required_skills_json = json.dumps(payload.required_skills)
    if payload.nice_skills is not None:
        job.nice_skills_json = json.dumps(payload.nice_skills)
    if payload.experience_min is not None:
        job.experience_min = payload.experience_min
    if payload.description is not None:
        job.description = payload.description.strip()
    if payload.status is not None:
        job.status = payload.status
    if payload.featured is not None and user.role == "admin":
        job.featured = payload.featured

    db.commit()
    db.refresh(job)
    return {"job": serialize_job(job)}


@router.delete("/{job_id}")
def delete_job(
    job_id: int,
    user: User = Depends(require_role("recruiter", "admin")),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if user.role == "recruiter" and job.recruiter_id != user.id:
        raise HTTPException(status_code=403, detail="Cannot delete another recruiter's job")

    db.delete(job)
    db.commit()
    log_audit(db, user.id, user.role, "JOB_DELETED", job.title, f"Job ID {job_id}")
    return {"deleted": True}


@router.get("/{job_id}/candidates")
def get_best_fit_candidates_for_job(
    job_id: int,
    user: User = Depends(require_role("recruiter", "admin")),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if user.role == "recruiter" and job.recruiter_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized for this job")

    candidates = db.query(User).filter(User.role == "candidate", User.is_active.is_(True)).all()
    weights = get_fit_weights(db)

    ranked = []
    for cand in candidates:
        fit = compute_fit(cand, job, weights)
        existing_app = (
            db.query(Application)
            .filter(Application.candidate_id == cand.id, Application.job_id == job.id)
            .first()
        )
        ranked.append(
            {
                "id": cand.id,
                "name": cand.name,
                "headline": cand.headline,
                "location": cand.location,
                "work_mode": cand.work_mode,
                "experience_years": cand.experience_years,
                "skills": parse_json_list(cand.skills_json),
                "avatar_color": cand.avatar_color,
                "public_key_jwk": cand.public_key_jwk,
                "application_stage": existing_app.stage if existing_app else None,
                "application_id": existing_app.id if existing_app else None,
                "fit": fit,
            }
        )

    ranked.sort(key=lambda c: c["fit"]["score"], reverse=True)
    return {"job": serialize_job(job), "candidates": ranked}
