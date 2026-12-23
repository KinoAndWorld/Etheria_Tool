"""Offline HUD recognition. Events are candidates, never automatic rule changes."""
from collections import Counter
from pathlib import Path
import json
import re
import math

import cv2
import numpy as np
from PIL import Image

from battle_data import HEROES
from .vision import Vision, HERO_X, ASSETS, normalize

HUD = Path(__file__).with_name("replay_hud.npz")


def portraits(folder, names):
    data = json.loads((folder/"simulation.json").read_text(encoding="utf-8-sig"))
    vision = Vision.__new__(Vision)
    with np.load(ASSETS) as atlas:
        vision.templates = dict(atlas)
    bank = {}
    teams = data.get("daily_capture", {}).get("teams", [])
    for side, name in enumerate(names):
        team = next((t for t in teams if t["name"] == name), None)
        if not team or len(team["rows"]) != 4 or not team.get("image"):
            raise ValueError(f"{name} 缺少当日阵容截图，请选有完整采集记录的日期。")
        with Image.open(folder/Path(team["image"]).name) as im:
            view = vision.view(normalize(im), "panel")
        if not view:
            raise ValueError(f"{name} 阵容截图未能定位。")
        for i,(x,r) in enumerate(zip(HERO_X,team["rows"])):
            face = np.array(view.crop((x-51,236,x-20,267)))[:,:,::-1]
            bank[side,i,r["name"]] = cv2.resize(face,(40,40))
    return bank


def match(im, tpl):
    score, xy = cv2.minMaxLoc(cv2.matchTemplate(im, tpl, cv2.TM_CCOEFF_NORMED))[1::2]
    return score, xy


def align(x, hud):
    # Q and E stay a known distance apart even when a video has black margins.
    q, (u,v) = match(x[525:665,895:1050],hud["q"])
    e, (r,s) = match(x[525:665,1080:1240],hud["e"])
    scale = (185+r-u)/183
    if min(q,e)<.65 or abs(v-s)>3 or not .80<scale<1.23:
        return None
    return 895+u,525+v,scale


def sample(x, layout, x1,y1,x2,y2, left=False):
    u,v,k = layout
    x0 = 1280-u if left else u
    anchor = 324 if left else 956
    y0 = 720-v if left else v
    top = 140 if left else 580
    a,b = round(x0+(x1-anchor)*k),round(y0+(y1-top)*k)
    w,h = x2-x1,y2-y1
    crop = x[max(0,b):b+round(h*k),max(0,a):a+round(w*k)]
    return cv2.resize(crop,(w,h)) if crop.size else np.zeros((h,w,3),np.uint8)


def read_actor(patch, bank):
    # Border color disambiguates mirror matches.
    ring = np.zeros(patch.shape[:2],np.uint8)
    cv2.circle(ring,(36,36),32,255,4)
    b,_,r,_ = cv2.mean(patch,mask=ring)
    scores = []
    for key,face in bank.items():
        score = match(patch[1:54,13:67],face)[0]
        if any(k[0]!=key[0] and k[2]==key[2] for k in bank):
            if (key[0]==0 and r>b) or (key[0]==1 and b>=r):
                continue
        scores.append((score,key))
    scores.sort(reverse=True)
    score, key = scores[0]
    return (key,score) if score>=.57 and score-scores[1][0]>.035 else (None,score)


def cooldown(patch,hud):
    score,n = max((match(patch,hud[f"cd{i}"])[0],i) for i in range(1,5))
    return n if score>.78 else 0


def classify(hero, counts, previous):
    choices = []
    for slot,cd in enumerate(counts,2):
        s = HEROES[hero].skills[slot-1]
        if cd and not s.passive and (cd==s.cd or cd>previous[slot-2]):
            choices.append(slot)
    if len(choices)==1:
        return f"S{choices[0]}"
    return "待核" if choices else "S1?"


def group_actions(samples, names):
    groups = []
    for row in samples:
        t,key,score,cd = row
        if not groups or key!=groups[-1][-1][1] or t-groups[-1][-1][0]>.72:
            groups.append([])
        groups[-1].append(row)
    history,events = {},[]
    for group in groups:
        if len(group)<2:
            continue
        side,_,hero = key = group[0][1]
        values = [Counter(row[3][j] for row in group if row[3][j]) for j in (0,1)]
        cds = tuple(c.most_common(1)[0][0] if c else 0 for c in values)
        slot = classify(hero,cds,history.get(key,(0,0)))
        if (events and events[-1]["side"]==side and events[-1]["hero"]==hero
                and slot in ("S2","S3") and history.get(key)==cds and events[-1]["value"]==slot):
            continue
        history[key] = cds
        best = max(group,key=lambda row:(row[3]==cds,row[2]))
        events.append(dict(time=group[0][0],frame=best[0],kind="行动",side=side,hero=hero,value=slot,
                           note=f"{names[side]} · W/E 冷却 {cds[0] or '–'}/{cds[1] or '–'} · 头像 {best[2]:.2f}"))
    return events


def read_names(path):
    from .vision import team_name
    cap=cv2.VideoCapture(str(path))
    try:
        vision=Vision()
        for sec in (8,3,15):
            cap.set(cv2.CAP_PROP_POS_MSEC,sec*1000)
            ok,x=cap.read()
            if not ok:
                continue
            im=Image.fromarray(cv2.resize(x,(1280,720))[:,:,::-1])
            for y in (33,14):
                names=[team_name(vision.line(im.crop((a,y,b,y+31)))[0])
                       for a,b in ((354,509),(771,923))]
                if all(names) and names[0]!=names[1]:
                    return names
        return ["",""]
    finally:
        cap.release()


