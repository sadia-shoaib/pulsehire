import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if not os.environ.get("PULSEHIRE_DATABASE_URL"):
    sys.exit("Set PULSEHIRE_DATABASE_URL to the Postgres connection string first.")

from backend.database import Base, SessionLocal, User, engine  # noqa: E402
from backend.seed import seed_database  # noqa: E402

Base.metadata.create_all(bind=engine)
db = SessionLocal()
try:
    seed_database(db)
    print(f"users={db.query(User).count()}")
finally:
    db.close()
