from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import (
    Application,
    ApplicationEvent,
    Job,
    JobSchedule,
    MomentumEvent,
    User,
    get_db,
)
from ..matching import compute_fit, get_fit_weights
from ..schemas import ApplicationCreateRequest, ApplicationUpdateRequest
from ..security import get_current_user, require_role

router = APIRouter(prefix="/api/applications", tags=["applications"])

STAGE_ORDER = ["wishlist", "applied", "screening", "interview", "offer", "accepted", "rejected"]
STAGE_XP = {
    "wishlist": 15,
    "applied": 35,
    "screening": 60,
    "interview": 95,
    "offer": 150,
    "accepted": 250,
    "rejected": 20,
}


def serialize_event(ev: ApplicationEvent) -> dict:
    return {
        "id": ev.id,
        "application_id": ev.application_id,
        "stage": ev.stage,
        "event_type": ev.event_type,
        "title": ev.title,
        "details": ev.details,
        "actor_role": ev.actor_role,
        "created_at": ev.created_at.isoformat() if ev.created_at else None,
    }


def serialize_schedule(s: JobSchedule, app: Application | None = None) -> dict:
    return {
        "id": s.id,
        "application_id": s.application_id,
        "candidate_id": s.candidate_id,
        "recruiter_id": s.recruiter_id,
        "title": s.title,
        "schedule_type": s.schedule_type,
        "scheduled_at": s.scheduled_at.isoformat() if s.scheduled_at else None,
        "duration_mins": s.duration_mins,
        "meeting_mode": s.meeting_mode,
        "meeting_link": s.meeting_link,
        "status": s.status,
        "notes": s.notes,
        "company": app.company if app else "",
        "role_title": app.role_title if app else "",
        "stage": app.stage if app else "",
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def serialize_application(app: Application) -> dict:
    upcoming_count = sum(1 for s in (app.schedules or []) if s.status == "upcoming")
    return {
        "id": app.id,
        "candidate_id": app.candidate_id,
        "job_id": app.job_id,
        "company": app.company,
        "role_title": app.role_title,
        "location": app.location,
        "work_mode": app.work_mode,
        "stage": app.stage,
        "fit_score": app.fit_score,
        "salary_target": app.salary_target,
        "encrypted_notes": app.encrypted_notes,
        "momentum_points": app.momentum_points,
        "upcoming_schedules_count": upcoming_count,
        "timeline_count": len(app.timeline_events or []),
        "created_at": app.created_at.isoformat() if app.created_at else None,
        "updated_at": app.updated_at.isoformat() if app.updated_at else None,
    }


@router.get("")
def list_applications(
    candidate: User = Depends(require_role("candidate")),
    db: Session = Depends(get_db),
):
    apps = (
        db.query(Application)
        .filter(Application.candidate_id == candidate.id)
        .order_by(Application.updated_at.desc())
        .all()
    )
    events = (
        db.query(MomentumEvent)
        .filter(MomentumEvent.user_id == candidate.id)
        .order_by(MomentumEvent.created_at.desc())
        .limit(12)
        .all()
    )
    upcoming_schedules = (
        db.query(JobSchedule)
        .filter(JobSchedule.candidate_id == candidate.id, JobSchedule.status == "upcoming")
        .order_by(JobSchedule.scheduled_at.asc())
        .all()
    )

    active_count = sum(1 for a in apps if a.stage not in ("rejected", "wishlist"))
    interviews = sum(1 for a in apps if a.stage in ("interview", "offer", "accepted"))
    offers = sum(1 for a in apps if a.stage in ("offer", "accepted"))
    avg_fit = round(sum(a.fit_score for a in apps) / max(1, len(apps))) if apps else 0

    return {
        "applications": [serialize_application(a) for a in apps],
        "momentum": {
            "xp": candidate.momentum_xp,
            "level": max(1, (candidate.momentum_xp // 150) + 1),
            "next_level_xp": ((candidate.momentum_xp // 150) + 1) * 150,
            "streak_days": candidate.streak_days,
            "weekly_goal": candidate.weekly_goal,
            "weekly_progress": min(candidate.weekly_goal, active_count),
            "interviews": interviews,
            "offers": offers,
            "avg_fit": avg_fit,
            "upcoming_schedules": len(upcoming_schedules),
            "events": [
                {
                    "id": e.id,
                    "event_type": e.event_type,
                    "points": e.points,
                    "summary": e.summary,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                }
                for e in events
            ],
        },
    }


@router.get("/{app_id}/track")
def get_application_full_track(
    app_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    app = db.query(Application).filter(Application.id == app_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    if user.role == "candidate" and app.candidate_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized to view this application track")
    if user.role == "recruiter":
        job = db.query(Job).filter(Job.id == app.job_id).first() if app.job_id else None
        if not job or job.recruiter_id != user.id:
            raise HTTPException(status_code=403, detail="Not authorized for this application")

    timeline = (
        db.query(ApplicationEvent)
        .filter(ApplicationEvent.application_id == app.id)
        .order_by(ApplicationEvent.created_at.desc())
        .all()
    )
    schedules = (
        db.query(JobSchedule)
        .filter(JobSchedule.application_id == app.id)
        .order_by(JobSchedule.scheduled_at.asc())
        .all()
    )
    return {
        "application": serialize_application(app),
        "timeline": [serialize_event(ev) for ev in timeline],
        "schedules": [serialize_schedule(s, app) for s in schedules],
    }


@router.post("")
def create_application(
    payload: ApplicationCreateRequest,
    candidate: User = Depends(require_role("candidate")),
    db: Session = Depends(get_db),
):
    if payload.stage not in STAGE_ORDER:
        raise HTTPException(status_code=400, detail="Invalid application stage")

    fit_score = 78
    if payload.job_id:
        existing = (
            db.query(Application)
            .filter(Application.candidate_id == candidate.id, Application.job_id == payload.job_id)
            .first()
        )
        if existing:
            raise HTTPException(status_code=400, detail="You are already tracking this job in your pipeline")
        job = db.query(Job).filter(Job.id == payload.job_id).first()
        if job:
            weights = get_fit_weights(db)
            fit_score = compute_fit(candidate, job, weights)["score"]

    pts = STAGE_XP.get(payload.stage, 25)
    app = Application(
        candidate_id=candidate.id,
        job_id=payload.job_id,
        company=payload.company.strip(),
        role_title=payload.role_title.strip(),
        location=payload.location.strip(),
        work_mode=payload.work_mode,
        stage=payload.stage,
        fit_score=fit_score,
        salary_target=payload.salary_target,
        encrypted_notes=payload.encrypted_notes,
        momentum_points=pts,
    )
    candidate.momentum_xp += pts
    db.add(app)
    db.flush()

    db.add(
        ApplicationEvent(
            application_id=app.id,
            stage=app.stage,
            event_type="application_created",
            title=f"Started tracking {app.role_title} @ {app.company}",
            details=f"Initial stage: {app.stage.title()} • Fit Score {fit_score}% (+{pts} XP)",
            actor_role="candidate",
        )
    )
    db.add(
        MomentumEvent(
            user_id=candidate.id,
            event_type="application_added",
            points=pts,
            summary=f"Added {app.role_title} @ {app.company} ({app.stage.title()})",
        )
    )
    db.commit()
    db.refresh(app)
    return {"application": serialize_application(app), "xp_awarded": pts, "total_xp": candidate.momentum_xp}


@router.put("/{app_id}")
def update_application(
    app_id: int,
    payload: ApplicationUpdateRequest,
    candidate: User = Depends(require_role("candidate")),
    db: Session = Depends(get_db),
):
    app = (
        db.query(Application)
        .filter(Application.id == app_id, Application.candidate_id == candidate.id)
        .first()
    )
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    xp_awarded = 0
    if payload.stage is not None and payload.stage != app.stage:
        if payload.stage not in STAGE_ORDER:
            raise HTTPException(status_code=400, detail="Invalid application stage")
        prev_stage = app.stage
        app.stage = payload.stage
        xp_awarded = STAGE_XP.get(payload.stage, 20)
        app.momentum_points += xp_awarded
        candidate.momentum_xp += xp_awarded
        label = "Resilience XP" if payload.stage == "rejected" else f"Advanced to {payload.stage.title()}"
        db.add(
            ApplicationEvent(
                application_id=app.id,
                stage=payload.stage,
                event_type="stage_transition",
                title=f"Moved from {prev_stage.title()} → {payload.stage.title()}",
                details=f"Earned +{xp_awarded} Momentum XP",
                actor_role="candidate",
            )
        )
        db.add(
            MomentumEvent(
                user_id=candidate.id,
                event_type="stage_changed",
                points=xp_awarded,
                summary=f"{label}: {app.role_title} @ {app.company}",
            )
        )

    if payload.salary_target is not None:
        app.salary_target = payload.salary_target
    if payload.encrypted_notes is not None:
        app.encrypted_notes = payload.encrypted_notes
        db.add(
            ApplicationEvent(
                application_id=app.id,
                stage=app.stage,
                event_type="vault_note_updated",
                title="Updated E2EE Private Notes",
                details="Encrypted AES-256-GCM note synced to application track.",
                actor_role="candidate",
            )
        )

    db.commit()
    db.refresh(app)
    return {"application": serialize_application(app), "xp_awarded": xp_awarded, "total_xp": candidate.momentum_xp}


@router.delete("/{app_id}")
def delete_application(
    app_id: int,
    candidate: User = Depends(require_role("candidate")),
    db: Session = Depends(get_db),
):
    app = (
        db.query(Application)
        .filter(Application.id == app_id, Application.candidate_id == candidate.id)
        .first()
    )
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")
    db.delete(app)
    db.commit()
    return {"deleted": True}


@router.put("/{app_id}/recruiter-stage")
def recruiter_advance_application(
    app_id: int,
    payload: ApplicationUpdateRequest,
    recruiter: User = Depends(require_role("recruiter", "admin")),
    db: Session = Depends(get_db),
):
    app = db.query(Application).filter(Application.id == app_id).first()
    if not app or not app.job_id:
        raise HTTPException(status_code=404, detail="Application not found")
    job = db.query(Job).filter(Job.id == app.job_id).first()
    if recruiter.role == "recruiter" and (not job or job.recruiter_id != recruiter.id):
        raise HTTPException(status_code=403, detail="Not authorized for this job's applicants")
    if payload.stage and payload.stage in STAGE_ORDER:
        prev_stage = app.stage
        app.stage = payload.stage
        candidate = db.query(User).filter(User.id == app.candidate_id).first()
        db.add(
            ApplicationEvent(
                application_id=app.id,
                stage=payload.stage,
                event_type="recruiter_stage_update",
                title=f"Recruiter updated stage: {prev_stage.title()} → {payload.stage.title()}",
                details=f"Updated by {recruiter.name} ({recruiter.company or 'Hiring Team'})",
                actor_role="recruiter",
            )
        )
        if candidate:
            pts = 45
            candidate.momentum_xp += pts
            db.add(
                MomentumEvent(
                    user_id=candidate.id,
                    event_type="recruiter_advanced",
                    points=pts,
                    summary=f"Recruiter moved {app.role_title} to {payload.stage.title()}!",
                )
            )
    db.commit()
    db.refresh(app)
    return {"application": serialize_application(app)}
