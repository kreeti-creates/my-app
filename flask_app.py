import json
import os
import re
from datetime import date
from flask import Flask, render_template_string, request, redirect, url_for

app = Flask(__name__)
DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")

QUESTIONS = [
    {"q": "Which language is used to build this app's logic?", "options": ["Python", "Photoshop", "Excel"], "answer": 0},
    {"q": "What does HTML do?", "options": ["Stores marks", "Builds page structure", "Sends emails"], "answer": 1},
    {"q": "Flask is a...", "options": ["Python web framework", "Database", "Browser"], "answer": 0},
    {"q": "What does CSS do?", "options": ["Styles the page", "Runs Python", "Hosts the site"], "answer": 0},
    {"q": "PythonAnywhere is used to...", "options": ["Edit photos", "Host the app online", "Play music"], "answer": 1},
]


def fmt(x):
    if x is None:
        return "-"
    try:
        x = float(x)
    except (TypeError, ValueError):
        return str(x)
    return str(int(x)) if x == int(x) else "%.1f" % x


app.add_template_filter(fmt, "fmt")


def num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def migrate(d):
    for s in d.get("subjects", []):
        if "components" not in s:
            total = s.get("q1max", 20) + s.get("q2max", 20) + s.get("endmax", 60)
            comps = []
            for nm, g, m in [("Quiz 1", "q1", "q1max"), ("Quiz 2", "q2", "q2max"), ("End Term", "end", "endmax")]:
                mx = s.get(m, 100) or 100
                comps.append({"name": nm, "max": mx, "weight": round(mx / total * 100, 1), "got": s.get(g)})
            s["components"] = comps
        s.setdefault("scale", "")
    for t in d.get("tasks", []):
        t.setdefault("subject", "")
        t.setdefault("due", "")
        t.setdefault("priority", "Medium")
    return d


def load():
    d = {"subjects": [], "tasks": [], "next_id": 1}
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE) as f:
                d = json.load(f)
        except Exception:
            pass
    return migrate(d)


def save(d):
    with open(DATA_FILE, "w") as f:
        json.dump(d, f)


def parse_scale(text):
    pairs = re.findall(r"([^=:\s,]+)\s*[=:]\s*([\d.]+)", text or "")
    scale = [(g, float(c)) for g, c in pairs]
    scale.sort(key=lambda x: -x[1])
    return scale


def grade_for(scale, pct):
    if not scale or pct is None:
        return ""
    for g, cut in scale:
        if pct >= cut:
            return g
    return "Below " + scale[-1][0]


def analyse(s):
    comps = s["components"]
    total_w = sum(c["weight"] for c in comps) or 1.0
    target = s["target"]
    graded = [c for c in comps if c["got"] is not None]
    ungraded = [c for c in comps if c["got"] is None]
    earned = sum(c["got"] / c["max"] * c["weight"] for c in graded)
    earned_pct = earned / total_w * 100
    done_w = sum(c["weight"] for c in graded)
    avg = earned / done_w * 100 if done_w > 0 else None
    scale = parse_scale(s.get("scale", ""))
    info = {"lines": [], "grade": ""}

    if graded and avg is not None:
        info["lines"].append("Secured so far: %.1f%% of the final grade (average %.1f%% on completed work)." % (earned_pct, avg))

    if not ungraded:
        ok = earned_pct >= target
        info.update(msg="Final score: %.1f%%" % earned_pct, level="good" if ok else "high",
                    tag="Target met" if ok else "Target missed")
        info["grade"] = grade_for(scale, earned_pct)
        return info

    info["grade"] = grade_for(scale, avg)
    need = target / 100.0 * total_w - earned
    rem_w = sum(c["weight"] for c in ungraded)
    if need <= 0:
        info.update(msg="Target already secured. Any score on the remaining work is enough.", level="good", tag="Safe")
        return info
    if rem_w <= 0 or need > rem_w:
        best = (earned + rem_w) / total_w * 100
        info.update(msg="Target not reachable. Best possible is %.1f%%." % best, level="high", tag="High risk")
        return info
    req = need / rem_w * 100
    level = "high" if req > 80 else "mid" if req > 50 else "good"
    tag = {"high": "High risk", "mid": "Medium risk", "good": "On track"}[level]
    info.update(msg="You need an average of %.0f%% on the remaining work." % req, level=level, tag=tag)
    for c in ungraded:
        info["lines"].append("%s: at least %s out of %s" % (c["name"], fmt(req * c["max"] / 100), fmt(c["max"])))
    return info


PAGE = """
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Exam Readiness Dashboard</title>
<style>
  body{font-family:Arial,sans-serif;margin:0;background:#f2f5fa;color:#222}
  header{background:#1f3a5f;color:#fff;padding:16px}
  header h1{margin:0;font-size:20px}
  nav a{color:#cfe3ff;margin-right:14px;font-size:14px;text-decoration:none}
  main{padding:14px;max-width:700px;margin:auto}
  .card{background:#fff;border-radius:10px;padding:14px;margin-bottom:14px;box-shadow:0 1px 4px rgba(0,0,0,.1)}
  h2{margin:0 0 10px;font-size:17px;color:#1f3a5f}
  input,select,button{font-size:15px;padding:9px;margin:4px 0;border:1px solid #bbb;border-radius:6px;box-sizing:border-box}
  input[type=text]{width:100%}
  .full{width:100%}
  button{background:#1f6fd1;color:#fff;border:0;cursor:pointer}
  button.del{background:#c0392b;padding:5px 9px;font-size:13px}
  button.alt{background:#5b6b82}
  .crow{display:flex;flex-wrap:wrap;gap:6px;border:1px solid #e1e6ef;border-radius:8px;padding:8px;margin-bottom:8px}
  .crow input{flex:1 1 28%;min-width:0}
  .crow .cn{flex:1 1 60%}
  .tag{display:inline-block;padding:3px 9px;border-radius:12px;font-size:12px;color:#fff}
  .good{background:#2e9e5b}.mid{background:#e0a100}.high{background:#c0392b}
  .task{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid #eee}
  .done{text-decoration:line-through;color:#888}
  small{color:#666}
  table{width:100%;border-collapse:collapse;font-size:14px;margin-bottom:8px}
  th,td{text-align:left;padding:5px 4px;border-bottom:1px solid #eee}
  .warn{color:#b9770e;font-size:13px}
  .bar{background:#e3e8f0;border-radius:8px;height:12px;overflow:hidden}
  .bar div{background:#2e9e5b;height:12px}
  details{margin:8px 0}
  summary{cursor:pointer;color:#1f6fd1}
  label{display:block;font-size:13px;margin-top:6px}
</style>
</head>
<body>
<header>
  <h1>Exam Readiness Dashboard</h1>
  <nav><a href="/">Dashboard</a><a href="/quiz">Take Quiz</a></nav>
</header>
<main>
{% block body %}{% endblock %}
</main>
</body>
</html>
"""

