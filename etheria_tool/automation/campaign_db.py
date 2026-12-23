"""Isolated campaign history and plans for each difficulty."""

from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3


ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "automation-runs" / "campaign.sqlite3"


def stage_id(value):
    match = re.fullmatch(r"#?(\d{1,3})-(\d{1,3})-(\d{1,3})", value.strip())
    if not match or min(map(int, match.groups())) < 1:
        raise ValueError("请输入章、关、场次，例如 14-5-05")
    a, b, c = map(int, match.groups())
    return f"{a}-{b}-{c:02}"


def team_key(team):
    if isinstance(team, str):
        team = re.split(r"[、,，/\s]+", team.strip())
    aliases = {
        "艾莉儿": "艾莉尔",
        "索尔=巴德凯": "索尔",
        "索尔＝巴德凯": "索尔",
        "索尔·巴德凯": "索尔",
    }
    names = [aliases.get(s.strip(), s.strip()) for s in team]
    if (
        len(names) != 4
        or len(set(names)) != 4
        or not all(re.fullmatch(r"[\w·]{1,16}", s) for s in names)
    ):
        raise ValueError("请填入四个不同的完整角色名")
    return json.dumps(names, ensure_ascii=False)


class CampaignDB:
    def hard_database(self):
        return CampaignDB(self.path.with_name(self.path.stem + "-hard" + self.path.suffix))

    def __init__(self, path=DB):
        self.path = Path(path)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS attempts(
                    run TEXT NOT NULL, action INTEGER NOT NULL, stage TEXT,
                    team TEXT, result TEXT NOT NULL CHECK(result IN ('win','loss')),
                    observed TEXT NOT NULL, evidence TEXT, PRIMARY KEY(run,action));
                CREATE INDEX IF NOT EXISTS stage_results ON attempts(stage,team,result);
                CREATE TABLE IF NOT EXISTS plans(
                    stage TEXT NOT NULL, team TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
                    id INTEGER PRIMARY KEY, UNIQUE(stage,team));
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=4)
        db.row_factory = sqlite3.Row
        return db

    def query(self, sql, args=()):
        with closing(self.connect()) as db, db:
            return db.execute(sql, args).fetchall()

    def record(self, run, action, stage, team, won, evidence, observed=None):
        self.query(
            """INSERT OR IGNORE INTO attempts VALUES(?,?,?,?,?,?,?)""",
            (
                run,
                action,
                stage_id(stage) if stage else None,
                team_key(team) if team else None,
                "win" if won else "loss",
                observed or datetime.now().isoformat(timespec="seconds"),
                str(evidence),
            ),
        )

    def add(self, stage, team):
        self._plan(stage, team, True)

    def suppress(self, stage, team):
        self._plan(stage, team, False)

    def _plan(self, stage, team, enabled):
        stage, raw = stage_id(stage), team_key(team)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for row in db.execute(
                "SELECT id,team FROM plans WHERE stage=?", (stage,)
            ).fetchall():
                if set(json.loads(row["team"])) == set(json.loads(raw)):
                    db.execute("DELETE FROM plans WHERE id=?", (row["id"],))
            db.execute(
                "INSERT INTO plans(stage,team,enabled) VALUES(?,?,?)",
                (stage, raw, enabled),
            )

    def chapter_choice(self, stage, excluded=()):
        stage = stage_id(stage)
        skip = {frozenset(t) for t in excluded if t}
        for row in self.query("SELECT team FROM plans WHERE stage=? AND enabled=0", (stage,)):
            skip.add(frozenset(json.loads(row["team"])))
        rows = self.query(
            """SELECT team, stage FROM attempts
               WHERE stage LIKE ? AND stage<>? AND result='win' AND team IS NOT NULL
               ORDER BY observed DESC, rowid DESC""",
            (stage.split("-")[0] + "-%", stage),
        )
        for row in rows:
            names = tuple(json.loads(row["team"]))
            if frozenset(names) not in skip:
                return names, f"同章补试 · {row['stage']}"
        return None

    def choices(self, stage, excluded=(), *, history=True):
        stage = stage_id(stage)
        skip = {frozenset(t) for t in excluded if t}
        rows = self.query(
            "SELECT team,enabled FROM plans WHERE stage=? ORDER BY id DESC", (stage,)
        )
        skip.update(frozenset(json.loads(r["team"])) for r in rows if not r["enabled"])
        candidates = [(r["team"], "指定") for r in rows if r["enabled"]]
        if history:
            for row in self.query(
                """SELECT team, SUM(result='win') AS wins, COUNT(*) AS n
                     FROM attempts WHERE stage=? AND team IS NOT NULL
                     GROUP BY team HAVING wins>0 ORDER BY (wins+1.0)/(COUNT(*)+2) DESC, wins DESC""",
                (stage,),
            ):
                candidates.append((row["team"], f"同关通关 {row['wins']}/{row['n']}"))
        for raw, source in candidates:
            team = tuple(json.loads(raw))
            if frozenset(team) not in skip:
                skip.add(frozenset(team))
                yield team, source
