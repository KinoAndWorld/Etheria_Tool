"""Regression coverage for the desktop wrapper's data and bracket behavior."""

from pathlib import Path
from collections import Counter
from importlib.util import find_spec
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from battle_sim import OBSERVED_AI, evaluate, load_roster
from etheria_tool import daily
from etheria_tool.model import ROOT, Session, write_json
from etheria_tool.prediction import audit_versions, predict, saved_summary
from etheria_tool.prediction_image import championship, ticket_picks, visible_matchups


ROSTER = ROOT / "fixtures/roster-2026-12-11.md"
SEMIS = ["DOKI娱乐", "十三区高校", "R.C.S", "踯躅街"]


class DesktopTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("cv2"), "requires the desktop vision dependencies")
    def test_shifted_team_logo_still_identifies_and_locates_the_card(self):
        import numpy as np
        from PIL import Image
        from etheria_tool.vision import ASSETS, SIZE, View, Vision

        vision = Vision.__new__(Vision)
        with np.load(ASSETS, allow_pickle=False) as assets:
            vision.templates = dict(assets)
        vision.line = lambda image: ("B6", .46)
        fixture = Image.new("RGB", SIZE, "#162029")
        logo = Image.fromarray(vision.templates["t_R.C.S"]).convert("RGB")
        fixture.paste(logo, (105, 504))
        view = View(fixture, 1.0, 1.0, 0, 0, "open")
        self.assertEqual(vision.card_name(view, 130, 498, required=True), "R.C.S")
        self.assertEqual(vision.team_card_point(view, 3, "R.C.S"), (136, 518))
        self.assertIsNone(vision.team_card_point(view, 3, "协会"))

    @unittest.skipUnless(find_spec("cv2"), "requires the desktop vision dependencies")
    def test_panel_fields_follow_the_body_when_title_scaling_differs(self):
        from PIL import Image
        from etheria_tool.vision import PANEL_BODY, SIZE, View, align_panel_body

        frame = Image.new("RGB", SIZE, "#162029")
        title = View(frame, .98, .98, 8.44, -5.86)
        self.assertIsNone(align_panel_body(title))

        bounds = (158, 143, 1122, 630)
        frame.paste("#d7d9e3", bounds)
        frame.paste("#17191d", (330, 290, 1080, 560))
        panel = align_panel_body(title)
        self.assertIsNotNone(panel)
        self.assertEqual((*panel.point(PANEL_BODY[:2]), *panel.point(PANEL_BODY[2:])), bounds)
        self.assertEqual(panel.point((370, 570)), (369, 572))

    @unittest.skipUnless(find_spec("cv2"), "requires the desktop vision dependencies")
    def test_matrix_tile_uses_its_border_even_when_the_glyph_splits_the_background(self):
        from PIL import Image
        from etheria_tool.vision import SIZE, View, matrix_tile

        frame = Image.new("RGB", SIZE, "#c7cbd8")
        view = View(frame, 1, 1, 0, 0)
        self.assertIsNone(matrix_tile(view, 416))
        frame.paste("#3a4150", (404, 515, 430, 540))
        frame.paste("#ddf68d", (415, 515, 419, 540))
        self.assertEqual(matrix_tile(view, 416), (417, 527, 430))

    @unittest.skipUnless(find_spec("cv2"), "requires the desktop vision dependencies")
    def test_vision_atlas_covers_matrices_supported_by_the_simulator(self):
        import numpy as np
        from battle_sim import MATRIX
        from etheria_tool.vision import ASSETS

        with np.load(ASSETS, allow_pickle=False) as assets:
            names = {key[2:].rsplit("#", 1)[0] for key in assets.files if key.startswith("m_")}
        self.assertEqual(names, MATRIX)

    def test_daily_prediction_replaces_only_after_success(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(daily, "ROOT", root), patch.object(daily, "RUNS", root / "predictions"):
                data = Session.from_roster(ROSTER)
                work = daily.draft_folder(data.date)
                data.save(work)
                for seed, state in ((10, "八强"), (20, "半决赛")):
                    data.stage = state
                    predict(data, work, lambda: False, lambda message: None,
                            base_runs=2, seed=seed, check_updates=False)
                    current = daily.publish(data.date, data, work)
                    self.assertEqual(current, root / "predictions" / data.date / "simulation.json")
                    payload = daily.read_json(current)
                    self.assertEqual(payload["seed"], seed)
                    self.assertEqual(len(payload["results"]), 1)
                    self.assertNotIn("sensitivity", payload)
                    baseline = payload["results"][0]
                    rows = payload["summary"]["rows"]
                    self.assertEqual(baseline["pairings_simulated"], len(rows))
                    self.assertNotIn("champions_with_hypothetical_tiebreak", baseline)
                    self.assertTrue(all(row["meeting"] > 0 for row in rows))
                records = daily.list_days()
                self.assertEqual([(row.date, row.stage) for row in records], [(data.date, "半决赛")])
                previous = current.read_bytes()
                working_capture = Session.read(work / "capture.json")
                working_capture.stage = "决赛"
                working_capture.save(work)
                with self.assertRaises(InterruptedError):
                    daily.publish(data.date, working_capture, work, stopped=lambda: True)
                self.assertEqual(current.read_bytes(), previous)
                self.assertEqual(daily.prediction_session(current, daily.read_json(current)).stage, "半决赛")
                self.assertEqual(daily.list_days()[0].draft, work / "capture.json")
                self.assertEqual(Session.from_roster(current.with_name("roster.md")).date, data.date)

    def test_published_capture_can_restore_the_matching_frame_pair(self):
        with TemporaryDirectory() as folder, patch.object(daily, "RUNS", Path(folder) / "predictions"):
            session = Session.from_roster(ROSTER)
            work = daily.draft_folder(session.date)
            first, second = work / "team-01-1.png", work / "team-01-2.png"
            first.write_bytes(b"first frame")
            second.write_bytes(b"second frame")
            session.teams[0].image = first.name
            board = work / "bracket.png"
            board.write_bytes(b"original bracket")
            session.bracket_image = board.name
            predict(session, work, lambda: False, lambda message: None, base_runs=1, check_updates=False)
            result = daily.publish(session.date, session, work)
            first.write_bytes(b"new draft capture")
            board.write_bytes(b"new draft bracket")
            saved = daily.prediction_session(result, daily.read_json(result))
            self.assertNotEqual(saved.teams[0].image, first.name)
            self.assertEqual((result.parent / saved.bracket_image).read_bytes(), b"original bracket")
            daily.copy_draft(saved, result.parent)
            self.assertEqual(saved.teams[0].image, first.name)
            self.assertEqual(first.read_bytes(), b"first frame")
            self.assertEqual(second.read_bytes(), b"second frame")

    def test_prediction_image_uses_ready_picks_then_distinct_conditional_matches(self):
        def match(first, second, label, rate, *, current=False, actual=""):
            return {"first": first, "second": second, "label": label, "primary_rate": rate,
                    "current": current, "actual": actual, "pick": first, "meeting": .8}

        rows = [match("DOKI娱乐", "协会", "八强", .79, current=True),
                match("莱伯茨生命", "美梦俱乐部", "八强", .99, actual="美梦俱乐部"),
                match("R.C.S", "美梦俱乐部", "左半决赛", .95),
                match("R.C.S", "莱伯茨生命", "左半决赛", .91),
                match("十三区高校", "海德拉银行", "右半决赛", .9)]
        self.assertEqual([row["pick"] for row in ticket_picks({"rows": rows})],
                         ["DOKI娱乐", "R.C.S", "十三区高校"])
        self.assertEqual(ticket_picks({"rows": rows[:2]}), rows[:1])
        self.assertEqual(ticket_picks({"champion": "R.C.S", "rows": rows}), [])
        self.assertIsNone(championship({"champion": "R.C.S"}).rate)
        winner = championship({"ranked": [("R.C.S", .61)], "ranked_other": [("协会", .53), ("R.C.S", .4)]})
        self.assertEqual((winner.team, winner.rate), ("R.C.S", .61))

    def test_saved_summary_recovers_baseline_pick_when_models_disagreed(self):
        confirmed = {"primary": "R.C.S", "primary_rate": .72, "pick": "",
                     "sensitivity": "协会", "current": True, "meeting": 1}
        unreachable = {**confirmed, "current": False, "meeting": 0, "representative": {}}
        possible = {**confirmed, "current": False, "meeting": .01}
        saved = {"rows": [confirmed, unreachable, possible]}
        summary = saved_summary({"summary": saved}, None)
        self.assertEqual([row["pick"] for row in summary["picks"]], ["R.C.S"])
        self.assertEqual([row["meeting"] for row in summary["rows"]], [1, .01])
        self.assertEqual(saved["rows"][0]["pick"], "")

    def test_prediction_image_keeps_known_matches_and_filters_rare_pairings(self):
        confirmed = {"meeting": 0, "current": True, "actual": ""}
        settled = {"meeting": 0, "current": False, "actual": "R.C.S"}
        never_met = {"meeting": 0, "current": False, "actual": ""}
        unlikely = {"meeting": .049, "current": False, "actual": ""}
        likely = {"meeting": .05, "current": False, "actual": ""}
        self.assertEqual(visible_matchups([confirmed, never_met, unlikely, settled, likely]),
                         [confirmed, settled, likely])

    def test_history_groups_legacy_runs_and_keeps_other_dates(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(daily, "ROOT", root), patch.object(daily, "RUNS", root / "predictions"):
                for suffix in ("101100-aabba1", "202200-aabba2"):
                    run = daily.RUNS / f"2026-12-11-{suffix}"
                    run.mkdir(parents=True)
                    write_json(run / "simulation.json", {"summary": {"date": "2026-12-11", "stage": suffix}})
                first = root / "simulation-2026-12-10.json"
                write_json(first, {"results": [{"champions": {"美梦俱乐部": 0.92}}]})
                write_json(root / "simulation-2026-12-11.json", {
                    "results": [{"champions": {"协会": 0.85}}],
                    "video_evidence": {"new_daily_roster_verified": False},
                })
                records = daily.list_days()
                self.assertEqual([row.date for row in records], ["2026-12-11", "2026-12-10"])
                self.assertEqual(records[0].stage, "202200-aabba2")
                self.assertEqual(records[1].result, first)

    def test_archived_legacy_history_keeps_its_roster(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(daily, "ROOT", root), patch.object(daily, "RUNS", root / "predictions"):
                legacy = daily.RUNS / "legacy"
                legacy.mkdir(parents=True)
                (legacy / ROSTER.name).write_bytes(ROSTER.read_bytes())
                result = legacy / "simulation-2026-12-11-corrected.json"
                write_json(result, {"results": [{"champions": {"协会": 0.85}}]})
                self.assertEqual(daily.list_days()[0].result, result)
                saved = daily.prediction_session(result, daily.read_json(result))
                self.assertEqual(saved.names, Session.from_roster(ROSTER).names)

    def test_roster_round_trips_through_manual_review_and_export(self):
        data = Session.from_roster(ROSTER)
        with TemporaryDirectory() as folder:
            data.save(folder)
            saved = Session.read(Path(folder) / "capture.json")
            self.assertFalse(saved.problems())
            self.assertEqual(load_roster(saved.export(folder)), load_roster(ROSTER))
            saved.teams[0].rows[0]["name"] = "未入库角色"
            self.assertTrue(any("技能库缺少" in issue for issue in saved.problems()))

    def test_predictions_condition_on_known_quarterfinals(self):
        data = Session.from_roster(ROSTER)
        data.advances[:4] = SEMIS
        data.stage = "半决赛"
        with TemporaryDirectory() as folder:
            data.save(folder)
            summary = predict(data, folder, lambda: False, lambda message: None,
                              base_runs=3, check_updates=False)
            games = {(r["first"], r["second"]) for r in summary["rows"] if r["current"]}
            self.assertEqual(games, {tuple(SEMIS[:2]), tuple(SEMIS[2:])})
            self.assertEqual(len([r for r in summary["rows"] if r["actual"]]), 4)
            finalists = daily.read_json(Path(folder) / "simulation.json")["results"][0]["finalist_probabilities"]
            self.assertEqual({(r["first"], r["second"]) for r in summary["rows"] if r["label"] == "决赛"},
                             {(first, second) for first in SEMIS[:2] for second in SEMIS[2:]
                              if finalists[first] and finalists[second]})
            self.assertTrue((Path(folder) / "report.md").is_file())

    def test_simulation_skips_unreachable_pairs_and_their_samples(self):
        calls = []

        class FirstTeamWins:
            def __init__(self, first, second, seed, scenario, *, trace):
                calls.append((first, second, trace))
                self.events = ["opening turn"] if trace else []
                self.skill_counts = {}

            def run(self, max_turns):
                return 0, 1

        with patch("battle_sim.Battle", FirstTeamWins):
            teams = {name: name for name in "ABCDEFGH"}
            result = evaluate(teams, OBSERVED_AI, 3, 42, 300, include_samples=True, include_tiebreak=False)
        reachable = {("A", "B"), ("C", "D"), ("E", "F"), ("G", "H"), ("A", "C"), ("E", "G"), ("A", "E")}
        self.assertEqual(Counter((first, second) for first, second, _ in calls),
                         Counter(dict.fromkeys(reachable, 4)))
        self.assertEqual(Counter((first, second) for first, second, trace in calls if trace),
                         Counter(dict.fromkeys(reachable, 2)))
        self.assertEqual(result["pairings_simulated"], 7)
        self.assertEqual(result["champions"], dict.fromkeys("BCDEFGH", 0.0) | {"A": 1.0})

    def test_advancement_must_match_bracket(self):
        data = Session.from_roster(ROSTER)
        data.advances[0] = "十三区高校"
        with self.assertRaisesRegex(ValueError, "晋级队伍"):
            data.winner_map()

    def test_simulation_can_stop_between_samples(self):
        with self.assertRaises(InterruptedError):
            evaluate(load_roster(ROSTER), OBSERVED_AI, 20, 20261211, 300, cancelled=lambda: True)

    def test_announcements_flag_a_relevant_new_change(self):
        def fake_public(address):
            if "/app/" in address:
                return '<a href="/moment/880000000000000000">版本更新公告</a>'
            return "<p>调整席琳丝的战斗技能</p>"

        audit = audit_versions(load_roster(ROSTER), lambda: False, fetch=fake_public)
        self.assertEqual(audit["state"], "review")
        self.assertEqual(audit["updates"][0]["names"], ["席琳丝"])

    def test_announcements_ignore_related_articles(self):
        def fake_public(address):
            if "/app/" in address:
                return '<a href="/moment/880000000000000000">闪断更新公告</a>'
            return ('<html><div class="tap-rich-content__body">修复夏妲开场计数</div>'
                    '<div class="recommended">席琳丝克制闪萝</div></html>')

        audit = audit_versions(load_roster(ROSTER), lambda: False, fetch=fake_public)
        self.assertEqual(audit["state"], "checked")


if __name__ == "__main__":
    unittest.main()
