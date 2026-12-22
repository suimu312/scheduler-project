"""可复用网页渲染内核（Page Kit）。

设计目标：把"美化"从某个写死的 HTML，变成可复用的确定性能力。
三样东西彻底分离：
  - 内容 content：由需求/规格填充，任意业务归一化到统一内容模型
  - 主题 theme：CSS 固化在代码里，模型碰不到（目前 dreamy-journal 水彩手账）
  - 原型 archetype：区块布局固化在代码里（journal 叙事流 / gallery 画廊）

模型只产出规格（枚举值 + 内容），程序确定性渲染；非法主题/原型直接拒绝。
同一主题 + 不同内容 -> 不同页面但同样精美，这才是"适配所有内容"的骨架。
"""
from __future__ import annotations

import argparse
import html as _html
import json
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# 主题皮肤（CSS 固化）。换主题 = 换这里一段，内容层完全不用动。
# dreamy-journal：水彩渐变 + 手账拼贴（倾斜卡/胶带/花瓣/拍立得/手写体）
# ---------------------------------------------------------------------------
DREAMY_JOURNAL_CSS = r'''/* theme: dreamy-journal —— 视觉资产，程序固化，不随内容变化 */
:root{
  --ink:#4a4668; --ink-soft:#8b86a6; --violet:#8b7fc4; --pink:#e3a6c0; --sea:#8fc9dd;
  --paper:rgba(255,255,255,.6); --line:rgba(255,255,255,.78);
  --serif:Georgia,"Songti SC","Noto Serif CJK SC",serif;
  --hand:"Segoe Script","Bradley Hand","STXingkai",cursive;
  --sans:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:var(--sans);color:var(--ink);min-height:100vh;position:relative;overflow-x:hidden;
  background:
    radial-gradient(1000px 560px at 14% 4%, rgba(255,255,255,.96), transparent 58%),
    radial-gradient(820px 520px at 86% 12%, rgba(214,224,246,.9), transparent 60%),
    radial-gradient(900px 640px at 50% 106%, rgba(246,220,232,.85), transparent 60%),
    linear-gradient(158deg,#eaf2fb 0%,#e6e6f6 44%,#f7e9f0 100%);
  background-attachment:fixed}
svg.sprite{position:absolute;width:0;height:0;overflow:hidden}
.ico{width:1em;height:1em;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round;vertical-align:-.15em}
.drift{position:fixed;inset:0;pointer-events:none;z-index:0;overflow:hidden}
.petal{position:absolute;border-radius:60% 10% 60% 10%;opacity:.5;animation:float 9s ease-in-out infinite}
.petal.p1{width:16px;height:16px;left:8%;top:22%;background:rgba(227,166,192,.7);animation-delay:0s}
.petal.p2{width:12px;height:12px;right:14%;top:30%;background:rgba(139,127,196,.55);animation-delay:1.6s}
.petal.p3{width:20px;height:20px;left:52%;bottom:14%;background:rgba(143,201,221,.5);animation-delay:3.2s}
.petal.p4{width:11px;height:11px;right:5%;bottom:26%;background:rgba(227,166,192,.65);animation-delay:4.5s}
.petal.p5{width:9px;height:9px;left:31%;top:64%;background:rgba(139,127,196,.5);animation-delay:2.4s}
.mote{position:absolute;width:6px;height:6px;border-radius:50%;background:rgba(255,255,255,.9);box-shadow:0 0 12px 3px rgba(255,240,210,.7);animation:twinkle 5s ease-in-out infinite}
.mote.m1{left:18%;top:12%;animation-delay:.5s}
.mote.m2{right:22%;bottom:18%;animation-delay:2s}
@keyframes float{0%,100%{transform:translateY(0) rotate(0)}50%{transform:translateY(-18px) rotate(40deg)}}
@keyframes twinkle{0%,100%{opacity:.25;transform:scale(.8)}50%{opacity:1;transform:scale(1.25)}}
.shell{position:relative;z-index:1;max-width:1220px;margin:0 auto;padding:26px 26px 70px;display:grid;grid-template-columns:60px minmax(0,1fr) 250px;gap:22px;align-items:start}
.rail{position:sticky;top:26px;display:flex;flex-direction:column;gap:8px;align-items:center;
  background:var(--paper);backdrop-filter:blur(16px);border:1px solid var(--line);border-radius:26px 22px 28px 20px;padding:14px 0;
  box-shadow:0 12px 30px rgba(120,120,170,.14)}
.ricon{width:42px;height:42px;border-radius:14px;display:grid;place-items:center;background:transparent;border:0;
  cursor:pointer;color:var(--ink-soft);font-size:18px;transition:transform .25s ease,background .25s ease}
.ricon:hover{transform:translateY(-2px) rotate(-6deg)}
.ricon.on{background:linear-gradient(145deg,#cdbfe8,#e6bdd2);color:#fff;box-shadow:0 8px 18px rgba(150,125,190,.35)}
.main{min-width:0}
.pillnav{display:inline-flex;gap:3px;padding:5px;border:1px solid rgba(255,255,255,.85);background:rgba(255,255,255,.5);
  backdrop-filter:blur(12px);border-radius:999px;margin-bottom:24px;box-shadow:0 6px 20px rgba(120,120,170,.1)}
.pillnav a{padding:8px 22px;border-radius:999px;font-size:12px;color:var(--ink-soft);text-decoration:none;letter-spacing:.06em;cursor:pointer}
.pillnav a.on{background:#fff;color:var(--ink);box-shadow:0 3px 10px rgba(120,120,170,.14)}
.banner{position:relative;height:320px;border-radius:26px 24px 22px 28px;overflow:hidden;margin-bottom:8px;
  border:1px solid rgba(255,255,255,.85);box-shadow:0 18px 46px rgba(110,120,170,.24);transform:rotate(-.5deg)}
.banner.scene-seaside{background:radial-gradient(120px 120px at 72% 26%, rgba(255,248,214,.95), transparent 62%),linear-gradient(180deg,#cfe6f2 0%,#bcd6ee 40%,#a8bce2 68%,#8f9fd0 100%)}
.banner.scene-dusk{background:radial-gradient(140px 140px at 74% 24%, rgba(255,236,205,.95), transparent 62%),linear-gradient(180deg,#f6dcea 0%,#e9c8dd 42%,#c9aed2 70%,#9f8fc4 100%)}
.banner.scene-forest{background:radial-gradient(130px 130px at 72% 26%, rgba(246,255,224,.9), transparent 62%),linear-gradient(180deg,#dcefe4 0%,#c3e0d4 42%,#a8cbbc 70%,#8bb0a8 100%)}
.sun{position:absolute;right:15%;top:19%;width:66px;height:66px;border-radius:50%;
  background:radial-gradient(circle at 40% 40%,#fff8dc,#ffe6a8);box-shadow:0 0 58px 22px rgba(255,228,160,.42)}
.arch{position:absolute;top:0;bottom:0;width:15%;background:linear-gradient(90deg,rgba(255,248,252,.8),rgba(255,248,252,.2))}
.arch.l{left:5%;clip-path:polygon(0 0,100% 0,80% 100%,0 100%)}
.arch.r{right:5%;clip-path:polygon(0 0,100% 0,100% 100%,20% 100%)}
.hill{position:absolute;left:0;right:0;bottom:0;height:48%;
  background:linear-gradient(180deg,rgba(238,224,240,.7),rgba(176,168,214,.85));
  clip-path:polygon(0 100%,0 58%,20% 30%,38% 54%,56% 18%,74% 48%,90% 28%,100% 52%,100% 100%)}
.sea{position:absolute;left:0;right:0;bottom:0;height:16%;background:linear-gradient(180deg,rgba(150,180,214,.2),rgba(110,130,186,.6))}
.sea::after{content:"";position:absolute;inset:0;background:repeating-linear-gradient(180deg,rgba(255,255,255,.16) 0 2px,transparent 2px 9px)}
.banner-copy{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.banner-copy .ring{width:26px;height:26px;border-radius:50%;border:2px solid rgba(255,255,255,.9);margin-bottom:12px}
.banner-copy h1{font-family:var(--serif);font-size:clamp(34px,5.4vw,54px);font-weight:400;letter-spacing:.14em;color:#fff;text-shadow:0 2px 16px rgba(90,90,140,.28)}
.banner-copy .it{font-family:var(--serif);font-size:17px;font-style:italic;color:rgba(255,255,255,.95);margin-top:6px}
.banner-copy .sub{font-family:var(--hand);font-size:12px;color:rgba(255,255,255,.85);margin-top:18px;letter-spacing:.08em}
.season{position:absolute;left:50%;bottom:12px;transform:translateX(-50%);font-size:11px;letter-spacing:.3em;color:#fff;text-shadow:0 1px 6px rgba(0,0,0,.2)}
.lace{height:18px;margin:26px 0 24px;background-repeat:repeat-x;background-size:32px 18px;
  background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='32' height='18'><path d='M0 9 Q8 20 16 9 Q24 -2 32 9' fill='none' stroke='rgba(255,255,255,.9)' stroke-width='3'/><circle cx='16' cy='9' r='2.5' fill='none' stroke='rgba(255,255,255,.9)' stroke-width='2'/></svg>")}
.stream-head{display:flex;align-items:baseline;gap:12px;margin-bottom:18px}
.stream-head h2{font-family:var(--serif);font-size:21px;font-weight:400;letter-spacing:.04em}
.stream-head span{font-size:11px;color:var(--ink-soft)}
.stream{display:flex;flex-direction:column;gap:20px}
/* 原型 journal：叙事流（错落日记卡） */
.stream.archetype-journal .note:nth-child(1){transform:rotate(-.7deg)}
.stream.archetype-journal .note:nth-child(2){transform:rotate(.6deg) translateX(10px)}
.stream.archetype-journal .note:nth-child(3){transform:rotate(-.4deg) translateX(-6px)}
/* 原型 gallery：画廊（并排视觉卡） */
.stream.archetype-gallery{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}
.stream.archetype-gallery .note{grid-template-columns:1fr;padding:14px}
.stream.archetype-gallery .cover{height:120px}
.stream.archetype-gallery .note:nth-child(odd){transform:rotate(-.6deg)}
.stream.archetype-gallery .note:nth-child(even){transform:rotate(.5deg)}
.note{position:relative;display:grid;grid-template-columns:92px minmax(0,1fr);gap:16px;padding:16px;
  background:var(--paper);backdrop-filter:blur(16px);border:1px solid var(--line);
  border-radius:20px 26px 18px 24px;box-shadow:0 10px 26px rgba(120,120,170,.12);
  transition:transform .3s ease,box-shadow .3s ease}
.note:hover{transform:rotate(0) translateY(-4px);box-shadow:0 18px 38px rgba(120,120,170,.2)}
.tape{position:absolute;top:-9px;left:26px;width:74px;height:18px;border-radius:2px;
  background:linear-gradient(90deg,rgba(227,166,192,.5),rgba(227,166,192,.28));
  box-shadow:0 1px 3px rgba(120,120,170,.15);transform:rotate(-5deg)}
.note.tone-pink .tape{left:auto;right:30px;background:linear-gradient(90deg,rgba(143,201,221,.5),rgba(143,201,221,.26));transform:rotate(4deg)}
.note.tone-sea .tape{left:38px;background:linear-gradient(90deg,rgba(139,127,196,.45),rgba(139,127,196,.24));transform:rotate(-3deg)}
.cover{height:92px;border-radius:15px 11px 16px 12px;position:relative;overflow:hidden;display:grid;place-items:center}
.cover span{font-family:var(--serif);font-size:28px;color:rgba(255,255,255,.9)}
.cover.c1{background:linear-gradient(150deg,#cfe0f2,#9fb4dc)}
.cover.c2{background:linear-gradient(150deg,#f0d5e0,#c6a3c8)}
.cover.c3{background:linear-gradient(150deg,#d5e6e8,#9dc4cd)}
.note-body{padding:3px 2px}
.note-top{display:flex;align-items:center;justify-content:space-between;gap:10px}
.note-top .k{font-size:10px;letter-spacing:.16em;color:var(--violet)}
.pill{font-size:10px;padding:3px 10px;border-radius:999px}
.pill.v{background:rgba(139,127,196,.14);color:var(--violet)}
.pill.p{background:rgba(227,166,192,.16);color:#b4708e}
.pill.s{background:rgba(143,201,221,.18);color:#5b93a8}
.note h3{font-family:var(--serif);font-size:16px;font-weight:400;margin:8px 0 6px}
.note p{font-size:12px;color:var(--ink-soft);line-height:1.8}
.note.done h3{text-decoration:line-through;color:var(--ink-soft)}
.quote{position:relative;text-align:center;font-family:var(--hand);font-style:italic;font-size:19px;line-height:1.75;
  color:#8a86a8;margin:52px auto 4px;max-width:600px;padding:26px 18px;transform:rotate(-1deg)}
.quote::before{content:"";position:absolute;inset:0;background:rgba(255,255,255,.34);border:1px solid rgba(255,255,255,.7);
  border-radius:22px 28px 20px 26px;box-shadow:0 10px 26px rgba(120,120,170,.1);z-index:-1}
.quote .flower{color:var(--pink)}
.side{display:flex;flex-direction:column;gap:18px;padding-bottom:8px}
.card{background:var(--paper);backdrop-filter:blur(16px);border:1px solid var(--line);
  border-radius:21px 25px 19px 23px;padding:19px;box-shadow:0 12px 28px rgba(120,120,170,.14);
  transition:transform .3s ease,box-shadow .3s ease}
.card:hover{transform:rotate(0) translateY(-3px);box-shadow:0 18px 34px rgba(120,120,170,.2)}
.card h4{font-family:var(--serif);font-size:13px;font-weight:400;letter-spacing:.08em;margin-bottom:12px}
.card.c-progress{transform:rotate(-1.2deg)}
.card.c-list{transform:rotate(.9deg) translateX(8px);border-radius:24px 20px 26px 18px}
.card.c-mood{transform:rotate(-.8deg) translateX(-4px)}
.card.c-note{transform:rotate(1deg) translateX(6px)}
.big{font-family:var(--serif);font-size:36px;font-weight:400;line-height:1;
  background:linear-gradient(100deg,var(--violet),var(--pink));-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent}
.card .cap{font-size:11px;color:var(--ink-soft);margin-top:6px}
.track{height:7px;border-radius:99px;background:rgba(255,255,255,.7);overflow:hidden;margin-top:13px}
.track i{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,var(--violet),var(--pink))}
.mini{display:flex;align-items:center;justify-content:space-between;font-size:12px;color:var(--ink-soft);padding:8px 0;border-bottom:1px solid rgba(255,255,255,.7)}
.mini:last-child{border-bottom:0}
.mini b{font-family:var(--serif);font-size:15px;font-weight:400;color:var(--ink)}
.mood-row{display:flex;align-items:center;gap:12px}
.mood-face{width:44px;height:44px;border-radius:50%;display:grid;place-items:center;font-size:22px;flex:none;
  background:linear-gradient(145deg,#f0d5e0,#cdbfe8);color:#fff;box-shadow:0 6px 14px rgba(180,140,190,.3)}
.mood-txt strong{font-family:var(--serif);font-size:14px;font-weight:400;display:block}
.mood-txt span{font-size:11px;color:var(--ink-soft)}
.quote-mini{font-family:var(--serif);font-size:13px;font-style:italic;line-height:1.7;color:var(--ink);margin-top:4px}
.quote-mini small{display:block;font-family:var(--sans);font-style:normal;font-size:10px;color:var(--ink-soft);margin-top:8px;letter-spacing:.06em}
.polaroid{position:relative;align-self:center;transform:rotate(2.5deg);margin-top:6px;padding:12px 12px 30px;width:88%;
  background:rgba(255,255,255,.82);border:1px solid rgba(255,255,255,.9);border-radius:4px;
  box-shadow:0 16px 34px rgba(110,110,160,.22);transition:transform .35s ease}
.polaroid:hover{transform:rotate(0) translateY(-5px) scale(1.02)}
.polaroid .tape{left:50%;transform:translateX(-50%) rotate(-3deg);top:-10px;background:linear-gradient(90deg,rgba(227,166,192,.55),rgba(227,166,192,.3))}
.photo{height:150px;border-radius:2px;position:relative;overflow:hidden;
  background:linear-gradient(180deg,#cfe6f2 0%,#bcd6ee 42%,#c6b3d8 70%,#a89ac9 100%)}
.photo.scene-dusk{background:linear-gradient(180deg,#f6dcea 0%,#e9c8dd 42%,#c9aed2 70%,#9f8fc4 100%)}
.photo.scene-forest{background:linear-gradient(180deg,#dcefe4 0%,#c3e0d4 42%,#a8cbbc 70%,#8bb0a8 100%)}
.photo .sun{right:18%;top:15%;width:34px;height:34px;box-shadow:0 0 30px 10px rgba(255,228,160,.4)}
.photo .hill{height:52%;background:linear-gradient(180deg,rgba(238,224,240,.75),rgba(160,150,200,.9));
  clip-path:polygon(0 100%,0 55%,25% 26%,48% 52%,70% 16%,100% 48%,100% 100%)}
.polaroid cap{display:block;text-align:center;font-family:var(--hand);font-size:12px;color:var(--ink-soft);margin-top:12px}
.stamp{align-self:flex-end;transform:rotate(-6deg);margin-top:-2px;margin-right:10px;width:74px;height:74px;
  border:2px dashed rgba(139,127,196,.5);border-radius:8px;display:grid;place-items:center;text-align:center;
  font-family:var(--hand);font-size:10px;line-height:1.4;color:var(--violet);background:rgba(255,255,255,.3);opacity:.85}
@media(max-width:980px){.shell{grid-template-columns:60px minmax(0,1fr)}.side{display:none}}
@media(max-width:620px){.shell{grid-template-columns:1fr}.rail{flex-direction:row;position:static;justify-content:center}
  .note{grid-template-columns:1fr}.cover{height:110px}.stream.archetype-gallery{grid-template-columns:1fr}
  .stream .note:nth-child(n){transform:none}}
@media(prefers-reduced-motion:reduce){.petal,.mote{animation:none}}
'''

