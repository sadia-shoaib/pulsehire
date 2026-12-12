from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .database import Base, SessionLocal, engine
from .routes import admin, applications, auth, jobs, messages, schedules
from .seed import seed_database

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="PulseHire — E2EE Momentum Job Market",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(jobs.router)
app.include_router(applications.router)
app.include_router(messages.router)
app.include_router(schedules.router)
app.include_router(admin.router)

app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "pulsehire", "e2ee": "ECDH-P256-SHA256-AES-GCM"}


@app.get("/")
def serve_landing():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/login/candidate")
def serve_candidate_login():
    return FileResponse(str(FRONTEND_DIR / "login" / "candidate.html"))


@app.get("/login/recruiter")
def serve_recruiter_login():
    return FileResponse(str(FRONTEND_DIR / "login" / "recruiter.html"))


@app.get("/login/admin")
def serve_admin_login():
    return FileResponse(str(FRONTEND_DIR / "login" / "admin.html"))


@app.get("/candidate")
def serve_candidate_dashboard():
    return FileResponse(str(FRONTEND_DIR / "candidate.html"))


@app.get("/recruiter")
def serve_recruiter_dashboard():
    return FileResponse(str(FRONTEND_DIR / "recruiter.html"))


@app.get("/admin")
def serve_admin_dashboard():
    return FileResponse(str(FRONTEND_DIR / "admin.html"))
