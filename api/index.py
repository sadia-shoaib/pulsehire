import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("PULSEHIRE_DATABASE_URL", "sqlite:////tmp/pulsehire.db")
os.environ.setdefault(
    "PULSEHIRE_JWT_SECRET",
    "pulsehire-vercel-demo-secret-change-in-project-env",
)

from backend.database import Base, SessionLocal, engine  # noqa: E402
from backend.main import app  # noqa: E402
from backend.seed import seed_database  # noqa: E402

Base.metadata.create_all(bind=engine)
_db = SessionLocal()
try:
    seed_database(_db)
finally:
    _db.close()

__all__ = ["app"]
