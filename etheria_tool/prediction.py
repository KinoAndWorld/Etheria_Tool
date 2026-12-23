"""Run the existing simulation and produce stage-aware tournament picks."""

from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from battle_sim import OBSERVED_AI, evaluate, load_roster
from .model import ROOT, write_json, write_text


RULE_VERSION = "国服 SS7.1 · 已查公告至 2026-12-11"
OFFICIAL = "https://www.taptap.cn/app/236627/topic?type=official"
KNOWN_CHANGES = {"876581234547888076", "876564436104512677", "877620070187008987",
                 "877941811480366295", "879768514452261497", "880468742742476926"}
TUNING_TITLE = re.compile(r"战斗平衡|版本更新|维护更新|闪断更新|平衡性调整|技能调整|紧急修复")
ARTICLE_BODY = re.compile(r'<(?:div|p)\b[^>]*class="[^"]*\btap-rich-content__body\b[^"]*"[^>]*>'
                          r'(.*?)</(?:div|p)>', re.DOTALL)
LABELS = ("八强", "左半决赛", "右半决赛", "决赛")


class Announcements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.text, self.current = [], [], ""

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            self.current = href if re.search(r"/moment/\d+", href) else ""
            self.text = []

    def handle_data(self, data):
        if self.current:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            self.links.append((self.current, " ".join(self.text).strip()))
            self.current = ""


