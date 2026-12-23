"""Validate the recorded campaign and deliberate negative controls, without input."""
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

import cv2
import numpy as np

from etheria_tool.automation.flow import Flow
from etheria_tool.automation.maa_backend import Matcher
from etheria_tool.automation.story import (
    BUNDLE, CHAPTER, DETAIL, FIGHT, MAP, POTION, READY, REFILL, REWARD, SKIP,
    START, STEPS, WIN, WIN_RETURN, BACK, CHAPTER_DONE, SLIDE,
)
from etheria_tool.automation.story_screen import Screen
from etheria_tool.automation.worker import Run, PendingClick
from etheria_tool.automation.ending import EndCheck


VIDEO = Path(".local-archive/videos/主线.mp4")
if not VIDEO.is_file():
    VIDEO = Path("主线.mp4")


class Resources(TestCase):
    def test_end_requires_two_explicit_banners(self):
        ending = EndCheck()
        ending.ocr = Mock()
        result = ending.ocr.return_value
        result.scores = [.99]
        frame = np.zeros((720,1280,3), np.uint8)
        for state, text, expected in ((WIN, "章节完成", None), (WIN, "全部通关", None),
                                      (FIGHT, "战斗失败", "战斗失败"),
                                      (FIGHT, "系统陷落", "战斗失败"),
                                      (FIGHT, "ELIMINATION FAILURE", "战斗失败"),
                                      (WIN, "系统陷落", None),
                                      (WIN, "主线全部通关", "主线全部通关"),
                                      (WIN, "主线已全部通关", "主线全部通关")):
            ending.reset(0)
            result.txts = [text]
            self.assertIsNone(ending.check(frame,state,6))
            self.assertEqual(ending.check(frame,state,12),expected)

    def test_defeat_marks_need_two_matching_frames_in_battle(self):
        ending = EndCheck()
        frame = np.zeros((720,1280,3),np.uint8)
        ending.ocr = Mock()
        ending.ocr.return_value.txts = ()
        for name,x,y in (("defeat_cn",494,297),("defeat_en",575,383)):
            data = (BUNDLE/"image"/(name+".png")).read_bytes()
            part = cv2.imdecode(np.frombuffer(data,np.uint8),1)
            h,w = part.shape[:2]
            frame[y:y+h,x:x+w] = part
        matcher = Matcher(BUNDLE)
        for t,expected in [(5,None),(6,"战斗失败")]:
            s = Screen(matcher,frame)
            self.assertEqual(ending.check(s.frame,FIGHT,t,locate=s.locate),expected)
        ending.ocr.assert_not_called()

    def test_assets_and_graph(self):
        self.assertTrue(READY)
        flow = Flow(STEPS)
        self.assertEqual(flow.state, START)
        self.assertEqual(next(s.after for s in STEPS if s.name == POTION), (REFILL,))


