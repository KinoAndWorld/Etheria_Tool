"""Capture records shared by the GUI, OCR and simulator."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from uuid import uuid4

from battle_data import HEROES
from battle_sim import Loadout, MATRIX, ROSTER_HEADERS, SHELLS, load_roster


ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "predictions"
STAT_KEYS = ("hp", "atk", "defense", "spd", "crit", "crit_damage", "acc", "res")
FIELDS = dict(zip(STAT_KEYS, ROSTER_HEADERS)) | {
    "name": "角色", "matrix_a": "矩阵 1", "points_a": "点数 1",
    "matrix_b": "矩阵 2", "points_b": "点数 2", "shell": "智壳", "level": "智壳等级",
}
ROW_KEYS = ("name", *STAT_KEYS, "matrix_a", "points_a", "matrix_b", "points_b", "shell", "level")
SLOTS = ("左上蓝方", "左上红方", "左下蓝方", "左下红方", "右上蓝方", "右上红方", "右下蓝方", "右下红方")


def today():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def write_text(path, text):
    path = Path(path)
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def write_json(path, payload):
    write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def int_field(raw, field_name, low, high):
    value = str(raw).strip()
    if not re.fullmatch(r"[0-9]+", value) or not low <= int(value) <= high:
        raise ValueError(f"{FIELDS[field_name]}数值无效：{value or '空'}")
    return int(value)


@dataclass
class Team:
    name: str = ""
    rows: list = field(default_factory=lambda: [{} for _ in range(4)])
    image: str = ""
    review: list = field(default_factory=list)

    def loadouts(self):
        if len(self.rows) != 4:
            raise ValueError("阵容应有四名角色")
        loadouts = []
        for index, row in enumerate(self.rows, 1):
            try:
                loadouts.append(to_loadout(row))
            except ValueError as error:
                raise ValueError(f"角色 {index} · {error}") from error
        if len({item.name for item in loadouts}) != 4:
            raise ValueError("同一队伍识别出重复角色")
        return loadouts


def to_loadout(row):
    name, shell = (str(row.get(k, "")).strip() for k in ("name", "shell"))
    if name not in HEROES:
        raise ValueError(f"技能库缺少角色：{name or '空'}")
    if shell not in SHELLS:
        raise ValueError(f"智壳库缺少：{shell or '空'}")
    stats = [int_field(row.get(k, ""), k, 1 if i < 4 else 0,
                       (1000000, 30000, 30000, 1000, 1000, 2000, 1000, 1000)[i])
             for i, k in enumerate(STAT_KEYS)]
    matrix = {}
    for suffix in ("a", "b"):
        key = str(row.get(f"matrix_{suffix}", "")).strip()
        if key not in MATRIX:
            raise ValueError(f"矩阵库缺少：{key or '空'}")
        matrix[key] = int_field(row.get(f"points_{suffix}", ""), f"points_{suffix}", 1, 24)
    if len(matrix) != 2:
        raise ValueError("两组矩阵应各有一个名称")
    level = int_field(row.get("level", ""), "level", 1, 40)
    return Loadout(name, *stats[:4], *(x / 100 for x in stats[4:]), matrix, shell, level)


def display_row(gear):
    rows = [gear.hp, gear.atk, gear.defense, gear.spd, *[round(getattr(gear, k) * 100) for k in STAT_KEYS[4:]]]
    (first, a), (second, b) = tuple(gear.matrix.items())
    return dict(zip(STAT_KEYS, map(str, rows))) | {
        "name": gear.name, "matrix_a": first, "points_a": str(a), "matrix_b": second,
        "points_b": str(b), "shell": gear.shell, "level": str(gear.shell_level),
    }


@dataclass
class Session:
    date: str
    teams: list = field(default_factory=lambda: [Team() for _ in range(8)])
    advances: list = field(default_factory=lambda: [""] * 7)
    stage: str = ""
    bracket_review: list = field(default_factory=list)
    observed_bracket: bool = False
    bracket_image: str = ""

    @property
    def names(self):
        return tuple(team.name for team in self.teams)

    def save(self, folder):
        write_json(Path(folder) / "capture.json", {"schema": 1, **asdict(self)})

    @classmethod
    def read(cls, path):
        path = Path(path)
        record = json.loads(path.read_text(encoding="utf-8-sig"))
        session = cls.from_record(record)
        if "bracket_image" not in record and session.observed_bracket and path.with_name("bracket.png").is_file():
            session.bracket_image = "bracket.png"
        return session

    @classmethod
    def from_record(cls, record):
        data = dict(record)
        if data.pop("schema", None) != 1 or len(data.get("teams", [])) != 8 or len(data.get("advances", [])) != 7:
            raise ValueError("不是有效的冠军预言家采集记录")
        data["teams"] = [Team(**entry) for entry in data["teams"]]
        return cls(**data)

    @classmethod
    def from_roster(cls, path):
        path = Path(path)
        match = re.search(r"\d{4}-\d{2}-\d{2}", path.stem)
        day = match[0] if match else ""
        if not day:
            with path.open(encoding="utf-8-sig") as source:
                match = re.match(r"^#\s+(\d{4}-\d{2}-\d{2})\b", source.readline())
                day = match[1] if match else ""
        return cls(day or today(),
                   [Team(name, [display_row(gear) for gear in rows])
                    for name, rows in load_roster(path).items()])

    def winner_map(self):
        pairs = [self.names[i:i + 2] for i in range(0, 8, 2)]
        pairs += [tuple(self.advances[i:i + 2]) for i in (0, 2, 4)]
        output = {}
        for pair, winner in zip(pairs, self.advances):
            if winner:
                if not all(pair) or winner not in pair:
                    raise ValueError("晋级队伍与前一轮对阵不一致")
                output[pair] = winner
        return output

    def problems(self):
        issues = list(self.bracket_review)
        if len(self.names) != 8 or not all(self.names) or len(set(self.names)) != 8:
            issues.append("对阵图应有八支不同的队伍")
        for index, team in enumerate(self.teams):
            prefix = team.name or SLOTS[index]
            if team.review:
                issues.extend(f"{prefix} · {field}" for field in team.review)
            try:
                team.loadouts()
            except ValueError as error:
                issues.append(f"{prefix} · {error}")
        try:
            self.winner_map()
        except ValueError as error:
            issues.append(str(error))
        return issues

    def export(self, folder):
        path = Path(folder) / "roster.md"
        lines = [f"# {self.date} 冠军预言家阵容", "",
                 "队伍依照左上、左下、右上、右下的八强顺序。活动按 0 命、555、觉醒智壳计算。", ""]
        columns = ("角色", *ROSTER_HEADERS, "源器矩阵", "智壳（等级）")
        for index, team in enumerate(self.teams):
            if any(token in team.name for token in ("|", "\n", "\r", "（")):
                raise ValueError("队名包含阵容文件无法使用的字符")
            lines += [f"### {team.name}（{'蓝' if index % 2 == 0 else '红'}方）", "",
                      "| " + " | ".join(columns) + " |", "| " + " | ".join(["---"] * len(columns)) + " |"]
            for gear in team.loadouts():
                row = display_row(gear)
                values = [gear.name] + [row[key] + ("%" if i >= 4 else "") for i, key in enumerate(STAT_KEYS)]
                values += ["／".join(f"{name} +{points}" for name, points in gear.matrix.items()),
                           f"{gear.shell}（{gear.shell_level}）"]
                lines.append("| " + " | ".join(values) + " |")
            lines.append("")
        write_text(path, "\n".join(lines))
        return path
