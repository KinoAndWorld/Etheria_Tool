from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

import cv2
from etheria_tool.automation.campaign import Campaign, Reader
from etheria_tool.automation.campaign_db import CampaignDB, stage_id, team_key
from etheria_tool.automation.formation import Card, Formation, read_strip
from etheria_tool.automation.maa_backend import Matcher
from etheria_tool.automation.story import BUNDLE
from etheria_tool.automation.story_screen import Screen
from etheria_tool.automation.worker import Run

STAGE = "14-5-05"
OLD = ("葵诺丝", "梨梨", "艾莉尔", "瑞玛丽")
NEW = ("索尔", "纳伽兰", "艾莉尔", "瑞玛丽")
OTHER = ("魁洛", "梨梨", "艾莉尔", "瑞玛丽")
LOSS = Path("automation-runs/20261222-191406-543397/last.jpg")
LOBBY_FRAME = Path("automation-runs/20261222-201054-039002/last.jpg")
RETURN_FRAME = Path("automation-runs/20261222-201859-470182/last.jpg")
DEPLOY_FRAME = Path("automation-runs/20261222-202430-740708/step-001.jpg")
OVERLAY_FRAME = Path("automation-runs/20261222-203144-357041/last.jpg")


class CampaignTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = CampaignDB(self.folder / "test.sqlite3")
        self.cam = Campaign(self.db, self.folder, Reader(), True)

    def test_same_team_budget_and_stage_checks(self):
        with self.assertRaises(ValueError):
            Campaign(self.db, self.folder, Reader(), adapt=True, same_retries=3)
        cam = Campaign(self.db, self.folder, Reader(), same_retries=3)
        self.db.add(STAGE, NEW)
        cam.detail(STAGE)
        for index in range(1, 5):
            cam.begin(index, OLD)
            cam.finish(False, "loss.png")
            plan = cam.recommend()
            if index == 4:
                self.assertIsNone(plan)
                self.assertIsNone(cam.target)
                break
            self.assertIn(f"{index}/3", plan)
            self.assertEqual(cam.target, (STAGE, OLD))
            self.assertRaises(InterruptedError, cam.difficulty, True)
            self.assertRaises(InterruptedError, cam.detail, "14-5-06")
            self.assertRaises(InterruptedError, cam.begin, 99, NEW)
        self.assertEqual(len(self.db.query("SELECT * FROM attempts")), 4)

    def test_same_team_next_stage_has_own_budget(self):
        cam = Campaign(self.db, self.folder, Reader(), same_retries=1)
        cam.detail(STAGE)
        cam.begin(1, OLD)
        cam.finish(False, "loss.png")
        self.assertIn("1/1", cam.recommend())
        cam.begin(2, OLD)
        cam.finish(True, "win.png", continue_stage=True)
        cam.begin(3, OLD)
        cam.finish(False, "loss.png")
        self.assertIn("14-5-06 · 原阵容重试 1/1", cam.recommend())

    @skipUnless(LOBBY_FRAME.exists(), "需要第十四章大厅截图")
    def test_lobby_card(self):
        from etheria_tool.automation.flow import Flow
        from etheria_tool.automation.story import LOBBY, STEPS

        screen = Screen(Matcher(BUNDLE), cv2.imread(str(LOBBY_FRAME)))
        flow = Flow(STEPS, start=0)
        self.assertIsNone(screen.intent(flow, 1))
        step, (x, y), _ = screen.intent(flow, 2)
        self.assertEqual(step.name, LOBBY)
        self.assertTrue(1055 < x < 1254 and 524 < y < 599)

    @skipUnless(RETURN_FRAME.exists(), "需要战败后无 NEW 的详情截图")
    def test_retry_row_requires_matching_loss(self):
        from etheria_tool.automation.story import FRESH

        a = cv2.imread(str(RETURN_FRAME))
        s = Screen(Matcher(BUNDLE), a)
        self.assertIsNone(s.locate(FRESH))
        self.db.record("r", 1, "14-5-04", OLD, False, "a")
        self.cam.confirm_retry(a, s)
        self.assertIsNone(s.locate(FRESH))
        self.db.record("r", 2, STAGE, OLD, False, "b")
        self.cam.confirm_retry(a, s)
        self.assertEqual(self.cam.reader.stage(a, s), STAGE)

    @skipUnless(DEPLOY_FRAME.exists(), "需要未确认关卡的编队截图")
    def test_unknown_stage_cannot_start_battle(self):
        frame = cv2.imread(str(DEPLOY_FRAME))
        with patch("etheria_tool.game_window.Window"), patch("etheria_tool.game_window.enable_dpi"), \
             patch("etheria_tool.automation.maa_backend.LiveDevice") as live, \
             patch("etheria_tool.automation.maa_backend.Matcher", return_value=Matcher(BUNDLE)), \
             patch("etheria_tool.automation.worker.sleep"):
            device = live.return_value
            device.read.side_effect = [frame, frame]
            with self.assertRaisesRegex(InterruptedError, "未按 F"):
                Run(self.folder, campaign=self.cam).live(False, background=True)
            device.action_key.assert_not_called()
            device.click.assert_not_called()
            device.confirmed_click.assert_not_called()
        self.assertRaises(InterruptedError, self.cam.begin, 1, OLD)

    @skipUnless(OVERLAY_FRAME.exists() and DEPLOY_FRAME.exists(), "需要浮窗与编队截图")
    @patch("etheria_tool.automation.formation.sleep")
    def test_dismiss_overlay_once_and_reread(self, sleep):
        overlay = cv2.imread(str(OVERLAY_FRAME))
        plain = cv2.imread(str(DEPLOY_FRAME))
        device = Mock()
        tall = Path("automation-runs/20261222-203516-775068/last.jpg")
        if tall.exists():
            from etheria_tool.automation.formation import card_overlay
            self.assertIsNotNone(card_overlay(Screen(Matcher(BUNDLE), cv2.imread(str(tall)))))
        device.read.side_effect = [overlay, overlay, overlay, plain, plain]
        changer = Formation(device, Matcher(BUNDLE), self.cam.reader, Mock(), True)
        _, cards = changer.snapshot(4)
        self.assertTrue(cards["葵诺丝"].selected)
        device.confirmed_click.assert_called_once()
        self.assertEqual(device.leave_card.call_count, 2)
        self.assertFalse(device.confirmed_click.call_args.kwargs.get("map_card"))
        self.assertLess(device.confirmed_click.call_args.args[1][1], 300)
        device.action_key.assert_not_called()
        stubborn = Path("automation-runs/20261223-002451-789528/last.jpg")
        if stubborn.exists():
            device.reset_mock()
            device.read.side_effect = [cv2.imread(str(stubborn))] * 6 + [plain, plain]
            changer.snapshot(4)
            self.assertEqual(device.confirmed_click.call_count, 3)
            for tap in device.confirmed_click.call_args_list:
                self.assertLess(tap.args[1][1], 400)
            device.action_key.assert_not_called()

    def test_hard_mode_is_not_normal_progress(self):
        from etheria_tool.automation.story import STEPS, CHAPTER, DETAIL, MAP
        from etheria_tool.automation.flow import Flow
        folder = Path("automation-runs/20261223-004803-953846")
        if not (folder / "step-064.jpg").exists():
            self.skipTest("需要跨难度截图")
        matcher = Matcher(BUNDLE)
        for i, name in [(62, CHAPTER), (63, MAP), (64, DETAIL), (4, MAP), (5, DETAIL)]:
            screen = Screen(matcher, cv2.imread(str(folder / f"step-{i:03}.jpg")))
            step = next(t for t in STEPS if t.name == name)
            self.assertEqual(screen.hard_mode(step), i >= 62)
            if i >= 62:
                flow = Flow(STEPS, start=0)
                screen.intent(flow, 1)
                self.assertEqual(screen.intent(flow, 2)[0].name, name)
                if name == DETAIL:
                    self.assertIsNotNone(screen.retry_point(step))
                    self.assertEqual(self.cam.reader.stage(screen.frame if screen.scale == 1 else cv2.imread(str(folder / "step-064.jpg")), screen), "13-1-01")

    def test_difficulty_isolates_losses_plans_and_chapter_fallback(self):
        c = self.cam
        self.db.add(STAGE, NEW)
        self.db.record("n", 1, STAGE, OLD, False, "loss")
        self.db.record("n", 2, "14-1-01", OTHER, True, "win")
        c.difficulty(True)
        c.detail(STAGE)
        self.assertIsNone(c.resume(OLD))
        c.begin(3, OLD)
        c.finish(False, "loss")
        self.assertIsNone(c.recommend())
        c.db.record("h", 4, "14-1-01", NEW, True, "win")
        self.assertIn("同章补试", c.recommend())
        self.assertRaises(InterruptedError, c.difficulty, False)
        self.assertEqual(len(c.db.query("SELECT * FROM attempts")), 2)
        self.assertEqual(len(self.db.query("SELECT * FROM attempts")), 2)

    def test_map_unlock_waits_for_final_caption(self):
        from etheria_tool.automation.worker import stable_map_card

        matcher = Matcher(BUNDLE)
        checked = 0
        for run, action in [("20261223-003921-295494", 19), ("20261223-002710-267370", 25)]:
            folder = Path("automation-runs") / run
            if not (folder / "last.jpg").exists():
                continue
            start = Screen(matcher, cv2.imread(str(folder / f"step-{action:03}.jpg")))
            end = Screen(matcher, cv2.imread(str(folder / "last.jpg")))
            self.assertFalse(stable_map_card(start.map_label(), end.map_label()))
            self.assertTrue(stable_map_card(end.map_label(), end.map_label()))
            checked += 1
        if not checked:
            self.skipTest("需要地图解锁动画截图")

    def test_chapter_fallback_once_after_exact_choices(self):
        d, c = self.db, self.cam
        d.record("r", 1, "14-1-01", ("甲","乙","丙","丁"), True, "a")
        d.record("r", 2, "14-2-01", OTHER, True, "b")
        d.record("r", 3, "14-4-01", OLD[::-1], True, "c")
        d.record("r", 4, "15-1-01", ("戊","己","庚","辛"), True, "d")
        d.add(STAGE, NEW)
        c.detail(STAGE)
        for i, team in enumerate((OLD, NEW, OTHER)):
            c.begin(i, team)
            c.finish(False, "loss")
            message = c.recommend()
            if i == 0:
                self.assertEqual(c.target, (STAGE, NEW))
            elif i == 1:
                self.assertIn("14-2-01", message)
                self.assertEqual(c.target, (STAGE, OTHER))
            else:
                self.assertIsNone(message)
        d.suppress(STAGE, OTHER)
        self.assertIsNone(d.chapter_choice(STAGE, [OLD, ("甲","乙","丙","丁")]))

    def test_priority_dedupe_and_disable(self):
        self.assertEqual(stage_id("14-5-5"), STAGE)
        self.assertRaises(ValueError, team_key, "索尔 索尔 艾莉尔 瑞玛丽")
        self.db.record("r", 1, STAGE, OTHER, True, "a")
        self.db.record("r", 1, STAGE, OTHER, True, "a")
        self.db.record("r", 2, "14-5-04", OLD, True, "a")
        self.db.add(STAGE, "索尔＝巴德凯 纳伽兰 艾莉儿 瑞玛丽")
        self.assertEqual(
            list(self.db.choices(STAGE)), [(NEW, "指定"), (OTHER, "同关通关 1/1")]
        )
        self.db.suppress(STAGE, OTHER[::-1])
        self.assertFalse(list(self.db.choices(STAGE, [NEW[::-1]])))

    def test_no_loop_or_stage_drift(self):
        c = self.cam
        self.db.add(STAGE, NEW)
        c.detail(STAGE)
        c.begin(1, OLD)
        c.finish(False, "loss.png")
        self.assertTrue(c.recommend())
        self.assertRaises(InterruptedError, c.detail, "14-5-06")
        self.assertRaises(InterruptedError, c.begin, 2, OLD)
        c.detail(STAGE)
        c.begin(2, NEW)
        c.finish(False, "loss2.png")
        self.assertIsNone(c.recommend())

    def test_resume_only_if_previous_team_matches(self):
        self.db.add(STAGE, NEW)
        self.db.record("r", 1, STAGE, OLD, False, "loss.jpg")
        self.cam.detail(STAGE)
        self.assertIsNone(self.cam.resume(OTHER))
        self.assertTrue(self.cam.resume(OLD))
        self.cam.begin(2, NEW)
        self.cam.finish(True, "win.jpg", True)
        self.assertEqual(self.cam.stage, "14-5-06")

    @patch("etheria_tool.automation.formation.sleep")
    def test_background_search_reaches_late_roster_without_clicks(self, sleep):
        device = Mock()
        changer = Formation(device, Mock(), Mock(), Mock(), True)
        frame = Mock(shape=(720, 1332, 3))
        page = 0

        def wheel(_, direction):
            nonlocal page
            page = max(0, page - direction)

        device.scroll_cards.side_effect = wheel
        changer.snapshot = lambda count: (frame, {str(page): Card(str(page), (155, 594), False)})
        _, cards = changer.scan({"26"}, 4)
        self.assertIn("26", cards)
        device.drag_row.assert_not_called()
        device.confirmed_click.assert_not_called()

    @patch("etheria_tool.automation.formation.sleep")
    @patch("etheria_tool.automation.formation.read_strip")
    def test_cross_page_switch(self, strip, sleep):
        import numpy as np

        frame = np.zeros((720, 1332, 3), dtype=np.uint8)
        device = Mock()
        device.read.return_value = frame
        selected = set(OLD)
        pages = [OLD, NEW[:2]]
        page = 0

        def drag(frame, start, end):
            nonlocal page
            page = int(start[0] > end[0])

        def cards(*args):
            return len(selected), {
                n: Card(n, (i, 600), n in selected) for i, n in enumerate(pages[page])
            }

        counts = []

        def toggle(frame, point, **kwargs):
            selected.symmetric_difference_update([pages[page][point[0]]])
            counts.append(len(selected))

        strip.side_effect = cards
        device.drag_row.side_effect = drag
        device.scroll_cards.side_effect = lambda frame, sign: drag(frame, (0,), (sign,))
        device.confirmed_click.side_effect = toggle
        matcher = Mock()
        matcher.locate.return_value = None
        changer = Formation(device, matcher, Mock(), Mock(), True)
        self.assertEqual(set(changer.apply(NEW, OLD)), set(NEW))
        self.assertEqual(counts, [3, 2, 1, 0, 1, 2, 3, 4])
        self.assertEqual(device.confirmed_click.call_count, 8)
        with self.assertRaisesRegex(InterruptedError, "未找到"):
            changer.apply(OTHER, NEW)
        self.assertEqual(len(selected), 3)
        device.action_key.assert_not_called()

    video_path = Path(".local-archive/videos/换阵.mp4")
    if not video_path.is_file():
        video_path = Path("换阵.mp4")

    @skipUnless(video_path.is_file(), "需要本地换阵录像")
    def test_recording(self):
        video = cv2.VideoCapture(str(self.video_path))
        self.addCleanup(video.release)
        matcher = Matcher(BUNDLE)
        r = self.cam.reader

        def frame(t):
            video.set(1, round(t * video.get(5)))
            return cv2.resize(video.read()[1][16:704], (1332, 720))

        detail, full, changed = frame(0), frame(8), frame(27)
        self.assertEqual(r.stage(detail, Screen(matcher, detail)), STAGE)
        self.assertEqual(r.team(full), OLD)
        for t, count, name, selected in [
            (10.7, 3, "葵诺丝", False),
            (13, 0, "艾莉尔", False),
            (16, 2, "艾莉尔", True),
            (22, 2, "纳伽兰", False),
            (23.7, 3, "纳伽兰", True),
            (27, 4, "索尔", True),
        ]:
            a = frame(t)
            n, cards = read_strip(a, Screen(matcher, a), r)
            self.assertEqual((n, cards[name].selected), (count, selected))
        if not LOSS.exists():
            return
        loss = cv2.imread(str(LOSS))
        # No exact-stage plan. Exercise the fallback and the real post-defeat
        # detail screen (the yellow NEW badge disappears after a loss).
        self.db.record("same-chapter", 1, "14-5-04", NEW, True, "win.jpg")
        self.db.record("same-chapter", 2, "14-5-03", OLD[::-1], True, "win.jpg")
        returned = cv2.imread(str(RETURN_FRAME)) if RETURN_FRAME.exists() else detail
        with (
            patch("etheria_tool.game_window.Window"),
            patch("etheria_tool.game_window.enable_dpi"),
            patch("etheria_tool.automation.maa_backend.LiveDevice") as live,
            patch("etheria_tool.automation.maa_backend.Matcher", return_value=matcher),
            patch("etheria_tool.automation.worker.sleep"),
            patch("etheria_tool.automation.worker.EndCheck") as ending,
            patch.object(Formation, "apply", return_value=NEW) as swap,
        ):
            live.return_value.read.side_effect = [
                detail,
                detail,
                full,
                full,
                full,
                loss,
                loss,
                returned,
                returned,
                full,
                full,
                changed,
                loss,
            ]
            ending.return_value.check.return_value = "战斗失败"
            Run(self.folder, campaign=self.cam).live(False, background=True)
            swap.assert_called_once_with(NEW, OLD)
            self.assertEqual(
                len(self.db.query("SELECT * FROM attempts WHERE result='loss'")), 2
            )
            swap.reset_mock()
            same = Campaign(self.db, self.folder / "same", r, same_retries=1)
            same.folder.mkdir()
            live.return_value.read.side_effect = [
                detail, detail, full, full, full, loss, loss,
                returned, returned, full, full, full, loss,
            ]
            Run(same.folder, campaign=same).live(False, background=True)
            swap.assert_not_called()
            losses = self.db.query("SELECT team FROM attempts WHERE run='same' AND result='loss'")
            self.assertEqual([row["team"] for row in losses], [team_key(OLD)] * 2)