DASH = PAGE.replace("{% block body %}{% endblock %}", """
<div class="card">
  <h2>Add a subject</h2>
  <form method="post" action="/add_subject">
    <input type="text" name="name" placeholder="Subject name" required>
    <small>Build this subject's own grading system. Add as many components as you need (quizzes, assignments, midterm, project, end term...). Leave "Got" blank if not taken yet.</small>
    <div id="rows" style="margin-top:8px"></div>
    <button type="button" class="alt" onclick="addRow('', 100, '')">+ Add component</button>
    <div><small>Total weight: <b id="wsum">0</b>% (should be 100)</small></div>
    <input class="full" name="target" placeholder="Target % (e.g. 85)" value="85" inputmode="decimal">
    <input type="text" name="scale" placeholder="Grade scale (optional) e.g. A=90, B=80, C=70, D=60">
    <button type="submit">Add subject</button>
  </form>
</div>

{% for s in subjects %}
<div class="card">
  <h2>{{ s.name }} <span class="tag {{ s.info.level }}">{{ s.info.tag }}</span></h2>
  <table>
    <tr><th>Component</th><th>Marks</th><th>Weight</th></tr>
    {% for c in s.components %}
    <tr><td>{{ c.name }}</td><td>{{ c.got|fmt }} / {{ c.max|fmt }}</td><td>{{ c.weight|fmt }}%</td></tr>
    {% endfor %}
  </table>
  {% if s.wwarn %}<div class="warn">Weights add up to {{ s.wsum|fmt }}%, not 100%. Results are scaled to the total.</div>{% endif %}
  <p><b>{{ s.info.msg }}</b></p>
  {% for line in s.info.lines %}<div><small>{{ line }}</small></div>{% endfor %}
  <p><small>Target: {{ s.target|fmt }}%{% if s.info.grade %} &nbsp;|&nbsp; Grade now: <b>{{ s.info.grade }}</b>{% endif %}</small></p>
  <details>
    <summary>Update marks</summary>
    <form method="post" action="/update_marks/{{ loop.index0 }}">
      {% for c in s.components %}
      <label>{{ c.name }} (out of {{ c.max|fmt }})
        <input class="full" name="got" inputmode="decimal" placeholder="blank = not taken yet" value="{{ c.got|fmt if c.got is not none else '' }}">
      </label>
      {% endfor %}
      <button type="submit">Save marks</button>
    </form>
  </details>
  <form method="post" action="/delete_subject/{{ loop.index0 }}"><button class="del">Delete subject</button></form>
</div>
{% else %}
<div class="card"><small>No subjects yet. Add one above.</small></div>
{% endfor %}

<div class="card">
  <h2>Tasks</h2>
  {% if tasks %}
    <div class="bar"><div style="width: {{ progress }}%"></div></div>
    <small>{{ done_count }} of {{ tasks|length }} done ({{ progress }}%){% if overdue_count %} &nbsp;|&nbsp; <b style="color:#c0392b">{{ overdue_count }} overdue</b>{% endif %}</small>
  {% endif %}
  <form method="post" action="/add_task">
    <input type="text" name="text" placeholder="New task" required>
    <select name="subject" class="full">
      <option value="">General (no subject)</option>
      {% for s in subjects %}<option>{{ s.name }}</option>{% endfor %}
    </select>
    <label>Deadline (optional) <input class="full" type="date" name="due"></label>
    <select name="priority" class="full">
      <option>High</option><option selected>Medium</option><option>Low</option>
    </select>
    <button type="submit">Add task</button>
  </form>
  {% for t in tasks %}
  <div class="task">
    <div>
      <span class="{{ 'done' if t.done }}">{{ t.text }}</span><br>
      <small>{{ t.subject or 'General' }}{% if t.due %} &bull; due {{ t.due }}{% endif %}</small>
      {% if t.overdue %}<b style="color:#c0392b;font-size:12px"> OVERDUE</b>{% endif %}
    </div>
    <div style="white-space:nowrap">
      <span class="tag {{ 'high' if t.priority == 'High' else 'mid' if t.priority == 'Medium' else 'good' }}">{{ t.priority }}</span>
      <form method="post" action="/toggle/{{ t.id }}" style="display:inline"><button>{{ 'Undo' if t.done else 'Done' }}</button></form>
      <form method="post" action="/delete_task/{{ t.id }}" style="display:inline"><button class="del">X</button></form>
    </div>
  </div>
  {% endfor %}
</div>

<script>
function calc(){
  var t=0;
  document.querySelectorAll('[name=cweight]').forEach(function(e){t+=parseFloat(e.value)||0;});
  document.getElementById('wsum').textContent=Math.round(t*10)/10;
}
function addRow(n,m,w){
  var d=document.createElement('div');
  d.className='crow';
  d.innerHTML='<input class="cn" name="cname" placeholder="Name (e.g. Quiz 1)" value="'+n+'">'
    +'<button type="button" class="del" onclick="this.parentNode.remove();calc();">x</button>'
    +'<input name="cmax" placeholder="Max marks" inputmode="decimal" value="'+m+'">'
    +'<input name="cweight" placeholder="Weight %" inputmode="decimal" value="'+w+'">'
    +'<input name="cgot" placeholder="Got (optional)" inputmode="decimal">';
  document.getElementById('rows').appendChild(d);
  calc();
}
document.addEventListener('input',calc);
addRow('Quiz 1',100,20);
addRow('Quiz 2',100,20);
addRow('End Term',100,60);
</script>
""")

