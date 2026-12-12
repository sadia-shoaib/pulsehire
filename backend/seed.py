import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from sqlalchemy.orm import Session

from .database import (
    Application,
    ApplicationEvent,
    AuditLog,
    Base,
    EncryptedMessage,
    Job,
    JobSchedule,
    MomentumEvent,
    PlatformConfig,
    User,
)
from .matching import DEFAULT_WEIGHTS, compute_fit
from .security import hash_password


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _generate_e2ee_bundle(password: str):
    priv_key = ec.generate_private_key(ec.SECP256R1())
    pub_nums = priv_key.public_key().public_numbers()
    priv_nums = priv_key.private_numbers()

    x_b64 = _b64url(pub_nums.x.to_bytes(32, "big"))
    y_b64 = _b64url(pub_nums.y.to_bytes(32, "big"))
    d_b64 = _b64url(priv_nums.private_value.to_bytes(32, "big"))

    pub_jwk = {
        "kty": "EC",
        "crv": "P-256",
        "x": x_b64,
        "y": y_b64,
        "ext": True,
    }
    priv_jwk = {
        "kty": "EC",
        "crv": "P-256",
        "x": x_b64,
        "y": y_b64,
        "d": d_b64,
        "ext": True,
        "key_ops": ["deriveKey", "deriveBits"],
    }

    salt = os.urandom(16)
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=100000,
    )
    wrapping_key = kdf.derive(password.encode("utf-8"))
    aes = AESGCM(wrapping_key)

    iv_priv = os.urandom(12)
    enc_priv = aes.encrypt(iv_priv, json.dumps(priv_jwk).encode("utf-8"), None)

    vault_key = os.urandom(32)
    iv_vault = os.urandom(12)
    enc_vault = aes.encrypt(iv_vault, vault_key, None)

    return {
        "priv_obj": priv_key,
        "pub_obj": priv_key.public_key(),
        "vault_key": vault_key,
        "public_key_jwk": json.dumps(pub_jwk),
        "encrypted_private_key": json.dumps({"iv": _b64(iv_priv), "ciphertext": _b64(enc_priv)}),
        "encrypted_vault_key": json.dumps({"iv": _b64(iv_vault), "ciphertext": _b64(enc_vault)}),
        "key_salt": _b64(salt),
    }


def _encrypt_vault_text(vault_key: bytes, text: str) -> str:
    iv = os.urandom(12)
    ct = AESGCM(vault_key).encrypt(iv, text.encode("utf-8"), None)
    return json.dumps({"iv": _b64(iv), "ciphertext": _b64(ct)})


def _encrypt_e2ee_message(sender_priv, recipient_pub, plaintext: str) -> tuple[str, str]:
    shared = sender_priv.exchange(ec.ECDH(), recipient_pub)
    aes_key = hashlib.sha256(shared).digest()
    iv = os.urandom(12)
    ct = AESGCM(aes_key).encrypt(iv, plaintext.encode("utf-8"), None)
    return _b64(ct), _b64(iv)


