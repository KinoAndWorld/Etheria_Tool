"""Local support bundles. Only named logs and explicitly selected images leave a run."""
import json
import os
from pathlib import Path
import platform
import re
import sys
import tempfile
import traceback
from datetime import datetime
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

from . import __version__

RUN = re.compile(r"(?:nav-)?[0-9]{8}-[0-9]{6}-[0-9]{6}")
SHOT = re.compile(r"(?:step-\d+|retry-\d+-\d+|loss-\d+)\.(?:jpg|png)")
MAX_LOG = 1024 * 1024


def redact(text):
    text = re.sub(r"(?i)[a-z]:[\\/]+users[\\/]+[^\\/\r\n]+", "<用户目录>", text)
    return re.sub(r"(?i)(authorization|password|token|api[_-]?key)(\s*[:=]\s*)(?:Bearer\s+)?[^\s,;]+",
                  r"\1\2***", text)


def recent(folder):
    if not folder.is_dir():
        return []
    return sorted((f for f in folder.iterdir() if RUN.fullmatch(f.name) and f.is_dir()
                   and f.resolve().parent == folder.resolve()), reverse=True)


def tail(file):
    with file.open("rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size-MAX_LOG))
        return redact(f.read().decode("utf8", errors="replace"))


def capture_errors(folder):
    original = sys.excepthook

    def report(exc, value, tb):
        try:
            folder.mkdir(exist_ok=True, parents=True)
            log = folder / "desktop.log"
            if log.exists() and log.stat().st_size > MAX_LOG:
                log.replace(folder / "desktop.previous.log")
            with log.open("a", encoding="utf8") as f:
                print(datetime.now().isoformat(), __version__, file=f)
                traceback.print_exception(exc, value, tb, file=f)
        finally:
            original(exc, value, tb)
    sys.excepthook = report


def export_bundle(output, folder, *, limit=3, images=False, notes="", live=None, options=None):
    if limit not in (1, 3, 5):
        raise ValueError("任务数量无效")
    output = Path(output)
    if output.suffix.lower() != ".zip":
        raise ValueError("请选择 ZIP 文件")
    runs = recent(folder)[:limit]
    info = dict(version=__version__, system=platform.system(), os_version=platform.version(),
                python=platform.python_version(), exported=datetime.now().isoformat(timespec="seconds"),
                options=options or {}, runs=[r.name for r in runs], screenshots=images)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with ZipFile(temp, "w", compression=ZIP_DEFLATED) as z:
            z.writestr("environment.json", json.dumps(info, ensure_ascii=False, indent=2))
            if notes.strip():
                z.writestr("问题描述.txt", redact(notes))
            for key in ("自动主线", "冠军预言家"):
                value = (live or {}).get(key, "")
                if value:
                    z.writestr(f"界面/{key}.txt", redact(value[-MAX_LOG:]))
            for directory in [folder, *runs]:
                names = ("desktop.log", "desktop.previous.log") if directory == folder else ("run.log", "worker.log")
                for name in names:
                    file = directory/name
                    if file.is_file() and file.resolve().parent == directory.resolve():
                        z.writestr(file.relative_to(folder).as_posix(), tail(file))
            if images:
                for run in runs:
                    shots = [p for p in run.iterdir() if (p.name in {"last.jpg","ending.png","preview.png","arrival.png"}
                             or SHOT.fullmatch(p.name)) and p.resolve().parent == run.resolve() and p.is_file()]
                    shots.sort(key=lambda f: (f.name == "last.jpg", f.stat().st_mtime_ns), reverse=True)
                    for file in shots[:3]:
                        if file.stat().st_size <= 5*1024*1024:
                            z.write(file, file.relative_to(folder).as_posix(), compress_type=ZIP_STORED)
        os.replace(temp, output)
    finally:
        temp.unlink(missing_ok=True)
