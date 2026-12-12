import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.main import app  # noqa: E402


def test_frontend_routes_and_health():
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        for route in [
            "/",
            "/login/candidate",
            "/login/recruiter",
            "/login/admin",
            "/candidate",
            "/recruiter",
            "/admin",
        ]:
            resp = client.get(route)
            assert resp.status_code == 200, f"Route {route} failed"
            assert "Pulse" in resp.text


def test_separate_login_portals_and_role_isolation():
    with TestClient(app) as client:
        r1 = client.post(
            "/api/auth/recruiter/login",
            json={"email": "hamza@candidate.pk", "password": "Candidate@2026"},
        )
        assert r1.status_code == 403

        r2 = client.post(
            "/api/auth/admin/login",
            json={"email": "hamza@candidate.pk", "password": "Candidate@2026"},
        )
        assert r2.status_code == 403

        cand_login = client.post(
            "/api/auth/candidate/login",
            json={"email": "hamza@candidate.pk", "password": "Candidate@2026"},
        )
        assert cand_login.status_code == 200
        cand_data = cand_login.json()
        assert cand_data["user"]["role"] == "candidate"
        assert cand_data["user"]["name"] == "Hamza Tariq"
        assert cand_data["user"]["encrypted_private_key"]
        cand_token = cand_data["access_token"]

        adm_denied = client.get(
            "/api/admin/overview",
            headers={"Authorization": f"Bearer {cand_token}"},
        )
        assert adm_denied.status_code == 403


def test_matching_kanban_full_track_scheduling_and_admin_workflow():
    with TestClient(app) as client:
        # 1. Public Pakistani market pulse
        pulse = client.get("/api/jobs/public/market-pulse")
        assert pulse.status_code == 200
        assert pulse.json()["active_jobs"] >= 5
        companies = {j["company"] for j in pulse.json()["featured_jobs"]}
        assert any(c in companies for c in ("Systems Limited", "10Pearls", "Arbisoft", "Contour Software"))

        # 2. Candidate login & best-fit jobs
        cand_token = client.post(
            "/api/auth/candidate/login",
            json={"email": "hamza@candidate.pk", "password": "Candidate@2026"},
        ).json()["access_token"]
        cand_headers = {"Authorization": f"Bearer {cand_token}"}

        jobs_res = client.get("/api/jobs", headers=cand_headers)
        assert jobs_res.status_code == 200
        jobs = jobs_res.json()["jobs"]
        assert len(jobs) >= 5
        assert jobs[0]["fit"]["score"] >= jobs[-1]["fit"]["score"]

        # 3. Create application, schedule interview, check full track, and complete schedule
        apps_before = client.get("/api/applications", headers=cand_headers).json()
        xp_before = apps_before["momentum"]["xp"]

        create_app = client.post(
            "/api/applications",
            headers=cand_headers,
            json={
                "company": "Systems Limited",
                "role_title": "Principal Cloud Architect",
                "stage": "applied",
                "salary_target": 600000,
                "encrypted_notes": '{"iv":"dGVzdGl2","ciphertext":"dGVzdGN0"}',
            },
        )
        assert create_app.status_code == 200
        app_id = create_app.json()["application"]["id"]
        assert create_app.json()["total_xp"] > xp_before

        adv = client.put(
            f"/api/applications/{app_id}",
            headers=cand_headers,
            json={"stage": "interview"},
        )
        assert adv.status_code == 200
        assert adv.json()["xp_awarded"] == 95

        sched = client.post(
            "/api/schedules",
            headers=cand_headers,
            json={
                "application_id": app_id,
                "title": "Lahore Panel Architecture Interview",
                "schedule_type": "Technical Interview",
                "scheduled_at": "2026-12-15T10:00:00Z",
                "duration_mins": 60,
                "meeting_mode": "Onsite Lahore",
                "notes": "Bring system diagram.",
            },
        )
        assert sched.status_code == 200
        sched_id = sched.json()["schedule"]["id"]
        assert sched.json()["xp_awarded"] == 20

        done_sched = client.put(
            f"/api/schedules/{sched_id}",
            headers=cand_headers,
            json={"status": "completed"},
        )
        assert done_sched.status_code == 200
        assert done_sched.json()["xp_awarded"] == 30

        track = client.get(f"/api/applications/{app_id}/track", headers=cand_headers)
        assert track.status_code == 200
        track_data = track.json()
        assert len(track_data["timeline"]) >= 4
        assert len(track_data["schedules"]) == 1

        # Cleanup test application (cascades events & schedules)
        assert client.delete(f"/api/applications/{app_id}", headers=cand_headers).status_code == 200

        # 4. E2EE Recruiter Connect directory & ciphertext messaging
        dir_res = client.get("/api/messages/directory", headers=cand_headers)
        assert dir_res.status_code == 200
        recruiters = dir_res.json()["contacts"]
        assert len(recruiters) >= 2
        zainab_id = recruiters[0]["id"]

        send_msg = client.post(
            "/api/messages/send",
            headers=cand_headers,
            json={
                "recipient_id": zainab_id,
                "ciphertext_b64": "ZW5jcnlwdGVkX2Jsb2I=",
                "iv_b64": "cmFuZG9tX2l2",
                "sender_public_key_jwk": '{"kty":"EC"}',
            },
        )
        assert send_msg.status_code == 200

        # 5. Recruiter login & candidate fit radar
        rec_token = client.post(
            "/api/auth/recruiter/login",
            json={"email": "zainab@recruiter.pk", "password": "Recruiter@2026"},
        ).json()["access_token"]
        rec_headers = {"Authorization": f"Bearer {rec_token}"}
        rec_jobs = client.get("/api/jobs", headers=rec_headers).json()["jobs"]
        assert len(rec_jobs) >= 1
        radar = client.get(f"/api/jobs/{rec_jobs[0]['id']}/candidates", headers=rec_headers)
        assert radar.status_code == 200
        assert len(radar.json()["candidates"]) >= 3

        # 6. Admin login, overview, and fit-weight tuning
        adm_token = client.post(
            "/api/auth/admin/login",
            json={"email": "admin@pulsehire.pk", "password": "Admin@2026"},
        ).json()["access_token"]
        adm_headers = {"Authorization": f"Bearer {adm_token}"}

        ov = client.get("/api/admin/overview", headers=adm_headers)
        assert ov.status_code == 200
        ov_data = ov.json()
        assert ov_data["kpis"]["total_users"] >= 7
        assert len(ov_data["e2ee_ciphertext_audit"]) >= 1

        tune = client.put(
            "/api/admin/fit-weights",
            headers=adm_headers,
            json={"skills": 50, "salary": 20, "work_mode": 15, "experience": 15},
        )
        assert tune.status_code == 200
        assert tune.json()["fit_weights"]["skills"] == 50