def seed_database(db: Session) -> None:
    if db.query(User).filter(User.email == "alex@candidate.io").first():
        for tbl in reversed(Base.metadata.sorted_tables):
            db.execute(tbl.delete())
        db.commit()
    elif db.query(User).count() > 0:
        return

    now = datetime.now(timezone.utc)

    db.add(PlatformConfig(key="fit_weights", value=json.dumps(DEFAULT_WEIGHTS)))

    # Pakistani Candidates, Recruiters & Admin with real WebCrypto-compatible E2EE bundles
    hamza_e2ee = _generate_e2ee_bundle("Candidate@2026")
    ayesha_e2ee = _generate_e2ee_bundle("Candidate@2026")
    bilal_e2ee = _generate_e2ee_bundle("Candidate@2026")

    zainab_e2ee = _generate_e2ee_bundle("Recruiter@2026")
    usman_e2ee = _generate_e2ee_bundle("Recruiter@2026")
    hira_e2ee = _generate_e2ee_bundle("Recruiter@2026")

    admin_e2ee = _generate_e2ee_bundle("Admin@2026")

    hamza = User(
        email="hamza@candidate.pk",
        name="Hamza Tariq",
        role="candidate",
        password_hash=hash_password("Candidate@2026"),
        headline="Senior Full-Stack & AI Systems Engineer",
        location="Lahore / Remote",
        work_mode="Remote",
        salary_min=420000,
        salary_max=650000,
        skills_json=json.dumps(["Python", "FastAPI", "JavaScript", "TypeScript", "React", "PostgreSQL", "Docker", "System Design", "LLM APIs"]),
        experience_years=5.5,
        bio="Building low-latency web platforms, encrypted SaaS workflows, and AI developer tooling from Lahore.",
        avatar_color="#00f0ff",
        public_key_jwk=hamza_e2ee["public_key_jwk"],
        encrypted_private_key=hamza_e2ee["encrypted_private_key"],
        encrypted_vault_key=hamza_e2ee["encrypted_vault_key"],
        key_salt=hamza_e2ee["key_salt"],
        encrypted_vault_notes=_encrypt_vault_text(
            hamza_e2ee["vault_key"],
            "Target comp: PKR 550k/mo + annual bonus. Prioritize Systems Limited and 10Pearls AI tracks. Prep system design walkthrough on zero-downtime key rotation.",
        ),
        is_verified=True,
        is_active=True,
        momentum_xp=420,
        streak_days=6,
        weekly_goal=8,
    )

    ayesha = User(
        email="ayesha@candidate.pk",
        name="Ayesha Siddiqui",
        role="candidate",
        password_hash=hash_password("Candidate@2026"),
        headline="Staff Product Designer & Design Systems Lead",
        location="Karachi / Hybrid",
        work_mode="Hybrid",
        salary_min=380000,
        salary_max=580000,
        skills_json=json.dumps(["Design Systems", "Figma", "CSS", "JavaScript", "Prototyping", "Accessibility", "User Research"]),
        experience_years=7.0,
        bio="Crafting tactile, high-craft digital products and design tokens for global teams.",
        avatar_color="#ff2bd6",
        public_key_jwk=ayesha_e2ee["public_key_jwk"],
        encrypted_private_key=ayesha_e2ee["encrypted_private_key"],
        encrypted_vault_key=ayesha_e2ee["encrypted_vault_key"],
        key_salt=ayesha_e2ee["key_salt"],
        encrypted_vault_notes=_encrypt_vault_text(ayesha_e2ee["vault_key"], "Portfolio case study updated for Arbisoft & Folio3 design leadership interviews."),
        is_verified=True,
        is_active=True,
        momentum_xp=310,
        streak_days=4,
        weekly_goal=6,
    )

    bilal = User(
        email="bilal@candidate.pk",
        name="Bilal Ahmed",
        role="candidate",
        password_hash=hash_password("Candidate@2026"),
        headline="Cloud Security & DevSecOps Architect",
        location="Islamabad / Remote",
        work_mode="Remote",
        salary_min=450000,
        salary_max=720000,
        skills_json=json.dumps(["Python", "Kubernetes", "Terraform", "AWS", "Zero Trust", "Cryptography", "Go", "Docker"]),
        experience_years=6.5,
        bio="Securing distributed cloud infrastructure and zero-knowledge pipelines.",
        avatar_color="#00ff9d",
        public_key_jwk=bilal_e2ee["public_key_jwk"],
        encrypted_private_key=bilal_e2ee["encrypted_private_key"],
        encrypted_vault_key=bilal_e2ee["encrypted_vault_key"],
        key_salt=bilal_e2ee["key_salt"],
        encrypted_vault_notes=_encrypt_vault_text(bilal_e2ee["vault_key"], "Targeting principal cloud security tracks in Islamabad & remote MENA teams."),
        is_verified=True,
        is_active=True,
        momentum_xp=275,
        streak_days=3,
        weekly_goal=5,
    )

    zainab = User(
        email="zainab@recruiter.pk",
        name="Zainab Khan",
        role="recruiter",
        password_hash=hash_password("Recruiter@2026"),
        headline="Principal Technical Recruiter — AI & Core Infra",
        company="Systems Limited",
        location="Lahore / Remote",
        work_mode="Remote",
        skills_json=json.dumps(["Python", "FastAPI", "System Design", "LLM APIs", "Kubernetes"]),
        experience_years=8.0,
        bio="Hiring senior full-stack and AI platform engineers for Systems Limited's global digital division.",
        avatar_color="#ff2bd6",
        public_key_jwk=zainab_e2ee["public_key_jwk"],
        encrypted_private_key=zainab_e2ee["encrypted_private_key"],
        encrypted_vault_key=zainab_e2ee["encrypted_vault_key"],
        key_salt=zainab_e2ee["key_salt"],
        is_verified=True,
        is_active=True,
    )

    usman = User(
        email="usman@recruiter.pk",
        name="Usman Farooq",
        role="recruiter",
        password_hash=hash_password("Recruiter@2026"),
        headline="Head of Engineering Talent",
        company="10Pearls",
        location="Karachi / Remote",
        work_mode="Remote",
        skills_json=json.dumps(["Python", "JavaScript", "Cryptography", "PostgreSQL", "Docker", "Zero Trust"]),
        experience_years=9.0,
        bio="Connecting security-minded full-stack and DevSecOps builders directly with 10Pearls engineering directors.",
        avatar_color="#a855f7",
        public_key_jwk=usman_e2ee["public_key_jwk"],
        encrypted_private_key=usman_e2ee["encrypted_private_key"],
        encrypted_vault_key=usman_e2ee["encrypted_vault_key"],
        key_salt=usman_e2ee["key_salt"],
        is_verified=True,
        is_active=True,
    )

    hira = User(
        email="hira@recruiter.pk",
        name="Hira Malik",
        role="recruiter",
        password_hash=hash_password("Recruiter@2026"),
        headline="Lead Product & Frontend Recruiter",
        company="Arbisoft",
        location="Lahore / Hybrid",
        work_mode="Hybrid",
        skills_json=json.dumps(["JavaScript", "TypeScript", "React", "CSS", "Design Systems"]),
        experience_years=6.0,
        bio="Building product engineering teams at Arbisoft across Lahore and Islamabad.",
        avatar_color="#f59e0b",
        public_key_jwk=hira_e2ee["public_key_jwk"],
        encrypted_private_key=hira_e2ee["encrypted_private_key"],
        encrypted_vault_key=hira_e2ee["encrypted_vault_key"],
        key_salt=hira_e2ee["key_salt"],
        is_verified=False,  # Pending admin verification demo
        is_active=True,
    )

    admin = User(
        email="admin@pulsehire.pk",
        name="Tariq Mehmood",
        role="admin",
        password_hash=hash_password("Admin@2026"),
        headline="Platform Security & Market Operations",
        company="PulseHire Pakistan HQ",
        location="Islamabad",
        work_mode="Remote",
        skills_json=json.dumps(["Security", "Operations", "Governance"]),
        experience_years=10.0,
        bio="Managing platform integrity, recruiter verification, and fit-matching telemetry across Pakistan.",
        avatar_color="#ffaa00",
        public_key_jwk=admin_e2ee["public_key_jwk"],
        encrypted_private_key=admin_e2ee["encrypted_private_key"],
        encrypted_vault_key=admin_e2ee["encrypted_vault_key"],
        key_salt=admin_e2ee["key_salt"],
        is_verified=True,
        is_active=True,
    )

    db.add_all([hamza, ayesha, bilal, zainab, usman, hira, admin])
    db.flush()

    # Pakistani Tech Marketplace Jobs (PKR/month)
    jobs = [
        Job(
            recruiter_id=zainab.id,
            title="Senior Full-Stack AI Engineer",
            company="Systems Limited",
            location="Lahore / Remote",
            work_mode="Remote",
            salary_min=480000,
            salary_max=680000,
            required_skills_json=json.dumps(["Python", "FastAPI", "JavaScript", "PostgreSQL", "LLM APIs"]),
            nice_skills_json=json.dumps(["Docker", "System Design", "React"]),
            experience_min=4.0,
            description="Architect high-throughput AI orchestration APIs and real-time enterprise portals for Systems Limited's global fintech clients.",
            market_demand_tag="Top 5% Match Velocity",
            status="active",
            featured=True,
        ),
        Job(
            recruiter_id=usman.id,
            title="Staff Security & Full-Stack Engineer",
            company="10Pearls",
            location="Karachi / Remote",
            work_mode="Remote",
            salary_min=500000,
            salary_max=720000,
            required_skills_json=json.dumps(["Python", "JavaScript", "Docker", "System Design", "PostgreSQL"]),
            nice_skills_json=json.dumps(["Cryptography", "Zero Trust", "TypeScript"]),
            experience_min=5.0,
            description="Lead end-to-end encrypted data pipelines, WebCrypto key custody, and resilient distributed services at 10Pearls.",
            market_demand_tag="E2EE Priority Hire",
            status="active",
            featured=True,
        ),
        Job(
            recruiter_id=zainab.id,
            title="Platform Backend Engineer (Python)",
            company="Contour Software",
            location="Islamabad / Remote",
            work_mode="Remote",
            salary_min=400000,
            salary_max=580000,
            required_skills_json=json.dumps(["Python", "FastAPI", "PostgreSQL", "Docker"]),
            nice_skills_json=json.dumps(["Kubernetes", "System Design"]),
            experience_min=3.0,
            description="Scale async Python microservices, observability dashboards, and developer APIs for Contour's North American SaaS portfolio.",
            market_demand_tag="Fast Track Interview",
            status="active",
            featured=False,
        ),
        Job(
            recruiter_id=hira.id,
            title="Senior Frontend & Design Systems Engineer",
            company="Arbisoft",
            location="Lahore / Hybrid",
            work_mode="Hybrid",
            salary_min=420000,
            salary_max=600000,
            required_skills_json=json.dumps(["JavaScript", "TypeScript", "React", "CSS", "Design Systems"]),
            nice_skills_json=json.dumps(["Figma", "Accessibility"]),
            experience_min=4.0,
            description="Own interactive design systems, motion micro-interactions, and high-speed edtech web platforms at Arbisoft.",
            market_demand_tag="High Growth",
            status="active",
            featured=True,
        ),
        Job(
            recruiter_id=usman.id,
            title="Cloud DevSecOps Architect",
            company="Netsol Technologies",
            location="Lahore / Hybrid",
            work_mode="Hybrid",
            salary_min=520000,
            salary_max=760000,
            required_skills_json=json.dumps(["Python", "Kubernetes", "Terraform", "AWS", "Zero Trust"]),
            nice_skills_json=json.dumps(["Docker", "Go", "Cryptography"]),
            experience_min=5.0,
            description="Harden multi-region cloud clusters, automate zero-trust IAM policies, and build compliance-as-code pipelines for Netsol.",
            market_demand_tag="Urgent Need",
            status="active",
            featured=False,
        ),
        Job(
            recruiter_id=zainab.id,
            title="Applied AI Solutions Engineer",
            company="Folio3",
            location="Karachi / Hybrid",
            work_mode="Hybrid",
            salary_min=360000,
            salary_max=520000,
            required_skills_json=json.dumps(["Python", "LLM APIs", "TypeScript", "SQL"]),
            nice_skills_json=json.dumps(["FastAPI", "Docker"]),
            experience_min=3.0,
            description="Partner with enterprise teams at Folio3 to deploy custom retrieval and evaluation workflows into production.",
            market_demand_tag="Rising Role",
            status="active",
            featured=False,
        ),
    ]
    db.add_all(jobs)
    db.flush()

    # Seed Hamza's Applications with Full Track Timelines
    apps_data = [
        (jobs[0], "interview", 580000, 95, "Engineering VP loved the WebCrypto architecture demo! Final system design round scheduled.", -3),
        (jobs[1], "screening", 600000, 60, "Usman confirmed 10Pearls security team wants a technical screening call.", -4),
        (jobs[2], "applied", 490000, 35, "Submitted tailored FastAPI scaling case study to Contour Software.", -5),
        (jobs[3], "wishlist", 510000, 15, "Bookmarked Arbisoft hybrid track — prepping React & design system examples.", -1),
    ]

    seeded_apps = []
    for job, stage, sal, pts, note_txt, day_offset in apps_data:
        fit = compute_fit(hamza, job)
        app = Application(
            candidate_id=hamza.id,
            job_id=job.id,
            company=job.company,
            role_title=job.title,
            location=job.location,
            work_mode=job.work_mode,
            stage=stage,
            fit_score=fit["score"],
            salary_target=sal,
            encrypted_notes=_encrypt_vault_text(hamza_e2ee["vault_key"], note_txt),
            momentum_points=pts,
            created_at=now + timedelta(days=day_offset),
            updated_at=now + timedelta(days=day_offset),
        )
        db.add(app)
        db.flush()
        seeded_apps.append(app)

        # Full Track Timeline events for each seeded application
        db.add(
            ApplicationEvent(
                application_id=app.id,
                stage="wishlist",
                event_type="application_created",
                title=f"Tracked {job.title} @ {job.company}",
                details=f"Initial Fit Score computed at {fit['score']}% ({fit['verdict']}).",
                actor_role="candidate",
                created_at=now + timedelta(days=day_offset),
            )
        )
        if stage in ("applied", "screening", "interview"):
            db.add(
                ApplicationEvent(
                    application_id=app.id,
                    stage="applied",
                    event_type="stage_transition",
                    title="Application Submitted",
                    details="Tailored profile & E2EE credentials shared with hiring team.",
                    actor_role="candidate",
                    created_at=now + timedelta(days=day_offset, hours=3),
                )
            )
        if stage in ("screening", "interview"):
            db.add(
                ApplicationEvent(
                    application_id=app.id,
                    stage="screening",
                    event_type="recruiter_review",
                    title="Shortlisted for Screening",
                    details=f"Recruiter reviewed skill matrix ({', '.join(fit['matched_skills'][:3])}).",
                    actor_role="recruiter",
                    created_at=now + timedelta(days=day_offset + 1),
                )
            )
        if stage == "interview":
            db.add(
                ApplicationEvent(
                    application_id=app.id,
                    stage="interview",
                    event_type="interview_unlocked",
                    title="Advanced to Technical & System Design Interview",
                    details="Zainab Khan scheduled final architecture discussion.",
                    actor_role="recruiter",
                    created_at=now + timedelta(days=day_offset + 2),
                )
            )

    # Seed upcoming Job Schedules for Hamza (so Scheduling & Full Track look alive immediately!)
    db.add_all(
        [
            JobSchedule(
                application_id=seeded_apps[0].id,
                candidate_id=hamza.id,
                recruiter_id=zainab.id,
                title="System Design & AI Architecture Round",
                schedule_type="System Design",
                scheduled_at=now + timedelta(days=1, hours=4),
                duration_mins=60,
                meeting_mode="Google Meet",
                meeting_link="https://meet.google.com/sys-ltd-ai",
                status="upcoming",
                notes="Walk through FastAPI concurrency + WebCrypto E2EE key rotation.",
            ),
            JobSchedule(
                application_id=seeded_apps[1].id,
                candidate_id=hamza.id,
                recruiter_id=usman.id,
                title="10Pearls Engineering Screening Call",
                schedule_type="HR Screening",
                scheduled_at=now + timedelta(days=2, hours=2),
                duration_mins=30,
                meeting_mode="Zoom",
                meeting_link="https://zoom.us/j/10pearls-sec",
                status="upcoming",
                notes="Confirm PKR salary band & remote timezone overlap.",
            ),
            JobSchedule(
                application_id=seeded_apps[2].id,
                candidate_id=hamza.id,
                recruiter_id=zainab.id,
                title="Contour Software Follow-up Check-in",
                schedule_type="Follow-up Reminder",
                scheduled_at=now + timedelta(days=4),
                duration_mins=15,
                meeting_mode="E2EE Chat",
                meeting_link="",
                status="upcoming",
                notes="Send polite E2EE follow-up if screening invite hasn't arrived.",
            ),
        ]
    )

    # Seed Ayesha's application
    ayesha_fit = compute_fit(ayesha, jobs[3])
    ayesha_app = Application(
        candidate_id=ayesha.id,
        job_id=jobs[3].id,
        company=jobs[3].company,
        role_title=jobs[3].title,
        location=jobs[3].location,
        work_mode=jobs[3].work_mode,
        stage="offer",
        fit_score=ayesha_fit["score"],
        salary_target=540000,
        encrypted_notes=_encrypt_vault_text(ayesha_e2ee["vault_key"], "Received verbal offer from Arbisoft Lahore! Reviewing benefits package."),
        momentum_points=140,
    )
    db.add(ayesha_app)
    db.flush()
    db.add(
        ApplicationEvent(
            application_id=ayesha_app.id,
            stage="offer",
            event_type="offer_received",
            title="Offer Extended by Arbisoft",
            details="Final offer review scheduled with hiring lead.",
            actor_role="recruiter",
        )
    )

    # Seed Momentum Events for Hamza's velocity chart
    momentum_logs = [
        (hamza.id, "streak_bonus", 40, "6-day consecutive momentum streak unlocked", -6),
        (hamza.id, "application_submitted", 35, "Applied to Platform Backend Engineer @ Contour Software", -5),
        (hamza.id, "stage_advanced", 60, "Advanced to Screening @ 10Pearls", -4),
        (hamza.id, "e2ee_outreach", 45, "Started encrypted intro with Zainab Khan (Systems Limited)", -3),
        (hamza.id, "stage_advanced", 95, "Unlocked Interview stage @ Systems Limited", -2),
        (hamza.id, "schedule_added", 25, "Scheduled System Design interview with Systems Limited", -1),
        (hamza.id, "daily_checkin", 25, "Daily momentum check-in completed", 0),
    ]
    for uid, etype, pts, summary, d_off in momentum_logs:
        db.add(
            MomentumEvent(
                user_id=uid,
                event_type=etype,
                points=pts,
                summary=summary,
                created_at=now + timedelta(days=d_off),
            )
        )

    # Seed real E2EE messages between Zainab/Usman and Hamza
    ct1, iv1 = _encrypt_e2ee_message(
        zainab_e2ee["priv_obj"],
        hamza_e2ee["pub_obj"],
        "Assalam-o-Alaikum Hamza! Your PulseHire Fit Score on Systems Limited's Senior Full-Stack AI role hit 94%. Confirmed your System Design slot for tomorrow!",
    )
    ct2, iv2 = _encrypt_e2ee_message(
        hamza_e2ee["priv_obj"],
        zainab_e2ee["pub_obj"],
        "Wa-Alaikum-Assalam Zainab! Thank you — I've added it to my PulseHire schedule and prepped the FastAPI + E2EE architecture notes.",
    )
    ct3, iv3 = _encrypt_e2ee_message(
        usman_e2ee["priv_obj"],
        hamza_e2ee["pub_obj"],
        "Hamza — 10Pearls' VP of Security reviewed your profile. Looking forward to our screening call this week to discuss the Staff Security track.",
    )

    db.add_all(
        [
            EncryptedMessage(
                sender_id=zainab.id,
                recipient_id=hamza.id,
                job_id=jobs[0].id,
                ciphertext_b64=ct1,
                iv_b64=iv1,
                sender_public_key_jwk=zainab.public_key_jwk,
                created_at=now - timedelta(hours=18),
            ),
            EncryptedMessage(
                sender_id=hamza.id,
                recipient_id=zainab.id,
                job_id=jobs[0].id,
                ciphertext_b64=ct2,
                iv_b64=iv2,
                sender_public_key_jwk=hamza.public_key_jwk,
                created_at=now - timedelta(hours=15),
                read_at=now - timedelta(hours=14),
            ),
            EncryptedMessage(
                sender_id=usman.id,
                recipient_id=hamza.id,
                job_id=jobs[1].id,
                ciphertext_b64=ct3,
                iv_b64=iv3,
                sender_public_key_jwk=usman.public_key_jwk,
                created_at=now - timedelta(hours=5),
            ),
        ]
    )

    db.add_all(
        [
            AuditLog(actor_id=admin.id, actor_role="admin", action="PLATFORM_INITIALIZED", target="PulseHire Pakistan", details="Seeded Pakistani tech companies, E2EE keys, and full-track schedules."),
            AuditLog(actor_id=zainab.id, actor_role="recruiter", action="JOB_PUBLISHED", target="Senior Full-Stack AI Engineer", details="Systems Limited listing live."),
            AuditLog(actor_id=hira.id, actor_role="recruiter", action="VERIFICATION_PENDING", target="hira@recruiter.pk", details="Arbisoft recruiter awaiting admin verification review."),
        ]
    )

    db.commit()
