from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..database import EncryptedMessage, Job, MomentumEvent, User, get_db
from ..matching import compute_candidate_recruiter_fit, get_fit_weights, parse_json_list
from ..schemas import SendMessageRequest
from ..security import get_current_user

router = APIRouter(prefix="/api/messages", tags=["messages"])


@router.get("/directory")
def get_connect_directory(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    weights = get_fit_weights(db)
    contacts = []

    if user.role == "candidate":
        recruiters = db.query(User).filter(User.role == "recruiter", User.is_active.is_(True)).all()
        for rec in recruiters:
            rec_jobs = db.query(Job).filter(Job.recruiter_id == rec.id, Job.status == "active").all()
            fit = compute_candidate_recruiter_fit(user, rec_jobs, weights)
            unread = (
                db.query(EncryptedMessage)
                .filter(
                    EncryptedMessage.sender_id == rec.id,
                    EncryptedMessage.recipient_id == user.id,
                    EncryptedMessage.read_at.is_(None),
                )
                .count()
            )
            contacts.append(
                {
                    "id": rec.id,
                    "name": rec.name,
                    "role": rec.role,
                    "company": rec.company,
                    "headline": rec.headline,
                    "location": rec.location,
                    "is_verified": rec.is_verified,
                    "avatar_color": rec.avatar_color,
                    "skills": parse_json_list(rec.skills_json),
                    "public_key_jwk": rec.public_key_jwk,
                    "open_roles_count": len(rec_jobs),
                    "fit": fit,
                    "unread_count": unread,
                }
            )
        contacts.sort(key=lambda c: (c["is_verified"], c["fit"]["best_score"]), reverse=True)
    else:
        # Recruiter or Admin sees candidates ranked by fit against their active jobs
        my_jobs = (
            db.query(Job).filter(Job.recruiter_id == user.id, Job.status == "active").all()
            if user.role == "recruiter"
            else db.query(Job).filter(Job.status == "active").all()
        )
        candidates = db.query(User).filter(User.role == "candidate", User.is_active.is_(True)).all()
        for cand in candidates:
            fit = compute_candidate_recruiter_fit(cand, my_jobs, weights)
            unread = (
                db.query(EncryptedMessage)
                .filter(
                    EncryptedMessage.sender_id == cand.id,
                    EncryptedMessage.recipient_id == user.id,
                    EncryptedMessage.read_at.is_(None),
                )
                .count()
            )
            contacts.append(
                {
                    "id": cand.id,
                    "name": cand.name,
                    "role": cand.role,
                    "company": cand.work_mode,
                    "headline": cand.headline,
                    "location": cand.location,
                    "is_verified": cand.is_verified,
                    "avatar_color": cand.avatar_color,
                    "skills": parse_json_list(cand.skills_json),
                    "public_key_jwk": cand.public_key_jwk,
                    "open_roles_count": len(my_jobs),
                    "fit": fit,
                    "unread_count": unread,
                }
            )
        contacts.sort(key=lambda c: c["fit"]["best_score"], reverse=True)

    return {"contacts": contacts}


@router.get("/thread/{peer_id}")
def get_encrypted_thread(
    peer_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    peer = db.query(User).filter(User.id == peer_id, User.is_active.is_(True)).first()
    if not peer:
        raise HTTPException(status_code=404, detail="Recipient not found")

    msgs = (
        db.query(EncryptedMessage)
        .filter(
            or_(
                (EncryptedMessage.sender_id == user.id) & (EncryptedMessage.recipient_id == peer_id),
                (EncryptedMessage.sender_id == peer_id) & (EncryptedMessage.recipient_id == user.id),
            )
        )
        .order_by(EncryptedMessage.created_at.asc())
        .all()
    )

    now = datetime.now(timezone.utc)
    dirty = False
    for m in msgs:
        if m.recipient_id == user.id and m.read_at is None:
            m.read_at = now
            dirty = True
    if dirty:
        db.commit()

    return {
        "peer": {
            "id": peer.id,
            "name": peer.name,
            "role": peer.role,
            "company": peer.company,
            "headline": peer.headline,
            "is_verified": peer.is_verified,
            "avatar_color": peer.avatar_color,
            "public_key_jwk": peer.public_key_jwk,
        },
        "messages": [
            {
                "id": m.id,
                "sender_id": m.sender_id,
                "recipient_id": m.recipient_id,
                "job_id": m.job_id,
                "ciphertext_b64": m.ciphertext_b64,
                "iv_b64": m.iv_b64,
                "key_algo": m.key_algo,
                "sender_public_key_jwk": m.sender_public_key_jwk,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "read_at": m.read_at.isoformat() if m.read_at else None,
            }
            for m in msgs
        ],
    }


@router.post("/send")
def send_encrypted_message(
    payload: SendMessageRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    recipient = db.query(User).filter(User.id == payload.recipient_id, User.is_active.is_(True)).first()
    if not recipient:
        raise HTTPException(status_code=404, detail="Recipient not found")

    msg = EncryptedMessage(
        sender_id=user.id,
        recipient_id=recipient.id,
        job_id=payload.job_id,
        ciphertext_b64=payload.ciphertext_b64,
        iv_b64=payload.iv_b64,
        key_algo=payload.key_algo,
        sender_public_key_jwk=payload.sender_public_key_jwk,
    )
    db.add(msg)

    if user.role == "candidate":
        user.momentum_xp += 15
        db.add(
            MomentumEvent(
                user_id=user.id,
                event_type="e2ee_message",
                points=15,
                summary=f"Sent E2EE message to {recipient.name} (+15 XP)",
            )
        )

    db.commit()
    db.refresh(msg)
    return {
        "message": {
            "id": msg.id,
            "sender_id": msg.sender_id,
            "recipient_id": msg.recipient_id,
            "job_id": msg.job_id,
            "ciphertext_b64": msg.ciphertext_b64,
            "iv_b64": msg.iv_b64,
            "key_algo": msg.key_algo,
            "sender_public_key_jwk": msg.sender_public_key_jwk,
            "created_at": msg.created_at.isoformat() if msg.created_at else None,
        }
    }