QUIZ = PAGE.replace("{% block body %}{% endblock %}", """
<div class="card">
  <h2>Quick Quiz</h2>
  {% if result is not none %}
    <p><b>Your score: {{ result }} / {{ questions|length }}</b></p>
    <a href="/quiz"><button type="button">Try again</button></a>
  {% else %}
  <form method="post">
    {% for q in questions %}
      <p><b>{{ loop.index }}. {{ q.q }}</b></p>
      {% set qi = loop.index0 %}
      {% for o in q.options %}
        <label><input type="radio" name="q{{ qi }}" value="{{ loop.index0 }}" required> {{ o }}</label>
      {% endfor %}
    {% endfor %}
    <br><button type="submit">Submit</button>
  </form>
  {% endif %}
</div>
""")


@app.route("/")
def dashboard():
    d = load()
    subjects = []
    for s in d["subjects"]:
        s = dict(s)
        s["info"] = analyse(s)
        s["wsum"] = sum(c["weight"] for c in s["components"])
        s["wwarn"] = abs(s["wsum"] - 100) > 0.05
        subjects.append(s)
    today = date.today().isoformat()
    rank = {"High": 0, "Medium": 1, "Low": 2}
    tasks = []
    for t in d["tasks"]:
        t = dict(t)
        t["overdue"] = bool(t["due"]) and not t["done"] and t["due"] < today
        tasks.append(t)
    tasks.sort(key=lambda t: (t["done"], t["due"] or "9999-99-99", rank.get(t["priority"], 1), t["id"]))
    done_count = sum(1 for t in tasks if t["done"])
    overdue_count = sum(1 for t in tasks if t["overdue"])
    progress = round(done_count / len(tasks) * 100) if tasks else 0
    return render_template_string(DASH, subjects=subjects, tasks=tasks, done_count=done_count,
                                  progress=progress, overdue_count=overdue_count)


def at(lst, i):
    return lst[i] if i < len(lst) else ""


@app.route("/add_subject", methods=["POST"])
def add_subject():
    d = load()
    f = request.form
    names = f.getlist("cname")
    maxs = f.getlist("cmax")
    ws = f.getlist("cweight")
    gots = f.getlist("cgot")
    comps = []
    for i, n in enumerate(names):
        n = n.strip()
        if not n:
            continue
        got = at(gots, i).strip()
        comps.append({
            "name": n,
            "max": num(at(maxs, i), 100) or 100,
            "weight": num(at(ws, i), 0),
            "got": num(got) if got else None,
        })
    if not comps:
        return redirect(url_for("dashboard"))
    if sum(c["weight"] for c in comps) <= 0:
        for c in comps:
            c["weight"] = round(100.0 / len(comps), 1)
    d["subjects"].append({
        "name": f.get("name", "Subject").strip() or "Subject",
        "components": comps,
        "target": num(f.get("target"), 85),
        "scale": f.get("scale", "").strip(),
    })
    save(d)
    return redirect(url_for("dashboard"))


@app.route("/update_marks/<int:i>", methods=["POST"])
def update_marks(i):
    d = load()
    if 0 <= i < len(d["subjects"]):
        gots = request.form.getlist("got")
        for j, c in enumerate(d["subjects"][i]["components"]):
            raw = at(gots, j).strip()
            c["got"] = num(raw) if raw else None
        save(d)
    return redirect(url_for("dashboard"))


@app.route("/delete_subject/<int:i>", methods=["POST"])
def delete_subject(i):
    d = load()
    if 0 <= i < len(d["subjects"]):
        d["subjects"].pop(i)
        save(d)
    return redirect(url_for("dashboard"))


@app.route("/add_task", methods=["POST"])
def add_task():
    d = load()
    f = request.form
    text = f.get("text", "").strip()
    if text:
        pr = f.get("priority", "Medium")
        d["tasks"].append({
            "id": d["next_id"], "text": text, "done": False,
            "subject": f.get("subject", "").strip(),
            "due": f.get("due", "").strip(),
            "priority": pr if pr in ("High", "Medium", "Low") else "Medium",
        })
        d["next_id"] += 1
        save(d)
    return redirect(url_for("dashboard"))


@app.route("/toggle/<int:tid>", methods=["POST"])
def toggle(tid):
    d = load()
    for t in d["tasks"]:
        if t["id"] == tid:
            t["done"] = not t["done"]
    save(d)
    return redirect(url_for("dashboard"))


@app.route("/delete_task/<int:tid>", methods=["POST"])
def delete_task(tid):
    d = load()
    d["tasks"] = [t for t in d["tasks"] if t["id"] != tid]
    save(d)
    return redirect(url_for("dashboard"))


@app.route("/quiz", methods=["GET", "POST"])
def quiz():
    result = None
    if request.method == "POST":
        result = 0
        for i, q in enumerate(QUESTIONS):
            if request.form.get("q%d" % i) == str(q["answer"]):
                result += 1
    return render_template_string(QUIZ, questions=QUESTIONS, result=result)


#if __name__ == "__main__
   # app.run(debug=True)

# ---- Per-visitor data (each person gets their own dashboard) ----
import uuid
from flask import g

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "userdata")
os.makedirs(DATA_DIR, exist_ok=True)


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
        resp.set_cookie("uid", g.new_uid, max_age=60 * 60 * 24 * 365, httponly=True, samesite="Lax")
    return resp


def load():
    d = {"subjects": [], "tasks": [], "next_id": 1}
    path = os.path.join(DATA_DIR, g.uid + ".json")
    if os.path.exists(path):
        try:
            with open(path) as f:
                d = json.load(f)
        except Exception:
            pass
    return migrate(d)