THEMES: dict[str, dict[str, Any]] = {
    "dreamy-journal": {
        "label": "水彩手账",
        "css": DREAMY_JOURNAL_CSS,
    },
}

ARCHETYPES: dict[str, dict[str, Any]] = {
    "journal": {"label": "叙事流", "class": "archetype-journal"},
    "gallery": {"label": "画廊", "class": "archetype-gallery"},
}

SPRITE = '''  <svg class="sprite" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false"><defs>
    <symbol id="i-home" viewBox="0 0 24 24"><path d="M4 11l8-7 8 7v9a1 1 0 01-1 1H5a1 1 0 01-1-1z"/></symbol>
    <symbol id="i-star" viewBox="0 0 24 24"><path d="M12 3l2.6 5.6 6.1.8-4.5 4.3 1.2 6-5.4-3-5.4 3 1.2-6L3.3 9.4l6.1-.8z"/></symbol>
    <symbol id="i-clock" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></symbol>
    <symbol id="i-check" viewBox="0 0 24 24"><path d="M5 12l4.5 4.5L19 7"/></symbol>
    <symbol id="i-pen" viewBox="0 0 24 24"><path d="M4 20l4-1 11-11-3-3L5 16z"/></symbol>
  </defs></svg>'''

APP_JS = r'''/* 框架级交互：只切状态，不含业务逻辑；内容全部来自 window.PAGE */
(function () {
  var P = window.PAGE || {};
  document.querySelectorAll('.pillnav a').forEach(function (a) {
    a.addEventListener('click', function () {
      document.querySelectorAll('.pillnav a').forEach(function (x) { x.classList.remove('on'); });
      a.classList.add('on');
    });
  });
  document.querySelectorAll('.ricon').forEach(function (b) {
    b.addEventListener('click', function () {
      document.querySelectorAll('.ricon').forEach(function (x) { x.classList.remove('on'); });
      b.classList.add('on');
    });
  });
  document.querySelectorAll('.note').forEach(function (n) {
    n.addEventListener('click', function () { n.classList.toggle('done'); });
  });
})();
'''


