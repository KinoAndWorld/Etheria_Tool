"""One published prediction and one editable capture per competition date."""

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from shutil import copy2
from uuid import uuid4

from .model import ROOT, RUNS, Session, write_json, write_text


DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
CHINA = timezone(timedelta(hours=8))


def day_of(text):
    match = DAY.match(text)
    if match:
        try:
            return date.fromisoformat(match[0]).isoformat()
        except ValueError:
            pass
    return ""


def day_folder(day):
    if day_of(day) != day or not day:
        raise ValueError("预测日期无效")
    return RUNS / day


def draft_folder(day):
    folder = day_folder(day) / "draft"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def legacy_roster(day):
    name = f"roster-{day}.md"
    original = ROOT / name
    return original if original.is_file() else RUNS / "legacy" / name


def prediction_session(path, payload):
    if snapshot := payload.get("daily_capture"):
        return Session.from_record(snapshot)
    capture = path.with_name("capture.json")
    if capture.is_file():
        return Session.read(capture)
    day = payload.get("summary", {}).get("date", "") or day_of(path.stem.removeprefix("simulation-"))
    if day and day_of(day) == day:
        roster = legacy_roster(day)
        if roster.is_file():
            return Session.from_roster(roster)
    return None


def copy_draft(session, source):
    folder = draft_folder(session.date)
    if source and source != folder:
        pairs = evidence_pairs(source)
        for index, team in enumerate(session.teams):
            copy_team_evidence(team, index, source, folder, pairs)
        board = image_file(source, session.bracket_image)
        if board is not None:
            copy2(board, folder / "bracket.png")
        session.bracket_image = "bracket.png" if board is not None else ""
    session.save(folder)
    return folder


def image_file(folder, name):
    if not name or Path(name).name != name or not name.lower().endswith(".png"):
        return None
    path = folder / name
    return path if path.is_file() else None


