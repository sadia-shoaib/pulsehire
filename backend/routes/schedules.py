from datetime import datetime, timezone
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
from ..schemas import JobScheduleCreateRequest, JobScheduleUpdateRequest
from ..security import get_current_user
from .applications import serialize_schedule

router = APIRouter(prefix="/api/schedules", tags=["schedules"])


def _parse_iso_dt(raw: str) -> datetime:
    cleaned = raw.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid date/time format. Use ISO format.")


@router.get("")
def list_schedules(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role == "candidate":
        rows = (
            db.query(JobSchedule)
            .filter(JobSchedule.candidate_id == user.id)
            .order_by(JobSchedule.scheduled_at.asc())
            .all()
        )
    elif user.role == "recruiter":
        rows = (
            db.query(JobSchedule)
            .filter(JobSchedule.recruiter_id == user.id)
            .order_by(JobSchedule.scheduled_at.asc())
            .all()
        )
    else:
        rows = db.query(JobSchedule).order_by(JobSchedule.scheduled_at.asc()).all()

    app_ids = {r.application_id for r in rows}
    apps = db.query(Application).filter(Application.id.in_(app_ids)).all() if app_ids else []
    app_map = {a.id: a for a in apps}

    return {"schedules": [serialize_schedule(r, app_map.get(r.application_id)) for r in rows]}


@router.post("")
def create_schedule(
    payload: JobScheduleCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    app = db.query(Application).filter(Application.id == payload.application_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    recruiter_id = None
    if user.role == "candidate":
        if app.candidate_id != user.id:
            raise HTTPException(status_code=403, detail="Cannot schedule on another candidate's application")
        if app.job_id:
            job = db.query(Job).filter(Job.id == app.job_id).first()
            recruiter_id = job.recruiter_id if job else None
    elif user.role == "recruiter":
        job = db.query(Job).filter(Job.id == app.job_id).first() if app.job_id else None
        if not job or job.recruiter_id != user.id:
            raise HTTPException(status_code=403, detail="Not authorized for this application")
        recruiter_id = user.id

    dt = _parse_iso_dt(payload.scheduled_at)
    sched = JobSchedule(
        application_id=app.id,
        candidate_id=app.candidate_id,
        recruiter_id=recruiter_id,
        title=payload.title.strip(),
        schedule_type=payload.schedule_type,
        scheduled_at=dt,
        duration_mins=payload.duration_mins,
        meeting_mode=payload.meeting_mode,
        meeting_link=payload.meeting_link.strip(),
        status="upcoming",
        notes=payload.notes.strip(),
    )
    db.add(sched)

    db.add(
        ApplicationEvent(
            application_id=app.id,
            stage=app.stage,
            event_type="schedule_created",
            title=f"Scheduled {payload.schedule_type}: {sched.title}",
            details=f"{dt.strftime('%d %b %Y %H:%M UTC')} • {payload.meeting_mode} ({payload.duration_mins}m)",
            actor_role=user.role,
        )
    )

    xp_awarded = 20
    cand = db.query(User).filter(User.id == app.candidate_id).first()
    if cand:
        cand.momentum_xp += xp_awarded
        db.add(
            MomentumEvent(
                user_id=cand.id,
                event_type="schedule_added",
                points=xp_awarded,
                summary=f"Scheduled {payload.schedule_type} @ {app.company} (+{xp_awarded} XP)",
            )
        )

    db.commit()
    db.refresh(sched)
    return {"schedule": serialize_schedule(sched, app), "xp_awarded": xp_awarded}


@router.put("/{schedule_id}")
def update_schedule(
    schedule_id: int,
    payload: JobScheduleUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sched = db.query(JobSchedule).filter(JobSchedule.id == schedule_id).first()
    if not sched:
        raise HTTPException(status_code=404, detail="Schedule not found")

    if user.role == "candidate" and sched.candidate_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    if user.role == "recruiter" and sched.recruiter_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    app = db.query(Application).filter(Application.id == sched.application_id).first()
    xp_awarded = 0

    if payload.title is not None:
        sched.title = payload.title.strip()
    if payload.scheduled_at is not None:
        sched.scheduled_at = _parse_iso_dt(payload.scheduled_at)
    if payload.meeting_mode is not None:
        sched.meeting_mode = payload.meeting_mode
    if payload.meeting_link is not None:
        sched.meeting_link = payload.meeting_link.strip()
    if payload.notes is not None:
        sched.notes = payload.notes.strip()

    if payload.status is not None and payload.status != sched.status:
        if payload.status not in ("upcoming", "completed", "cancelled"):
            raise HTTPException(status_code=400, detail="Invalid schedule status")
        sched.status = payload.status
        if app:
            db.add(
                ApplicationEvent(
                    application_id=app.id,
                    stage=app.stage,
                    event_type=f"schedule_{payload.status}",
                    title=f"{sched.schedule_type} marked {payload.status.title()}: {sched.title}",
                    details=sched.notes or "Status updated",
                    actor_role=user.role,
                )
            )
        if payload.status == "completed":
            xp_awarded = 30
            cand = db.query(User).filter(User.id == sched.candidate_id).first()
            if cand:
                cand.momentum_xp += xp_awarded
                db.add(
                    MomentumEvent(
                        user_id=cand.id,
                        event_type="schedule_completed",
                        points=xp_awarded,
                        summary=f"Completed {sched.schedule_type}: {sched.title} (+{xp_awarded} XP)",
                    )
                )

    db.commit()
    db.refresh(sched)
    return {"schedule": serialize_schedule(sched, app), "xp_awarded": xp_awarded}


@router.delete("/{schedule_id}")
def delete_schedule(
    schedule_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sched = db.query(JobSchedule).filter(JobSchedule.id == schedule_id).first()
    if not sched:
        raise HTTPException(status_code=404, detail="Schedule not found")
    if user.role == "candidate" and sched.candidate_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    if user.role == "recruiter" and sched.recruiter_id != user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    db.delete(sched)
    db.commit()
    return {"deleted": True}