def _e(value: Any) -> str:
    return _html.escape(str(value), quote=True)


def normalize_content(spec: dict[str, Any]) -> dict[str, Any]:
    """把任意业务内容归一化到统一内容模型（确定性，缺字段给占位）。"""
    src = spec.get("content") if isinstance(spec.get("content"), dict) else {}
    out: dict[str, Any] = {
        "brand": str(src.get("brand") or "DAYDREAM"),
        "nav": [str(x) for x in (src.get("nav") or ["About", "Home", "More"])][:5],
        "active_nav": int(src.get("active_nav", 1)),
        "hero": {
            "headline": str((src.get("hero") or {}).get("headline") or out_brand(src)),
            "script": str((src.get("hero") or {}).get("script") or "A little journey"),
            "caption": str((src.get("hero") or {}).get("caption") or "— 慢慢来，也是一种抵达 —"),
            "scene": str((src.get("hero") or {}).get("scene") or "seaside"),
            "season": str((src.get("hero") or {}).get("season") or "TODAY"),
        },
        "intro": {
            "title": str((src.get("intro") or {}).get("title") or "本期精选"),
            "hint": str((src.get("intro") or {}).get("hint") or "按你的节奏，一件一件来"),
        },
        "items": [],
        "stats": [],
        "mini": [],
    }
    tones = ["violet", "pink", "sea"]
    covers = ["c1", "c2", "c3"]
    glyphs = ["✿", "☾", "❋", "✦", "❀", "✧"]
    for i, raw in enumerate(src.get("items") or []):
        if not isinstance(raw, dict):
            continue
        out["items"].append({
            "tag": str(raw.get("tag") or f"ITEM · {i + 1:02d}"),
            "title": str(raw.get("title") or "未命名"),
            "desc": str(raw.get("desc") or ""),
            "badge": str(raw.get("badge") or ""),
            "tone": str(raw.get("tone") or tones[i % 3]),
            "cover": str(raw.get("cover") or covers[i % 3]),
            "glyph": str(raw.get("glyph") or glyphs[i % len(glyphs)]),
            "pill": str(raw.get("pill") or "v"),
        })
    for raw in src.get("stats") or []:
        if isinstance(raw, dict):
            out["stats"].append({
                "value": str(raw.get("value") or ""),
                "label": str(raw.get("label") or ""),
                "hint": str(raw.get("hint") or ""),
            })
    for raw in src.get("mini") or []:
        if isinstance(raw, dict):
            out["mini"].append({"label": str(raw.get("label") or ""), "value": str(raw.get("value") or "")})
    out["mood"] = {k: str((src.get("mood") or {}).get(k) or v) for k, v in {
        "icon": "☀", "title": "此刻正好", "sub": "适合慢慢来",
    }.items()}
    out["message"] = {k: str((src.get("message") or {}).get(k) or v) for k, v in {
        "title": "今日寄语", "text": "路不远，慢一点也能到。", "by": "写给正在 Reading 的你",
    }.items()}
    out["polaroid"] = {k: str((src.get("polaroid") or {}).get(k) or v) for k, v in {
        "caption": "somewhere quiet · 2026", "scene": "",
    }.items()}
    out["stamp"] = [str(x) for x in (src.get("stamp") or ["KEEP", "CALM", "& WANDER"])][:4]
    out["quote"] = str(src.get("quote") or "Slow down, breathe deeply, and enjoy the little things ✿ along the way.")
    return out