def save(d):
    with open(os.path.join(DATA_DIR, g.uid + ".json"), "w") as f:
        json.dump(d, f)

# ---- Clearer layout for the form and cards ----
DASH = PAGE.replace("{% block body %}{% endblock %}", """
<style>
.crow{display:block}
.top{display:flex;gap:6px;align-items:center}
.top .cn{flex:1 1 auto;width:auto}
.trio{display:flex;gap:6px;margin-top:4px}
.trio div{flex:1;min-width:0}
.trio input{width:100%}
label.f{display:block;font-size:12px;color:#555;margin:2px 0 0}
.help{background:#eef4fb;border-radius:8px;padding:10px;font-size:13px;line-height:1.5;margin:8px 0}
</style>

<div class="card">
  <details {% if not subjects %}open{% endif %}>
  <summary style="font-size:17px;font-weight:bold;color:#1f3a5f">+ Add a subject</summary>
  <div class="help">
    <b>How to fill this in</b><br>
    1. Type the subject name.<br>
    2. Add one row for every part of your grade (Quiz 1, Quiz 2, Assignment, End Term...).<br>
    3. In each row: <b>Out of</b> = total marks of that exam, <b>Weightage</b> = how many % it counts towards the final grade, <b>Marks you got</b> = your score (leave empty if you have not taken it yet).<br>
    4. All weightages should add up to 100.<br>
    <i>Example: Quiz 1 is out of 20, counts 10%, and you scored 16. Type 20, 10 and 16.</i>
  </div>
  <form method="post" action="/add_subject">
    <label class="f">Subject name</label>
    <input type="text" name="name" placeholder="e.g. Mathematics" required>
    <div id="rows" style="margin-top:8px"></div>
    <button type="button" class="alt" onclick="addRow('', 100, '')">+ Add another component</button>
    <div style="margin:6px 0"><small>Total weightage: <b id="wsum">0</b>% (should be 100)</small></div>
    <label class="f">Your target (the % you want to score overall)</label>
    <input class="full" name="target" placeholder="e.g. 85" value="85" inputmode="decimal">
    <label class="f">Grade scale (optional)</label>
    <input type="text" name="scale" placeholder="e.g. A=90, B=80, C=70, D=60">
    <button type="submit">Save subject</button>
  </form>
  </details>
</div>

{% for s in subjects %}
<div class="card">
  <h2>{{ s.name }} <span class="tag {{ s.info.level }}">{{ s.info.tag }}</span></h2>
  <table>
    <tr><th>Component</th><th>Your marks</th><th>Weightage</th></tr>
    {% for c in s.components %}
    <tr><td>{{ c.name }}</td>
      <td>{% if c.got is none %}<small>Not taken yet</small>{% else %}{{ c.got|fmt }} / {{ c.max|fmt }}{% endif %}</td>
      <td>{{ c.weight|fmt }}%</td></tr>
    {% endfor %}
  </table>
  {% if s.wwarn %}<div class="warn">Weightages add up to {{ s.wsum|fmt }}%, not 100%. Results are scaled to the total.</div>{% endif %}
  <p><b>{{ s.info.msg }}</b></p>
  {% for line in s.info.lines %}<div><small>{{ line }}</small></div>{% endfor %}
  <p><small>Target: {{ s.target|fmt }}%{% if s.info.grade %} &nbsp;|&nbsp; Grade now: <b>{{ s.info.grade }}</b>{% endif %}</small></p>
  <details>
    <summary>Enter or update your marks</summary>
    <form method="post" action="/update_marks/{{ loop.index0 }}">
      {% for c in s.components %}
      <label>{{ c.name }}: marks you got (out of {{ c.max|fmt }})
        <input class="full" name="got" inputmode="decimal" placeholder="leave empty if not taken yet" value="{{ c.got|fmt if c.got is not none else '' }}">
      </label>
      {% endfor %}
      <button type="submit">Save marks</button>
    </form>
  </details>
  <form method="post" action="/delete_subject/{{ loop.index0 }}"><button class="del">Delete subject</button></form>
</div>
{% else %}
<div class="card"><small>No subjects yet. Add one above.</small></div>
{% endfor %}

<div class="card">
  <h2>Tasks</h2>
  {% if tasks %}
    <div class="bar"><div style="width: {{ progress }}%"></div></div>
    <small>{{ done_count }} of {{ tasks|length }} done ({{ progress }}%){% if overdue_count %} &nbsp;|&nbsp; <b style="color:#c0392b">{{ overdue_count }} overdue</b>{% endif %}</small>
  {% endif %}
  <form method="post" action="/add_task">
    <input type="text" name="text" placeholder="New task" required>
    <label class="f">Subject</label>
    <select name="subject" class="full">
      <option value="">General (no subject)</option>
      {% for s in subjects %}<option>{{ s.name }}</option>{% endfor %}
    </select>
    <label class="f">Deadline (optional)</label>
    <input class="full" type="date" name="due">
    <label class="f">Priority</label>
    <select name="priority" class="full">
      <option>High</option><option selected>Medium</option><option>Low</option>
    </select>
    <button type="submit">Add task</button>
  </form>
  {% for t in tasks %}
  <div class="task">
    <div>
      <span class="{{ 'done' if t.done }}">{{ t.text }}</span><br>
      <small>{{ t.subject or 'General' }}{% if t.due %} &bull; due {{ t.due }}{% endif %}</small>
      {% if t.overdue %}<b style="color:#c0392b;font-size:12px"> OVERDUE</b>{% endif %}
    </div>
    <div style="white-space:nowrap">
      <span class="tag {{ 'high' if t.priority == 'High' else 'mid' if t.priority == 'Medium' else 'good' }}">{{ t.priority }}</span>
      <form method="post" action="/toggle/{{ t.id }}" style="display:inline"><button>{{ 'Undo' if t.done else 'Done' }}</button></form>
      <form method="post" action="/delete_task/{{ t.id }}" style="display:inline"><button class="del">X</button></form>
    </div>
  </div>
  {% endfor %}
</div>

<script>
function calc(){
  var t=0;
  document.querySelectorAll('[name=cweight]').forEach(function(e){t+=parseFloat(e.value)||0;});
  t=Math.round(t*10)/10;
  var el=document.getElementById('wsum');
  el.textContent=t;
  el.style.color=(Math.abs(t-100)<0.05)?'#2e9e5b':'#c0392b';
}
function addRow(n,m,w){
  var d=document.createElement('div');
  d.className='crow';
  d.innerHTML='<div class="top"><input class="cn" name="cname" placeholder="Name, e.g. Quiz 1" value="'+n+'">'
    +'<button type="button" class="del" onclick="this.parentNode.parentNode.remove();calc();">Remove</button></div>'
    +'<div class="trio">'
    +'<div><label class="f">Out of (max marks)</label><input name="cmax" inputmode="decimal" value="'+m+'"></div>'
    +'<div><label class="f">Weightage (%)</label><input name="cweight" inputmode="decimal" value="'+w+'"></div>'
    +'<div><label class="f">Marks you got</label><input name="cgot" inputmode="decimal" placeholder="empty if not taken"></div>'
    +'</div>';
  document.getElementById('rows').appendChild(d);
  calc();
}
document.addEventListener('input',calc);
addRow('Quiz 1',100,20);
addRow('Quiz 2',100,20);
addRow('End Term',100,60);
</script>
""")
# ---- Results page (progress summary) ----
def level_for(p):
    return "good" if p >= 75 else "mid" if p >= 50 else "high"


