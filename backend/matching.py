import json
from typing import Any

from sqlalchemy.orm import Session

from .database import Job, PlatformConfig, User

DEFAULT_WEIGHTS = {
    "skills": 45,
    "salary": 20,
    "work_mode": 20,
    "experience": 15,
}


def parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [str(item).strip() for item in data if str(item).strip()]
    except Exception:
        pass
    return []


def get_fit_weights(db: Session) -> dict[str, int]:
    row = db.query(PlatformConfig).filter(PlatformConfig.key == "fit_weights").first()
    if row:
        try:
            parsed = json.loads(row.value)
            if isinstance(parsed, dict) and all(k in parsed for k in DEFAULT_WEIGHTS):
                return {k: int(parsed[k]) for k in DEFAULT_WEIGHTS}
        except Exception:
            pass
    return dict(DEFAULT_WEIGHTS)


def compute_fit(
    candidate: User,
    job: Job,
    weights: dict[str, int] | None = None,
) -> dict[str, Any]:
    w = weights or DEFAULT_WEIGHTS
    total_weight = max(1, sum(w.values()))

    cand_skills_raw = parse_json_list(candidate.skills_json)
    cand_skills_map = {s.lower(): s for s in cand_skills_raw}

    req_skills = parse_json_list(job.required_skills_json)
    nice_skills = parse_json_list(job.nice_skills_json)

    matched_req = [s for s in req_skills if s.lower() in cand_skills_map]
    missing_req = [s for s in req_skills if s.lower() not in cand_skills_map]
    matched_nice = [s for s in nice_skills if s.lower() in cand_skills_map]

    if req_skills:
        req_ratio = len(matched_req) / len(req_skills)
        nice_bonus = (len(matched_nice) / max(1, len(nice_skills))) * 0.12 if nice_skills else 0.0
        skill_ratio = min(1.0, req_ratio * 0.92 + nice_bonus + (0.08 if req_ratio == 1.0 else 0.0))
    else:
        skill_ratio = 0.85

    # Salary overlap ratio
    c_min = candidate.salary_min or 300000
    c_max = candidate.salary_max or max(c_min, 600000)
    j_min = job.salary_min or 350000
    j_max = job.salary_max or max(j_min, 650000)

    overlap = min(c_max, j_max) - max(c_min, j_min)
    if overlap >= 0:
        salary_ratio = 1.0
        salary_fit = "Aligned"
    elif j_max >= c_min:
        salary_ratio = 0.85
        salary_fit = "Competitive"
    else:
        gap = max(1, c_min - j_max)
        salary_ratio = max(0.25, 1.0 - (gap / max(1, c_min)))
        salary_fit = "Below Target"

    # Work mode & location match
    c_mode = (candidate.work_mode or "Remote").lower()
    j_mode = (job.work_mode or "Remote").lower()
    if c_mode == j_mode:
        mode_ratio = 1.0
        mode_fit = "Exact Match"
    elif "remote" in (c_mode, j_mode) and "hybrid" in (c_mode, j_mode):
        mode_ratio = 0.72
        mode_fit = "Flexible Bridge"
    elif j_mode == "remote":
        mode_ratio = 0.9
        mode_fit = "Remote Friendly"
    else:
        mode_ratio = 0.45
        mode_fit = "Mode Mismatch"

    # Experience match
    c_exp = float(candidate.experience_years or 0)
    j_exp = float(job.experience_min or 0)
    if c_exp >= j_exp:
        exp_ratio = 1.0
        experience_fit = "Meets/Exceeds"
    elif j_exp - c_exp <= 1.5:
        exp_ratio = 0.78
        experience_fit = "Close Stretch"
    else:
        exp_ratio = max(0.35, 1.0 - ((j_exp - c_exp) * 0.18))
        experience_fit = "Growth Stretch"

    weighted_score = (
        skill_ratio * w["skills"]
        + salary_ratio * w["salary"]
        + mode_ratio * w["work_mode"]
        + exp_ratio * w["experience"]
    ) / total_weight

    score = max(12, min(99, round(weighted_score * 100)))

    if score >= 85:
        verdict = "Elite Match"
    elif score >= 72:
        verdict = "Strong Fit"
    elif score >= 58:
        verdict = "Solid Contender"
    else:
        verdict = "Growth Stretch"

    insight_parts = []
    if matched_req:
        insight_parts.append(f"Strong core overlap in {', '.join(matched_req[:3])}")
    if missing_req:
        insight_parts.append(f"Bridge gap by highlighting {missing_req[0]}")
    else:
        insight_parts.append("100% of required technical stack covered")

    return {
        "score": score,
        "verdict": verdict,
        "matched_skills": matched_req + matched_nice,
        "missing_skills": missing_req,
        "salary_fit": salary_fit,
        "mode_fit": mode_fit,
        "experience_fit": experience_fit,
        "breakdown": {
            "skills": round(skill_ratio * 100),
            "salary": round(salary_ratio * 100),
            "work_mode": round(mode_ratio * 100),
            "experience": round(exp_ratio * 100),
        },
        "insight": " • ".join(insight_parts),
    }


def compute_candidate_recruiter_fit(
    candidate: User,
    recruiter_jobs: list[Job],
    weights: dict[str, int] | None = None,
) -> dict[str, Any]:
    if not recruiter_jobs:
        return {
            "best_score": 68,
            "best_job_id": None,
            "best_job_title": "General Talent Network",
            "verdict": "Network Match",
            "matched_skills": parse_json_list(candidate.skills_json)[:3],
            "missing_skills": [],
        }

    best = None
    best_job = None
    for job in recruiter_jobs:
        res = compute_fit(candidate, job, weights)
        if best is None or res["score"] > best["score"]:
            best = res
            best_job = job

    return {
        "best_score": best["score"],
        "best_job_id": best_job.id if best_job else None,
        "best_job_title": best_job.title if best_job else "",
        "verdict": best["verdict"],
        "matched_skills": best["matched_skills"],
        "missing_skills": best["missing_skills"],
    }