def out_brand(src: dict[str, Any]) -> str:
    return str(src.get("brand") or "DAYDREAM")


def render_index(model: dict[str, Any], theme: str, archetype: str) -> str:
    h = model["hero"]
    nav_html = "".join(
        f'<a href="#" class="{"on" if i == model["active_nav"] else ""}">{_e(label)}</a>'
        for i, label in enumerate(model["nav"])
    )
    items_html = ""
    for it in model["items"]:
        pill = it["pill"] if it["pill"] in ("v", "p", "s") else "v"
        items_html += f'''<article class="note tone-{_e(it['tone'])}">
  <span class="tape"></span>
  <div class="cover {_e(it['cover'])}"><span>{_e(it['glyph'])}</span></div>
  <div class="note-body">
    <div class="note-top"><span class="k">{_e(it['tag'])}</span><span class="pill {pill}">{_e(it['badge'])}</span></div>
    <h3>{_e(it['title'])}</h3>
    <p>{_e(it['desc'])}</p>
  </div>
</article>'''
    if not items_html:
        items_html = '<article class="note"><span class="tape"></span><div class="cover c1"><span>✿</span></div><div class="note-body"><div class="note-top"><span class="k">EMPTY</span><span class="pill v">待填充</span></div><h3>还没有内容</h3><p>在规格的 content.items 里填入内容即可。</p></div></article>'

    stats_html = ""
    for s in model["stats"]:
        if s == model["stats"][0]:
            pct = "".join(ch for ch in s["value"] if ch.isdigit())
            width = f"{min(int(pct), 100)}%" if pct else "25%"
            stats_html += f'''<div class="card c-progress" style="position:relative">
  <span class="tape" style="left:20px"></span>
  <h4>{_e(s['label'])}</h4>
  <div class="big">{_e(s['value'])}</div>
  <div class="cap">{_e(s['hint'])}</div>
  <div class="track"><i style="width:{width}"></i></div>
</div>'''
        else:
            stats_html += f'''<div class="card c-list">
  <h4>{_e(s['label'])}</h4>
  <div class="big">{_e(s['value'])}</div>
  <div class="cap">{_e(s['hint'])}</div>
</div>'''

    mini_html = "".join(
        f'<div class="mini"><span>{_e(m["label"])}</span><b>{_e(m["value"])}</b></div>'
        for m in model["mini"]
    )
    stamp_html = "<br>".join(_e(x) for x in model["stamp"])
    photo_scene = f' scene-{_e(model["polaroid"]["scene"])}' if model["polaroid"]["scene"] else ""

    return f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(h['headline'])} · {_e(model['brand'])}</title>