def build_results(d):
    today = date.today().isoformat()
    results = []
    avgs = []
    for s in d["subjects"]:
        info = analyse(s)
        total_w = sum(c["weight"] for c in s["components"]) or 1.0
        done_w = 0.0
        earned = 0.0
        comps = []
        for c in s["components"]:
            pct = None
            if c["got"] is not None:
                pct = c["got"] / c["max"] * 100
                done_w += c["weight"]
                earned += c["got"] / c["max"] * c["weight"]
            comps.append({"name": c["name"], "got": c["got"], "max": c["max"], "weight": c["weight"],
                          "pct": pct, "bar": min(100, pct) if pct is not None else 0,
                          "level": level_for(pct) if pct is not None else "good"})
        avg = earned / done_w * 100 if done_w > 0 else None
        if avg is not None:
            avgs.append(avg)
        mine = [t for t in d["tasks"] if t.get("subject") == s["name"]]
        td = sum(1 for t in mine if t["done"])
        results.append({
            "name": s["name"], "info": info, "comps": comps, "target": s["target"],
            "completed": round(done_w / total_w * 100), "secured": round(earned / total_w * 100, 1),
            "tasks_total": len(mine), "tasks_done": td,
            "task_pct": round(td / len(mine) * 100) if mine else 0,
        })
    tasks = d["tasks"]
    general = [t for t in tasks if not t.get("subject")]
    gd = sum(1 for t in general if t["done"])
    overdue = sum(1 for t in tasks if t.get("due") and not t["done"] and t["due"] < today)
    return {
        "results": results,
        "overall_avg": sum(avgs) / len(avgs) if avgs else None,
        "n_subjects": len(d["subjects"]),
        "tasks_total": len(tasks),
        "tasks_done": sum(1 for t in tasks if t["done"]),
        "overdue": overdue,
        "general_total": len(general), "general_done": gd,
        "general_pct": round(gd / len(general) * 100) if general else 0,
    }


RES = PAGE.replace("{% block body %}{% endblock %}", """
<style>
.stats{display:flex;gap:8px;flex-wrap:wrap}
.stat{flex:1 1 40%;background:#f2f5fa;border-radius:10px;padding:10px;text-align:center;font-size:13px;color:#555}
.stat b{display:block;font-size:24px;color:#1f3a5f}
.bar div.mid{background:#e0a100}
.bar div.high{background:#c0392b}
.lbl{display:flex;justify-content:space-between;font-size:14px;gap:8px}
.sec{margin:12px 0 4px;font-size:13px;color:#1f3a5f;font-weight:bold}
</style>

<div class="card">
  <h2>Overall progress</h2>
  <div class="stats">
    <div class="stat"><b>{{ n_subjects }}</b>Subjects</div>
    <div class="stat"><b>{% if overall_avg is none %}-{% else %}{{ "%.1f"|format(overall_avg) }}%{% endif %}</b>Average score so far</div>
    <div class="stat"><b>{{ tasks_done }}/{{ tasks_total }}</b>Tasks done</div>
    <div class="stat"><b style="color:{{ '#c0392b' if overdue else '#2e9e5b' }}">{{ overdue }}</b>Overdue tasks</div>
  </div>
</div>

{% for s in results %}
<div class="card">
  <h2>{{ s.name }} <span class="tag {{ s.info.level }}">{{ s.info.tag }}</span></h2>

  <div class="sec">Marks scored</div>
  {% for c in s.comps %}
  <div style="margin:8px 0">
    <div class="lbl">
      <span>{{ c.name }} <small>({{ c.weight|fmt }}% weightage)</small></span>
      <span>{% if c.pct is none %}<small>Not taken yet</small>{% else %}<b>{{ c.got|fmt }}/{{ c.max|fmt }}</b> ({{ "%.0f"|format(c.pct) }}%){% endif %}</span>
    </div>
    <div class="bar"><div class="{{ c.level }}" style="width: {{ c.bar }}%"></div></div>
  </div>
  {% endfor %}

  <div class="sec">Grading completed</div>
  <div class="lbl"><span>{{ s.completed }}% of the weightage is done</span><span><small>Secured {{ s.secured }}% of the final grade</small></span></div>
  <div class="bar"><div style="width: {{ s.completed }}%"></div></div>

  <div class="sec">Where you stand</div>
  <div><b>{{ s.info.msg }}</b></div>
  {% for line in s.info.lines %}<div><small>{{ line }}</small></div>{% endfor %}
  <div><small>Target: {{ s.target|fmt }}%{% if s.info.grade %} &nbsp;|&nbsp; Grade now: <b>{{ s.info.grade }}</b>{% endif %}</small></div>

  <div class="sec">Tasks for this subject</div>
  {% if s.tasks_total %}
  <div class="lbl"><span>{{ s.tasks_done }} of {{ s.tasks_total }} done</span><span>{{ s.task_pct }}%</span></div>
  <div class="bar"><div style="width: {{ s.task_pct }}%"></div></div>
  {% else %}<small>No tasks added for this subject yet.</small>{% endif %}
</div>
{% else %}
<div class="card"><small>No subjects yet. Go to the Dashboard and add your first subject to see your results here.</small></div>
{% endfor %}

{% if general_total %}
<div class="card">
  <h2>General tasks</h2>
  <div class="lbl"><span>{{ general_done }} of {{ general_total }} done</span><span>{{ general_pct }}%</span></div>
  <div class="bar"><div style="width: {{ general_pct }}%"></div></div>
</div>
{% endif %}
""")

