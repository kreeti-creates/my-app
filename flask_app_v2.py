"""
Exam Readiness Dashboard - one clean Flask file.

Paste this whole file as /home/Kreeti/mysite/flask_app.py
(the WSGI file keeps working: from flask_app import app as application)

Pages:   /  (subjects)   /tasks   /results   /quiz
Storage: one JSON file per visitor in the "userdata" folder (cookie "uid").
"""
import json
import math
import os
import re
import uuid
from datetime import date, datetime

from flask import Flask, g, redirect, render_template, request, url_for
from jinja2 import DictLoader

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "userdata")
os.makedirs(DATA_DIR, exist_ok=True)

# Safety limits (the site is public, so keep each visitor's data small)
MAX_SUBJECTS = 20
MAX_COMPONENTS = 12
MAX_TASKS = 200
MAX_STEPS = 30

PRIORITIES = ["High", "Medium", "Low"]
PRIORITY_RANK = {"High": 0, "Medium": 1, "Low": 2}

# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------


def num(value, default=None):
    """Text -> finite number, or `default` when empty or invalid."""
    try:
        x = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return default
    return x if math.isfinite(x) else default


def clean(text, limit):
    """Trim spaces and cut to a maximum length."""
    return " ".join(str(text or "").split())[:limit]


def valid_date(text):
    try:
        date.fromisoformat(str(text or ""))
        return str(text)
    except ValueError:
        return ""


def pretty_date(iso):
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d %b %Y")
    except (TypeError, ValueError):
        return ""


def up1(x):
    """Round UP to one decimal so a 'needed' figure is never understated."""
    return math.ceil(round(x * 10, 6)) / 10


@app.template_filter("fmt")
def fmt(x):
    """85.0 -> 85, 82.55 -> 82.5 or 82.6 (one decimal), None -> empty."""
    if x is None or x == "":
        return ""
    try:
        x = round(float(x), 1)
    except (TypeError, ValueError):
        return str(x)
    return str(int(x)) if x == int(x) else str(x)


# ----------------------------------------------------------------------------
# Per-visitor data (each browser gets its own dashboard)
# ----------------------------------------------------------------------------


@app.before_request
def identify_visitor():
    uid = request.cookies.get("uid", "")
    if not re.fullmatch(r"[a-f0-9]{32}", uid):
        uid = uuid.uuid4().hex
        g.new_uid = uid
    g.uid = uid


@app.after_request
def remember_visitor(resp):
    if getattr(g, "new_uid", None):
        resp.set_cookie("uid", g.new_uid, max_age=60 * 60 * 24 * 365,
                        httponly=True, samesite="Lax")
    resp.headers["Cache-Control"] = "no-store"
    return resp


def migrate(d):
    """Make any saved data (old or new) safe and complete."""
    if not isinstance(d, dict):
        d = {}
    subjects = []
    for s in d.get("subjects", []):
        if not isinstance(s, dict):
            continue
        comps = []
        for c in s.get("components", []):
            if not isinstance(c, dict):
                continue
            mx = num(c.get("max"), 100.0)
            if mx <= 0:
                mx = 100.0
            got = num(c.get("got"))
            if got is not None:
                got = max(0.0, min(got, mx))
            comps.append({
                "name": clean(c.get("name"), 40) or "Part",
                "max": mx,
                "weight": max(0.0, num(c.get("weight"), 0.0)),
                "got": got,
            })
        target = num(s.get("target"), 85.0)
        subjects.append({
            "name": clean(s.get("name"), 60) or "Subject",
            "target": max(0.0, min(target, 100.0)),
            "scale": clean(s.get("scale"), 80),
            "components": comps,
        })
    tasks = []
    top_id = 0
    for t in d.get("tasks", []):
        if not isinstance(t, dict):
            continue
        try:
            tid = int(t.get("id"))
        except (TypeError, ValueError):
            continue
        top_id = max(top_id, tid)
        steps = []
        for st in t.get("steps", []) or []:
            if isinstance(st, dict):
                steps.append({"label": clean(st.get("label"), 40) or "Step",
                              "done": bool(st.get("done"))})
        try:
            progress = int(t.get("progress", 0) or 0)
        except (TypeError, ValueError):
            progress = 0
        priority = t.get("priority") if t.get("priority") in PRIORITIES else "Medium"
        tasks.append({
            "id": tid,
            "text": clean(t.get("text"), 120) or "Task",
            "done": bool(t.get("done")),
            "subject": clean(t.get("subject"), 60),
            "due": valid_date(t.get("due")),
            "priority": priority,
            "progress": max(0, min(100, progress)),
            "steps": steps,
        })
    try:
        next_id = int(d.get("next_id", 1))
    except (TypeError, ValueError):
        next_id = 1
    return {"subjects": subjects, "tasks": tasks, "next_id": max(next_id, top_id + 1)}


def load():
    data = {}
    path = os.path.join(DATA_DIR, g.uid + ".json")
    if os.path.exists(path):
        try:
            with open(path) as f:
                data = json.load(f)
        except Exception:
            data = {}
    return migrate(data)


def save(d):
    path = os.path.join(DATA_DIR, g.uid + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f)
    os.replace(tmp, path)


# ----------------------------------------------------------------------------
# Grades
# ----------------------------------------------------------------------------

# Default scale: 90+ S, 80+ A, 70+ B, 60+ C, 50+ D, below 50 Fail
DEFAULT_SCALE = [(90.0, "S"), (80.0, "A"), (70.0, "B"), (60.0, "C"), (50.0, "D")]
GRADE_LEVEL = {"S": "good", "A": "good", "B": "blue", "C": "blue", "D": "mid", "Fail": "high"}


def parse_scale(text):
    """'A=90, B=80' -> [(90.0, 'A'), (80.0, 'B')] sorted high to low."""
    pairs = []
    for part in re.split(r"[,;\n]+", text or ""):
        m = re.fullmatch(r"\s*([^=:]+?)\s*[=:]\s*(\d+(?:\.\d+)?)\s*", part)
        if m:
            pairs.append((float(m.group(2)), m.group(1).strip()))
    pairs.sort(reverse=True)
    return pairs


def grade_for(pct, scale_text):
    pct = round(pct, 6)  # so 90 is never read as 89.9999999
    custom = parse_scale(scale_text)
    if custom:
        for limit, name in custom:
            if pct >= limit:
                return name
        return "Below scale"
    for limit, name in DEFAULT_SCALE:
        if pct >= limit:
            return name
    return "Fail"


def level_for(pct):
    return "good" if pct >= 75 else "mid" if pct >= 50 else "high"


# ----------------------------------------------------------------------------
# Subject analysis (weighted score, marks needed, risk, grade)
# ----------------------------------------------------------------------------


def analyse(s):
    comps = s["components"]
    total_w = sum(c["weight"] for c in comps)
    base = total_w if total_w > 0 else 1.0
    done_w = 0.0
    earned = 0.0
    for c in comps:
        if c["got"] is not None:
            done_w += c["weight"]
            earned += c["got"] / c["max"] * c["weight"]

    secured = earned / base * 100            # % of the final grade already earned
    remain = (total_w - done_w) / base * 100  # % of the final grade still open
    avg = round(earned / done_w * 100, 6) if done_w > 0 else None
    target = s["target"]

    info = {
        "tag": "", "level": "grey", "msg": "", "lines": [],
        "secured": secured, "remain": remain, "avg": avg,
        "completed": done_w / base * 100 if total_w > 0 else 0,
        "wsum": total_w, "wwarn": abs(total_w - 100) > 0.05,
        "grade_name": "", "grade_level": "grey",
        "expected": None, "expected_grade": "", "final": False,
    }

    if avg is not None and total_w > 0:
        info["grade_name"] = grade_for(avg, s["scale"])
        info["grade_level"] = GRADE_LEVEL.get(info["grade_name"], "blue") \
            if not parse_scale(s["scale"]) else "blue"
        expected = secured + remain * avg / 100
        info["expected"] = expected
        info["expected_grade"] = grade_for(expected, s["scale"])

    if total_w <= 0:
        info.update(tag="Set weightages", level="mid",
                    msg="All weightages are 0. Edit this subject and add the weightage of each part.")
        return info

    if remain <= 0.01:  # everything is taken
        info["final"] = True
        if secured >= target - 1e-9:
            info.update(tag="Safe", level="good",
                        msg="Final score " + fmt(secured) + "%. You reached your target of " + fmt(target) + "%.")
        else:
            info.update(tag="Target missed", level="high",
                        msg="Final score " + fmt(secured) + "%. Your target was " + fmt(target) + "%.")
        return info

    if done_w == 0:
        info.update(tag="Not started", level="grey",
                    msg="No marks yet. You will need an average of " + fmt(up1(target)) +
                        "% on everything to reach " + fmt(target) + "%.")
        return info

    needed = (target - secured) / remain * 100  # average % needed on the rest
    if needed <= 0:
        info.update(tag="Safe", level="good",
                    msg="You have already secured your target of " + fmt(target) + "%.")
        return info
    if needed > 100:
        best = secured + remain
        info.update(tag="Target not reachable", level="high",
                    msg="Even full marks on the rest gives " + fmt(best) + "%, below your target of " +
                        fmt(target) + "%.")
        return info

    if needed <= 65:
        info.update(tag="On track", level="good")
    elif needed <= 80:
        info.update(tag="Medium risk", level="mid")
    else:
        info.update(tag="High risk", level="high")
    info["msg"] = ("You need an average of " + fmt(up1(needed)) +
                   "% on the remaining work to reach " + fmt(target) + "%.")
    for c in comps:
        if c["got"] is None and c["weight"] > 0:
            info["lines"].append(c["name"] + ": at least " + fmt(up1(needed / 100 * c["max"])) +
                                 " out of " + fmt(c["max"]))
    return info


