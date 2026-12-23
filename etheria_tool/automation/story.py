"""Normal main campaign. Regions are in the 1280 x 720 recording, not desktop pixels."""

from pathlib import Path

from .flow import Anchor, Step


BUNDLE = Path(__file__).with_name("story_assets")
START = "大厅起点"
LOBBY = "打开大厅主线卡片"
CHAPTER = "打开新章节"
CHAPTER_DONE = "领取章节完成奖励"
BACK = "从已完成地图返回章节列表"
SLIDE = "左滑至下一章"
MAP = "进入 NEW 节点"
DETAIL = "前往挑战"
FIGHT = "满编出战"
WIN = "胜利后继续战斗"
WIN_RETURN = "胜利后点击空白处返回"
SKIP = "跳过剧情"
REWARD = "关闭奖励"
REFILL = "打开稳定值兑换"
POTION = "使用 1 个精神稳定剂"
DISMISS_PAGES = (WIN_RETURN, REWARD, CHAPTER_DONE)
BACKGROUND_RETRIES = (BACK, SLIDE, CHAPTER, DETAIL, FIGHT, SKIP, *DISMISS_PAGES)


def mark(name, x, y, w, h, confidence=.82):
    return Anchor(name + ".png", (x,y,w,h), confidence)


EXCHANGE = mark("exchange", 560, 92, 160, 70)
HERO_STATS = mark("hero_stats", 0, 230, 1280, 474, .84)
HERO_SHELL = mark("hero_shell", 0, 230, 1280, 474, .83)
ITEM = mark("item", 507, 236, 106, 104, .87)
CHECK = mark("selected", 578, 232, 54, 50, .86)
ONE = mark("one", 580, 358, 120, 56, .84)
SINGLE = mark("single", 663, 368, 28, 37, .88)
MINIMUM = mark("minimum", 472, 381, 83, 61, .86)
ITEM_TEXT = mark("item_text", 474, 429, 342, 60, .8)
ITEM_COST_PARTS = tuple(mark(f"cost_part{i}", 488+90*i, 432, 116, 54, .88) for i in range(3))
DIAMONDS = mark("diamonds", 420, 426, 440, 65)
DIAMOND_CHECKED = mark("diamond_checked", 723, 226, 64, 72)
FRESH = mark("fresh", 977, 154, 83, 320, .75)
BOSS = mark("boss", 927, 154, 180, 116, .8)
FIRST_REWARD = mark("first_reward", 224, 454, 122, 60, .84)
AGAIN = mark("again", 972, 570, 246, 96, .76)
FOUR = mark("four", 162, 460, 172, 66, .78)
F_KEYS = {
    DETAIL: mark("hotkey_f", 855, 488, 78, 70, .77),
    FIGHT: mark("hotkey_f", 956, 559, 230, 83, .77),
}
ALTERNATIVES = {
    "go.png": (mark("arrow", 980, 476, 90, 78, .78), (-55, 0)),
    "enemy.png": (mark("cost", 915, 450, 90, 68, .77), (0, 0)),
    "prize.png": (mark("gift", 210, 256, 127, 112, .76), (0, 0)),
    "mode.png": (mark("mode_icon", 84, 80, 204, 132, .74), (0, 0)),
    "tab.png": (mark("tab_icon", 100, 620, 235, 96, .78), (0, 0)),
    "skip.png": (mark("skip_icon", 1020, 20, 250, 86, .82), (0, 0)),
}
VICTORY_MARKS = (mark("win", 0, 256, 368, 173, .76), mark("duration", 0, 362, 227, 88, .73))
RESULT_STATS = mark("result_stats", 0, 565, 242, 142, .81)
DEFEAT_MARKS = (mark("defeat_cn", 427, 250, 426, 163, .88),
                mark("defeat_en", 507, 349, 276, 90, .8))