<link rel="stylesheet" href="styles.css">
</head>
<body>
{SPRITE}
<div class="drift">
  <i class="petal p1"></i><i class="petal p2"></i><i class="petal p3"></i><i class="petal p4"></i><i class="petal p5"></i>
  <i class="mote m1"></i><i class="mote m2"></i>
</div>
<div class="shell">
  <aside class="rail">
    <button class="ricon on"><svg class="ico"><use href="#i-home"/></svg></button>
    <button class="ricon"><svg class="ico"><use href="#i-star"/></svg></button>
    <button class="ricon"><svg class="ico"><use href="#i-clock"/></svg></button>
    <button class="ricon"><svg class="ico"><use href="#i-check"/></svg></button>
    <button class="ricon"><svg class="ico"><use href="#i-pen"/></svg></button>
  </aside>
  <main class="main">
    <nav class="pillnav">{nav_html}</nav>
    <section class="banner scene-{_e(h['scene'])}">
      <div class="arch l"></div><div class="arch r"></div>
      <div class="sun"></div><div class="hill"></div><div class="sea"></div>
      <div class="banner-copy">
        <div class="ring"></div>
        <h1>{_e(h['headline'])}</h1>
        <div class="it">{_e(h['script'])}</div>
        <div class="sub">{_e(h['caption'])}</div>
      </div>
      <div class="season">‹ &nbsp; {_e(h['season'])} &nbsp; ›</div>
    </section>
    <div class="lace"></div>
    <div class="stream-head"><h2>{_e(model['intro']['title'])}</h2><span>{_e(model['intro']['hint'])}</span></div>
    <section class="stream {ARCHETYPES[archetype]['class']}">{items_html}</section>
    <div class="quote">{_e(model['quote'])}</div>
  </main>
  <aside class="side">
    {stats_html}
    <div class="card c-list"><h4>一览</h4>{mini_html}</div>
    <div class="card c-mood">
      <h4>此刻心情</h4>
      <div class="mood-row">
        <div class="mood-face">{_e(model['mood']['icon'])}</div>
        <div class="mood-txt"><strong>{_e(model['mood']['title'])}</strong><span>{_e(model['mood']['sub'])}</span></div>
      </div>
    </div>
    <div class="card c-note">
      <h4>{_e(model['message']['title'])}</h4>
      <div class="quote-mini">“{_e(model['message']['text'])}”<small>— {_e(model['message']['by'])}</small></div>
    </div>
    <div class="polaroid">
      <span class="tape"></span>
      <div class="photo{photo_scene}"><div class="sun"></div><div class="hill"></div></div>
      <cap>{_e(model['polaroid']['caption'])}</cap>
    </div>
    <div class="stamp">{stamp_html}</div>
  </aside>