# ----------------------------------------------------------------------------
# Tasks
# ----------------------------------------------------------------------------


def steps_done(t):
    return sum(1 for x in t["steps"] if x["done"])


def task_progress(t):
    if t["steps"]:
        return round(steps_done(t) / len(t["steps"]) * 100)
    if t["done"]:
        return 100
    return max(0, min(99, t["progress"]))


def task_stats(tasks):
    n = len(tasks)
    return {
        "total": n,
        "done": sum(1 for t in tasks if t["done"]),
        "pct": round(sum(task_progress(t) for t in tasks) / n) if n else 0,
    }


def decorate_tasks(tasks):
    today = date.today().isoformat()
    out = []
    for t in tasks:
        v = dict(t)
        v["pct"] = task_progress(t)
        v["overdue"] = bool(t["due"]) and not t["done"] and t["due"] < today
        v["due_text"] = pretty_date(t["due"])
        v["steps_done"] = steps_done(t)
        out.append(v)
    out.sort(key=lambda v: (v["done"], v["due"] or "9999-99-99", PRIORITY_RANK[v["priority"]], v["id"]))
    return out


def summarize(d):
    today = date.today().isoformat()
    rows = []
    avgs = []
    for i, s in enumerate(d["subjects"]):
        info = analyse(s)
        if info["avg"] is not None:
            avgs.append(info["avg"])
        comps = []
        for c in s["components"]:
            pct = c["got"] / c["max"] * 100 if c["got"] is not None else None
            comps.append({
                "name": c["name"], "got": c["got"], "max": c["max"], "weight": c["weight"],
                "pct": pct, "bar": min(100, pct) if pct is not None else 0,
                "level": level_for(pct) if pct is not None else "good",
            })
        mine = [t for t in d["tasks"] if t["subject"] == s["name"]]
        rows.append({"i": i, "s": s, "info": info, "comps": comps, "tasks": task_stats(mine)})
    general = [t for t in d["tasks"] if not t["subject"]]
    return {
        "rows": rows,
        "n_subjects": len(rows),
        "overall_avg": sum(avgs) / len(avgs) if avgs else None,
        "tasks_total": len(d["tasks"]),
        "tasks_done": sum(1 for t in d["tasks"] if t["done"]),
        "overdue": sum(1 for t in d["tasks"] if t["due"] and not t["done"] and t["due"] < today),
        "general": task_stats(general),
    }


# ----------------------------------------------------------------------------
# Quiz
# ----------------------------------------------------------------------------

QUESTIONS = [
    {"q": "Quiz 1 counts for 20% of the final grade and you scored 80% in it. How much of the final grade have you secured?",
     "options": ["8%", "16%", "20%", "80%"], "answer": 1},
    {"q": "Which study method is best for remembering things for a long time?",
     "options": ["Reading the notes once more", "Highlighting every line",
                 "Spaced practice with self-testing", "Cramming the night before"], "answer": 2},
    {"q": "Task A is due tomorrow (High priority), task B is due next week (High), task C is due next month (Low). Which do you start first?",
     "options": ["Task A", "Task B", "Task C", "It does not matter"], "answer": 0},
    {"q": "In this app, which grade does a score of exactly 90% get?",
     "options": ["A", "S", "B", "Fail"], "answer": 1},
    {"q": "The weightages of all parts of a subject (quizzes, assignments, end term) should add up to:",
     "options": ["50%", "80%", "100%", "200%"], "answer": 2},
]

# ----------------------------------------------------------------------------
# Page templates (HTML + CSS + a little JS)
# ----------------------------------------------------------------------------

