import threading

from a2wsgi import ASGIMiddleware
from firebase_functions import https_fn
from firebase_functions.options import set_global_options

from backend.database import Base, SessionLocal, engine
from backend.main import app
from backend.seed import seed_database

set_global_options(max_instances=10)

_wsgi = ASGIMiddleware(app)
_init_lock = threading.Lock()
_initialized = False
_SKIP_HEADERS = {"content-length", "transfer-encoding", "connection", "date", "server"}


def _ensure_db() -> None:
    global _initialized
    if _initialized:
        return
    with _init_lock:
        if _initialized:
            return
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            seed_database(db)
        finally:
            db.close()
        _initialized = True


@https_fn.on_request()
def api(req: https_fn.Request) -> https_fn.Response:
    _ensure_db()
    captured: dict = {}

    def start_response(status, headers, exc_info=None):
        captured["status"] = int(status.split(" ", 1)[0])
        captured["headers"] = headers
        return lambda chunk: None

    body = b"".join(_wsgi(req.environ, start_response))
    headers = [
        (key, value)
        for key, value in captured.get("headers", [])
        if key.lower() not in _SKIP_HEADERS
    ]
    return https_fn.Response(body, status=captured.get("status", 500), headers=headers)