NAV_OLD = '<a href="/quiz">Take Quiz</a>'
NAV_NEW = '<a href="/results">Results</a><a href="/quiz">Take Quiz</a>'
DASH = DASH.replace(NAV_OLD, NAV_NEW)
QUIZ = QUIZ.replace(NAV_OLD, NAV_NEW)
RES = RES.replace(NAV_OLD, NAV_NEW)


@app.route("/results")
def results():
    return render_template_string(RES, **build_results(load()))


# ---- Task progress: show and update how much work is done ----
def eff_progress(t):
    if t.get("done"):
        return 100
    try:
        p = int(t.get("progress", 0) or 0)
    except (TypeError, ValueError):
        p = 0
    return max(0, min(99, p))


def build_results(d):
    today = date.today().isoformat()
    results = []
    avgs = []
    for s in d["subjects"]:
        info = analyse(s)
        total_w = sum(c["weight"] for c in s["components"]) or 1.0
        done_w = 0.0
        earned = 0.0
        comps = []
        for c in s["components"]:
            pct = None
            if c["got"] is not None:
                pct = c["got"] / c["max"] * 100
                done_w += c["weight"]
                earned += c["got"] / c["max"] * c["weight"]
            comps.append({"name": c["name"], "got": c["got"], "max": c["max"], "weight": c["weight"],
                          "pct": pct, "bar": min(100, pct) if pct is not None else 0,
                          "level": level_for(pct) if pct is not None else "good"})
        avg = earned / done_w * 100 if done_w > 0 else None
        if avg is not None:
            avgs.append(avg)
        mine = [t for t in d["tasks"] if t.get("subject") == s["name"]]
        td = sum(1 for t in mine if t["done"])
        work = round(sum(eff_progress(t) for t in mine) / len(mine)) if mine else 0
        results.append({
            "name": s["name"], "info": info, "comps": comps, "target": s["target"],
            "completed": round(done_w / total_w * 100), "secured": round(earned / total_w * 100, 1),
            "tasks_total": len(mine), "tasks_done": td, "task_pct": work,
        })
    tasks = d["tasks"]
    general = [t for t in tasks if not t.get("subject")]
    gd = sum(1 for t in general if t["done"])
    gwork = round(sum(eff_progress(t) for t in general) / len(general)) if general else 0
    overdue = sum(1 for t in tasks if t.get("due") and not t["done"] and t["due"] < today)
    return {
        "results": results,
        "overall_avg": sum(avgs) / len(avgs) if avgs else None,
        "n_subjects": len(d["subjects"]),
        "tasks_total": len(tasks),
        "tasks_done": sum(1 for t in tasks if t["done"]),
        "overdue": overdue,
        "general_total": len(general), "general_done": gd, "general_pct": gwork,
    }


@app.route("/set_progress/<int:tid>", methods=["POST"])
def set_progress(tid):
    d = load()
    try:
        p = int(request.form.get("p", "0"))
    except ValueError:
        p = 0
    p = max(0, min(100, p))
    for t in d["tasks"]:
        if t["id"] == tid:
            t["progress"] = p
            t["done"] = (p == 100)
    save(d)
    return redirect(url_for("dashboard"))


OVERDUE_OLD = '{% if t.overdue %}<b style="color:#c0392b;font-size:12px"> OVERDUE</b>{% endif %}'
PROGRESS_UI = OVERDUE_OLD + """
      {% set eff = 100 if t.done else ([t.progress or 0, 99]|min) %}
      {% set sel = 100 if eff == 100 else (eff // 25) * 25 %}
      <div class="bar" style="margin-top:6px"><div style="width: {{ eff }}%;background: {{ '#2e9e5b' if eff >= 75 else '#e0a100' if eff >= 40 else '#c0392b' }}"></div></div>
      <form method="post" action="/set_progress/{{ t.id }}" style="margin:2px 0"><small>Work done: </small><select name="p" onchange="this.form.submit()" style="padding:4px;font-size:13px;margin:0">{% for v in [0,25,50,75,100] %}<option value="{{ v }}" {% if v == sel %}selected{% endif %}>{{ v }}%</option>{% endfor %}</select></form>"""
DASH = DASH.replace(OVERDUE_OLD, PROGRESS_UI)
RES = RES.replace("{{ s.tasks_done }} of {{ s.tasks_total }} done</span>",
                  "{{ s.tasks_done }} of {{ s.tasks_total }} finished &bull; work done overall</span>")
RES = RES.replace("{{ general_done }} of {{ general_total }} done</span>",
                  "{{ general_done }} of {{ general_total }} finished &bull; work done overall</span>")



