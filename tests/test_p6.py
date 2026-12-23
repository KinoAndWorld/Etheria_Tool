from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from etheria_tool.replay import group_actions, icon_events, classify
from etheria_tool.replay_review import ROOT, save, compare, suggested_day, analyze, archive


class ReplayTests(unittest.TestCase):
    names=["美梦俱乐部","R.C.S"]

    def test_group_and_ignore_one_frame(self):
        key=(0,0,"月夜见")
        samples=[(t,key,.84,cd) for t,cd in [(1,(0,4)),(1.2,(0,4)),(3,(0,4)),(3.2,(0,4)),
                                             (6,(4,2)),(6.1,(4,2)),(7,(0,0))]]
        events=group_actions(samples,self.names)
        self.assertEqual([e["value"] for e in events],["S3","S2"])
        self.assertEqual(classify("米娅",(0,0),(0,0)),"S1?")
        self.assertEqual(classify("米娅",(4,4),(0,0)),"待核")

    def test_status_intervals(self):
        bank={(0,i,n):None for i,n in enumerate(["月夜见","凌罗","荼蘼","丹弗里"])}
        rows=[(20,[1]*4),(20.1,[1]*4),(20.3,[1,0,1,1]),(21.7,[0,1,0,0])]
        events=icon_events(rows,bank)
        self.assertEqual(len(events),4)
        self.assertEqual(events[1]["end"],20.1)
        self.assertEqual(events[0]["end"],20.3)

    def test_date(self):
        days=["2026-12-15","2026-12-14"]
        self.assertEqual(suggested_day(Path("1214-银行.mp4"),days),days[1])
        self.assertEqual(suggested_day(Path("12-14_美梦.mp4"),days),days[1])

    def test_cache_preserves_user_corrections(self):
        with TemporaryDirectory() as f,patch("etheria_tool.replay_review.ROOT",Path(f)):
            path=Path(f)/"x.mp4"
            path.write_bytes(b"test")
            folder=Path(f)/"2026-12-14"
            folder.mkdir()
            (folder/"roster.md").write_text("test")
            dest=archive(path,folder,self.names)
            data=dict(teams=self.names,comparison="ok",date=folder.name,events=[
                dict(time=2,frame=2,kind="暴击",hero="",value="7663",original="7034",note="",verified=True)])
            save(dest,data)
            self.assertEqual(analyze(path,folder,self.names,None,None)[1],data)
            self.assertNotEqual(dest,archive(path,folder,list(reversed(self.names))))
            self.assertIn("已确认",(dest/"时间线.md").read_text(encoding="utf8"))

    def test_unknown_breaks_prefix(self):
        events=[dict(kind="行动",side=0,hero="月夜见",value="S1?")]
        self.assertIn("未确认",compare(None,self.names,events))

    def test_real_clip_when_available(self):
        path=ROOT/"复盘/12-14_美梦 vs RCS.mp4"
        if not path.is_file():
            self.skipTest("local replay not installed")
        from etheria_tool.replay import scan
        events=scan(path,ROOT/"predictions/2026-12-14",self.names,limit=23)
        actions=[e["hero"]+e["value"] for e in events if e["kind"]=="行动"]
        self.assertEqual(actions[:5],["月夜见S3","荼蘼S3","米娅S2","丹弗里S3","拿鹤S3"])
        frozen={e["hero"] for e in events if e["kind"]=="状态" and e["time"]<=20<=e["end"]}
        self.assertEqual(frozen,{"月夜见","凌罗","荼蘼","丹弗里"})
        self.assertTrue(any(e["kind"]=="暴击" and e["value"]=="760" for e in events))
