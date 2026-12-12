# PulseHire Pakistan — E2EE Neon Momentum Job Hunt & Recruiter Match Platform

PulseHire transforms the job hunt into a momentum-building, XP-powered pipeline with Pakistani tech market roles, full application track timelines, interview scheduling, algorithmic Best-Fit matching, separate role-locked login portals, an Admin Operations Console, and true client-side End-to-End Encryption (`ECDH P-256 + SHA-256 + AES-256-GCM`).

## Run Locally

```powershell
cd "C:\Users\Tesla Laptops\.gemini\antigravity\scratch\pulsehire"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000` in your browser.

## Separate Login Portals & Demo Accounts

- **Landing Page**: `http://127.0.0.1:8000/`
- **Candidate Portal**: `http://127.0.0.1:8000/login/candidate` (`hamza@candidate.pk` / `Candidate@2026`)
- **Recruiter Portal**: `http://127.0.0.1:8000/login/recruiter` (`zainab@recruiter.pk` / `Recruiter@2026`)
- **Admin Console**: `http://127.0.0.1:8000/login/admin` (`admin@pulsehire.pk` / `Admin@2026`)