# ===== BLOCK 7: WELCOME STICKER + HOW-TO TOUR =====
TOUR_HTML = """
<style>
#wl{position:fixed;inset:0;z-index:99999;background:linear-gradient(135deg,#1f3a5f,#2563eb,#7c3aed);
  color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;
  text-align:center;padding:20px;transition:opacity .4s;font-family:Arial,sans-serif}
#wl.hide{opacity:0;pointer-events:none}
#wl .em{font-size:88px;display:inline-block;animation:wlDance 1s ease-in-out infinite}
#wl .row{font-size:40px;margin:8px 0}
#wl .row span{display:inline-block;animation:wlBounce 1.2s ease-in-out infinite}
#wl .row span:nth-child(2){animation-delay:.2s}
#wl .row span:nth-child(3){animation-delay:.4s}
#wl .row span:nth-child(4){animation-delay:.6s}
#wl h1{font-size:25px;margin:10px 0 6px}
#wl p{font-size:16px;line-height:1.5;margin:4px 0 14px;max-width:320px}
#wl .stepno{font-size:13px;opacity:.8;margin-bottom:4px}
#wl .btns{display:flex;gap:10px;margin-top:6px}
#wl button{font-size:16px;font-weight:bold;padding:12px 24px;border:0;border-radius:24px;cursor:pointer}
#wl .next{background:#fff;color:#1f3a5f}
#wl .back{background:#ffffff33;color:#fff}
#wl .skip{background:transparent;color:#fff;text-decoration:underline;font-weight:normal;margin-top:12px;font-size:15px}
#wl .dots{margin-top:16px}
#wl .dots i{display:inline-block;width:9px;height:9px;border-radius:50%;background:#ffffff55;margin:0 4px}
#wl .dots i.on{background:#fff}
#wl .slide{display:none;flex-direction:column;align-items:center}
#wl .slide.show{display:flex;animation:wlIn .35s}
#wl-help{position:fixed;right:14px;bottom:14px;z-index:9999;width:44px;height:44px;border-radius:50%;
  background:#1f6fd1;color:#fff;font-size:22px;font-weight:bold;border:0;box-shadow:0 2px 8px #0005}
@keyframes wlDance{0%,100%{transform:rotate(-12deg) translateY(0)}50%{transform:rotate(12deg) translateY(-18px)}}
@keyframes wlBounce{0%,100%{transform:translateY(0)}50%{transform:translateY(-14px)}}
@keyframes wlIn{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}
</style>

<div id="wl">
  <div id="wl-slides"></div>
  <div class="btns">
    <button type="button" class="back" id="wl-back" onclick="wlGo(-1)">Back</button>
    <button type="button" class="next" id="wl-next" onclick="wlGo(1)">Next</button>
  </div>
  <div class="dots" id="wl-dots"></div>
  <button type="button" class="skip" id="wl-skip" onclick="wlClose()">Skip</button>
</div>
<button type="button" id="wl-help" title="How to use" onclick="wlOpen()" style="display:none">?</button>

<script>
(function(){
  var p = location.pathname;
  var ov = document.getElementById("wl");
  var hb = document.getElementById("wl-help");
  if(p === "/login" || p === "/verify"){ ov.remove(); hb.remove(); return; }

  var steps = [
    {e:"&#128131;", row:true, t:"Welcome!", d:"Your exam buddy is here. Quick 6-step tour, or skip and dive in."},
    {e:"&#10133;", t:"1. Add a subject", d:"Tap '+ Add a subject'. Add a row for each part of your grade: Quiz, Assignment, End Term... Enter 'Out of', 'Weightage %', and your marks (leave empty if not taken)."},
    {e:"&#9999;&#65039;", t:"2. Update your marks", d:"After each exam, open 'Update marks' on the subject card and type your score. Everything recalculates instantly."},
    {e:"&#127919;", t:"3. Read your risk tag", d:"The coloured tag tells you: Safe, On track, Medium risk or High risk. It also shows the minimum marks you need in each remaining exam."},
    {e:"&#9989;", t:"4. Track your tasks", d:"Add tasks with a subject, deadline and priority. Use the 'Work done' dropdown to show progress. 100% marks it done."},
    {e:"&#128202;", t:"5. See your Results", d:"Open the Results page from the top menu for your overall average, marks bars, and task progress per subject."},
    {e:"&#129504;", t:"6. Take the Quick Quiz", d:"Try the Quick Quiz from the menu for a fast 5-question brain check. You're all set, good luck!"}
  ];
  var cur = 0;
  var box = document.getElementById("wl-slides");
  var dots = document.getElementById("wl-dots");

  steps.forEach(function(s,i){
    var d = document.createElement("div");
    d.className = "slide";
    d.innerHTML = '<div class="stepno">' + (i === 0 ? "" : "Step " + i + " of " + (steps.length-1)) + '</div>'
      + '<div class="em">' + s.e + '</div>'
      + (s.row ? '<div class="row"><span>&#128218;</span><span>&#128526;</span><span>&#127891;</span><span>&#128170;</span></div>' : '')
      + '<h1>' + s.t + '</h1><p>' + s.d + '</p>';
    box.appendChild(d);
    var dot = document.createElement("i");
    dots.appendChild(dot);
  });

  function render(){
    var sl = box.children, ds = dots.children;
    for(var i=0;i<sl.length;i++){
      sl[i].className = "slide" + (i===cur ? " show" : "");
      ds[i].className = (i===cur ? "on" : "");
    }
    document.getElementById("wl-back").style.visibility = cur === 0 ? "hidden" : "visible";
    var last = cur === steps.length - 1;
    document.getElementById("wl-next").textContent = last ? "Start using the app" : "Next";
    document.getElementById("wl-skip").style.display = last ? "none" : "inline-block";
  }

  window.wlGo = function(n){
    if(cur + n >= steps.length){ wlClose(); return; }
    cur = Math.max(0, cur + n);
    render();
  };
  window.wlClose = function(){
    ov.classList.add("hide");
    hb.style.display = "block";
    try{ sessionStorage.setItem("wlSeen","1"); }catch(e){}
    setTimeout(function(){ ov.style.display = "none"; }, 450);
  };
  window.wlOpen = function(){
    cur = 0; render();
    ov.style.display = "flex";
    setTimeout(function(){ ov.classList.remove("hide"); }, 20);
    hb.style.display = "none";
  };

  var seen = false;
  try{ seen = !!sessionStorage.getItem("wlSeen"); }catch(e){}
  render();
  if(seen){ ov.style.display = "none"; ov.classList.add("hide"); hb.style.display = "block"; }
})();
</script>
"""