def evidence_pairs(folder):
    try:
        pairs = read_json(folder / "simulation.json").get("daily_evidence_pairs", {})
        return pairs if isinstance(pairs, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def second_frame(first, index, pairs):
    expected = f"team-{index + 1:02d}-1.png"
    name = expected.replace("-1.png", "-2.png") if first.name == expected else pairs.get(first.name)
    return image_file(first.parent, name)


def copy_team_evidence(team, index, source, target, pairs):
    first = image_file(source, team.image)
    if not first:
        team.image = ""
        return
    if source == target:
        return
    second = second_frame(first, index, pairs)
    if second:
        base = f"team-{index + 1:02d}"
        copy2(first, target / f"{base}-1.png")
        copy2(second, target / f"{base}-2.png")
        team.image = f"{base}-1.png"
    else:
        name = stored_image(first, target)
        team.image = name


def stored_image(source, folder):
    data = source.read_bytes()
    digest = sha256(data).hexdigest()[:24]
    destination = folder / f"capture-{digest}.png"
    if not destination.exists():
        temp = folder / f".capture-{uuid4().hex}.tmp"
        temp.write_bytes(data)
        temp.replace(destination)
    return destination.name


def reusable_capture(day, names, draft):
    candidates = [draft / "capture.json", day_folder(day) / "simulation.json"]
    candidates += sorted(RUNS.glob(f"{day}-*/capture.json"), reverse=True)
    for path in candidates:
        try:
            capture = (Session.read(path) if path.name == "capture.json"
                       else prediction_session(path, read_json(path)))
            if capture and capture.date == day and capture.observed_bracket and capture.names == tuple(names):
                return path.parent, capture
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


def publish(day, session, draft, calculation=None, *, stopped=None):
    folder = day_folder(day)
    folder.mkdir(parents=True, exist_ok=True)
    calculation = calculation or draft
    payload = read_json(calculation / "simulation.json")
    if session.date != day or payload["summary"]["date"] != day:
        raise ValueError("阵容日期与预测日期不一致")
    snapshot = {"schema": 1, **asdict(session)}
    bracket = image_file(draft, session.bracket_image)
    snapshot["bracket_image"] = stored_image(bracket, folder) if bracket else ""
    pairs = {}
    for index, team in enumerate(snapshot["teams"]):
        source = image_file(draft, team["image"])
        if source:
            team["image"] = stored_image(source, folder)
            if second := second_frame(source, index, {}):
                pairs[team["image"]] = stored_image(second, folder)
        else:
            team["image"] = ""
    report = (calculation / "report.md").read_text(encoding="utf-8")
    roster = (calculation / "roster.md").read_text(encoding="utf-8")
    if stopped and stopped():
        raise InterruptedError("已停止，保留上次预测。")
    payload["daily_capture"] = snapshot
    payload["daily_evidence_pairs"] = pairs
    payload["daily_saved_at"] = datetime.now(CHINA).isoformat(timespec="seconds")
    payload["daily_exports"] = {"report.md": report, "roster.md": roster}
    # A single atomic replacement publishes both the result and its input snapshot.
    write_json(folder / "simulation.json", payload)
    restore_exports(folder, payload)
    return folder / "simulation.json"


def restore_exports(folder, payload):
    exports = payload.get("daily_exports", {})
    for name in ("report.md", "roster.md"):
        if text := exports.get(name):
            file = folder / name
            if not file.is_file() or file.read_text(encoding="utf-8") != text:
                write_text(file, text)


@dataclass
class DayRecord:
    date: str
    result: Path | None = None
    draft: Path | None = None
    stage: str = ""
    leader: str = ""
    actual: bool = False
    updated: float = 0.0
    result_time: float = 0.0
    draft_time: float = 0.0

    @property
    def pending(self):
        return self.draft is not None and (self.result is None or self.draft_time > self.result_time)

    @property
    def status(self):
        if self.result and self.pending:
            return "有待分析阵容"
        if self.result:
            return "已结算" if self.actual else "已预测"
        return "待继续"

    @property
    def time(self):
        if not self.updated:
            return "—"
        modified = datetime.fromtimestamp(self.updated, CHINA)
        return modified.strftime("%H:%M" if modified.date().isoformat() == self.date else "%m-%d %H:%M")


def list_days():
    records = {}
    scores = {}
    draft_scores = {}

    def result(path, day, priority):
        if not path.is_file():
            return
        try:
            data = read_json(path)
            if data.get("video_evidence", {}).get("new_daily_roster_verified") is False:
                return
            summary = data.get("summary")
            if summary is not None:
                if summary.get("date") != day:
                    return
                stage = summary.get("stage") or "预测记录"
                champion = summary.get("champion")
                leaders = summary.get("ranked", [])
                leader = champion or (leaders[0][0] if leaders else "")
                actual = bool(champion)
            else:
                leaders = data["results"][0]["champions"]
                leader = max(leaders, key=leaders.get)
                stage, actual = "赛前预测", False
            modified = path.stat().st_mtime
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
            return
        rank = priority, modified, str(path)
        if rank <= scores.get(day, (-1, 0, "")):
            return
        scores[day] = rank
        record = records.setdefault(day, DayRecord(day))
        record.result, record.stage, record.leader, record.actual = path, stage, leader, actual
        record.result_time = modified
        record.updated = max(record.updated, modified)

    def draft(path, day, priority):
        try:
            capture = Session.read(path)
            if capture.date != day or not any(capture.names):
                return
            modified = path.stat().st_mtime
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return
        rank = priority, modified, str(path)
        if rank <= draft_scores.get(day, (-1, 0, "")):
            return
        draft_scores[day] = rank
        record = records.setdefault(day, DayRecord(day))
        record.draft = path
        record.draft_time = modified
        record.updated = max(record.updated, modified)
        if record.result is None:
            record.stage = capture.stage or "阵容采集"

    for archive in (*ROOT.glob("simulation-20*.json"), *(RUNS / "legacy").glob("simulation-20*.json")):
        suffix = archive.stem.removeprefix("simulation-")
        day = day_of(suffix)
        if day and suffix in (day, f"{day}-corrected"):
            result(archive, day, int(suffix.endswith("-corrected")))
    for folder in RUNS.iterdir() if RUNS.is_dir() else ():
        day = day_of(folder.name)
        if not day or not folder.is_dir():
            continue
        if folder.name == day:
            result(folder / "simulation.json", day, 3)
            draft(folder / "draft" / "capture.json", day, 3)
        elif re.fullmatch(rf"{re.escape(day)}-\d{{6}}-[0-9a-f]{{6}}", folder.name):
            result(folder / "simulation.json", day, 2)
            draft(folder / "capture.json", day, 2)
    return sorted(records.values(), key=lambda record: record.date, reverse=True)