def icon_events(rows, bank):
    events=[]
    for i in range(4):
        hero = next(k[2] for k in bank if k[:2]==(0,i))
        groups=[]
        for t,scores in rows:
            if scores[i]<.84:
                continue
            if not groups or t-groups[-1][-1][0]>.41:
                groups.append([])
            groups[-1].append((t,scores[i]))
        for hits in groups:
            if len(hits)<2:
                continue
            start,end=hits[0][0],hits[-1][0]
            events.append(dict(time=start,frame=max(hits,key=lambda x:x[1])[0],hero=hero,side=0,
                               kind="状态",value="冰冻",end=end,note=f"蓝方第{i+1}行 · 图标可见至 {end:.2f}s"))
    return events


def bursts(x,hud):
    # Look for the burst mark at the left of a critical number, then check in color.
    area=x[80:555,175:1130]
    small=cv2.resize(cv2.cvtColor(area,cv2.COLOR_BGR2GRAY),None,fx=.5,fy=.5)
    for f in (19,26):
        mark=cv2.resize(hud["burst"],(f,f))
        ref=cv2.resize(cv2.cvtColor(mark,cv2.COLOR_BGR2GRAY),(round(f/2),round(f/2)))
        response=cv2.matchTemplate(small,ref,cv2.TM_CCOEFF_NORMED)
        for _ in range(4):
            score,(u,v)=cv2.minMaxLoc(response)[1::2]
            if score<.67:
                break
            cv2.circle(response,(u,v),10,0,-1)
            left,top=175+2*u-4,80+2*v-4
            confidence,(dx,dy)=match(x[top:top+f+9,left:left+f+9],mark)
            if confidence<.71:
                continue
            a,b=left+dx+f,top+dy+f
            crop=x[b-int(1.24*f):b+2,a-1:a+int(3.6*f)]
            blue,green,red=cv2.split(crop.astype(np.int16))
            if np.mean((red>145)&(green+40<red)&(blue>green))<.055:
                continue
            yield confidence,a,b,crop


def read_damage(vision, candidates, stop=lambda:False):
    accepted=[]
    for t,score,a,b,crop in sorted(candidates,key=lambda r:-r[1]):
        if stop():
            raise InterruptedError
        if any(abs(t-e["time"])<.48 and abs(a-e["x"])<35 and abs(b-e["y"])<65 and score<.79 for e in accepted):
            continue
        txt,conf=vision.line(Image.fromarray(crop[:,:,::-1]))
        if not re.fullmatch(r"\d{3,5}",txt) or conf<.72 or txt.startswith("0"):
            continue
        if any(abs(t-e["time"])<.85 and abs(a-e["x"])<75 and (e["value"] in txt or txt in e["value"]) and abs(b-e["y"])<65 for e in accepted):
            continue
        accepted.append(dict(time=t,frame=t,kind="暴击",hero="",value=txt,x=a,y=b,
                             note=f"OCR {conf:.2f} · 归属待核"))
    return accepted


def scan(path, folder, names, status=lambda s:None, stop=lambda:False, limit=None):
    if names[0]==names[1]:
        raise ValueError("请选择两个不同的队伍。")
    bank=portraits(folder,names)
    with np.load(HUD) as data:
        hud=dict(data)
    cap=cv2.VideoCapture(str(path))
    try:
        fps=cap.get(cv2.CAP_PROP_FPS)
        total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not cap.isOpened() or not math.isfinite(fps) or fps<=0 or total<=0:
            raise ValueError("录像打不开或没有有效帧率。")
        if limit:
            total=min(total,round(limit*fps))
        stride=max(1,round(fps/8))
        samples,icons,damage=[],[],[]
        layout=None
        for i in range(total):
            if stop():
                raise InterruptedError
            if not cap.grab():
                if total-i>max(fps, total*.01):
                    raise ValueError("录像中途解码失败，请检查文件。")
                break
            if i%stride:
                continue
            ok,x=cap.retrieve()
            if not ok:
                continue
            t=round(i/fps,3)
            if i%(stride*16)==0:
                status(f"读取画面 {t:.1f} / {total/fps:.1f} 秒")
            x=cv2.resize(x,(1280,720))
            pos=align(x,hud)
            if pos:
                key,score=read_actor(sample(x,pos,855,577,928,650),bank)
                if key:
                    cd=tuple(cooldown(sample(x,pos,u-16,592,u+16,632),hud) for u in (1081,1172))
                    samples.append((t,key,score,cd))
            if pos:
                layout=pos
            if layout:
                scores=[]
                for y in (72,116,160,204):
                    patch=sample(x,layout,145,y-15,258,y+15,True)
                    scores.append(max(match(patch,hud[k])[0] for k in ("ice","ice2")))
                icons.append((t,scores))
            for score,a,b,crop in bursts(x,hud):
                damage.append((t,score,a,b,crop.copy()))
        events=group_actions(samples,names)
        if not events:
            raise ValueError("没有识别到行动。请核对日期、对阵和画面是否包含完整的技能栏。")
        events.extend(icon_events(icons,bank))
        if damage:
            status(f"核对 {len(damage)} 个暴击画面")
            vision=Vision()
            events.extend(read_damage(vision,damage,stop))
        return sorted(events,key=lambda e:e["time"])
    finally:
        cap.release()