@skipUnless(VIDEO.is_file(), "主线录像未保存在本机")
class CampaignTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matcher = Matcher(BUNDLE)
        cls.frames = {}
        v = cv2.VideoCapture(str(VIDEO))
        try:
            for t in [0, 10, 12, 21, 29, 62, 94, 100, 102, 104, 105.2, 106.6, 154, 157, 161.4]:
                v.set(cv2.CAP_PROP_POS_FRAMES, round(t*30))
                ok, frame = v.read()
                if not ok:
                    raise RuntimeError(f"无法读取 {t} 秒")
                cls.frames[t] = frame
        finally:
            v.release()

    def inspect(self, frame, state=START, allow=True):
        flow = Flow(STEPS)
        flow.state = state
        screen = Screen(self.matcher, frame)
        reason = screen.blocked(flow, allow)
        if reason:
            return reason, None
        self.assertIsNone(screen.intent(flow, 0))
        result = screen.intent(flow, .33)
        return (result[0].name, result[1]) if result else (None, None)

    def test_text_and_background_changes(self):
        for t, expected in ((0,CHAPTER), (10,MAP), (12,DETAIL)):
            frame = self.frames[t].copy()
            if t == 0:
                frame[270:620,422:850] = 71
                frame[128:215,481:717] = 140
                frame[130:175,73:149] = 0
                frame[663:693,237:296] = 0
            elif t == 10:
                frame[328:377,573:682] = 0
                frame[513:632] = 128
            else:
                frame[172:283,240:853] = 128
                frame[350:421,240:853] = 128
                frame[435:462,229:619] = 64
                frame[505:535,916:1005] = 100
            for sample in (frame, cv2.resize(frame[16:704],(1332,720))):
                self.assertEqual(self.inspect(sample)[0], expected)

    def test_team_count(self):
        self.assertEqual(self.inspect(self.frames[21])[0], FIGHT)
        self.assertEqual(self.inspect(self.frames[29]), (None, None))

    def test_scrolling_map_reacquires_only_same_card_after_settling(self):
        frame = self.frames[10]
        step = next(s for s in STEPS if s.name == MAP)
        base = Screen(self.matcher,frame)
        origin = base.map_point(step)
        self.assertIsNotNone(base.map_label())
        pending = PendingClick(step,origin,0,base.map_label())
        def shifted(dx):
            copy = frame.copy()
            copy[260:450] = np.roll(copy[260:450],dx,axis=1)
            return Screen(self.matcher,copy)
        for i,dx in enumerate((330,200,0,-100,-300,-450)):
            s = shifted(dx)
            self.assertAlmostEqual(s.map_point(step)[0],origin[0]+dx,delta=2)
            self.assertIsNone(pending.retry(s,2+i))
        self.assertIsNone(pending.retry(s,8))
        self.assertEqual(pending.retry(s,9), (s.map_point(step)[0]-25,origin[1]))
        self.assertTrue(pending.scrolled)
        for t,offset in ((12,-12),(16,40),(20,-32)):
            for when in (t-2,t-1):
                self.assertIsNone(pending.retry(s,when))
            self.assertEqual(pending.retry(s,t),(s.map_point(step)[0]+offset,origin[1]))
        different = shifted(350)
        x,y = different.locate(step.target)
        different.frame[y+10:y+38,x-112:x-44] = 60
        for t in (21,22,23,24):
            self.assertIsNone(pending.retry(different,t))
        for t in (26,27):
            self.assertIsNone(pending.retry(s,t))
        with self.assertRaisesRegex(InterruptedError,"5 次"):
            pending.retry(s,28)

    def test_clipped_map_card_requires_visible_lower_edge(self):
        page = self.frames[10].copy()
        step = next(s for s in STEPS if s.name == MAP)
        x,y = Screen(self.matcher,page).locate(step.target)
        page[255:455] = np.roll(page[255:455],89-x,axis=1)
        page[y+10:y+48,:90] = 40
        page[y+52:y+75,:90] = 190
        s = Screen(self.matcher,page)
        self.assertEqual(self.inspect(page)[0], MAP)
        self.assertEqual(s.map_point(step)[0],66)
        page[y+52:y+75,:90] = 40
        self.assertIsNone(self.inspect(page)[0])

    def test_action_key_only_when_button_visible(self):
        for t, expected in [(12,DETAIL), (21,FIGHT), (29,None), (62,None), (102,None), (104,None)]:
            screen = Screen(self.matcher,self.frames[t])
            self.assertEqual([s.name for s in STEPS if screen.has_action_key(s)],
                             [expected] if expected else [])

    def test_background_uses_key_for_challenge_and_formation(self):
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()), \
             patch("etheria_tool.game_window.Window") as window, patch("etheria_tool.game_window.enable_dpi"), \
             patch("etheria_tool.automation.maa_backend.LiveDevice") as live, \
             patch("etheria_tool.automation.maa_backend.Matcher", return_value=self.matcher), \
             patch("etheria_tool.automation.worker.sleep"), \
             patch("etheria_tool.automation.worker.EndCheck") as ending:
            device = live.return_value
            device.read.side_effect = [self.frames[t] for t in (12,12,21,21,62,62,21,21,29)]
            ending.return_value.check.return_value = "战斗失败"
            Run(Path(directory)).live(False,background=True)
            self.assertEqual(device.action_key.call_count, 3)
            self.assertEqual(device.click.call_count, 1)
            window.return_value.foreground.assert_not_called()

    def test_stage_must_be_new_and_selected(self):
        self.assertEqual(self.inspect(self.frames[161.4])[0], DETAIL)
        frame = self.frames[12].copy()
        frame[200:225,907:997] = 2
        self.assertEqual(self.inspect(frame), (None,None))
        self.assertEqual(self.inspect((self.frames[12] * .45).astype(np.uint8)), (None,None))

    def test_boss_needs_both_emblem_and_first_clear_reward(self):
        page = self.frames[12].copy()
        page[154:474,977:1060] = 30
        page[454:514,224:346] = 30
        for name,x,y in (("boss",976,183),("first_reward",271,475)):
            self.assertIsNone(self.inspect(page, MAP)[0])
            data = (BUNDLE/"image"/(name+".png")).read_bytes()
            patch_image = cv2.imdecode(np.frombuffer(data,np.uint8),1)
            h,w = patch_image.shape[:2]
            page[y:y+h,x:x+w] = patch_image
        for state in (START,MAP):
            self.assertEqual(self.inspect(page,state)[0],DETAIL)
        page[183:238,976:1036] = 30
        self.assertIsNone(self.inspect(page,MAP)[0])

    def test_chapter_screen_after_story_can_reach_next_fight(self):
        for start in (SKIP, REWARD, MAP, WIN_RETURN, BACK, CHAPTER_DONE, SLIDE):
            flow = Flow(STEPS)
            flow.state = start
            for i,(t,expected) in enumerate(((0,CHAPTER),(10,MAP),(12,DETAIL),(21,FIGHT))):
                screen = Screen(self.matcher,self.frames[t])
                self.assertIsNone(screen.intent(flow,2*i))
                self.assertEqual(screen.intent(flow,2*i+1)[0].name,expected)

    def test_clear_chapter_and_return_only_from_finished_map(self):
        def paste(frame, name, x, y):
            data = (BUNDLE/"image"/(name+".png")).read_bytes()
            img = cv2.imdecode(np.frombuffer(data,np.uint8),1)
            h,w = img.shape[:2]
            frame[y:y+h,x:x+w] = img
        done = np.zeros((720,1280,3),np.uint8)
        paste(done,"chapter_continue",575,648)
        self.assertIsNone(self.inspect(done,SKIP)[0])
        paste(done,"chapter_done",587,299)
        self.assertEqual(self.inspect(done,SKIP)[0], CHAPTER_DONE)
        page = self.frames[10].copy()
        paste(page,"boss_cleared",444,336)
        paste(page,"movie_cleared",830,339)
        self.assertEqual(self.inspect(page,CHAPTER_DONE)[0], MAP)
        page[302:357,527:821] = 150
        self.assertEqual(self.inspect(page,CHAPTER_DONE)[0], BACK)
        carousel = self.frames[0].copy()
        paste(carousel,"side_chapter",1058,298)
        self.assertEqual(self.inspect(carousel,BACK)[0], CHAPTER)
        carousel[199:304,744:889] = 140
        self.assertEqual(self.inspect(carousel,BACK)[0], SLIDE)

    def test_victory_and_low_energy(self):
        self.assertEqual(self.inspect(self.frames[62], FIGHT)[0], WIN)
        self.assertGreater(self.inspect(self.frames[62], FIGHT)[1][0], 1000)
        self.assertLess(self.inspect(self.frames[94], FIGHT)[1][0], 900)
        self.assertEqual(self.inspect(self.frames[62], WIN), (None,None))

    def test_result_without_continue_returns_to_new_node(self):
        frame = self.frames[62].copy()
        for name,x,y in (("result_stats",85,617),("result_drop",1117,414)):
            template = cv2.imdecode(np.frombuffer((BUNDLE/"image"/(name+".png")).read_bytes(),
                                                  np.uint8),cv2.IMREAD_COLOR)
            h,w = template.shape[:2]
            frame[y:y+h,x:x+w] = template
        self.assertEqual(self.inspect(frame, FIGHT)[0], WIN)
        frame[560:656,972:1218] = 25
        for state in (START,FIGHT):
            self.assertEqual(self.inspect(frame,state), (WIN_RETURN,(963,569)))
        screen = Screen(self.matcher, frame)
        step = next(s for s in STEPS if s.name == WIN_RETURN)
        pending = PendingClick(step, (963,569), 0)
        for t in (1,2,4):
            point = pending.retry(screen,t)
        self.assertEqual(point, (963,569))
        self.assertIsNone(pending.retry(Screen(self.matcher,self.frames[10]),5))
        self.assertTrue(pending.left)
        self.assertEqual(self.inspect(frame, WIN_RETURN), (None,None))
        self.assertEqual(self.inspect(self.frames[10], WIN_RETURN)[0], MAP)
        self.assertEqual(self.inspect(self.frames[154], WIN_RETURN)[0], SKIP)
        self.assertEqual(self.inspect((frame*.45).astype(np.uint8), FIGHT), (None,None))
        frame[250:450,:370] = 25
        self.assertEqual(self.inspect(frame, FIGHT), (None,None))

    def test_resume_low_stamina_with_variable_text_spacing(self):
        page = self.frames[102].copy()
        page[320:380,650:820] = np.roll(page[320:380,650:820], -3, axis=1)
        for state in (START,DETAIL,WIN):
            self.assertEqual(self.inspect(page,state)[0], REFILL)
        for left,right in [(457,640),(658,825)]:
            missing = page.copy()
            missing[320:380,left:right] = 200
            self.assertEqual(self.inspect(missing), (None,None))
        self.assertIsNone(self.inspect(self.frames[104],START)[1])

    def test_no_diamonds_or_unknown_quantity(self):
        self.assertEqual(self.inspect(self.frames[102], DETAIL)[0], REFILL)
        for t in (104, 105.2):
            for image in (self.frames[t], cv2.resize(self.frames[t][16:704], (1332,720))):
                label, point = self.inspect(image, REFILL)
                if t == 104:
                    self.assertEqual(label, POTION)
                else:
                    self.assertIn("晶钻", label)
                    self.assertIsNone(point)
                self.assertIsNone(self.inspect(image, WIN)[1])
                self.assertIsNone(self.inspect(image, REFILL, allow=False)[1])
        image = self.frames[104].copy()
        image[375:398,669:686] = 201
        self.assertIsNone(self.inspect(image, REFILL)[1])

    def test_client_refill_cost_requires_all_parts_and_single_selection(self):
        frame = self.frames[104].copy()
        frame[429:489,474:816] = 210
        for i in range(3):
            raw = (BUNDLE/"image"/f"cost_part{i}.png").read_bytes()
            frame[444:473,500+90*i:590+90*i] = cv2.imdecode(np.frombuffer(raw,np.uint8),1)
        self.assertEqual(self.inspect(frame, REFILL)[0], POTION)
        for x in (500,590,680):
            changed = frame.copy()
            changed[444:473,x:x+90] = 210
            self.assertIsNone(self.inspect(changed, REFILL)[1])
        changed = frame.copy()
        changed[374:399,666:688] = 210
        cv2.putText(changed,"2",(667,394),cv2.FONT_HERSHEY_SIMPLEX,.6,(25,25,25),2)
        self.assertIsNone(self.inspect(changed, REFILL)[1])
        changed = frame.copy()
        changed[200:360] = self.frames[105.2][200:360]
        self.assertIsNone(self.inspect(changed, REFILL)[1])

    def test_resume_refill_requires_opt_in_and_only_confirms_once(self):
        for allow in (False,True):
            with TemporaryDirectory() as directory, redirect_stdout(StringIO()), \
                 patch("etheria_tool.game_window.Window"), patch("etheria_tool.game_window.enable_dpi"), \
                 patch("etheria_tool.automation.maa_backend.LiveDevice") as live, \
                 patch("etheria_tool.automation.maa_backend.Matcher", return_value=self.matcher), \
                 patch("etheria_tool.automation.worker.sleep"):
                device = live.return_value
                device.read.side_effect = [self.frames[t] for t in
                    (102,102,104,104,104,104,104,106.6,106.6,100,100,102,102)]
                with self.assertRaisesRegex(InterruptedError,"体力不足"):
                    Run(Path(directory),allow_item=allow).live(False,background=True)
                self.assertEqual(device.confirmed_click.call_count, 3 if allow else 0)
                device.click.assert_not_called()

    def test_story_and_rewards(self):
        self.assertEqual(self.inspect(self.frames[106.6], POTION)[0], REWARD)
        self.assertEqual(self.inspect(self.frames[154], MAP)[0], SKIP)
        self.assertEqual(self.inspect(self.frames[157], SKIP)[0], REWARD)

    def test_skip_can_reacquire_after_cut_only_after_three_matches(self):
        step = next(s for s in STEPS if s.name == SKIP)
        screen = Screen(self.matcher,self.frames[154])
        point = screen.retry_point(step)
        self.assertTrue(point)
        pending = PendingClick(step,point,0)
        self.assertIsNone(pending.retry(screen,1))
        self.assertIsNone(pending.retry(Screen(self.matcher,self.frames[29]),2))
        self.assertIsNone(pending.retry(screen,4))
        self.assertIsNone(pending.retry(screen,5))
        self.assertEqual(pending.retry(screen,6), point)

    def test_background_reward_resumes_with_mouse(self):
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()), \
             patch("etheria_tool.game_window.Window"), patch("etheria_tool.game_window.enable_dpi"), \
             patch("etheria_tool.automation.maa_backend.LiveDevice") as live, \
             patch("etheria_tool.automation.maa_backend.Matcher", return_value=self.matcher), \
             patch("etheria_tool.automation.worker.sleep"), \
             patch("etheria_tool.automation.worker.EndCheck") as ending:
            device = live.return_value
            device.read.side_effect = [self.frames[t] for t in (157,157,10,10,12,12,21,21,29)]
            ending.return_value.check.return_value = "战斗失败"
            Run(Path(directory)).live(False,background=True)
            device.dismiss_result.assert_not_called()
            self.assertEqual(device.confirmed_click.call_count, 2)
            device.click.assert_not_called()
            self.assertEqual(device.action_key.call_count, 2)

    def test_retry_challenge_only_while_same_stage_visible(self):
        step = next(s for s in STEPS if s.name == DETAIL)
        s = Screen(self.matcher, self.frames[12])
        pending = PendingClick(step, s.retry_point(step), 0, s.stage_label())
        self.assertTrue(pending.origin)
        for t in (1,2):
            self.assertIsNone(pending.retry(s, t))
        self.assertIsNotNone(pending.retry(s, 3.5))
        self.assertIsNone(pending.retry(Screen(self.matcher, self.frames[102]), 5))
        self.assertTrue(pending.left)
        for t in (6,7,8,9):
            self.assertIsNone(pending.retry(s, t))
        changed = PendingClick(step, s.retry_point(step), 0, s.stage_label())
        self.assertIsNone(changed.retry(Screen(self.matcher, self.frames[161.4]), 4))
        self.assertTrue(changed.left)

    def test_exchange_and_continue_never_retried(self):
        for step in STEPS:
            if step.name not in (WIN, POTION, REFILL):
                continue
            pending = PendingClick(step,(60,70),0)
            for i in range(10):
                self.assertIsNone(pending.retry(None,i))

    def test_navigation_retries_unchanged_map_then_stops_before_challenge(self):
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()), \
             patch("etheria_tool.game_window.Window"), patch("etheria_tool.game_window.enable_dpi"), \
             patch("etheria_tool.automation.maa_backend.LiveDevice") as live, \
             patch("etheria_tool.automation.maa_backend.Matcher", return_value=self.matcher), \
             patch("etheria_tool.automation.worker.sleep"), \
             patch("etheria_tool.automation.worker.monotonic", side_effect=iter(i*.25 for i in range(100))):
            device = live.return_value
            device.read.side_effect = [self.frames[t] for t in (10,10,10,10,10,10,12,12)]
            Run(Path(directory)).live(False, navigate=True)
            self.assertEqual(device.click.call_count, 2)
            for call in device.click.call_args_list:
                self.assertTrue(call.kwargs["map_card"])
            self.assertTrue((Path(directory)/"arrival.png").exists())

    def test_fresh_frame_can_veto_confirmation(self):
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()), \
             patch("etheria_tool.game_window.Window"), patch("etheria_tool.game_window.enable_dpi"), \
             patch("etheria_tool.automation.maa_backend.LiveDevice") as live, \
             patch("etheria_tool.automation.maa_backend.Matcher", return_value=self.matcher), \
             patch("etheria_tool.automation.worker.sleep"):
            device = live.return_value
            # A manual change to diamonds on the final refresh must prevent
            # confirmation even after two matching item frames.
            device.read.side_effect = [self.frames[t] for t in (100,100,102,102,104,104,105.2)]
            with self.assertRaisesRegex(InterruptedError, "未兑换"):
                Run(Path(directory), allow_item=True).live(False)
            self.assertEqual(device.click.call_count, 2)

    def test_win_continues_until_defeat(self):
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()), \
             patch("etheria_tool.game_window.Window"), patch("etheria_tool.game_window.enable_dpi"), \
             patch("etheria_tool.automation.maa_backend.LiveDevice") as live, \
             patch("etheria_tool.automation.maa_backend.Matcher", return_value=self.matcher), \
             patch("etheria_tool.automation.worker.sleep"), \
             patch("etheria_tool.automation.worker.EndCheck") as ending:
            device = live.return_value
            device.read.side_effect = [self.frames[t] for t in (0,0,10,10,12,12,21,21,62,62,21,21,29)]
            ending.return_value.check.return_value = "战斗失败"
            Run(Path(directory)).live(False)
            self.assertEqual(device.click.call_count, 6)
            self.assertIn("战斗失败", (Path(directory)/"run.log").read_text(encoding="utf8"))
