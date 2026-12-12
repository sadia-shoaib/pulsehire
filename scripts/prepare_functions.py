import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FUNCTIONS = ROOT / "functions"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")


def copy_dir(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=IGNORE)
    files = sum(1 for _ in dst.rglob("*") if _.is_file())
    print(f"copied {src.name}/ -> functions/{dst.name}/ ({files} files)")


copy_dir(ROOT / "backend", FUNCTIONS / "backend")
copy_dir(ROOT / "frontend", FUNCTIONS / "frontend")