def fetch_public(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-CN,zh;q=0.9"})
    with urlopen(request, timeout=4) as response:
        if urlparse(response.url).hostname != "www.taptap.cn":
            raise OSError("公告地址跳转至其他网站")
        return response.read(2000000).decode("utf-8", "replace")


def audit_versions(teams, stopped, fetch=fetch_public):
    current = {gear.name for roster in teams.values() for gear in roster}
    current.update(gear.shell for roster in teams.values() for gear in roster)
    current.update(name for roster in teams.values() for gear in roster for name in gear.matrix)
    result = {"version": RULE_VERSION, "source": OFFICIAL, "updates": [], "state": "checked"}
    if "夏妲" in current:
        result["updates"].append({"url": "https://www.taptap.cn/moment/880468742742476926",
                                  "names": ["夏妲"]})
    try:
        parser = Announcements()
        parser.feed(fetch(OFFICIAL))
        links = [link for link, title in parser.links if TUNING_TITLE.search(title)]
        if not links:
            raise OSError("官方公告列表未展示版本更新标题")
        for link in list(dict.fromkeys(links))[:5]:
            if stopped():
                raise InterruptedError("已停止")
            address = urljoin(OFFICIAL, link)
            change = re.search(r"/moment/(\d+)", address)[1]
            if (change in KNOWN_CHANGES or int(change) < 879768514452261497
                    or urlparse(address).hostname != "www.taptap.cn"):
                continue
            page = fetch(address)
            sections = ARTICLE_BODY.findall(page)
            if not sections and (re.search(r"<html|<!doctype|aliyun_waf", page[:1500], re.I) or not page.strip()):
                raise OSError("未读到公告正文")
            text = unescape(re.sub(r"<[^>]+>", " ", "\n".join(sections) if sections else page))
            relevant = sorted(name for name in current if (name in text if len(name) >= 2 else
                              re.search(rf"[「〖【·]{re.escape(name)}[」〗】]", text)))
            if relevant or re.search("战斗平衡|伤害计算|效果抵抗|通用战斗|技能调整", text):
                result["updates"].append({"url": address, "names": relevant})
        if result["updates"]:
            result["state"] = "review"
    except (OSError, ValueError) as error:
        if isinstance(error, InterruptedError):
            raise
        result["state"] = "unverified"
        result["reason"] = str(error)
    return result


def match_index(result):
    groups = [result["first_round"], result["semifinal_matchups"]["left"],
              result["semifinal_matchups"]["right"], result["final_matchups"]]
    return {(label, match["first"], match["second"]): match
            for label, matches in zip(LABELS, groups) for match in matches}


def choose(match, runs):
    if "first_rate" in match:
        a, b = match["first_rate"], match["second_rate"]
        return ("" if abs(a-b) <= 1e-12 else match["first" if a > b else "second"]), max(a,b)
    counts = match["first_wins"], match["second_wins"]
    if counts[0] == counts[1]:
        return "", counts[0] / runs
    side = int(counts[1] > counts[0])
    return match[("first", "second")[side]], counts[side] / runs


def display_rate(rate, runs):
    return f"{runs}/{runs}" if rate == 1 else f"{rate:.1%}"


def pick_score(row):
    return min(row["model_rates"].values()) if row.get("model_rates") else row["primary_rate"]


def row_rate(row, runs):
    if "model_rates" not in row:
        return display_rate(row["primary_rate"], runs)
    return "样本全胜" if row["primary_rate"] == 1 else f"{row['primary_rate']:.1%}"


def champion_note(summary):
    models = summary.get("model_champions")
    if not models:
        return "基准模拟"
    favorite = summary["ranked"][0][0]
    rates = [r.get(favorite, 0) for r in models.values()]
    return f"多模型 · 夺冠率范围 {min(rates):.1%}–{max(rates):.1%}"


def current_picks(rows, limit=2):
    return sorted((row for row in rows if row["current"] and row["pick"]),
                  key=lambda row: (-pick_score(row), -row["primary_rate"]))[:limit]


def has_matchup(row):
    return row.get("actual") or row.get("current") or row.get("meeting", 0) > 0


def report_data(session, baseline, audit):
    known = session.winner_map()
    confirmed = set(zip(session.names[::2], session.names[1::2]))
    confirmed.update(zip(session.advances[:6:2], session.advances[1:6:2]))
    rows = []
    for (label, first, second), match in match_index(baseline).items():
        pair = first, second
        pick, rate = choose(match, baseline["runs_per_pair"])
        actual = known.get(pair, "")
        rows.append({"label": label, "first": first, "second": second, "primary": pick,
                     "primary_rate": rate, "pick": pick, "actual": actual,
                     "current": pair in confirmed and not actual,
                     "meeting": match.get("meeting_probability", 1 if label == "八强" else 0),
                     "representative": match.get("representative")})
        if "model_rates" in match:
            rows[-1].update({key: match[key] for key in
                             ("model_rates", "sample_count", "disagreement", "unresolved_rate")})
    rows = [row for row in rows if has_matchup(row)]
    rows.sort(key=lambda row: (LABELS.index(row["label"]), -row["meeting"]))
    ranked = sorted(baseline["champions"].items(), key=lambda pair: -pair[1])
    return {"rows": rows, "picks": current_picks(rows), "ranked": ranked, "audit": audit,
            "model_champions": baseline.get("model_champions"),
            "base_runs": baseline["runs_per_pair"],
            "unresolved_bracket": baseline["unresolved_bracket"], "champion": session.advances[-1],
            "stage": session.stage, "date": session.date}


def saved_summary(payload, session):
    saved = payload.get("summary")
    results = payload.get("results")
    if results and session is not None:
        audit = saved["audit"] if saved else {"state": "checked", "version": "历史模拟存档", "updates": []}
        if not session.stage:
            session.stage = saved.get("stage", "冠军竞猜") if saved else "冠军竞猜"
        return report_data(session, results[0], audit)
    if saved is None:
        raise ValueError("旧预测缺少配套的当日阵容。")
    # Older summary-only files already have baseline values for each simulated pair.
    rows = [dict(row, pick=row["primary"]) for row in saved["rows"]
            if row["primary_rate"] is not None and has_matchup(row)]
    return {**saved, "rows": rows, "picks": current_picks(rows)}


def markdown(summary):
    lines = [f"# {summary['date']} 冠军预言家", "", summary["audit"]["version"], ""]
    recommendation = describe(summary)
    lines += [line for line in recommendation.splitlines() if line] + [""]
    mode = "多模型" if summary.get("model_champions") else "基准模拟"
    lines += [f"| 阶段 | 对阵 | 选择 / 实战结果 | {mode} | 对阵状态 |", "| --- | --- | --- | --- | --- |"]
    for row in summary["rows"]:
        lines.append("| " + " | ".join(table_row(row, summary)) + " |")
    if summary.get("model_champions"):
        lines += ["", "## 各假设下推荐方的模拟胜率（平手列左方）", "",
                  "单场按最低模拟胜率优先。未相遇的假设不参与该场，样本全胜也可能预测错误。", ""]
        for row in summary["rows"]:
            rates = "，".join(f"{name} {rate:.1%}" for name, rate in row["model_rates"].items())
            lines.append(f"- {row['first']} vs {row['second']}（{row['sample_count']} 局，未决 {row['unresolved_rate']:.1%}） · {rates}")
    return "\n".join(lines) + "\n"


def describe(summary):
    audit = summary["audit"]
    if audit["state"] == "review":
        title = "发现可能相关的技改。以下为现有规则的试算，请先核对公告。"
    elif audit["state"] == "unverified":
        title = f"公告检查未完成，当前按{audit['version']}计算。"
    else:
        title = audit["version"]
    if summary["champion"]:
        champion = f"实战冠军 · {summary['champion']}"
    else:
        first, chance = summary["ranked"][0]
        champion = f"{'当前夺冠倾向' if '冠军竞猜' not in summary['stage'] else '赛前冠军'} · {first} {chance:.1%}"
    picks = "、".join(f"{row['pick']}（{row_rate(row, summary['base_runs'])}）"
                     for row in summary["picks"])
    bets = "本轮已结算" if summary["champion"] else f"单场优先 · {picks or '等待当前对阵或晋级结果确认'}"
    text = [champion, bets, title]
    if summary.get("model_champions") and not summary["champion"]:
        text.insert(1, champion_note(summary))
    text.extend(f"待核验 · {item['url']}" for item in audit["updates"])
    return "\n".join(text)


def matchup_status(row):
    if row["actual"]:
        return "已结算"
    if row["current"]:
        return "已确定"
    meeting = row["meeting"]
    rate = "<0.1%" if meeting < .001 else f"{meeting:.1%}"
    return f"相遇率 {rate}"


def table_row(row, summary):
    direction = f"{row['actual']} 实战胜出" if row["actual"] else row["pick"] or "模拟平手"
    rate = row_rate(row, summary["base_runs"])
    if "model_rates" in row:
        base = ("分歧 · " if row["primary"] and row["disagreement"] else "") + rate
        if row["actual"] or not row["primary"]:
            base = f"{row['primary'] or '双方各'} {rate}"
    else:
        base = f"{row['primary'] or '双方各'} {rate}"
    return row["label"], f"{row['first']} vs {row['second']}", direction, base, matchup_status(row)


def predict(session, folder, stopped, status, *, base_runs=500, seed=None, check_updates=True, ensemble=False):
    issues = session.problems()
    if issues:
        raise ValueError("\n".join(issues))
    roster = session.export(folder)
    teams = load_roster(roster)
    seed = seed if seed is not None else int(session.date.replace("-", "")) * 100
    versions = {"version": RULE_VERSION, "state": "unverified", "source": OFFICIAL, "updates": []}
    if check_updates:
        status("正在检查官方版本公告。")
        versions = audit_versions(teams, stopped)

    def progress(count, first, second):
        status(f"基准模拟 · 已完成 {count} 组 · {first} vs {second}")

    options = {"known_winners": session.winner_map(), "cancelled": stopped}
    extra = {}
    if ensemble:
        from p2.ensemble import simulate
        baseline, extra["components"] = simulate(teams, base_runs, seed, status, **options)
    else:
        baseline = evaluate(teams, OBSERVED_AI, base_runs, seed, 300,
                            progress=progress, include_samples=True, include_tiebreak=False, **options)
    summary = report_data(session, baseline, versions)
    hashes = {file.name: sha256(file.read_bytes()).hexdigest()
              for file in (roster, ROOT / "battle_sim.py", ROOT / "battle_data.py")}
    if ensemble:
        for source in ("p0/engine.py", "p1/engine.py", "p2/models.py", "p2/ensemble.py"):
            hashes[source] = sha256((ROOT / source).read_bytes()).hexdigest()
    write_json(Path(folder) / "simulation.json", {
        **extra,
        "seed": seed, "max_turns": 300, "input_sha256": hashes,
        "results": [baseline],
        "actual_advances": session.advances, "summary": summary,
    })
    write_text(Path(folder) / "report.md", markdown(summary))
    return summary