BASE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} - Exam Readiness</title>
<style>
:root{--ink:#17233b;--paper:#f4f6fa;--card:#fff;--line:#dfe4ee;--mute:#66728a;--blue:#2f5bea;--red:#d6403a;--green:#1f9d62;--amber:#c97a06}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding-bottom:92px}
.top{background:var(--ink);color:#fff;padding:14px 16px 18px}
.brand{font-size:12px;color:#9fb0d3;letter-spacing:.3px}
.top h1{margin:2px 0 0;font:700 26px/1.2 Georgia,"Times New Roman",serif}
.top p{margin:4px 0 0;color:#b9c3da;font-size:14px}
main{max-width:640px;margin:0 auto;padding:4px 12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;margin:12px 0}
h2{margin:0 0 6px;font:700 20px/1.25 Georgia,"Times New Roman",serif}
small,.small{color:var(--mute);font-size:13px}
.between{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
.line{display:flex;justify-content:space-between;gap:10px;font-size:14px;margin-top:8px}
.sec{margin:16px 0 2px;font-size:13px;font-weight:700;color:var(--blue)}
.red{color:var(--red)}.green{color:var(--green)}
label.f{display:block;font-size:13px;color:var(--mute);margin:12px 0 4px}
input,select{width:100%;padding:11px 12px;border:1px solid var(--line);border-radius:10px;font:inherit;background:#fff;color:var(--ink)}
input:focus,select:focus,button:focus-visible,a:focus-visible{outline:3px solid #b9c8fb;outline-offset:1px}
select{appearance:auto}
input[type=checkbox],input[type=radio]{width:22px;height:22px;margin:0;flex:none}
.btn{display:inline-block;border:0;border-radius:10px;background:var(--blue);color:#fff;padding:11px 16px;font:600 15px/1.2 system-ui,sans-serif;text-decoration:none;cursor:pointer}
.btn.soft{background:#e9eefd;color:var(--blue)}
.btn.danger{background:#fde8e7;color:#b42a24}
.btn.sm{padding:7px 11px;font-size:13px}
.chip{display:inline-block;padding:2px 10px;border-radius:99px;font-size:12px;font-weight:700;white-space:nowrap}
.chip.good{background:#dcf5e8;color:#136b43}.chip.mid{background:#fdf0d3;color:#8a5304}
.chip.high{background:#fde8e7;color:#a8231d}.chip.grey{background:#e9ecf3;color:#47536d}
.chip.blue{background:#e4ebfd;color:#2447b8}
.bar{height:10px;background:#e8ebf3;border-radius:99px;overflow:hidden;margin-top:4px}
.bar>i{display:block;height:100%;border-radius:99px;background:var(--blue)}
.bar>i.good{background:var(--green)}.bar>i.mid{background:#e2a007}.bar>i.high{background:var(--red)}
.barwrap{position:relative;margin-top:6px}
.mark{position:absolute;top:-4px;width:3px;height:18px;background:var(--ink);border-radius:2px}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.stat{background:#f3f5fb;border-radius:12px;padding:10px;font-size:13px;color:var(--mute)}
.stat b{display:block;font-size:24px;color:var(--ink);font-family:Georgia,serif}
.help{background:#eef3ff;border-radius:10px;padding:10px 12px;font-size:13px;line-height:1.55;margin:8px 0}
summary{cursor:pointer;font-weight:700;color:var(--blue);padding:6px 0}
details>summary::marker{color:var(--blue)}
.stamp{width:66px;height:66px;flex:none;border:3px solid var(--blue);color:var(--blue);border-radius:10px;display:flex;align-items:center;justify-content:center;font:700 36px Georgia,serif;transform:rotate(-6deg);text-align:center;line-height:1}
.stamp.good{border-color:var(--green);color:var(--green)}
.stamp.mid{border-color:var(--amber);color:var(--amber)}
.stamp.high{border-color:var(--red);color:var(--red)}
.stamp.grey{border-color:#b7bfd0;color:#b7bfd0}
.stamp.long{font-size:15px}
.gradebox{display:flex;gap:14px;align-items:center;margin:8px 0 12px}
table{width:100%;border-collapse:collapse;font-size:14px;margin-top:6px}
th,td{text-align:left;padding:6px 4px;border-bottom:1px solid var(--line)}
th{font-size:12px;color:var(--mute);font-weight:600}
.warn{background:#fdf0d3;color:#7a4a05;border-radius:10px;padding:8px 10px;font-size:13px;margin:8px 0}
.comp{border:1px solid var(--line);border-radius:12px;padding:10px;margin:10px 0;background:#fafbfe}
.comp-top{display:flex;gap:8px;align-items:center}
.trio{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;margin-top:8px}
.trio label{font-size:11px;color:var(--mute)}
.trio input{padding:9px 8px;margin-top:2px}
.strike{text-decoration:line-through;color:var(--mute)}
.steps label{display:flex;gap:12px;align-items:center;padding:7px 0;font-size:15px;border-top:1px solid var(--line)}
.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:center}
.q{margin:14px 0}.q p{margin:0 0 6px;font-weight:600}
.opt{display:flex;gap:12px;align-items:center;padding:9px 10px;border:1px solid var(--line);border-radius:10px;margin:6px 0}
.opt.ok{border-color:var(--green);background:#e8f8ef}.opt.bad{border-color:var(--red);background:#fdeceb}
.tabs{position:fixed;left:0;right:0;bottom:0;display:flex;background:#fff;border-top:1px solid var(--line);padding-bottom:env(safe-area-inset-bottom);z-index:20}
.tabs a{flex:1;text-align:center;padding:8px 2px 10px;font-size:12px;color:var(--mute);text-decoration:none;border-top:3px solid transparent}
.tabs a span{display:block;font-size:21px;line-height:1.2}
.tabs a.on{color:var(--blue);font-weight:700;border-top-color:var(--blue)}
#welcome{position:fixed;inset:0;z-index:100;background:linear-gradient(160deg,#2f5bea,#6a3fd6 60%,#e0457b);color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:24px;transition:opacity .5s}
#welcome.hide{opacity:0;pointer-events:none}
#welcome h2{font-size:30px;color:#fff;margin:18px 0 4px}
#welcome p{margin:0 0 24px;opacity:.9}
.stick{font-size:58px;display:inline-block;margin:0 4px;animation:dance 1s ease-in-out infinite}
@keyframes dance{0%,100%{transform:translateY(0) rotate(-12deg)}50%{transform:translateY(-24px) rotate(12deg)}}
@media (prefers-reduced-motion:reduce){.stick{animation:none}#welcome{transition:none}}
</style>
</head>
<body>
{% block welcome %}{% endblock %}
<header class="top">
  <div class="brand">Exam Readiness Dashboard</div>
  <h1>{{ title }}</h1>
  <p>{{ subtitle }}</p>
</header>
<main>
{% block content %}{% endblock %}
</main>
<nav class="tabs">
  <a href="/" class="{{ 'on' if active == 'subjects' }}"><span>&#128218;</span>Subjects</a>
  <a href="/tasks" class="{{ 'on' if active == 'tasks' }}"><span>&#9989;</span>Tasks</a>
  <a href="/results" class="{{ 'on' if active == 'results' }}"><span>&#128202;</span>Results</a>
  <a href="/quiz" class="{{ 'on' if active == 'quiz' }}"><span>&#129504;</span>Quiz</a>
</nav>
<script>
function recalcWeights(f){
  var t=0;
  f.querySelectorAll('[name=cweight]').forEach(function(e){t+=parseFloat((e.value||'').replace(',','.'))||0;});
  t=Math.round(t*10)/10;
  var el=f.querySelector('.wsum');
  if(el){el.textContent=t;el.style.color=(Math.abs(t-100)<0.05)?'#1f9d62':'#d6403a';}
}
function addRow(btn){
  var f=btn.closest('form');
  var tpl=document.getElementById('rowtpl');
  f.querySelector('.rows').appendChild(tpl.content.cloneNode(true));
  recalcWeights(f);
}
function rmRow(btn){
  var f=btn.closest('form');
  btn.closest('.comp').remove();
  recalcWeights(f);
}
document.addEventListener('input',function(e){
  var f=e.target.closest?e.target.closest('form[data-comps]'):null;
  if(f){recalcWeights(f);}
});
document.querySelectorAll('form[data-comps]').forEach(recalcWeights);
</script>
{% block scripts %}{% endblock %}
</body>
</html>
"""

FORMS = """
{% macro row(c) %}
<div class="comp">
  <div class="comp-top">
    <input type="text" name="cname" value="{{ c.name }}" placeholder="Name, e.g. Quiz 1" maxlength="40">
    <button type="button" class="btn danger sm" onclick="rmRow(this)">Remove</button>
  </div>
  <div class="trio">
    <label>Out of<input name="cmax" inputmode="decimal" value="{{ c.max|fmt }}"></label>
    <label>Weightage %<input name="cweight" inputmode="decimal" value="{{ c.weight|fmt }}"></label>
    <label>Marks you got<input name="cgot" inputmode="decimal" value="{{ c.got|fmt }}" placeholder="blank"></label>
  </div>
</div>
{% endmacro %}

{% macro subject_form(action, s, label) %}
{% set comps = s.components if s else [
  {"name": "Quiz 1", "max": 100, "weight": 20, "got": None},
  {"name": "Quiz 2", "max": 100, "weight": 20, "got": None},
  {"name": "End Term", "max": 100, "weight": 60, "got": None}] %}
<form method="post" action="{{ action }}" data-comps>
  <label class="f">Subject name</label>
  <input type="text" name="name" value="{{ s.name if s else '' }}" placeholder="e.g. Mathematics" maxlength="60" required>
  <label class="f">Parts of your grade</label>
  <div class="rows">
    {% for c in comps %}{{ row(c) }}{% endfor %}
  </div>
  <button type="button" class="btn soft sm" onclick="addRow(this)">+ Add another part</button>
  <p class="small">Total weightage: <b class="wsum">0</b>% (should be 100)</p>
  <label class="f">Your target: the % you want to score overall</label>
  <input name="target" inputmode="decimal" value="{{ s.target|fmt if s else '85' }}">
  <label class="f">Your own grade scale (optional)</label>
  <input type="text" name="scale" value="{{ s.scale if s else '' }}" placeholder="Leave empty to use S / A / B / C / D / Fail" maxlength="80">
  <div class="actions"><button class="btn" type="submit">{{ label }}</button></div>
</form>
<template id="rowtpl">{{ row({"name": "", "max": 100, "weight": "", "got": None}) }}</template>
{% endmacro %}
"""

DASHBOARD = """{% extends "base.html" %}
{% from "forms.html" import subject_form %}
{% block welcome %}
<div id="welcome">
  <div><span class="stick">&#127891;</span><span class="stick" style="animation-delay:.15s">&#128214;</span><span class="stick" style="animation-delay:.3s">&#9997;&#65039;</span><span class="stick" style="animation-delay:.45s">&#127942;</span></div>
  <h2>Welcome!</h2>
  <p>Let's get you exam ready.</p>
  <button class="btn soft" id="skipw" type="button">Skip</button>
</div>
{% endblock %}
{% block content %}
<div class="card">
  <div class="stats">
    <div class="stat"><b>{{ n_subjects }}</b>Subjects</div>
    <div class="stat"><b>{% if overall_avg is none %}-{% else %}{{ overall_avg|fmt }}%{% endif %}</b>Average score so far</div>
    <div class="stat"><b>{{ tasks_done }}/{{ tasks_total }}</b>Tasks done</div>
    <div class="stat"><b class="{{ 'red' if overdue else 'green' }}">{{ overdue }}</b>Overdue tasks</div>
  </div>
</div>

<div class="card">
  <details {% if not rows %}open{% endif %}>
    <summary>+ Add a subject</summary>
    <div class="help">
      <b>How to fill this in</b><br>
      1. Type the subject name.<br>
      2. Add one row for every part of your grade (Quiz 1, Assignment, End Term...).<br>
      3. <b>Out of</b> = total marks. <b>Weightage</b> = how many % it counts towards the final grade. <b>Marks you got</b> = your score (leave empty if not taken yet).<br>
      4. All weightages should add up to 100.<br>
      <i>Example: Quiz 1 is out of 20, counts 10%, and you scored 16. Type 20, 10 and 16.</i>
    </div>
    {{ subject_form("/add_subject", None, "Save subject") }}
  </details>
</div>

{% for r in rows %}
{% set info = r.info %}
<div class="card" id="s{{ r.i }}">
  <div class="between">
    <h2>{{ r.s.name }}</h2>
    <span class="chip {{ info.level }}">{{ info.tag }}</span>
  </div>
  <div class="gradebox">
    <div class="stamp {{ info.grade_level }} {{ 'long' if info.grade_name|length > 2 }}">{{ info.grade_name or '?' }}</div>
    <div>
      {% if info.avg is none %}
        <b>No grade yet</b><br><small>Enter your marks to see it.</small>
      {% else %}
        <b>Grade now: {{ info.grade_name }}</b><br>
        <small>Average on finished work: {{ info.avg|fmt }}%</small><br>
        <small>Target: {{ r.s.target|fmt }}%</small>
      {% endif %}
    </div>
  </div>
  <div class="small">Secured {{ info.secured|fmt }}% of the final grade (marker = target)</div>
  <div class="barwrap">
    <div class="bar"><i style="width: {{ [info.secured, 100]|min }}%"></i></div>
    <div class="mark" style="left: calc({{ r.s.target }}% - 1px)"></div>
  </div>
  <p><b>{{ info.msg }}</b></p>
  {% for line in info.lines %}<div><small>{{ line }}</small></div>{% endfor %}
  {% if info.wwarn %}<div class="warn">Weightages add up to {{ info.wsum|fmt }}%, not 100%. Results are scaled to the total.</div>{% endif %}

  <table>
    <tr><th>Part</th><th>Your marks</th><th>Weightage</th></tr>
    {% for c in r.s.components %}
    <tr><td>{{ c.name }}</td>
      <td>{% if c.got is none %}<small>Not taken yet</small>{% else %}{{ c.got|fmt }} / {{ c.max|fmt }}{% endif %}</td>
      <td>{{ c.weight|fmt }}%</td></tr>
    {% endfor %}
  </table>

  <details>
    <summary>Enter or update your marks</summary>
    <form method="post" action="/update_marks/{{ r.i }}">
      {% for c in r.s.components %}
      <label class="f">{{ c.name }}: marks you got (out of {{ c.max|fmt }})</label>
      <input name="got" inputmode="decimal" value="{{ c.got|fmt }}" placeholder="Leave empty if not taken yet">
      {% endfor %}
      <div class="actions"><button class="btn" type="submit">Save marks</button></div>
    </form>
  </details>

  <div class="actions">
    <a class="btn soft sm" href="/edit/{{ r.i }}">Edit subject</a>
    <form method="post" action="/delete_subject/{{ r.i }}" onsubmit="return confirm('Delete this subject? Its tasks move to General.')">
      <button class="btn danger sm" type="submit">Delete subject</button>
    </form>
  </div>
</div>
{% else %}
<div class="card"><small>No subjects yet. Add your first subject above.</small></div>
{% endfor %}
{% endblock %}
{% block scripts %}
<script>
(function(){
  var w=document.getElementById('welcome');
  if(!w){return;}
  if(sessionStorage.getItem('welcomed')){w.remove();return;}
  function close(){
    sessionStorage.setItem('welcomed','1');
    w.classList.add('hide');
    setTimeout(function(){w.remove();},600);
  }
  document.getElementById('skipw').onclick=close;
  setTimeout(close,4500);
})();
</script>
{% endblock %}
"""

EDIT = """{% extends "base.html" %}
{% from "forms.html" import subject_form %}
{% block content %}
<div class="card">
  <div class="help">Change anything you like. To remove a part, tap Remove next to it. Your tasks stay linked to this subject, even if you rename it.</div>
  {{ subject_form("/edit/" ~ i, s, "Save changes") }}
  <div class="actions"><a class="btn soft sm" href="/">Cancel</a></div>
</div>
{% endblock %}
"""

TASKS = """{% extends "base.html" %}
{% block content %}
<div class="card">
  <details {% if not tasks %}open{% endif %}>
    <summary>+ Add a task</summary>
    <form method="post" action="/add_task">
      <label class="f">What do you need to do?</label>
      <input type="text" name="text" placeholder="e.g. Finish Maths revision" maxlength="120" required>
      <label class="f">Subject</label>
      <select name="subject">
        <option value="">General (no subject)</option>
        {% for name in subject_names %}<option>{{ name }}</option>{% endfor %}
      </select>
      <label class="f">Deadline (optional)</label>
      <input type="date" name="due">
      <label class="f">Priority</label>
      <select name="priority">
        <option>High</option><option selected>Medium</option><option>Low</option>
      </select>
      <div class="help" style="margin-top:14px">
        <b>Want checkboxes?</b> Fill one of these two boxes and the task becomes a checklist. Leave both empty for a simple task.
      </div>
      <label class="f">Number of chapters or parts</label>
      <input name="count" inputmode="numeric" placeholder="e.g. 8">
      <label class="f">What do you call each part?</label>
      <input type="text" name="word" value="Chapter" maxlength="20">
      <label class="f">Or type your own checkboxes, separated by commas</label>
      <input type="text" name="custom" placeholder="e.g. Notes, Practice problems, Revision" maxlength="300">
      <div class="actions"><button class="btn" type="submit">Add task</button></div>
    </form>
  </details>
</div>

{% if tasks %}
<div class="card">
  <div class="line" style="margin-top:0"><span>{{ stats.done }} of {{ stats.total }} finished</span><span>{{ stats.pct }}% work done overall</span></div>
  <div class="bar"><i style="width: {{ stats.pct }}%"></i></div>
</div>
{% endif %}

{% for t in tasks %}
{% set lv = 'good' if t.pct >= 75 else 'mid' if t.pct >= 40 else 'high' %}
<div class="card" id="task-{{ t.id }}">
  <div class="between">
    <div>
      <b class="{{ 'strike' if t.done }}">{{ t.text }}</b><br>
      <small>{{ t.subject or 'General' }}{% if t.due %} &bull; due {{ t.due_text }}{% endif %}</small>
      {% if t.overdue %} <span class="chip high">Overdue</span>{% endif %}
    </div>
    <span class="chip {{ {'High':'high','Medium':'mid','Low':'good'}[t.priority] }}">{{ t.priority }}</span>
  </div>

  <div class="line"><span>
    {% if t["steps"] %}{{ t.steps_done }} of {{ t["steps"]|length }} done{% else %}Work done{% endif %}
  </span><b>{{ t.pct }}%</b></div>
  <div class="bar"><i class="{{ lv }}" style="width: {{ t.pct }}%"></i></div>

  {% if t["steps"] %}
  <div class="steps" style="margin-top:10px">
    {% for st in t["steps"] %}
    <form method="post" action="/toggle_step/{{ t.id }}/{{ loop.index0 }}">
      <label>
        <input type="checkbox" {% if st.done %}checked{% endif %} onchange="this.form.submit()">
        <span class="{{ 'strike' if st.done }}">{{ st.label }}</span>
      </label>
    </form>
    {% endfor %}
  </div>
  {% else %}
  <form method="post" action="/set_progress/{{ t.id }}" style="margin-top:10px">
    <label class="small">Work done</label>
    <select name="p" onchange="this.form.submit()">
      {% set sel = (t.pct // 25) * 25 %}
      {% for v in [0, 25, 50, 75, 100] %}<option value="{{ v }}" {% if v == sel %}selected{% endif %}>{{ v }}%</option>{% endfor %}
    </select>
  </form>
  {% endif %}

  <div class="actions">
    <form method="post" action="/toggle_task/{{ t.id }}"><button class="btn soft sm" type="submit">{{ 'Undo' if t.done else 'Mark all done' if t["steps"] else 'Mark done' }}</button></form>
    <form method="post" action="/delete_task/{{ t.id }}" onsubmit="return confirm('Delete this task?')"><button class="btn danger sm" type="submit">Delete</button></form>
  </div>
</div>
{% else %}
<div class="card"><small>No tasks yet. Add one above.</small></div>
{% endfor %}
{% endblock %}
"""

RESULTS = """{% extends "base.html" %}
{% block content %}
<div class="card">
  <h2>Overall progress</h2>
  <div class="stats">
    <div class="stat"><b>{{ n_subjects }}</b>Subjects</div>
    <div class="stat"><b>{% if overall_avg is none %}-{% else %}{{ overall_avg|fmt }}%{% endif %}</b>Average score so far</div>
    <div class="stat"><b>{{ tasks_done }}/{{ tasks_total }}</b>Tasks done</div>
    <div class="stat"><b class="{{ 'red' if overdue else 'green' }}">{{ overdue }}</b>Overdue tasks</div>
  </div>
</div>

{% for r in rows %}
{% set info = r.info %}
<div class="card">
  <div class="between">
    <h2>{{ r.s.name }}</h2>
    <span class="chip {{ info.level }}">{{ info.tag }}</span>
  </div>

  <div class="sec">Marks scored</div>
  {% for c in r.comps %}
  <div class="line">
    <span>{{ c.name }} <small>({{ c.weight|fmt }}% weightage)</small></span>
    <span>{% if c.pct is none %}<small>Not taken yet</small>{% else %}<b>{{ c.got|fmt }}/{{ c.max|fmt }}</b> ({{ c.pct|fmt }}%){% endif %}</span>
  </div>
  <div class="bar"><i class="{{ c.level }}" style="width: {{ c.bar }}%"></i></div>
  {% endfor %}

  <div class="sec">Grading completed</div>
  <div class="line"><span>{{ info.completed|fmt }}% of the weightage is done</span><small>Secured {{ info.secured|fmt }}% of the final grade</small></div>
  <div class="bar"><i style="width: {{ info.completed }}%"></i></div>

  <div class="sec">Expected result</div>
  {% if info.expected is none %}
    <small>Enter some marks to see your expected result.</small>
  {% elif info.final %}
    <div>Final score <b>{{ info.expected|fmt }}%</b>, grade <b>{{ info.expected_grade }}</b>.</div>
  {% else %}
    <div>If you keep scoring your current average of {{ info.avg|fmt }}%, your final score will be about <b>{{ info.expected|fmt }}%</b>, grade <b>{{ info.expected_grade }}</b>.</div>
  {% endif %}
  <div style="margin-top:6px"><small>Grade now: <b>{{ info.grade_name or '-' }}</b> &nbsp;|&nbsp; Target: {{ r.s.target|fmt }}%</small></div>

  <div class="sec">Where you stand</div>
  <div><b>{{ info.msg }}</b></div>
  {% for line in info.lines %}<div><small>{{ line }}</small></div>{% endfor %}

  <div class="sec">Tasks for this subject</div>
  {% if r.tasks.total %}
  <div class="line"><span>{{ r.tasks.done }} of {{ r.tasks.total }} finished</span><span>{{ r.tasks.pct }}% work done</span></div>
  <div class="bar"><i style="width: {{ r.tasks.pct }}%"></i></div>
  {% else %}<small>No tasks added for this subject yet.</small>{% endif %}
</div>
{% else %}
<div class="card"><small>No subjects yet. Go to Subjects and add your first one to see your results here.</small></div>
{% endfor %}

{% if general.total %}
<div class="card">
  <h2>General tasks</h2>
  <div class="line"><span>{{ general.done }} of {{ general.total }} finished</span><span>{{ general.pct }}% work done</span></div>
  <div class="bar"><i style="width: {{ general.pct }}%"></i></div>
</div>
{% endif %}
{% endblock %}
"""

QUIZ = """{% extends "base.html" %}
{% block content %}
<div class="card">
  {% if result %}
    <h2>You scored {{ result.score }} / {{ questions|length }}</h2>
    <p>{{ result.message }}</p>
  {% else %}
    <small>Answer all 5 questions, then tap Check my answers.</small>
  {% endif %}
  <form method="post" action="/quiz">
    {% for q in questions %}
    {% set qi = loop.index0 %}
    <div class="q">
      <p>{{ loop.index }}. {{ q.q }}</p>
      {% for o in q.options %}
      {% set oi = loop.index0 %}
      <label class="opt {% if result %}{{ 'ok' if oi == q.answer else 'bad' if result.picked[qi] == oi }}{% endif %}">
        <input type="radio" name="q{{ qi }}" value="{{ oi }}" {% if result and result.picked[qi] == oi %}checked{% endif %} required>
        <span>{{ o }}</span>
      </label>
      {% endfor %}
    </div>
    {% endfor %}
    <div class="actions"><button class="btn" type="submit">{{ 'Try again' if result else 'Check my answers' }}</button></div>
  </form>
</div>
{% endblock %}
"""

app.jinja_loader = DictLoader({
    "base.html": BASE,
    "forms.html": FORMS,
    "dashboard.html": DASHBOARD,
    "edit.html": EDIT,
    "tasks.html": TASKS,
    "results.html": RESULTS,
    "quiz.html": QUIZ,
})


def page(template, active, title, subtitle, **ctx):
    return render_template(template, active=active, title=title, subtitle=subtitle, **ctx)


# ----------------------------------------------------------------------------
# Subjects
# ----------------------------------------------------------------------------


def read_subject_form():
    name = clean(request.form.get("name"), 60)
    comps = []
    rows = zip(request.form.getlist("cname"), request.form.getlist("cmax"),
               request.form.getlist("cweight"), request.form.getlist("cgot"))
    for n, m, w, got in rows:
        n = clean(n, 40)
        if not n:
            continue
        mx = num(m, 100.0)
        if mx <= 0:
            mx = 100.0
        gv = num(got)
        if gv is not None:
            gv = max(0.0, min(gv, mx))
        comps.append({"name": n, "max": mx, "weight": max(0.0, num(w, 0.0)), "got": gv})
        if len(comps) >= MAX_COMPONENTS:
            break
    target = max(0.0, min(num(request.form.get("target"), 85.0), 100.0))
    scale = clean(request.form.get("scale"), 80)
    return name, comps, target, scale


def unique_name(name, subjects, skip=None):
    taken = {s["name"] for i, s in enumerate(subjects) if i != skip}
    if name not in taken:
        return name
    n = 2
    while (name + " (" + str(n) + ")") in taken:
        n += 1
    return name + " (" + str(n) + ")"


@app.route("/")
def dashboard():
    d = load()
    return page("dashboard.html", "subjects", "Your subjects",
                "Marks, targets and grades for every subject", **summarize(d))


@app.route("/add_subject", methods=["POST"])
def add_subject():
    d = load()
    name, comps, target, scale = read_subject_form()
    if name and comps and len(d["subjects"]) < MAX_SUBJECTS:
        d["subjects"].append({"name": unique_name(name, d["subjects"]), "target": target,
                              "scale": scale, "components": comps})
        save(d)
    return redirect(url_for("dashboard"))


@app.route("/edit/<int:i>", methods=["GET", "POST"])
def edit_subject(i):
    d = load()
    if i < 0 or i >= len(d["subjects"]):
        return redirect(url_for("dashboard"))
    s = d["subjects"][i]
    if request.method == "POST":
        name, comps, target, scale = read_subject_form()
        old_name = s["name"]
        new_name = unique_name(name, d["subjects"], skip=i) if name else old_name
        if comps:
            s["components"] = comps
        s["name"] = new_name
        s["target"] = target
        s["scale"] = scale
        if new_name != old_name:
            for t in d["tasks"]:
                if t["subject"] == old_name:
                    t["subject"] = new_name
        save(d)
        return redirect(url_for("dashboard") + "#s" + str(i))
    return page("edit.html", "subjects", "Edit subject", s["name"], s=s, i=i)


@app.route("/update_marks/<int:i>", methods=["POST"])
def update_marks(i):
    d = load()
    if 0 <= i < len(d["subjects"]):
        s = d["subjects"][i]
        for c, raw in zip(s["components"], request.form.getlist("got")):
            gv = num(raw)
            c["got"] = max(0.0, min(gv, c["max"])) if gv is not None else None
        save(d)
    return redirect(url_for("dashboard") + "#s" + str(i))


@app.route("/delete_subject/<int:i>", methods=["POST"])
def delete_subject(i):
    d = load()
    if 0 <= i < len(d["subjects"]):
        gone = d["subjects"].pop(i)["name"]
        for t in d["tasks"]:
            if t["subject"] == gone:
                t["subject"] = ""
        save(d)
    return redirect(url_for("dashboard"))


# ----------------------------------------------------------------------------
# Tasks
# ----------------------------------------------------------------------------


def back_to_task(tid):
    return redirect(url_for("tasks_page") + "#task-" + str(tid))


@app.route("/tasks")
def tasks_page():
    d = load()
    return page("tasks.html", "tasks", "Your tasks", "Tick off chapters and track your work",
                tasks=decorate_tasks(d["tasks"]), stats=task_stats(d["tasks"]),
                subject_names=[s["name"] for s in d["subjects"]])


@app.route("/add_task", methods=["POST"])
def add_task():
    d = load()
    text = clean(request.form.get("text"), 120)
    if not text or len(d["tasks"]) >= MAX_TASKS:
        return redirect(url_for("tasks_page"))
    subject = clean(request.form.get("subject"), 60)
    if subject not in [s["name"] for s in d["subjects"]]:
        subject = ""
    priority = request.form.get("priority")
    if priority not in PRIORITIES:
        priority = "Medium"

    labels = [clean(x, 40) for x in request.form.get("custom", "").split(",")]
    labels = [x for x in labels if x][:MAX_STEPS]
    if not labels:
        count = num(request.form.get("count"))
        if count is not None and count >= 1:
            word = clean(request.form.get("word"), 20) or "Chapter"
            labels = [word + " " + str(k) for k in range(1, min(int(count), MAX_STEPS) + 1)]

    d["tasks"].append({
        "id": d["next_id"], "text": text, "done": False, "subject": subject,
        "due": valid_date(request.form.get("due")), "priority": priority,
        "progress": 0, "steps": [{"label": x, "done": False} for x in labels],
    })
    d["next_id"] += 1
    save(d)
    return redirect(url_for("tasks_page"))


def find_task(d, tid):
    for t in d["tasks"]:
        if t["id"] == tid:
            return t
    return None

@app.route("/toggle_task/<int:tid>", methods=["POST"])
def toggle_task(tid):
    d = load()
    t = find_task(d, tid)
    if t:
        new_state = not t["done"]
        t["done"] = new_state
        t["progress"] = 100 if new_state else 0
        for st in t["steps"]:
            st["done"] = new_state
        save(d)
    return back_to_task(tid)


@app.route("/toggle_step/<int:tid>/<int:idx>", methods=["POST"])
def toggle_step(tid, idx):
    d = load()
    t = find_task(d, tid)
    if t and 0 <= idx < len(t["steps"]):
        t["steps"][idx]["done"] = not t["steps"][idx]["done"]
        t["done"] = steps_done(t) == len(t["steps"])
        t["progress"] = task_progress(t)
        save(d)
    return back_to_task(tid)


@app.route("/set_progress/<int:tid>", methods=["POST"])
def set_progress(tid):
    d = load()
    t = find_task(d, tid)
    if t and not t["steps"]:
        p = num(request.form.get("p"), 0.0)
        p = int(max(0, min(100, p)))
        t["progress"] = p
        t["done"] = (p == 100)
        save(d)
    return back_to_task(tid)


@app.route("/delete_task/<int:tid>", methods=["POST"])
def delete_task(tid):
    d = load()
    d["tasks"] = [t for t in d["tasks"] if t["id"] != tid]
    save(d)
    return redirect(url_for("tasks_page"))


# ----------------------------------------------------------------------------
# Results and quiz
# ----------------------------------------------------------------------------


@app.route("/results")
def results_page():
    d = load()
    return page("results.html", "results", "Your results",
                "How much you have done and what to expect", **summarize(d))


@app.route("/quiz", methods=["GET", "POST"])
def quiz_page():
    result = None
    if request.method == "POST":
        picked = []
        score = 0
        for qi, q in enumerate(QUESTIONS):
            choice = request.form.get("q" + str(qi), "")
            idx = int(choice) if choice.isdigit() and int(choice) < len(q["options"]) else -1
            picked.append(idx)
            if idx == q["answer"]:
                score += 1
        if score == len(QUESTIONS):
            message = "Perfect score. You are ready!"
        elif score >= 3:
            message = "Good work. Check the green answers and try once more."
        else:
            message = "Keep practising. The green answers show the correct choices."
        result = {"score": score, "picked": picked, "message": message}
    return page("quiz.html", "quiz", "Quick quiz", "Five questions to test yourself",
                questions=QUESTIONS, result=result)


@app.errorhandler(404)
def not_found(e):
    return redirect(url_for("dashboard"))


if __name__ == "__main__":
    app.run(debug=True)



# =====================================================================
# EXTRA FEATURES: dark mode, charts, study timer + notes, printable report
# (this whole block goes at the very bottom of flask_app.py)
# =====================================================================
from datetime import timedelta
from flask import jsonify
from jinja2 import ChoiceLoader
from markupsafe import Markup, escape

MAX_NOTES = 300
MAX_STUDY = 2000


# ---------- extra per-visitor storage (notes + study log) ----------
def xclean(x):
    out = {"notes": [], "study": [], "next_note": 1}
    if not isinstance(x, dict):
        return out
    top = 0
    for n in x.get("notes", []):
        if not isinstance(n, dict):
            continue
        try:
            nid = int(n.get("id"))
        except (TypeError, ValueError):
            continue
        top = max(top, nid)
        out["notes"].append({"id": nid, "subject": clean(n.get("subject"), 60),
                             "text": str(n.get("text") or "")[:1000], "when": clean(n.get("when"), 20)})
    for e in x.get("study", []):
        if not isinstance(e, dict):
            continue
        m = num(e.get("minutes"))
        dt = valid_date(e.get("date"))
        if m is not None and dt:
            out["study"].append({"date": dt, "subject": clean(e.get("subject"), 60),
                                 "minutes": int(max(0, min(600, round(m))))})
    try:
        nn = int(x.get("next_note", 1))
    except (TypeError, ValueError):
        nn = 1
    out["next_note"] = max(nn, top + 1)
    return out


def xload():
    data = {}
    path = os.path.join(DATA_DIR, g.uid + ".extra.json")
    if os.path.exists(path):
        try:
            with open(path) as f:
                data = json.load(f)
        except Exception:
            data = {}
    return xclean(data)


def xsave(x):
    path = os.path.join(DATA_DIR, g.uid + ".extra.json")
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(x, f)
    os.replace(tmp, path)


def mins_text(m):
    m = int(m)
    if m >= 60:
        return str(m // 60) + " h " + str(m % 60) + " min"
    return str(m) + " min"


# ---------- tiny SVG chart helpers (work in light and dark mode) ----------
def lvl_color(level):
    return {"good": "var(--green)", "mid": "var(--amber)", "high": "var(--red)",
            "blue": "var(--blue)"}.get(level, "var(--blue)")


TXT = 'style="fill:var(--ink);font:600 12px system-ui,sans-serif"'
TXT_S = 'style="fill:var(--mute);font:11px system-ui,sans-serif"'


def chart_avg(rows):
    h = 40 * len(rows) + 4
    p = ['<svg viewBox="0 0 320 %d" width="100%%" role="img" aria-label="Average score against target" style="display:block">' % h]
    for k, r in enumerate(rows):
        y = k * 40
        s, info = r["s"], r["info"]
        p.append('<text x="0" y="%d" %s>%s</text>' % (y + 12, TXT, escape(s["name"][:30])))
        p.append('<rect x="0" y="%d" width="270" height="10" rx="5" style="fill:var(--line)"/>' % (y + 18))
        if info["avg"] is not None:
            w = max(0.0, min(100.0, info["avg"])) * 2.7
            p.append('<rect x="0" y="%d" width="%.1f" height="10" rx="5" style="fill:%s"/>' % (y + 18, w, lvl_color(level_for(info["avg"]))))
            label = fmt(info["avg"]) + "%"
        else:
            label = "no marks"
        p.append('<rect x="%.1f" y="%d" width="3" height="18" rx="1.5" style="fill:var(--ink)"/>' % (s["target"] * 2.7 - 1.5, y + 14))
        p.append('<text x="276" y="%d" %s>%s</text>' % (y + 27, TXT, label))
    p.append("</svg>")
    return Markup("".join(p))


def chart_split(rows):
    use = [r for r in rows if r["info"]["wsum"] > 0]
    if not use:
        return Markup("<small>Set the weightages to see this chart.</small>")
    h = 52 * len(use) + 4
    p = ['<svg viewBox="0 0 320 %d" width="100%%" role="img" aria-label="Secured, lost and open share of the final grade" style="display:block">' % h]
    for k, r in enumerate(use):
        y = k * 52
        s, info = r["s"], r["info"]
        secured = max(0.0, info["secured"])
        lost = max(0.0, info["completed"] - info["secured"])
        openp = max(0.0, info["remain"])
        p.append('<text x="0" y="%d" %s>%s</text>' % (y + 12, TXT, escape(s["name"][:30])))
        p.append('<clipPath id="cp%d"><rect x="0" y="%d" width="300" height="14" rx="7"/></clipPath>' % (k, y + 18))
        p.append('<g clip-path="url(#cp%d)">' % k)
        p.append('<rect x="0" y="%d" width="300" height="14" style="fill:var(--line)"/>' % (y + 18))
        x0 = 0.0
        for val, col in ((secured, "var(--green)"), (lost, "var(--red)")):
            w = min(300 - x0, val * 3.0)
            if w > 0:
                p.append('<rect x="%.1f" y="%d" width="%.1f" height="14" style="fill:%s"/>' % (x0, y + 18, w, col))
                x0 += w
        p.append("</g>")
        p.append('<rect x="%.1f" y="%d" width="3" height="22" rx="1.5" style="fill:var(--ink)"/>' % (s["target"] * 3.0 - 1.5, y + 14))
        p.append('<text x="0" y="%d" %s>secured %s%% | lost %s%% | still open %s%% | target %s%%</text>'
                 % (y + 46, TXT_S, fmt(secured), fmt(lost), fmt(openp), fmt(s["target"])))
    p.append("</svg>")
    return Markup("".join(p))


def chart_comp(comps):
    n = len(comps)
    if n == 0:
        return Markup("")
    plot_w = 300.0
    slot = plot_w / n
    bw = min(44.0, slot * 0.62)
    nm = 10 if n <= 6 else 7 if n <= 9 else 5
    p = ['<svg viewBox="0 0 320 156" width="100%" role="img" aria-label="Score in each part" style="display:block">']
    for k, c in enumerate(comps):
        cx = 10 + slot * k + slot / 2
        x = cx - bw / 2
        p.append('<rect x="%.1f" y="22" width="%.1f" height="90" rx="5" style="fill:var(--line)"/>' % (x, bw))
        if c["pct"] is not None:
            hh = max(0.0, min(100.0, c["pct"])) * 0.9
            p.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="5" style="fill:%s"/>'
                     % (x, 112 - hh, bw, hh, lvl_color(c["level"])))
            val = fmt(c["pct"]) + "%"
        else:
            val = "-"
        p.append('<text x="%.1f" y="16" text-anchor="middle" %s>%s</text>' % (cx, TXT, val))
        p.append('<text x="%.1f" y="127" text-anchor="middle" %s>%s</text>' % (cx, TXT_S, escape(c["name"][:nm])))
        p.append('<text x="%.1f" y="141" text-anchor="middle" %s>%s%%</text>' % (cx, TXT_S, fmt(c["weight"])))
    p.append("</svg>")
    return Markup("".join(p))


def chart_donut(done, prog, todo):
    total = done + prog + todo
    if total == 0:
        return Markup("<small>No tasks yet.</small>")
    r = 42
    c = 2 * math.pi * r
    p = ['<svg viewBox="0 0 120 120" width="150" height="150" role="img" aria-label="Tasks finished, in progress and not started">']
    off = 0.0
    for n, col in ((done, "var(--green)"), (prog, "var(--amber)"), (todo, "var(--line)")):
        if n <= 0:
            continue
        ln = c * n / total
        p.append('<circle cx="60" cy="60" r="%d" fill="none" stroke-width="16" style="stroke:%s" '
                 'stroke-dasharray="%.2f %.2f" stroke-dashoffset="%.2f" transform="rotate(-90 60 60)"/>' % (r, col, ln, c - ln, -off))
        off += ln
    p.append('<text x="60" y="58" text-anchor="middle" style="fill:var(--ink);font:700 22px Georgia,serif">%d</text>' % total)
    p.append('<text x="60" y="74" text-anchor="middle" %s>tasks</text>' % TXT_S)
    p.append("</svg>")
    return Markup("".join(p))


def task_counts(d):
    done = prog = todo = 0
    for t in d["tasks"]:
        if t["done"]:
            done += 1
        elif task_progress(t) > 0:
            prog += 1
        else:
            todo += 1
    return done, prog, todo


# ---------- study statistics ----------
def study_stats(x):
    today = date.today()
    days = [today - timedelta(days=k) for k in range(6, -1, -1)]
    by_day = {dd.isoformat(): 0 for dd in days}
    by_sub = {}
    for e in x["study"]:
        if e["date"] in by_day:
            by_day[e["date"]] += e["minutes"]
        key = e["subject"] or "General"
        by_sub[key] = by_sub.get(key, 0) + e["minutes"]
    today_total = by_day[today.isoformat()]
    week_total = sum(by_day.values())
    top = max(list(by_day.values()) + [30])
    p = ['<svg viewBox="0 0 320 150" width="100%" role="img" aria-label="Minutes studied in the last 7 days" style="display:block">']
    for k, dd in enumerate(days):
        v = by_day[dd.isoformat()]
        cx = 22 + k * 46
        hh = 90.0 * v / top
        p.append('<rect x="%d" y="24" width="28" height="90" rx="6" style="fill:var(--line)"/>' % (cx - 14))
        if v > 0:
            p.append('<rect x="%d" y="%.1f" width="28" height="%.1f" rx="6" style="fill:var(--blue)"/>' % (cx - 14, 114 - hh, hh))
        p.append('<text x="%d" y="16" text-anchor="middle" %s>%s</text>' % (cx, TXT_S, v if v else "-"))
        p.append('<text x="%d" y="132" text-anchor="middle" %s>%s</text>' % (cx, TXT_S, dd.strftime("%a")))
    p.append("</svg>")
    subjects = sorted(by_sub.items(), key=lambda kv: -kv[1])
    return {"today": today_total, "week": week_total, "today_text": mins_text(today_total),
            "week_text": mins_text(week_total), "chart": Markup("".join(p)),
            "subjects": [(n, mins_text(m)) for n, m in subjects]}


# ---------- page templates ----------
CHARTS = """{% extends "base.html" %}
{% block content %}
{% if not rows %}
<div class="card"><small>Add a subject and enter some marks first. Your charts will show up here.</small></div>
{% else %}
<div class="card">
  <h2>Average vs target</h2>
  <div class="small">The bar is your average on finished work. The black line is your target.</div>
  {{ c_avg }}
</div>
<div class="card">
  <h2>Where your marks went</h2>
  <div class="small">Each bar is 100% of the final grade. The black line is your target.</div>
  {{ c_split }}
  <div class="legend">
    <span><i style="background:var(--green)"></i>Secured</span>
    <span><i style="background:var(--red)"></i>Lost on finished work</span>
    <span><i style="background:var(--line)"></i>Still open</span>
  </div>
</div>
{% for r in rows %}
<div class="card">
  <h2>{{ r.s.name }}</h2>
  <div class="small">Score in each part. Under each name: its weightage.</div>
  {{ r.chart }}
</div>
{% endfor %}
{% endif %}
<div class="card">
  <h2>Your tasks</h2>
  <div class="donutrow">
    {{ donut }}
    <div class="legend" style="flex-direction:column;gap:6px;font-size:14px">
      <span><i style="background:var(--green)"></i>Finished: {{ counts[0] }}</span>
      <span><i style="background:var(--amber)"></i>In progress: {{ counts[1] }}</span>
      <span><i style="background:var(--line)"></i>Not started: {{ counts[2] }}</span>
    </div>
  </div>
</div>
<div class="card noprint">
  <a class="btn" href="/report">Print or save report as PDF</a>
</div>
{% endblock %}
"""

STUDY = """{% extends "base.html" %}
{% block content %}
<div class="card">
  <h2>Study timer</h2>
  <label class="f">What are you studying? (optional)</label>
  <select id="tsub">
    <option value="">General</option>
    {% for n in subject_names %}<option>{{ n }}</option>{% endfor %}
  </select>
  <div class="actions" id="modes">
    <button class="btn soft sm" type="button" data-m="25" data-k="focus">Focus 25</button>
    <button class="btn soft sm" type="button" data-m="50" data-k="focus">Focus 50</button>
    <button class="btn soft sm" type="button" data-m="5" data-k="break">Break 5</button>
    <button class="btn soft sm" type="button" data-m="15" data-k="break">Long break 15</button>
  </div>
  <label class="f">Or choose your own minutes</label>
  <input id="tmin" inputmode="numeric" value="25">
  <div class="timer" id="tshow">25:00</div>
  <div class="bar"><i id="tbar" style="width:0%"></i></div>
  <div class="actions">
    <button class="btn" id="tgo" type="button">Start</button>
    <button class="btn soft" id="treset" type="button">Reset</button>
  </div>
  <p class="small" id="tmsg">Finished focus sessions are saved to your study log automatically. Keep this page open while the timer runs.</p>
</div>

<div class="card">
  <h2>Study log</h2>
  <div class="stats">
    <div class="stat"><b>{{ st.today_text }}</b>studied today</div>
    <div class="stat"><b>{{ st.week_text }}</b>in the last 7 days</div>
  </div>
  <div class="sec">Last 7 days (minutes)</div>
  {{ st.chart }}
  {% if st.subjects %}
  <div class="sec">By subject (all time)</div>
  <table>
    {% for name, text in st.subjects %}<tr><td>{{ name }}</td><td>{{ text }}</td></tr>{% endfor %}
  </table>
  {% endif %}
  <details>
    <summary>Add study time by hand</summary>
    <form method="post" action="/log_study">
      <label class="f">Minutes studied</label>
      <input name="minutes" inputmode="numeric" placeholder="e.g. 45" required>
      <label class="f">Subject</label>
      <select name="subject">
        <option value="">General</option>
        {% for n in subject_names %}<option>{{ n }}</option>{% endfor %}
      </select>
      <div class="actions"><button class="btn" type="submit">Save</button></div>
    </form>
  </details>
</div>

<div class="card">
  <h2>Notes</h2>
  <details {% if not notes %}open{% endif %}>
    <summary>+ Add a note</summary>
    <form method="post" action="/add_note">
      <label class="f">Subject</label>
      <select name="subject">
        <option value="">General</option>
        {% for n in subject_names %}<option>{{ n }}</option>{% endfor %}
      </select>
      <label class="f">Your note</label>
      <textarea name="text" rows="4" maxlength="1000" placeholder="e.g. Formulas to remember, doubts to ask, important topics" required></textarea>
      <div class="actions"><button class="btn" type="submit">Save note</button></div>
    </form>
  </details>
  {% for n in notes %}
  <div class="note">
    <div class="between">
      <span class="chip blue">{{ n.subject or 'General' }}</span>
      <small>{{ n.when }}</small>
    </div>
    <div class="notetext">{{ n.text }}</div>
    <form method="post" action="/delete_note/{{ n.id }}" onsubmit="return confirm('Delete this note?')">
      <button class="btn danger sm" type="submit">Delete</button>
    </form>
  </div>
  {% else %}
  <small>No notes yet.</small>
  {% endfor %}
</div>
{% endblock %}
{% block scripts %}
<script>
(function(){
  function $(id){return document.getElementById(id);}
  var total=25*60,left=total,run=false,endAt=0,tick=null,kind='focus',lock=null;
  function fmtT(s){var m=Math.floor(s/60),x=s%60;return (m<10?'0':'')+m+':'+(x<10?'0':'')+x;}
  function show(){
    $('tshow').textContent=fmtT(left);
    $('tbar').style.width=(total?(100-left/total*100):0)+'%';
    document.title=run?(fmtT(left)+' - Study'):'Study - Exam Readiness';
  }
  function stop(){
    run=false;
    if(tick){clearInterval(tick);tick=null;}
    if(lock){try{lock.release();}catch(e){}lock=null;}
    $('tgo').textContent=(left<total&&left>0)?'Resume':'Start';
  }
  function setMin(m,k){
    m=Math.max(1,Math.min(180,parseInt(m,10)||25));
    stop();kind=k||'focus';total=m*60;left=total;$('tmin').value=m;
    $('tgo').textContent='Start';show();
  }
  function beep(){
    try{
      var a=new (window.AudioContext||window.webkitAudioContext)();
      [0,0.35,0.7].forEach(function(t){
        var o=a.createOscillator(),g=a.createGain();
        o.frequency.value=880;o.connect(g);g.connect(a.destination);
        g.gain.setValueAtTime(0.2,a.currentTime+t);
        o.start(a.currentTime+t);o.stop(a.currentTime+t+0.2);
      });
    }catch(e){}
    if(navigator.vibrate){navigator.vibrate([300,150,300]);}
  }
  function logIt(mins){
    fetch('/log_study',{method:'POST',
      headers:{'X-Requested-With':'fetch','Content-Type':'application/x-www-form-urlencoded'},
      body:'minutes='+mins+'&subject='+encodeURIComponent($('tsub').value)})
    .then(function(r){return r.json();})
    .then(function(j){$('tmsg').textContent='Session saved: '+mins+' min. Studied today: '+j.today+' min. Reload the page to see your log.';})
    .catch(function(){$('tmsg').textContent='Time is up! It could not be saved automatically. Use Add study time by hand below.';});
  }
  function finish(){
    stop();left=0;show();beep();
    var mins=Math.round(total/60);
    if(kind==='focus'){logIt(mins);}
    else{$('tmsg').textContent='Break over. Ready for the next focus session?';}
    $('tgo').textContent='Start';
  }
  $('tgo').onclick=function(){
    if(run){left=Math.max(0,Math.ceil((endAt-Date.now())/1000));stop();show();return;}
    if(left<=0){left=total;}
    run=true;endAt=Date.now()+left*1000;$('tgo').textContent='Pause';
    if(navigator.wakeLock){navigator.wakeLock.request('screen').then(function(l){lock=l;}).catch(function(){});}
    tick=setInterval(function(){
      left=Math.max(0,Math.ceil((endAt-Date.now())/1000));show();
      if(left<=0){finish();}
    },250);
    show();
  };
  $('treset').onclick=function(){stop();left=total;$('tgo').textContent='Start';show();};
  $('tmin').onchange=function(){setMin(this.value,'focus');};
  document.querySelectorAll('#modes button').forEach(function(b){
    b.onclick=function(){setMin(b.getAttribute('data-m'),b.getAttribute('data-k'));};
  });
  show();
})();
</script>
{% endblock %}
"""

REPORT = """{% extends "base.html" %}
{% block content %}
<div class="card noprint">
  <button class="btn" type="button" onclick="window.print()">Save as PDF / Print</button>
  <div class="help">On your phone: tap the button, then choose <b>Save as PDF</b> as the printer. On a laptop: choose <b>Save as PDF</b> as the destination.</div>
</div>
<div class="card">
  <h2>Summary</h2>
  <div class="small">Created on {{ today }}</div>
  <div class="stats" style="margin-top:8px">
    <div class="stat"><b>{{ n_subjects }}</b>Subjects</div>
    <div class="stat"><b>{% if overall_avg is none %}-{% else %}{{ overall_avg|fmt }}%{% endif %}</b>Average score so far</div>
    <div class="stat"><b>{{ tasks_done }}/{{ tasks_total }}</b>Tasks done</div>
    <div class="stat"><b>{{ study_week }}</b>Studied in the last 7 days</div>
  </div>
</div>
{% if rows %}
<div class="card">
  <h2>Average vs target</h2>
  {{ c_avg }}
</div>
<div class="card">
  <h2>Where your marks went</h2>
  {{ c_split }}
  <div class="legend">
    <span><i style="background:var(--green)"></i>Secured</span>
    <span><i style="background:var(--red)"></i>Lost on finished work</span>
    <span><i style="background:var(--line)"></i>Still open</span>
  </div>
</div>
{% endif %}
{% for r in rows %}
{% set info = r.info %}
<div class="card">
  <div class="between">
    <h2>{{ r.s.name }}</h2>
    <span class="chip {{ info.level }}">{{ info.tag }}</span>
  </div>
  <div class="small">Grade now: <b>{{ info.grade_name or '-' }}</b> &nbsp;|&nbsp; Target: {{ r.s.target|fmt }}% &nbsp;|&nbsp; Secured: {{ info.secured|fmt }}% of the final grade</div>
  <table>
    <tr><th>Part</th><th>Your marks</th><th>Weightage</th></tr>
    {% for c in r.comps %}
    <tr><td>{{ c.name }}</td>
      <td>{% if c.pct is none %}Not taken yet{% else %}{{ c.got|fmt }} / {{ c.max|fmt }} ({{ c.pct|fmt }}%){% endif %}</td>
      <td>{{ c.weight|fmt }}%</td></tr>
    {% endfor %}
  </table>
  <div><b>{{ info.msg }}</b></div>
  {% for line in info.lines %}<div><small>{{ line }}</small></div>{% endfor %}
</div>
{% endfor %}
<div class="card">
  <h2>Tasks</h2>
  {% if tasks %}
  <table>
    <tr><th>Task</th><th>Subject</th><th>Due</th><th>Done</th></tr>
    {% for t in tasks %}
    <tr><td>{{ t.text }}</td><td>{{ t.subject or 'General' }}</td><td>{{ t.due_text or '-' }}</td><td>{{ t.pct }}%</td></tr>
    {% endfor %}
  </table>
  {% else %}<small>No tasks.</small>{% endif %}
</div>
{% if study_subjects %}
<div class="card">
  <h2>Study time</h2>
  <table>
    {% for name, text in study_subjects %}<tr><td>{{ name }}</td><td>{{ text }}</td></tr>{% endfor %}
  </table>
</div>
{% endif %}
{% endblock %}
"""

app.jinja_loader = ChoiceLoader([
    DictLoader({"charts.html": CHARTS, "study.html": STUDY, "report.html": REPORT}),
    app.jinja_loader,
])


# ---------- routes ----------
@app.route("/charts")
def charts_view():
    d = load()
    s = summarize(d)
    rows = [{"s": r["s"], "chart": chart_comp(r["comps"])} for r in s["rows"]]
    done, prog, todo = task_counts(d)
    return page("charts.html", "charts", "Charts", "Your marks and tasks as pictures",
                rows=rows, c_avg=chart_avg(s["rows"]), c_split=chart_split(s["rows"]),
                donut=chart_donut(done, prog, todo), counts=(done, prog, todo))


@app.route("/study")
def study_view():
    d = load()
    x = xload()
    notes = sorted(x["notes"], key=lambda n: -n["id"])
    return page("study.html", "study", "Study", "Focus timer, study log and notes",
                subject_names=[s["name"] for s in d["subjects"]], st=study_stats(x), notes=notes)


@app.route("/log_study", methods=["POST"])
def log_study():
    d = load()
    x = xload()
    mins = num(request.form.get("minutes"))
    subj = clean(request.form.get("subject"), 60)
    if subj not in [s["name"] for s in d["subjects"]]:
        subj = ""
    if mins is not None and 1 <= mins <= 600:
        x["study"].append({"date": date.today().isoformat(), "subject": subj, "minutes": int(round(mins))})
        x["study"] = x["study"][-MAX_STUDY:]
        xsave(x)
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify(ok=True, today=study_stats(x)["today"])
    return redirect(url_for("study_view"))


@app.route("/add_note", methods=["POST"])
def add_note():
    d = load()
    x = xload()
    text = str(request.form.get("text") or "").replace("\r", "").strip()[:1000]
    subj = clean(request.form.get("subject"), 60)
    if subj not in [s["name"] for s in d["subjects"]]:
        subj = ""
    if text and len(x["notes"]) < MAX_NOTES:
        x["notes"].append({"id": x["next_note"], "subject": subj, "text": text,
                           "when": datetime.now().strftime("%d %b %Y")})
        x["next_note"] += 1
        xsave(x)
    return redirect(url_for("study_view") + "#notes")


@app.route("/delete_note/<int:nid>", methods=["POST"])
def delete_note(nid):
    x = xload()
    x["notes"] = [n for n in x["notes"] if n["id"] != nid]
    xsave(x)
    return redirect(url_for("study_view"))


@app.route("/report")
def report_view():
    d = load()
    s = summarize(d)
    x = xload()
    st = study_stats(x)
    return page("report.html", "results", "Exam readiness report", "Your marks, tasks and study time",
                today=date.today().strftime("%d %b %Y"), c_avg=chart_avg(s["rows"]),
                c_split=chart_split(s["rows"]), tasks=decorate_tasks(d["tasks"]),
                study_week=st["week_text"], study_subjects=st["subjects"], **s)


# ---------- dark mode, print styles, extra tabs (added to every page) ----------
XHEAD = """
<style>
textarea{width:100%;padding:11px 12px;border:1px solid var(--line);border-radius:10px;font:inherit;background:#fff;color:var(--ink);resize:vertical}
.timer{font:700 56px/1.1 Georgia,serif;text-align:center;margin:10px 0 6px;color:var(--ink)}
.legend{display:flex;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--mute);margin-top:6px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px}
.donutrow{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.note{border-top:1px solid var(--line);padding:10px 0}
.notetext{white-space:pre-wrap;margin:6px 0 8px}
.tabs a{font-size:11px}
.themebtn{position:fixed;top:10px;right:10px;z-index:50;border:0;border-radius:99px;padding:8px 12px;background:rgba(255,255,255,.2);color:#fff;font-size:16px;cursor:pointer}
html[data-theme=dark]{--ink:#e7ecf8;--paper:#0e1424;--card:#161e36;--line:#283152;--mute:#9aa7c7;--blue:#7ea0ff;--red:#ff6b64;--green:#3ccb8a;--amber:#f0b032;color-scheme:dark}
html[data-theme=dark] .top{background:#0a0f1c}
html[data-theme=dark] input,html[data-theme=dark] select,html[data-theme=dark] textarea{background:#0f1730;color:var(--ink)}
html[data-theme=dark] .btn{background:#4f78ff;color:#fff}
html[data-theme=dark] .btn.soft{background:#1f2b52;color:#a9c0ff}
html[data-theme=dark] .btn.danger{background:#3a1c26;color:#ff9a94}
html[data-theme=dark] .chip.good{background:#12392a;color:#6fe0ab}
html[data-theme=dark] .chip.mid{background:#3d2f0c;color:#f3c25a}
html[data-theme=dark] .chip.high{background:#40181a;color:#ff9b95}
html[data-theme=dark] .chip.grey{background:#252d47;color:#aab5d1}
html[data-theme=dark] .chip.blue{background:#1b2a55;color:#a9c0ff}
html[data-theme=dark] .stat{background:#1b2542}
html[data-theme=dark] .help{background:#182349}
html[data-theme=dark] .warn{background:#3a2d0c;color:#f3c25a}
html[data-theme=dark] .comp{background:#121a30}
html[data-theme=dark] .bar{background:#26304f}
html[data-theme=dark] .opt.ok{background:#12392a}
html[data-theme=dark] .opt.bad{background:#40181a}
html[data-theme=dark] .tabs{background:#0f1730}
@media print{
  :root,html[data-theme=dark]{--ink:#17233b;--paper:#fff;--card:#fff;--line:#dfe4ee;--mute:#66728a;--blue:#2f5bea;--red:#d6403a;--green:#1f9d62;--amber:#c97a06}
  body{background:#fff;color:#17233b;padding-bottom:0}
  .tabs,.themebtn,.noprint,#welcome{display:none!important}
  .top{background:#fff;color:#17233b;padding:0 0 8px;border-bottom:2px solid #17233b}
  .top h1,.top .brand,.top p{color:#17233b}
  .card{break-inside:avoid;border:1px solid #cfd6e6}
  *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
}
</style>
<script>
try{var _t=localStorage.getItem('theme');if(!_t){_t=(window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches)?'dark':'light';}document.documentElement.setAttribute('data-theme',_t);}catch(e){}
</script>
"""

XBODY = """
<button class="themebtn" id="themebtn" type="button" aria-label="Switch between light and dark mode"></button>
<script>
(function(){
  var b=document.getElementById('themebtn'),prev=null;
  function cur(){return document.documentElement.getAttribute('data-theme')||'light';}
  function paint(){b.innerHTML=cur()==='dark'?'&#9728;&#65039;':'&#127769;';}
  b.onclick=function(){
    var n=cur()==='dark'?'light':'dark';
    document.documentElement.setAttribute('data-theme',n);
    try{localStorage.setItem('theme',n);}catch(e){}
    paint();
  };
  window.addEventListener('beforeprint',function(){prev=cur();document.documentElement.setAttribute('data-theme','light');});
  window.addEventListener('afterprint',function(){if(prev){document.documentElement.setAttribute('data-theme',prev);}});
  paint();
})();
</script>
"""

RESULTS_EXTRA = """
<div class="card noprint">
  <h2>More</h2>
  <div class="actions" style="margin-top:0">
    <a class="btn soft sm" href="/charts">See charts</a>
    <a class="btn soft sm" href="/report">Print or save as PDF</a>
  </div>
</div>
"""


@app.after_request
def add_extras(resp):
    try:
        if resp.status_code != 200 or resp.mimetype != "text/html" or resp.direct_passthrough:
            return resp
        h = resp.get_data(as_text=True)
        if "</head>" not in h:
            return resp
        path = request.path
        h = h.replace("</head>", XHEAD + "</head>", 1)
        tabs = ""
        for url, icon, label in (("/charts", "&#128200;", "Charts"), ("/study", "&#9200;", "Study")):
            on = ' class="on"' if path == url else ""
            tabs += '<a href="%s"%s><span>%s</span>%s</a>' % (url, on, icon, label)
        h = h.replace("</nav>", tabs + "</nav>", 1)
        if path == "/results":
            h = h.replace("</main>", RESULTS_EXTRA + "</main>", 1)
        h = h.replace("</body>", XBODY + "</body>", 1)
        resp.set_data(h)
    except Exception:
        pass
    return resp