@app.after_request
def add_tour_screen(resp):
    try:
        if (resp.mimetype == "text/html" and resp.status_code == 200
                and not resp.direct_passthrough):
            html = resp.get_data(as_text=True)
            if "</body>" in html and 'id="wl"' not in html:
                resp.set_data(html.replace("</body>", TOUR_HTML + "</body>", 1))
    except Exception:
        pass
    return resp

# ---- Checklist tasks (chapters / custom checkboxes) ----
@app.route("/add_checklist_task", methods=["POST"])
def add_checklist_task():
    d = load()
    text = request.form.get("text", "").strip()
    if not text:
        return redirect(url_for("dashboard"))
    custom = [x.strip() for x in request.form.get("custom", "").split(",") if x.strip()]
    if custom:
        labels = custom[:30]
    else:
        try:
            n = int(request.form.get("count", "0") or 0)
        except ValueError:
            n = 0
        n = max(1, min(n, 30))
        word = request.form.get("word", "").strip() or "Chapter"
        labels = [word + " " + str(i) for i in range(1, n + 1)]
    d["tasks"].append({
        "id": d["next_id"], "text": text, "done": False,
        "subject": request.form.get("subject", ""),
        "due": request.form.get("due", ""),
        "priority": request.form.get("priority", "Medium"),
        "progress": 0,
        "steps": [{"label": l, "done": False} for l in labels],
    })
    d["next_id"] += 1
    save(d)
    return redirect(url_for("dashboard"))


@app.route("/toggle_step/<int:tid>/<int:idx>", methods=["POST"])
def toggle_step(tid, idx):
    d = load()
    for t in d["tasks"]:
        steps = t.get("steps", [])
        if t["id"] == tid and 0 <= idx < len(steps):
            steps[idx]["done"] = not steps[idx]["done"]
            n = sum(1 for s_ in steps if s_["done"])
            t["progress"] = round(n / len(steps) * 100)
            t["done"] = (n == len(steps))
    save(d)
    return redirect(url_for("dashboard"))


CHECKLIST_FORM = """<h2>Tasks</h2>
  <details style="margin:8px 0">
    <summary style="font-weight:bold;color:#1f3a5f">+ Add a checklist task (chapters)</summary>
    <form method="post" action="/add_checklist_task">
      <input type="text" name="text" placeholder="e.g. Finish Maths syllabus" required>
      <label class="f">Subject</label>
      <select name="subject" class="full">
        <option value="">General (no subject)</option>
        {% for s in subjects %}<option>{{ s.name }}</option>{% endfor %}
      </select>
      <label class="f">How many chapters / parts?</label>
      <input class="full" name="count" inputmode="numeric" placeholder="e.g. 8" value="5">
      <label class="f">Name of each part (Chapter, Unit, Topic...)</label>
      <input class="full" type="text" name="word" value="Chapter">
      <label class="f">Or type your own checkboxes, separated by commas (optional)</label>
      <input class="full" type="text" name="custom" placeholder="e.g. Notes, Practice, Revision">
      <label class="f">Deadline (optional)</label>
      <input class="full" type="date" name="due">
      <label class="f">Priority</label>
      <select name="priority" class="full">
        <option>High</option><option selected>Medium</option><option>Low</option>
      </select>
      <button type="submit">Add checklist task</button>
    </form>
  </details>"""

CHECKLIST_UI = """{% if t["steps"] %}
      <div style="margin:6px 0">
      <small>{{ t["steps"]|selectattr("done")|list|length }} of {{ t["steps"]|length }} done</small>
      {% for st in t["steps"] %}
        <form method="post" action="/toggle_step/{{ t.id }}/{{ loop.index0 }}" style="margin:0">
          <label style="display:flex;gap:10px;align-items:center;padding:6px 0;font-size:15px">
            <input type="checkbox" style="width:22px;height:22px;margin:0" {% if st.done %}checked{% endif %} onchange="this.form.submit()">
            <span class="{{ 'done' if st.done }}">{{ st.label }}</span>
          </label>
        </form>
      {% endfor %}
      </div>
      {% endif %}
      {% if not t["steps"] %}<form method="post" action="/set_progress/{{ t.id }}\""""

DASH = DASH.replace("<h2>Tasks</h2>", CHECKLIST_FORM, 1)
DASH = DASH.replace('<form method="post" action="/set_progress/{{ t.id }}"', CHECKLIST_UI[:-1], 1)
DASH = DASH.replace("</select></form>", "</select></form>{% endif %}", 1)


# ---- Default grade scale: S / A / B / C / D / Fail ----
DEFAULT_GRADES = [(90, "S"), (80, "A"), (70, "B"), (60, "C"), (50, "D")]


def grade_default(pct):
    for limit, g in DEFAULT_GRADES:
        if pct >= limit:
            return g
    return "Fail"


_analyse_before_grades = analyse


def analyse(s):
    info = _analyse_before_grades(s)
    if (s.get("scale") or "").strip():
        return info
    earned = 0.0
    done_w = 0.0
    for c in s["components"]:
        if c.get("got") is not None and c.get("max"):
            done_w += c["weight"]
            earned += c["got"] / c["max"] * c["weight"]
    if done_w > 0:
        pct = earned / done_w * 100
        info["grade"] = grade_default(pct) + " (" + str(round(pct, 1)) + "%)"
    else:
        info["grade"] = ""
    return info


DASH = DASH.replace("Grade scale (optional)", "Grade scale (optional, leave empty for S/A/B/C/D/Fail)")