CHAPTER_BADGE = mark("chapter", 744, 199, 145, 105, .75)
SIDE_CARD = mark("side_chapter", 957, 251, 226, 101, .77)
CHAPTER_MARKS = (mark("tab", 119, 634, 219, 82), mark("mode", 6, 80, 222, 140))
MAP_BADGE = mark("node", 0, 255, 1280, 200, .72)
FINAL_BOSS = mark("boss_cleared", 292, 286, 332, 135, .84)
# Shape detectors handled by Screen, without Maa image templates.
LOBBY_CARD = Anchor("layout:story-card", (855, 452, 425, 163))
LOBBY_BAR = Anchor("layout:menu-row", (390, 605, 890, 104))
STEPS = (
    Step(LOBBY, LOBBY_CARD, (LOBBY_BAR,), (START, CHAPTER_DONE, REWARD)),
    Step(CHAPTER_DONE, mark("chapter_continue", 530, 614, 220, 83, .78),
         (mark("chapter_done", 550, 265, 180, 100, .82),),
         (START, WIN, WIN_RETURN, REWARD, SKIP, MAP, FIGHT), offset=(0,-76), timeout=60),
    Step(BACK, mark("back", 0, 19, 187, 74),
         (mark("chat", 0, 580, 192, 125), FINAL_BOSS, mark("movie_cleared",685,286,336,135,.84)),
         (START, CHAPTER_DONE, SKIP, REWARD, WIN_RETURN), timeout=40),
    Step(SLIDE, SIDE_CARD, CHAPTER_MARKS, (BACK, START, CHAPTER_DONE, LOBBY), offset=(-285,63), timeout=35),
    Step(CHAPTER, CHAPTER_BADGE, CHAPTER_MARKS,
         (START, LOBBY, WIN, WIN_RETURN, REWARD, SKIP, MAP, CHAPTER_DONE, BACK, SLIDE), timeout=45, offset=(-170, 98)),
    Step(MAP, MAP_BADGE,
         (mark("back", 0, 19, 187, 74), mark("chat", 0, 580, 192, 125)),
         (START, LOBBY, CHAPTER, WIN, WIN_RETURN, REWARD, SKIP, CHAPTER_DONE, SLIDE), timeout=35, offset=(-58, 24)),
    Step(DETAIL, mark("go", 858, 474, 226, 95, .76),
         (mark("enemy", 458, 403, 155, 84), mark("prize", 188, 402, 168, 80), FRESH),
         (START, LOBBY, MAP, REWARD, WIN, WIN_RETURN, CHAPTER, CHAPTER_DONE), timeout=50),
    Step(FIGHT, mark("fight", 988, 560, 280, 133, .77),
         (mark("formation", 77, 449, 225, 80, .71), mark("full", 167, 466, 166, 54, .82),
          mark("swords", 976, 479, 302, 179, .72)),
         (START, DETAIL, WIN, REWARD), timeout=300, offset=(0,-32)),
    Step(WIN, AGAIN, VICTORY_MARKS, (FIGHT,), timeout=60, victory=True),
    Step(WIN_RETURN, RESULT_STATS, (*VICTORY_MARKS, mark("result_drop", 976, 372, 304, 110, .8)),
         (START, FIGHT), timeout=60, victory=True, offset=(847, -73)),
    Step(REFILL, mark("refill", 664, 391, 230, 104),
         (mark("low_prefix", 457, 318, 197, 64, .78),
          mark("low_question", 628, 318, 197, 64, .78),
          mark("prompt", 536, 205, 204, 91)),
         (START, DETAIL, WIN)),
    Step(POTION, mark("accept", 573, 513, 137, 117, .85),
         (EXCHANGE, ITEM, CHECK, ONE, SINGLE, MINIMUM, ITEM_TEXT), (REFILL,)),
    Step(SKIP, mark("skip", 1030, 20, 248, 98, .77),
         (mark("eye", 26, 17, 209, 78, .74), mark("dialog", 0, 17, 156, 77, .74)),
         (START, MAP, LOBBY, CHAPTER, WIN, WIN_RETURN, DETAIL, REWARD, CHAPTER_DONE), timeout=60),
    Step(REWARD, mark("close", 510, 557, 260, 102, .76),
         (mark("obtained", 525, 92, 226, 110, .77),), (SKIP, POTION, WIN, WIN_RETURN, MAP, DETAIL, START, CHAPTER_DONE),
         offset=(0,-76)),
)

ASSETS = {a.file for step in STEPS for a in (step.target, *step.guards) if a.file.endswith(".png")}
ASSETS.update(a.file for a,_ in ALTERNATIVES.values())
ASSETS.update(a.file for a in (DIAMONDS, DIAMOND_CHECKED, FOUR, BOSS, FIRST_REWARD))
ASSETS.update(a.file for a in F_KEYS.values())
ASSETS.update(a.file for a in ITEM_COST_PARTS)
ASSETS.update(a.file for a in DEFEAT_MARKS)
ASSETS.update(a.file for a in (HERO_STATS, HERO_SHELL))
READY = all((BUNDLE / "image" / name).is_file() for name in ASSETS)