</div>
<script>window.PAGE = {json.dumps(model, ensure_ascii=False)};</script>
<script src="app.js"></script>
</body>
</html>
'''


def render(spec: dict[str, Any]) -> dict[str, str]:
    """确定性渲染：规格 -> 四件套。非法主题/原型直接拒绝。"""
    theme = str(spec.get("theme") or "dreamy-journal")
    archetype = str(spec.get("archetype") or "journal")
    if theme not in THEMES:
        raise ValueError(f"未知主题 {theme!r}，可选：{sorted(THEMES)}")
    if archetype not in ARCHETYPES:
        raise ValueError(f"未知原型 {archetype!r}，可选：{sorted(ARCHETYPES)}")
    model = normalize_content(spec)
    return {
        "index.html": render_index(model, theme, archetype),
        "styles.css": THEMES[theme]["css"],
        "app.js": APP_JS,
        "page-model.json": json.dumps(model, ensure_ascii=False, indent=2) + "\n",
    }


def write_outputs(spec: dict[str, Any], out_dir: Path) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = render(spec)
    written = []
    for name, text in files.items():
        (out_dir / name).write_text(text, encoding="utf-8")
        written.append(name)
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="可复用网页渲染内核")
    ap.add_argument("--spec", required=True, help="内容规格 JSON 路径")
    ap.add_argument("--output-dir", required=True, help="输出目录")
    args = ap.parse_args(argv)
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    written = write_outputs(spec, Path(args.output_dir))
    print("渲染完成：", "、".join(written))
    print("主题:", spec.get("theme", "dreamy-journal"), "| 原型:", spec.get("archetype", "journal"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
