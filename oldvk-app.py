import os, sqlite3, secrets, time
from functools import wraps
from flask import Flask, request, session, redirect, url_for, g, abort, send_from_directory, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "oldvk.db")
UP = os.path.join(BASE, "static", "uploads_oldvk")
os.makedirs(UP, exist_ok=True)
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "oldvk-vlebedine-secret-2026")
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    d = g.pop("db", None)
    if d: d.close()

def init():
    d = sqlite3.connect(DB)
    d.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, name TEXT, pass TEXT, avatar TEXT, status TEXT DEFAULT '', city TEXT DEFAULT '', relation TEXT DEFAULT '', admin INTEGER DEFAULT 0, created INTEGER);
    CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY AUTOINCREMENT, author INTEGER, wall_user INTEGER, group_id INTEGER, text TEXT, created INTEGER);
    CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY AUTOINCREMENT, post INTEGER, author INTEGER, text TEXT, created INTEGER);
    CREATE TABLE IF NOT EXISTS likes(post INTEGER, user INTEGER, PRIMARY KEY(post,user));
    CREATE TABLE IF NOT EXISTS friends(a INTEGER, b INTEGER, status TEXT, PRIMARY KEY(a,b));
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, frm INTEGER, dst INTEGER, text TEXT, created INTEGER, read INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS photos(id INTEGER PRIMARY KEY AUTOINCREMENT, user INTEGER, file TEXT, created INTEGER);
    CREATE TABLE IF NOT EXISTS media(id INTEGER PRIMARY KEY AUTOINCREMENT, user INTEGER, kind TEXT, file TEXT, title TEXT, created INTEGER);
    CREATE TABLE IF NOT EXISTS groups(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, descr TEXT, owner INTEGER, created INTEGER);
    CREATE TABLE IF NOT EXISTS group_members(group_id INTEGER, user INTEGER, PRIMARY KEY(group_id,user));
    CREATE TABLE IF NOT EXISTS bookmarks(user INTEGER, post INTEGER, PRIMARY KEY(user,post));
    CREATE TABLE IF NOT EXISTS gift_catalog(id INTEGER PRIMARY KEY AUTOINCREMENT, gift TEXT, name TEXT);
    CREATE TABLE IF NOT EXISTS blacklist(owner INTEGER, blocked INTEGER, PRIMARY KEY(owner,blocked));
    CREATE TABLE IF NOT EXISTS gifts(id INTEGER PRIMARY KEY AUTOINCREMENT, frm INTEGER, dst INTEGER, gift TEXT, created INTEGER);
    CREATE TABLE IF NOT EXISTS photo_comments(id INTEGER PRIMARY KEY AUTOINCREMENT, photo INTEGER, author INTEGER, text TEXT, created INTEGER);
    CREATE TABLE IF NOT EXISTS photo_likes(photo INTEGER, user INTEGER, PRIMARY KEY(photo,user));
    """)
    for col in ("attach","attach_kind"):
        try:
            d.execute(f"ALTER TABLE messages ADD COLUMN {col} TEXT DEFAULT ''")
        except Exception:
            pass
    try:
        d.execute("ALTER TABLE photos ADD COLUMN is_avatar INTEGER DEFAULT 0")
    except Exception:
        pass
    for col in ("birthday","work","langs","birthday_vis","interests","about"):
        try:
            d.execute(f"ALTER TABLE users ADD COLUMN {col} TEXT DEFAULT ''")
        except Exception:
            pass
    for col in ("relation_partner","relation_confirmed","rating","coins","banned"):
        try:
            d.execute(f"ALTER TABLE users ADD COLUMN {col} INTEGER DEFAULT 0")
        except Exception:
            pass
    try:
        d.execute("ALTER TABLE users ADD COLUMN verified INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        d.execute("ALTER TABLE users ADD COLUMN last_seen INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        d.execute("ALTER TABLE gift_catalog ADD COLUMN price INTEGER DEFAULT 5")
    except Exception:
        pass
    try:
        d.execute("ALTER TABLE gifts ADD COLUMN anon INTEGER DEFAULT 0")
    except Exception:
        pass
    if d.execute("SELECT COUNT(*) FROM gift_catalog").fetchone()[0] == 0:
        for g in ["🍦","🎈","🍊","🎉","🌹","💛","🦢","🎂","🍾","🧸","💎","👑","🚗","🎸","⚽","🌻"]:
            d.execute("INSERT INTO gift_catalog(gift,name) VALUES(?,?)", (g,g))
    d.execute("UPDATE users SET verified=1 WHERE admin=1")
    d.commit(); d.close()
init()

def current_user():
    return me()

def me():
    uid = session.get("uid")
    if not uid: return None
    d=db(); d.execute("UPDATE users SET last_seen=? WHERE id=?", (int(time.time()),uid)); d.commit()
    u=d.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if u and u["banned"]:
        session.clear(); return None
    return u

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not me(): return redirect(url_for("login"))
        return f(*a, **k)
    return w

def can(owner,k,viewer):
    if owner==viewer: return True
    db().execute("CREATE TABLE IF NOT EXISTS privacy(user INTEGER, k TEXT, v TEXT, PRIMARY KEY(user,k))")
    r=db().execute("SELECT v FROM privacy WHERE user=? AND k=?", (owner,k)).fetchone()
    v=r["v"] if r else "Все пользователи"
    if v=="Все пользователи": return True
    if v=="Только я": return False
    return bool(db().execute("SELECT 1 FROM friends WHERE status='ok' AND ((a=? AND b=?) OR (a=? AND b=?))", (owner,viewer,viewer,owner)).fetchone())

def gift_html(g, size=52):
    if str(g).startswith("tg:"):
        return f'<img src="/tgfile/{esc(str(g)[3:])}" style="width:{size}px;height:{size}px;object-fit:cover;display:block">'
    if str(g).startswith("http://") or str(g).startswith("https://"):
        return f'<img src="{esc(g)}" style="width:{size}px;height:{size}px;object-fit:cover;display:block">'
    return esc(g)
def esc(s):
    return (str(s or "").replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace('"',"&quot;"))

def file_url(v):
    s = str(v or "")
    if s.startswith("tg:"): return "/tgfile/" + s[3:]
    if s.startswith("http://") or s.startswith("https://") or s.startswith("/"): return s
    return "/static/uploads_oldvk/" + s

def ava(u, cls="ava"):
    if u and u["avatar"]:
        return f'<img class="{cls}" src="{esc(file_url(u["avatar"]))}">' 
    letter = esc((u["name"] or "?")[:1].upper()) if u else "?"
    return f'<div class="{cls} noava">{letter}</div>'

def when(ts):
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts or 0))

CSS = """
*{box-sizing:border-box}body{margin:0;background:#f7f7f7;font-family:Tahoma,Verdana,Arial,sans-serif;font-size:13px;color:#000}
a{color:#2a5885;text-decoration:none}a:hover{text-decoration:underline}
.header{background:#4c75a3;color:#fff;border-bottom:1px solid #466a94;position:sticky;top:0;z-index:10}
.header-in{max-width:990px;margin:auto;display:flex;align-items:center;gap:14px;padding:0 10px;height:42px}
.logo{font-weight:bold;font-size:19px;color:#fff;white-space:nowrap}.logo b{background:#fff;color:#4c75a3;border-radius:2px;padding:0 4px;margin-right:5px}
.search{flex:0 1 230px}.search input{width:100%;border:0;border-radius:2px;padding:5px 8px;font-family:Tahoma}
.topnav{margin-left:auto;display:flex;gap:12px;align-items:center}.topnav a{color:#dbe7f2;font-size:12px}
.owl{background:none;border:0;color:#fff;cursor:pointer;font-size:11px;line-height:1}
.wrap{max-width:990px;margin:14px auto;display:grid;grid-template-columns:150px 1fr;gap:14px;padding:0 10px}
.side{background:#fff;border:1px solid #d3d9de;height:max-content;padding:6px 0}
.side a{display:block;padding:5px 10px;font-size:12.5px}.side a:hover{background:#e1e7ed;text-decoration:none}
.card{background:#fff;border:1px solid #d3d9de;border-radius:2px;padding:12px;margin-bottom:12px}
.btn{background:#5e81a8;color:#fff;border:1px solid #5e81a8;border-radius:2px;padding:6px 14px;cursor:pointer;font-family:Tahoma;font-size:12.5px;display:inline-block}
.btn.light{background:#e5ebf1;color:#2a5885;border-color:#d3d9de}
input,textarea,select{font-family:Tahoma;font-size:13px;border:1px solid #d3d9de;border-radius:2px;padding:7px;width:100%;margin:4px 0 10px}
textarea{min-height:64px;resize:vertical}.small{color:#818c99;font-size:11.5px}.err{background:#ffecec;border:1px solid #f0b4b4;padding:8px;margin-bottom:10px}
.ok{background:#eef7ee;border:1px solid #b9dcb9;padding:8px;margin-bottom:10px}
.profile{display:grid;grid-template-columns:220px 1fr;gap:14px}.bigava{width:220px;height:260px;object-fit:cover;border-radius:2px;background:#dbe7f2}
.noava{display:flex;align-items:center;justify-content:center;font-size:64px;color:#4c75a3;font-weight:bold}
.ava{width:44px;height:44px;object-fit:cover;border-radius:2px;background:#dbe7f2;flex:0 0 auto}
.ava.noava{font-size:20px}.post{display:flex;gap:10px}.post-main{flex:1;min-width:0}.post-text{white-space:pre-wrap;word-wrap:break-word;margin:6px 0}
.actions{display:flex;gap:12px;flex-wrap:wrap;margin-top:8px}.actions button{background:none;border:0;color:#2a5885;cursor:pointer;font-family:Tahoma;padding:0}
.comment{display:flex;gap:8px;margin-top:10px;border-top:1px solid #e7e8ec;padding-top:8px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px}.grid img{width:100%;height:150px;object-fit:cover}
.person{display:flex;gap:10px;align-items:center;padding:8px 0;border-bottom:1px solid #e7e8ec}
.msg{max-width:75%;padding:8px 10px;border-radius:8px;margin:6px 0;background:#f0f2f5}.msg.mine{margin-left:auto;background:#dbe7f2}
h1{font-size:20px;margin:0 0 8px}h2{font-size:15px;margin:0 0 10px;color:#2a5885}
.badge{background:#f5c542;color:#000;border-radius:10px;padding:2px 8px;font-size:11px;font-weight:bold}
body.dark{background:#111;color:#eee}body.dark .side,body.dark .card{background:#1d1d1f;border-color:#333;color:#eee}
body.dark .side a{color:#dbe7f2}body.dark .side a:hover{background:#2b2b2e}body.dark a{color:#8ab4e0}
body.dark input,body.dark textarea,body.dark select{background:#2b2b2e;color:#eee;border-color:#444}
body.dark .msg{background:#2b2b2e}body.dark .msg.mine{background:#294766}body.dark .comment,body.dark .person{border-color:#333}

.auth{display:grid;grid-template-columns:1fr 320px;gap:28px;max-width:990px;margin:0 auto}
.auth-promo h1{font-size:21px;font-weight:normal;color:#000;margin:18px 0 10px}
.auth-promo p{font-size:14px;line-height:1.45;color:#333;max-width:560px}

.ours{margin-top:24px;background:#fff;border:1px solid #d3d9de;border-radius:2px;padding:18px;display:flex;gap:18px;align-items:center;max-width:560px}
.ours-swan{font-size:92px;line-height:1}.ours h3{margin:0 0 8px;font-size:20px;color:#2a5885}
.ours p{margin:0;color:#333}.ours-tags{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.ours-tags span{background:#e5ebf1;color:#2a5885;border-radius:2px;padding:5px 9px}
body.dark .ours{background:#1d1d1f;border-color:#333}body.dark .ours p{color:#eee}
.phones{display:none}
.phone{width:150px;height:300px;background:#111;border-radius:22px;padding:28px 8px 18px;box-shadow:0 2px 8px #bbb}
.phone.white{background:#f5f5f5;border:1px solid #ddd}
.phone-screen{background:#fff;height:100%;overflow:hidden;font-size:10px;color:#333}
.phone-head{background:#4c75a3;color:#fff;padding:7px;font-weight:bold}
.phone-post{padding:8px;border-bottom:1px solid #e7e8ec;line-height:1.35}
.phone-photo{height:86px;background:linear-gradient(135deg,#8ab4e0,#f5c542);margin:6px 0}
.auth-box{background:#fff;border:1px solid #d3d9de;border-radius:2px;padding:14px;margin-bottom:14px}
.auth-box h2{text-align:center;color:#000;font-size:18px;font-weight:normal;margin:6px 0 4px}
.auth-box .sub{text-align:center;color:#818c99;margin-bottom:14px}
.birth{display:grid;grid-template-columns:1fr 1.4fr 1fr;gap:8px}
body.dark .auth-promo h1,body.dark .auth-promo p{color:#eee}
body.dark .auth-box{background:#1d1d1f;border-color:#333}body.dark .auth-box h2{color:#eee}

.wrap:has(.dl){grid-template-columns:1fr;max-width:990px}.dl{display:grid;grid-template-columns:190px 1fr;gap:0;width:100%;max-width:990px;margin:0 auto;background:#fff;border:1px solid #d3d9de}
.dl-left{padding:14px;border-right:1px solid #e7e8ec;background:#f7f7f7}
.dl-left label{font-size:11px;color:#818c99}
.dl-main{padding:18px 22px}.dl-main h1{font-size:19px;margin:0 0 8px}
.dl-main hr{border:0;border-top:1px solid #e7e8ec;margin:14px 0}
.dl-reg{max-width:320px;margin:10px auto}.dl-reg .btn{width:100%}
.dl-left .btn{width:100%;margin-bottom:8px;background:#e5ebf1;color:#2a5885;border-color:#d3d9de}
.captcha{font-size:22px;letter-spacing:8px;text-align:center;font-weight:bold;color:#2a5885;margin:6px 0}
.dl-foot{max-width:990px;margin:10px auto;color:#818c99;font-size:11px;display:flex;gap:24px;flex-wrap:wrap;padding:0 10px}
body.dark .dl{background:#1d1d1f;border-color:#333}body.dark .pact a,body.dark .pact button{background:#2b2b2e;color:#dbe7f2}body.dark .card h1,body.dark .card h2{background:#2b2b2e;color:#dbe7f2;border-color:#333}body.dark .info-row{border-color:#333}body.dark .info-row b{color:#999}body.dark .dl-left{background:#171717;border-color:#333}

.burger{display:none;background:none;border:0;color:#fff;font-size:24px;cursor:pointer;padding:6px 10px}
.drawer{display:none}
@media(max-width:640px){
.burger{display:block}
aside.menu{display:none}
.drawer{display:block;position:fixed;top:0;left:-285px;width:275px;height:100%;background:#333333;color:#ffffff;z-index:99;transition:left .25s;overflow-y:auto;box-shadow:2px 0 12px rgba(0,0,0,.4)}
.drawer.open{left:0}
.drawer .dsearch{padding:12px}.drawer .dsearch input{background:#222222;border-color:#222222;color:#fff;margin:0}
.drawer a{display:flex;gap:14px;align-items:center;color:#f5f5f5;padding:15px 18px;border-bottom:1px solid #444444;font-size:16px}
.drawer a:hover{background:#444444;text-decoration:none}
.drawer .duser{display:flex;gap:12px;align-items:center;padding:14px 18px;border-bottom:1px solid #444444}
.drawer .duser img{width:44px;height:44px;border-radius:50%;object-fit:cover}
.drawer .duser b{font-size:17px}
.doverlay{display:none;position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:98}
.doverlay.open{display:block}
}
.card h1,.card h2{background:#e9edf1;color:#45688e;margin:-14px -14px 12px;padding:9px 14px;font-size:13px;border-bottom:1px solid #d3d9de}
.person{display:flex;gap:12px;align-items:center;padding:10px 6px;border-bottom:1px solid #e7e8ec}
.person:hover{background:#f5f7fa}
.msg{padding:8px 10px;border-bottom:1px solid #e7e8ec}
.msg.mine{background:#f0f4f8}
.side a{padding:5px 8px;border-radius:2px}
.side a:hover{background:#e5ebf1;text-decoration:none}
.dl input,.dl select{height:30px;padding:4px 8px;margin:3px 0 8px;font-size:12.5px;box-sizing:border-box}
.dl-main p{margin:6px 0;font-size:12.5px;line-height:1.45}
.dl-reg{max-width:270px}
.dl-left .btn{padding:7px 10px;font-size:12.5px}
@media(max-width:640px){.dl{grid-template-columns:118px 1fr}.dl-left{padding:10px 8px}.dl-main{padding:12px 10px}.dl-main h1{font-size:15px}.dl-reg{max-width:230px}.dl-foot{font-size:10px;gap:12px}}
@media(max-width:640px){.auth{grid-template-columns:1fr}.phones{justify-content:center}.phone{width:104px;height:220px}.auth-promo h1{font-size:19px}}
@media(max-width:640px){.wrap{grid-template-columns:1fr}.side{display:none}}
.profile{display:grid;grid-template-columns:210px 1fr;gap:14px;align-items:start}
.pava{width:100%;height:260px;object-fit:cover;border-radius:2px;display:block;background:#dbe7f2;color:#45688e;font-size:90px;text-align:center;line-height:260px}
.pact a,.pact button{display:block;width:100%;text-align:left;background:#e5ebf1;color:#2a5885;border:0;border-radius:2px;padding:7px 10px;margin-top:6px;cursor:pointer;font-family:Tahoma;font-size:12.5px;box-sizing:border-box}
.pact a:hover{background:#dfe6ee;text-decoration:none}
.info-row{display:flex;gap:10px;padding:5px 0;border-bottom:1px dotted #d3d9de}
.info-row b{width:170px;color:#818c99;font-weight:normal;flex:none}
@media(max-width:640px){.profile{grid-template-columns:1fr}.bigava{width:100%;height:300px}.search{display:none}.topnav a.hide{display:none}}

.profile{display:grid!important;grid-template-columns:210px minmax(0,1fr)!important;gap:14px!important;align-items:start!important}
.profile>div{min-width:0!important}
.pava{width:100%!important;max-width:210px!important;height:260px!important;object-fit:cover!important;display:block!important}
.pact a,.pact button{display:block!important;width:100%!important;box-sizing:border-box!important;padding:7px 10px!important;margin-top:6px!important;background:#e5ebf1!important;color:#2a5885!important;border:0!important;text-align:left!important}
body.dark .pact a,body.dark .pact button{background:#2b2b2e!important;color:#dbe7f2!important}
.info-row{display:flex!important;gap:10px!important;padding:5px 0!important}
.info-row b{width:170px!important;flex:none!important;color:#818c99!important;font-weight:normal!important}
.side{background:transparent!important;border:0!important;padding:0!important}
.side a{display:block!important;padding:4px 6px!important;color:#2a5885!important;font-size:12.5px!important}
body.dark .side a{color:#dbe7f2!important}
@media(max-width:640px){.profile{grid-template-columns:1fr!important}.pava{max-width:100%!important}}

.topbar{background:#4c75a3!important;color:#ffffff!important}
.topbar a,.topnav a,.logo{color:#ffffff!important;font-weight:bold!important;text-shadow:0 1px 2px rgba(0,0,0,.35)}
.topnav a{opacity:1!important}
.search input{background:#ffffff!important;color:#111111!important;border:0!important}
.search input::placeholder{color:#45688e!important}
body.dark .topbar{background:#000000!important;color:#ffffff!important;border-bottom:2px solid #4c75a3}
body.dark .topbar a,body.dark .topnav a,body.dark .logo{color:#ffffff!important}
"""

def page(title, body):
    u = me()
    unread = 0
    if u:
        unread = db().execute("SELECT COUNT(*) c FROM messages WHERE dst=? AND read=0", (u["id"],)).fetchone()["c"]
        req = db().execute("SELECT COUNT(*) c FROM friends WHERE b=? AND status='req'", (u["id"],)).fetchone()["c"]
    else:
        req = 0
    side = ""
    if u:
        side = f"""<nav class="side">
        <a href="/id{u['id']}">Моя Страница</a>
        <a href="/friends">Мои Друзья{(' ('+str(req)+')') if req else ''}</a>
        <a href="/photos">Мои Фотографии</a><a href="/videos">Мои Видеозаписи</a>
        <a href="/audios">Мои Аудиозаписи</a><a href="/messages">Мои Сообщения{(' ('+str(unread)+')') if unread else ''}</a>
        <a href="/groups">Мои Группы</a><a href="/news">Мои Новости</a><a href="/messages">Мои Ответы</a>
        <a href="/bookmarks">Мои Закладки</a><a href="/settings">Мои Настройки</a><a href="https://eyl-games.pages.dev/" target="_blank">Мои Игры</a><a href="https://eyl-tv-live.pages.dev/" target="_blank">Мой Телеканал</a><a href="https://eyl-journal.pages.dev/" target="_blank">Сказочные Друзья</a><a href="https://business-card-eyl.pages.dev/" target="_blank">Моя визитка</a><a href="https://newyear-tree-ua.pages.dev/" target="_blank">Моя Ёлочка</a><a href="https://eyl.wispbyte.app" target="_blank">Моя E.Y.L</a><a href="/logout">Выйти</a></nav>"""
        top = f'<a class="hide" href="/people">люди</a><a class="hide" href="/groups">сообщества</a><a class="hide" href="/audios">музыка</a><a class="hide" href="/settings">помощь</a><a href="/logout">выйти</a>'
    else:
        side = ''
        top = '<a href="/login">войти</a>'
    if u:
        if u["admin"]:
            side = side.replace('<a href="/logout">Выйти</a>', '<a href="/admin">Моя админка</a><a href="/logout">Выйти</a>')
        drawer = f'''<div class="dsearch"><form action="/people"><input name="q" placeholder="Поиск"></form></div>
        <a class="duser" href="/id{u['id']}"><img src="{esc(file_url(u['avatar'])) if u['avatar'] else '/static/swan.jpg'}"><b>{esc(u['name'])}</b></a>
        <a href="/news">📰 Новости</a><a href="/messages">💬 Ответы</a><a href="/messages">✉️ Сообщения</a>
        <a href="/friends">👤 Друзья</a><a href="/groups">👥 Группы</a><a href="/photos">📷 Фотографии</a>
        <a href="/videos">🎬 Видеозаписи</a><a href="/audios">🎵 Аудиозаписи</a>
        <a href="/bookmarks">⭐ Закладки</a><a href="https://eyl-games.pages.dev/" target="_blank">🎮 Игры</a><a href="https://eyl-journal.pages.dev/" target="_blank">📰 Журнал</a><a href="/people">🔍 Поиск</a><a href="/settings">⚙️ Настройки</a>
        {('<a href="/admin">Моя админка</a>' if u['admin'] else '')}<a href="/logout">Выйти</a>'''
    else:
        drawer = '<div class="dsearch"><form action="/people"><input name="q" placeholder="Поиск"></form></div><a href="/">Вход</a><a href="/register">Регистрация</a>'
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} | Влебедине</title>
<style>{CSS}</style></head><body>
<header class="header"><div class="header-in"><button class="burger" onclick="document.querySelector('.drawer').classList.add('open');document.querySelector('.doverlay').classList.add('open')">☰</button><a class="logo" href="/"><b>В</b>лебедине</a>
<form class="search" action="/people"><input name="q" placeholder="Поиск"></form>
<nav class="topnav">{top}</nav></div></header>
<div class="doverlay" onclick="document.querySelector('.drawer').classList.remove('open');this.classList.remove('open')"></div>
<nav class="drawer">{drawer}</nav>
<div class="wrap">{side}<main>{body}</main></div>
<script>if(localStorage.oldvkdark=='1')document.body.classList.add('dark')</script><script>
(function(){{var last=localStorage.vlebLastMsg?parseInt(localStorage.vlebLastMsg):null;
function klek(){{try{{var c=new (window.AudioContext||window.webkitAudioContext)();[0,140].forEach(function(d){{var o=c.createOscillator(),g=c.createGain();o.type='sine';o.frequency.value=880;g.gain.setValueAtTime(.25,c.currentTime+d/1000);g.gain.exponentialRampToValueAtTime(.001,c.currentTime+d/1000+.12);o.connect(g);g.connect(c.destination);o.start(c.currentTime+d/1000);o.stop(c.currentTime+d/1000+.13)}})}}catch(e){{}}}}
function toast(m){{var d=document.createElement('a');d.href='/messages/'+m.frm;d.style.cssText='position:fixed;left:14px;bottom:14px;z-index:9999;background:#fff;color:#222;border:1px solid #b8c6d6;border-left:5px solid #4c75a3;border-radius:10px;box-shadow:0 8px 28px rgba(0,0,0,.28);padding:10px 14px;display:flex;gap:10px;align-items:center;max-width:320px;text-decoration:none;animation:vlebUp .35s ease';
d.innerHTML='<img src="'+m.avatar+'" style="width:46px;height:46px;border-radius:8px;object-fit:cover"><span><b style="color:#45688e">'+m.name+'</b><br><span style="font-size:13px">'+m.text.replace(/</g,'&lt;')+'</span></span>';
document.body.appendChild(d);klek();setTimeout(function(){{d.style.opacity='0';d.style.transition='opacity .5s';setTimeout(function(){{d.remove()}},550)}},7000)}}
var st=document.createElement('style');st.textContent='@keyframes vlebUp{{from{{transform:translateY(80px);opacity:0}}to{{transform:none;opacity:1}}}}';document.head.appendChild(st);
function poll(){{fetch('/api/newmsg?after='+(last===null?999999999:last)).then(function(r){{return r.json()}}).then(function(j){{if(last===null){{last=j.last;localStorage.vlebLastMsg=last;return}}j.msgs.forEach(toast);if(j.last>last){{last=j.last;localStorage.vlebLastMsg=last}}}}).catch(function(){{}})}}
poll();setInterval(poll,5000)}})();
</script></body></html>"""

def post_html(p):
    u = me()
    author = db().execute("SELECT * FROM users WHERE id=?", (p["author"],)).fetchone()
    likes = db().execute("SELECT COUNT(*) c FROM likes WHERE post=?", (p["id"],)).fetchone()["c"]
    comments = db().execute("SELECT * FROM comments WHERE post=? ORDER BY id", (p["id"],)).fetchall()
    ch = ""
    for c in comments:
        cu = db().execute("SELECT * FROM users WHERE id=?", (c["author"],)).fetchone()
        ch += f'<div class="comment">{ava(cu)}<div><a href="/id{cu["id"]}"><b>{esc(cu["name"])}</b></a> <span class="small">{when(c["created"])}</span><div class="post-text">{esc(c["text"])}</div></div></div>'
    return f"""<div class="card"><div class="post">{ava(author)}<div class="post-main">
    <a href="/id{author['id']}"><b>{esc(author['name'])}</b></a> <span class="small">{when(p['created'])}</span>
    <div class="post-text">{esc(p['text'])}</div>
    <div class="actions"><form method="post" action="/post/{p['id']}/like"><button>❤ {likes}</button></form>
    <form method="post" action="/post/{p['id']}/bookmark"><button>Закладка</button></form></div>
    {ch}<form method="post" action="/post/{p['id']}/comment"><input name="text" placeholder="Написать комментарий..." required></form>
    </div></div></div>"""

def save_file(f, kinds):
    if not f or not f.filename: return None
    ext = os.path.splitext(f.filename or "")[1].lower().lstrip(".")
    if ext not in kinds: return None
    name = secrets.token_hex(10) + "." + ext
    data = f.read()
    if not data: return None
    # Second storage for Vlebedine: ZXC free file hosting.
    # Direct CDN link is stored in DB; local AlwaysData copy is only a fallback.
    try:
        import json, mimetypes, urllib.request
        boundary = "----vlebedine" + secrets.token_hex(12)
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        body = (
            ("--" + boundary + "\r\n").encode()
            + ('Content-Disposition: form-data; name="file"; filename="' + name + '"\r\n').encode()
            + ("Content-Type: " + ctype + "\r\n\r\n").encode()
            + data
            + ("\r\n--" + boundary + "--\r\n").encode()
        )
        headers = {
            "Content-Type": "multipart/form-data; boundary=" + boundary,
            "User-Agent": "Mozilla/5.0",
        }
        key = os.environ.get("ZXC_API_KEY", "").strip()
        if key: headers["X-API-Key"] = key
        req = urllib.request.Request("https://upload.zxcinc.dev/upload", data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=120) as resp:
            out = json.loads(resp.read().decode("utf-8", "replace"))
        url = out.get("directUrl") or out.get("url")
        if out.get("ok") and url and str(url).startswith("https://"):
            return str(url)
    except Exception:
        pass
    with open(os.path.join(UP, name), "wb") as fh:
        fh.write(data)
    return name


def auth_page(err=""):
    a=secrets.randbelow(8)+2; b=secrets.randbelow(8)+2
    session["captcha"]=str(a+b)
    errh=('<div class="err">'+esc(err)+'</div>') if err else ''
    body=f"""<div class="dl"><aside class="dl-left">{errh}
    <form method="post" action="/login" autocomplete="off"><label>Email</label><input name="username" autocomplete="off" autocapitalize="none" spellcheck="false" required>
    <label>Пароль</label><input type="password" name="password" autocomplete="off" required>
    <button class="btn">Вход</button></form>
    <a class="btn" href="/register">Регистрация</a><br><a class="small" href="/register">Забыли пароль?</a></aside>
    <section class="dl-main"><h1>Влебедине — социальная сеть, аналог ВКонтакте</h1>
    <p>Влебедине — тёплое место, где друзья снова рядом 💛</p><p><b>Для чего этот сайт?</b></p>
    <p>Чтобы общаться с близкими, делиться фотографиями и видео, слушать музыку, дарить подарки и просто радоваться жизни — спокойно, красиво и по-доброму, как в старые хорошие времена.</p>
    <hr><p><b>Моментальная регистрация</b></p>
    <div class="dl-reg"><form method="post" action="/register" autocomplete="off">
    <input name="name" placeholder="Ваше имя" autocomplete="off" required>
    <input name="surname" placeholder="Ваша фамилия" autocomplete="off" required>
    <input name="username" placeholder="Ваш Email" autocomplete="off" autocapitalize="none" spellcheck="false" required>
    <input type="password" name="password" placeholder="Пароль" autocomplete="new-password" required>
    <select name="sex"><option>Пол</option><option>Женский</option><option>Мужской</option></select>
    <button class="btn">Зарегистрироваться</button></form></div>
    <hr><p><b>И как же войти на сайт?</b></p>
    <p>Зарегистрируйтесь за одну минуту — и вы уже дома. Чужие пароли вводить <b>не нужно</b>, здесь всё своё и честное.</p>
    <p>Влебедине сделан с любовью: ровный старый дизайн, друзья, стена, фотографии, музыка, видео и группы — без лишнего шума и без чужих названий.</p>
    <p>Присоединяйтесь, будем рады каждому новому другу 💛</p></section></div>
    <div class="dl-foot"><span>Влебедине 2026</span><span>О нас</span><span>Правила</span><span>Приватность</span><span>Люди</span><span>Новости</span><span>Сообщества</span></div>"""
    return page("Добро пожаловать", body)

@app.route("/")
def index():
    u = me()
    if u: return redirect(f"/id{u['id']}")
    return auth_page()

@app.route("/register", methods=["GET","POST"])
def register():
    u=me()
    if u: return redirect(f"/id{u['id']}")
    err = ""
    if request.method == "POST":
        name = (request.form.get("name","").strip() + " " + request.form.get("surname","").strip()).strip()
        username = request.form.get("username","").strip().lower()
        pw = request.form.get("password","")
        if not name or not username or len(pw) < 4:
            err = "Заполни имя, логин и пароль от 4 знаков."
        elif db().execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
            err = "Такой логин уже занят."
        else:
            first = db().execute("SELECT COUNT(*) c FROM users").fetchone()["c"] == 0
            used={r["id"] for r in db().execute("SELECT id FROM users").fetchall()}
            new_id=1
            while new_id in used: new_id+=1
            cur = db().execute("INSERT INTO users(id,username,name,pass,admin,created) VALUES(?,?,?,?,?,?)",
                (new_id, username, name, generate_password_hash(pw), 1 if first else 0, int(time.time())))
            try:
                wg = db().execute("SELECT gift FROM gift_catalog WHERE lower(name) LIKE '%добро%' OR lower(name) LIKE '%пожаловать%' ORDER BY id DESC LIMIT 1").fetchone()
                if wg and new_id != 1:
                    db().execute("INSERT INTO gifts(frm,dst,gift,created,anon) VALUES(1,?,?,?,0)", (new_id, wg["gift"], int(time.time())))
            except Exception: pass
            ref = session.pop("ref", None)
            if ref and ref != cur.lastrowid:
                db().execute("UPDATE users SET coins=COALESCE(coins,0)+10 WHERE id=?", (ref,))
            db().commit(); session["uid"] = cur.lastrowid
            return redirect(f"/id{cur.lastrowid}")
    return auth_page(err)

@app.route("/ref/<int:uid>")
def ref_link(uid):
    u=me()
    if u: return redirect(f"/id{u['id']}")
    session["ref"] = uid
    return redirect("/register")

@app.route("/login", methods=["GET","POST"])
def login():
    err = ""
    if request.method == "POST":
        u = db().execute("SELECT * FROM users WHERE username=?", (request.form.get("username","").strip().lower(),)).fetchone()
        if u and check_password_hash(u["pass"], request.form.get("password","")):
            session["uid"] = u["id"]; return redirect(f"/id{u['id']}")
        err = "Неправильный логин или пароль."
    return auth_page(err)

@app.route("/logout")
def logout():
    session.clear(); return redirect("/login")

@app.route("/id<int:uid>")
@login_required
def profile(uid):
    u = me(); p = db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not p: abort(404)
    if p["banned"]:
        return page("Страница заблокирована", f'<div class="card" style="text-align:center;padding:40px"><div style="font-size:90px">🦢</div><h1>{esc(p["name"])}</h1><p>Мы обнаружили на странице подозрительную активность и временно заморозили её, чтобы вырвать из рук злоумышленников.</p><p class="small">Страница заблокирована в связи с возможным нарушением правил сайта.</p></div>')
    posts = db().execute("SELECT * FROM posts WHERE wall_user=? ORDER BY id DESC", (uid,)).fetchall()
    friends = db().execute("""SELECT users.* FROM friends JOIN users ON users.id=CASE WHEN friends.a=? THEN friends.b ELSE friends.a END
        WHERE (friends.a=? OR friends.b=?) AND friends.status='ok' LIMIT 12""", (uid,uid,uid)).fetchall()
    photos = db().execute("SELECT * FROM photos WHERE user=? ORDER BY id DESC LIMIT 8", (uid,)).fetchall()
    rel = db().execute("SELECT * FROM friends WHERE (a=? AND b=?) OR (a=? AND b=?) ORDER BY (status='ok') DESC", (u["id"],uid,uid,u["id"])).fetchone()
    if u["id"] == uid:
        act = '<a class="btn light" href="/settings">Редактировать</a>'
    elif rel and rel["status"] == "ok":
        act = f'<a class="btn" href="/messages/{uid}">Написать сообщение</a>'
    elif rel:
        act = '<span class="small">Заявка отправлена</span>'
    else:
        act = f'<form method="post" action="/friend/{uid}"><button class="btn">Добавить в друзья</button></form>'
    fr = '<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px;text-align:center">' + "".join(f'<a href="/id{f["id"]}" style="display:block">{ava(f)}<span style="display:block;margin-top:4px">{esc(f["name"])}</span></a>' for f in friends) + '</div>' if friends else '<p class="small">Пока нет друзей</p>'
    subs = '<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px;text-align:center">' + "".join(f'<a href="/id{f["id"]}"><img src="{esc(file_url(f["avatar"]))}" style="width:100%;height:64px;object-fit:cover;display:block" onerror="this.style.display=\'none\'"><span class="small">{esc(f["name"])}</span></a>' if f["avatar"] else f'<a href="/id{f["id"]}"><div style="height:64px;background:#333;color:#fff;font-size:28px;line-height:64px">📷</div><span class="small">{esc(f["name"])}</span></a>' for f in friends) + '</div>' if friends else '<p class="small">Пока нет подписчиков</p>'
    ph = "".join(f'<a href="/photo/{x["id"]}"><img style="width:100%;height:80px;object-fit:cover" src="{esc(file_url(x["file"]))}"></a>' for x in photos)
    if u["id"] == uid:
        acts = ''
    else:
        acts = f'<a href="/messages/{uid}">Отправить сообщение</a>'
        if rel and rel["status"] == "ok":
            acts += '<span class="small" style="display:block;padding:7px 10px">✓ У Вас в друзьях</span><form method="post" action="/friend/{uid}/delete"><button>Удалить из друзей</button></form>'
        elif rel:
            acts += '<span class="small">Заявка отправлена</span>'
        else:
            acts += f'<form method="post" action="/friend/{uid}"><button>Добавить в друзья</button></form>'
        acts += f'<a href="/gifts/{uid}">Отправить подарок</a><a href="/photos">Фотографии с ней</a><a href="/videos">Видеозаписи с ней</a>'
    gift_rows = db().execute("SELECT gifts.*, users.name sender FROM gifts JOIN users ON users.id=gifts.frm WHERE gifts.dst=? ORDER BY gifts.id DESC LIMIT 8", (uid,)).fetchall() if can(uid,"gifts",u["id"]) else []
    gift_total = db().execute("SELECT COUNT(*) c FROM gifts WHERE dst=?", (uid,)).fetchone()["c"] if can(uid,"gifts",u["id"]) else 0
    if not can(uid,"friends",u["id"]): friends=[]
    if not can(uid,"wall",u["id"]): posts=[x for x in posts if x["author"]==uid]
    import time as _t
    _diff=_t.time()-(p["last_seen"] or 0)
    if u["id"]!=uid and not can(uid,"lastseen",u["id"]):
        seen_text="был(а) недавно" if _diff<86400 else "был(а) давно"
    elif _diff<300: seen_text="Online"
    elif _diff<3600: seen_text=f"был(а) {int(_diff//60)} мин назад"
    elif _diff<86400: seen_text=f"был(а) {int(_diff//3600)} ч назад"
    else: seen_text="был(а) давно"
    partner = db().execute("SELECT * FROM users WHERE id=?", (p['relation_partner'],)).fetchone() if p['relation_partner'] else None
    online_fr=[f for f in friends if f["last_seen"] and __import__("time").time()-f["last_seen"]<300]
    online_html='<div class="card"><h2>🟢 Друзья онлайн</h2><p class="small">'+str(len(online_fr))+' онлайн</p>'+(('<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px;text-align:center">'+"".join(f'<a href="/id{f["id"]}" style="display:block">{ava(f)}<span style="display:block;margin-top:4px">{esc(f["name"])}</span><span style="color:#7ac74f;font-size:11px">● онлайн</span></a>' for f in online_fr)+'</div>') if online_fr else '<p class="small">Сейчас никого нет онлайн</p>')+'</div>' 
    body = f"""<div class="profile"><div>
    <div class="card"><a href="/avatars/{uid}">{ava(p,"pava")}</a><div class="pact">{acts}</div>
    {('<p><a href="/gifts/'+str(uid)+'" style="display:block;text-align:center;background:#5b7fa6;color:#fff;font-weight:bold;padding:10px;border-radius:2px">Подарок себе</a></p>') if u["id"]==uid else ""}
    <p><a href="/settings">Редактировать страницу</a><br><a href="/admin">Поднять рейтинг</a></p>
    <div style="background:#333;height:18px;border-radius:2px;overflow:hidden;position:relative"><div style="background:#f5c542;height:18px;width:{min(100,p['rating'] or 0)}%"></div><span style="position:absolute;inset:0;text-align:center;font-size:11px;line-height:18px;color:#fff">{p['rating'] or 0}%</span></div>
    <p><a href="/photos">📷 добавить фотографии</a><br><a href="/settings">📇 Заполнить контакты</a></p></div>
    <div class="card"><h2>Друзья</h2><p class="small">[ {len(friends)} друг ]</p>{fr}</div>{online_html}
    <div class="card"><h2><a href="/photos">Фотоальбомы</a></h2><p class="small">{1 if photos else 0} альбом · {len(photos)} фотографий</p><div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px">{ph}</div></div>
    </div><div>
    <div class="card"><h1>{esc(p['name'])} {'<span title="Подтверждённая страница" style="color:#0077ff;font-weight:900;font-size:20px;vertical-align:middle">✓</span>' if p['verified'] else ''} {'<span class="badge">Администратор</span>' if p['admin'] else ''} <span class="small" style="float:right">{seen_text}</span></h1>
    <p class="small">{esc(p['status']) or 'изменить статус'}</p>
    {f'<div class="info-row"><b>День рождения:</b><span>{esc(p["birthday"]) or "—"}</span></div>' if (u['id']==uid or not p['birthday_vis'] or p['birthday_vis']=='all' or (p['birthday_vis']=='friends' and rel and rel['status']=='ok')) else ''}
    <div class="info-row"><b>Родной город:</b><span>{esc(p['city']) or '—'}</span></div>
    <div class="info-row"><b>Семейное положение:</b><span>{esc(p['relation']) or '—'}{(' с <a href="/id'+str(partner['id'])+'">'+esc(partner['name'])+'</a>') if partner else ''}{' <span class="small">(ожидает подтверждения)</span>' if partner and not p['relation_confirmed'] else ''}</span></div>
    {('<form method="post" action="/relation/confirm/'+str(uid)+'"><button class="btn">Подтвердить семейное положение</button></form>') if partner and partner['id']==u['id'] and not p['relation_confirmed'] else ''}
    <div class="info-row"><b>Место работы:</b><span>{esc(p['work']) or '—'}</span></div>
    <div class="info-row"><b>Языки:</b><span>{esc(p['langs']) or '—'}</span></div>
    <p><a href="#" onclick="document.getElementById('moreinfo').style.display=document.getElementById('moreinfo').style.display=='block'?'none':'block';return false">Показать подробную информацию</a></p><div id="moreinfo" style="display:none"><div class="info-row"><b>Интересы:</b><span>{esc(p['interests']) or '—'}</span></div><div class="info-row"><b>О себе:</b><span>{esc(p['about']) or '—'}</span></div></div></div>
    {('<div class="card"><h2>'+str(len(photos))+' фотографий <a href="/photos" style="float:right;font-weight:normal">добавить фотографии</a></h2><div class="grid">'+ph+'</div></div>') if ph else '<div class="card"><h2>0 фотографий <a href="/photos" style="float:right;font-weight:normal">добавить фотографии</a></h2></div>'}
    <div class="card" style="padding:0;overflow:hidden;border-radius:0;box-shadow:none"><div style="background:#4c75a3;padding:10px 14px;display:flex;justify-content:space-between;align-items:center"><b style="color:#fff;font-size:16px">Подарки</b><span class="small"><a href="/gifts/{uid}" style="color:#fff;font-weight:bold">Отправить подарок</a> <span style="color:#dbe7f5">|</span> <a href="/gifts/list/{uid}" style="color:#fff;font-weight:bold">Все</a></span></div>
    <div style="padding:8px 10px"><div class="small" style="margin-bottom:8px">{gift_total} подарков</div>
    <div style="display:flex;flex-wrap:nowrap;overflow-x:auto;gap:6px;background:#fff;border:1px solid #d7e0ea;padding:10px 6px">{''.join(f'<a href="/gifts/list/{uid}" title="{"Анонимный подарок" if g["anon"] else "От "+esc(g["sender"])}" style="background:transparent;border:none;text-align:center;font-size:44px;flex:0 0 84px;width:84px;height:92px;display:flex;align-items:center;justify-content:center;overflow:hidden;filter:drop-shadow(0 6px 10px rgba(0,0,0,.35))">{gift_html(g["gift"],72)}</a>' for g in gift_rows) or '<span class="small">Пока подарков нет</span>'}</div></div></div>
    <div class="card"><h2>{len(posts)} записей</h2></div>
    <div class="card"><form method="post" action="/wall/{uid}"><textarea name="text" placeholder="Что у Вас нового?" required></textarea>
    <button class="btn">Опубликовать</button></form></div>
    {''.join(post_html(x) for x in posts) or '<div class="card">На стене пока пусто</div>'}</div></div>"""
    return page(p["name"], body)

@app.route("/wall/<int:uid>", methods=["POST"])
@login_required
def wall(uid):
    text = request.form.get("text","").strip()
    if text and can(uid,"wallpost",me()["id"]):
        db().execute("INSERT INTO posts(author,wall_user,text,created) VALUES(?,?,?,?)", (me()["id"],uid,text,int(time.time()))); db().commit()
    return redirect(f"/id{uid}")

@app.route("/post/<int:pid>/like", methods=["POST"])
@login_required
def like(pid):
    u = me()
    old = db().execute("SELECT * FROM likes WHERE post=? AND user=?", (pid,u["id"])).fetchone()
    if old: db().execute("DELETE FROM likes WHERE post=? AND user=?", (pid,u["id"]))
    else: db().execute("INSERT INTO likes(post,user) VALUES(?,?)", (pid,u["id"]))
    db().commit(); return redirect(request.referrer or "/news")

@app.route("/post/<int:pid>/comment", methods=["POST"])
@login_required
def comment(pid):
    text = request.form.get("text","").strip()
    post = db().execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    if text and post and can(post["wall_user"],"comment",me()["id"]):
        db().execute("INSERT INTO comments(post,author,text,created) VALUES(?,?,?,?)", (pid,me()["id"],text,int(time.time()))); db().commit()
    return redirect(request.referrer or "/news")

@app.route("/post/<int:pid>/bookmark", methods=["POST"])
@login_required
def bookmark(pid):
    db().execute("INSERT OR IGNORE INTO bookmarks(user,post) VALUES(?,?)", (me()["id"],pid)); db().commit()
    return redirect(request.referrer or "/bookmarks")

GIFTS = ["🍦","🎈","🍊","🎉","🌹","💛","🦢","🎂","🍾","🧸","💎","👑","🚗","🎸","⚽","🌻"]
@app.route("/gifts")
@app.route("/gifts/list/<int:uid>")
@login_required
def gifts_page(uid=None):
    u = me(); owner = db().execute("SELECT * FROM users WHERE id=?", (uid or u["id"],)).fetchone() or u
    rows = db().execute("SELECT gifts.*, users.name sender FROM gifts JOIN users ON users.id=gifts.frm WHERE gifts.dst=? ORDER BY gifts.id DESC", (owner["id"],)).fetchall()
    cards="".join(f'<div style="background:#222;border:1px solid #444;border-radius:10px;padding:10px;text-align:center"><div style="height:110px;display:flex;align-items:center;justify-content:center;font-size:72px;overflow:hidden;border-radius:8px">{gift_html(g["gift"],110)}</div><div class="small">{"Анонимный подарок" if g["anon"] else "от "+esc(g["sender"])}</div><div class="small">{when(g["created"])}</div></div>' for g in rows)
    body=f"<div class='card'><h1>🎁 Подарки — {esc(owner['name'])} ({len(rows)})</h1><div style='display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px'>{cards or '<p class=small>Пока подарков нет</p>'}</div></div>"
    return page("Подарки", body)

@app.route("/gifts/<int:uid>", methods=["GET","POST"])
@login_required
def gift_send(uid):
    u = me(); p = db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not p: abort(404)
    if p["banned"]:
        return page("Страница заблокирована", f'<div class="card" style="text-align:center;padding:40px"><div style="font-size:90px">🦢</div><h1>{esc(p["name"])}</h1><p>Мы обнаружили на странице подозрительную активность и временно заморозили её, чтобы вырвать из рук злоумышленников.</p><p class="small">Страница заблокирована в связи с возможным нарушением правил сайта.</p></div>')
    if request.method == "POST":
        g = request.form.get("gift","💛")
        prow = db().execute("SELECT price FROM gift_catalog WHERE gift=?", (g,)).fetchone(); price = 0 if u["id"]==2 else (prow["price"] if prow and prow["price"] is not None else 5)
        if (u["coins"] or 0) < price:
            return page("Подарки", "<div class='card'><h1>Не хватает лебединок 🦢</h1><p>Подарок стоит 5 лебединок. Лебединки начисляет администратор.</p></div>")
        if g in GIFTS or db().execute("SELECT 1 FROM gift_catalog WHERE gift=?", (g,)).fetchone():
            db().execute("UPDATE users SET coins=coins-? WHERE id=?", (price, u["id"]))
            db().execute("INSERT INTO gifts(frm,dst,gift,created,anon) VALUES(?,?,?,?,?)", (u["id"],uid,g,int(time.time()),1 if request.form.get("anon") else 0)); db().commit()
        return redirect(f"/id{uid}")
    body = f"<div class='card'><h1>Отправить подарок — {esc(p['name'])}</h1><div style='display:grid;grid-template-columns:repeat(auto-fill,minmax(90px,1fr));gap:12px'>"
    catalog_rows = db().execute("SELECT * FROM gift_catalog ORDER BY id").fetchall()
    body += "".join(f'<form method="post"><input type="hidden" name="gift" value="{r["gift"]}"><button style="width:100%;height:140px;font-size:64px;padding:10px;display:flex;align-items:center;justify-content:center;overflow:hidden;background:linear-gradient(180deg,#fff,#eef3f8);border:1px solid #d3d9de;border-radius:10px;cursor:pointer;box-shadow:0 2px 6px rgba(0,0,0,.15)">{gift_html(r["gift"],110)}</button><div style="text-align:center;font-weight:bold;margin-top:6px">🦢 {r["price"] if r["price"] is not None else 5} лебединок</div><label style="display:block;text-align:center;margin-top:6px"><input type="checkbox" name="anon" value="1" style="width:auto"> Анонимно</label></form>' for r in catalog_rows)
    body += "</div><p class='small'>Цены подарков в лебединках 🦢 Можно отправить анонимно — отметь галочку в форме подарка.</p></div>"
    return page("Подарки", body)

@app.route("/bookmarks")
@login_required
def bookmarks():
    posts = db().execute("SELECT posts.* FROM bookmarks JOIN posts ON posts.id=bookmarks.post WHERE bookmarks.user=? ORDER BY posts.id DESC", (me()["id"],)).fetchall()
    return page("Закладки", "<div class='card'><h1>Мои Закладки</h1></div>" + ("".join(post_html(p) for p in posts) or "<div class='card'>Пока пусто</div>"))

@app.route("/news")
@login_required
def news():
    posts = db().execute("SELECT * FROM posts ORDER BY id DESC LIMIT 50").fetchall()
    return page("Новости", "<div class='card'><h1>Мои Новости</h1></div>" + ("".join(post_html(p) for p in posts) or "<div class='card'>Пока нет новостей</div>"))

@app.route("/people")
@login_required
def people():
    u = me(); q = request.args.get("q","").strip(); sex = request.args.get("sex",""); relf = request.args.get("relation",""); photo = request.args.get("photo","")
    rows = db().execute("SELECT * FROM users ORDER BY id").fetchall()
    out = []
    for x in rows:
        if q and q.lower() not in (x["name"]+" "+x["username"]+" "+(x["city"] or "")).lower(): continue
        if sex and (x["sex"] or "") != sex: continue
        if relf and relf.lower() not in (x["relation"] or "").lower(): continue
        if photo and not x["avatar"]: continue
        rel = db().execute("SELECT * FROM friends WHERE (a=? AND b=?) OR (a=? AND b=?) ORDER BY (status='ok') DESC", (u["id"],x["id"],x["id"],u["id"])).fetchone()
        if x["id"] == u["id"]: btn = ""
        elif rel and rel["status"] == "ok": btn = '<span class="small">✓ У Вас в друзьях</span>'
        elif rel and rel["a"] == x["id"]: btn = f'<form method="post" action="/friend/accept/{x["id"]}"><button class="btn light">Принять заявку</button></form>'
        elif rel: btn = '<span class="small">Заявка отправлена</span>'
        else: btn = f'<form method="post" action="/friend/{x["id"]}"><button class="btn light">Добавить в друзья</button></form>'
        msg = f'<br><a href="/messages/{x["id"]}">Написать сообщение</a>' if x["id"] != u["id"] else ""
        out.append(f'<div class="person">{ava(x)}<div style="flex:1"><a href="/id{x["id"]}"><b>{esc(x["name"])}</b></a> <span class="small">Online</span><div class="small">{esc(x["city"] or "")}</div></div><div>{btn}{msg}</div></div>')
    body = f"""<div style="display:grid;grid-template-columns:minmax(0,1fr) 220px;gap:14px;align-items:start"><div class="card"><h1>Люди</h1>
    <form style="display:flex;gap:8px"><input name="q" value="{esc(q)}" placeholder="Начните вводить любое имя, название или слово" style="flex:1"><button class="btn">Поиск</button></form>
    <p><b>Люди</b> &nbsp; <a href="/news">📰 Новости</a> &nbsp; <a href="/groups">Сообщества</a> &nbsp; <a href="/audios">🎵 Аудиозаписи</a> &nbsp; <a href="/videos">🎬 Видеозаписи</a></p>
    <h2>Рекомендации</h2>{''.join(out) or '<p class="small">Никого не нашлось</p>'}</div>
    <div class="card"><h2>Фильтры</h2><form>
    <label>Регион</label><input name="q" value="{esc(q)}" placeholder="Выбор страны / города">
    <label>Пол</label><label style="display:block;margin:4px 0"><input type="radio" name="sex" value="Женский" {'checked' if sex=='Женский' else ''} style="width:auto"> Женский</label><br>
    <label style="display:block;margin:4px 0"><input type="radio" name="sex" value="Мужской" {'checked' if sex=='Мужской' else ''} style="width:auto"> Мужской</label><br>
    <label style="display:block;margin:4px 0"><input type="radio" name="sex" value="" {'checked' if not sex else ''} style="width:auto"> Любой</label>
    <label>Семейное положение</label><select name="relation"><option value="">Выбор статуса</option><option {'selected' if relf=='Не женат' else ''}>Не женат</option><option {'selected' if relf=='Не замужем' else ''}>Не замужем</option><option {'selected' if relf=='Женат' else ''}>Женат</option><option {'selected' if relf=='Замужем' else ''}>Замужем</option><option {'selected' if relf=='Есть подруга' else ''}>Есть подруга</option><option {'selected' if relf=='Есть друг' else ''}>Есть друг</option><option {'selected' if relf=='Встречаются' else ''}>Встречаются</option><option {'selected' if relf=='В активном поиске' else ''}>В активном поиске</option><option {'selected' if relf=='Всё сложно' else ''}>Всё сложно</option><option {'selected' if relf=='Помолвлены' else ''}>Помолвлены</option></select>
    <label style="display:block;margin:4px 0"><input type="checkbox" name="photo" value="1" {'checked' if photo else ''} style="width:auto"> с фотографией</label><br>
    <label style="display:block;margin:4px 0"><input type="checkbox" checked style="width:auto"> сейчас на сайте</label>
    <button class="btn" style="width:100%;margin-top:10px">Показать</button></form></div></div>"""
    return page("Люди", body)

@app.route("/friend/<int:uid>", methods=["POST"])
@login_required
def friend(uid):
    u = me()
    if uid != u["id"]:
        db().execute("INSERT OR IGNORE INTO friends(a,b,status) VALUES(?,?,'req')", (u["id"],uid)); db().commit()
    return redirect(f"/id{uid}")

@app.route("/friend/<int:uid>/delete", methods=["POST"])
@login_required
def friend_delete(uid):
    u=me(); d=db(); d.execute("DELETE FROM friends WHERE (a=? AND b=?) OR (a=? AND b=?)",(u["id"],uid,uid,u["id"])); d.commit(); return redirect(f"/id{uid}")
@app.route("/friends")
@login_required
def friends():
    u = me()
    reqs = db().execute("SELECT users.* FROM friends JOIN users ON users.id=friends.a WHERE friends.b=? AND friends.status='req'", (u["id"],)).fetchall()
    rows = db().execute("""SELECT users.* FROM friends JOIN users ON users.id=CASE WHEN friends.a=? THEN friends.b ELSE friends.a END
        WHERE (friends.a=? OR friends.b=?) AND friends.status='ok'""", (u["id"],u["id"],u["id"])).fetchall()
    body = "<div class='card'><h1>Мои Друзья</h1>"
    if reqs:
        body += "<h2>Заявки в друзья</h2>" + "".join(
            f'<div class="person">{ava(r)}<a href="/id{r["id"]}">{esc(r["name"])}</a><form method="post" action="/friend/{r["id"]}/accept"><button class="btn">Принять</button></form></div>' for r in reqs)
    body += "".join(f'<div class="person">{ava(r)}<a href="/id{r["id"]}">{esc(r["name"])}</a></div>' for r in rows) or "<p>Пока нет друзей</p>"
    return page("Друзья", body + "</div>")

@app.route("/friend/<int:uid>/accept", methods=["POST"])
@login_required
def friend_accept(uid):
    db().execute("UPDATE friends SET status='ok' WHERE a=? AND b=?", (uid,me()["id"])); db().commit()
    return redirect("/friends")

@app.route("/api/newmsg")
@login_required
def api_newmsg():
    u=me(); after=int(request.args.get("after",0) or 0)
    rows=db().execute("SELECT messages.id,messages.text,messages.frm,users.name,users.avatar FROM messages JOIN users ON users.id=messages.frm WHERE messages.dst=? AND messages.id>? ORDER BY messages.id",(u["id"],after)).fetchall()
    last=db().execute("SELECT COALESCE(MAX(id),0) m FROM messages WHERE dst=?",(u["id"],)).fetchone()["m"]
    return {"last":last,"msgs":[{"id":r["id"],"frm":r["frm"],"name":r["name"],"avatar":file_url(r["avatar"]) if r["avatar"] else "/static/swan.jpg","text":(r["text"] or "")[:120]} for r in rows]}


KOLOBKI=['158.gif', 'Aiwan-JC_empathy4.gif', 'Aiwan-JC_empathy5.gif', 'Alex_01.gif', 'Alex_02.gif', 'Alex_03.gif', 'Alvarin_07.gif', 'Alvarin_34.gif', 'Archie_07.gif', 'BMK_01.gif', 'Cherna-O_o.gif', 'Cherna-aggh.gif', 'Cherna-aiwans_lab.gif', 'Cherna-argonian1.gif', 'Cherna-bird.gif', 'Cherna-boat.gif', 'Cherna-botanek.gif', 'Cherna-cannon.gif', 'Cherna-cat.gif', 'Cherna-champagne.gif', 'Cherna-cr_squirrel.gif', 'Cherna-dagoth_ur2.gif', 'Cherna-dancee.gif', 'Cherna-dunmer.gif', 'Cherna-dzhamshut.gif', 'Cherna-girl_on_weight.gif', 'Cherna-girl_pirate.gif', 'Cherna-girl_thin.gif', 'Cherna-girl_thin1.gif', 'Cherna-glamur_eng_d.gif', 'Cherna-glamur_eng_l.gif', 'Cherna-glamur_rus.gif', 'Cherna-home.gif', 'Cherna-inquisitor.gif', 'Cherna-inquisitor_2.gif', 'Cherna-khajiit.gif', 'Cherna-kunst.gif', 'Cherna-lizard.gif', 'Cherna-pirate.gif', 'Cherna-smell.gif', 'Cherna-soldier.gif', 'Cherna-squirrel.gif', 'Cherna-tower.gif', 'Cherna-tower_2.gif', 'Cherna-tv.gif', 'Cherna-ua.gif', 'Cherna-ua_2.gif', 'Cherna-vivec.gif', 'Cherna_01.gif', 'Cherna_02.gif', 'Cherna_03.gif', 'Cherna_04.gif', 'Cherna_05.gif', 'Cherna_06.gif', 'Cherna_07.gif', 'Cherna_08.gif', 'Cherna_09.gif', 'Cherna_10_d.gif', 'Cherna_10_l.gif', 'Cherna_11.gif', 'Cherna_12.gif', 'Connie-JC_window.gif', 'Connie_cleaning-glasses.gif', 'Connie_click-me.gif', 'Connie_entrance.gif', 'Connie_grinder.gif', 'Connie_happy-mail-girl.gif', 'Connie_happy-mail.gif', 'Connie_male-snore.gif', 'Connie_pinnochio.gif', 'Connie_pull-pigtails.gif', 'Connie_remember911.gif', 'Connie_runner.gif', 'Connie_sadguy.gif', 'Connie_search-the-sky.gif', 'Connie_something-smells.gif', 'Connie_tapping.gif', 'Connie_threaten.gif', 'Connie_twiddle-thumbs.gif', 'Connie_twiddle.gif', 'Connie_wacky-boy.gif', 'Connie_wacky-girl.gif', 'Connie_windowtongue.gif', 'Connie_yo-yo.gif', 'Elffy_1.gif', 'Elffy_10.gif', 'Elffy_11.gif', 'Elffy_12.gif', 'Elffy_13.gif', 'Elffy_14.gif', 'Elffy_15.gif', 'Elffy_16.gif', 'Elffy_17.gif', 'Elffy_18.gif', 'Elffy_19.gif', 'Elffy_2.gif', 'Elffy_20.gif', 'Elffy_21.gif', 'Elffy_22.gif', 'Elffy_23.gif', 'Elffy_24.gif', 'Elffy_25.gif', 'Elffy_26.gif', 'Elffy_27.gif', 'Elffy_28.gif', 'Elffy_29.gif', 'Elffy_3.gif', 'Elffy_30.gif', 'Elffy_31.gif', 'Elffy_32.gif', 'Elffy_33.gif', 'Elffy_34.gif', 'Elffy_35.gif', 'Elffy_36.gif', 'Elffy_37.gif', 'Elffy_38.gif', 'Elffy_39.gif', 'Elffy_4.gif', 'Elffy_40.gif', 'Elffy_41.gif', 'Elffy_42.gif', 'Elffy_43.gif', 'Elffy_44.gif', 'Elffy_45.gif', 'German.gif', 'JC-LOL.gif', 'JC-ROFL.gif', 'JC-goalie.gif', 'JC-hysterical.gif', 'JC-mitt.gif', 'JC-tumbleweed.gif', 'JC_3-Bears.gif', 'JC_BabyBear.gif', 'JC_CheckIt.gif', 'JC_banger.gif', 'JC_boo.gif', 'JC_boogie.gif', 'JC_burp.gif', 'JC_cheers.gif', 'JC_cheesy.gif', 'JC_clap.gif', 'JC_clapgirl.gif', 'JC_clover.gif', 'JC_coffee.gif', 'JC_coffee2.gif', 'JC_cookies.gif', 'JC_cowmoo.gif', 'JC_cupidboy.gif', 'JC_cupidgirl.gif', 'JC_dance.gif', 'JC_depressed.gif', 'JC_domowhack.gif', 'JC_doubledown.gif', 'JC_doubleup.gif', 'JC_drink.gif', 'JC_duh.gif', 'JC_exclamation.gif', 'JC_faint.gif', 'JC_fan.gif', 'JC_fever.gif', 'JC_finger.gif', 'JC_flirt.gif', 'JC_frankie.gif', 'JC_ghey.gif', 'JC_gimmefive.gif', 'JustCuz_clapping.gif', 'Laie_10.gif', 'Laie_100.gif', 'Laie_11.gif', 'Laie_12.gif', 'Laie_13.gif', 'Laie_15.gif', 'Laie_16.gif', 'Laie_17.gif', 'Laie_19.gif', 'Laie_2.gif', 'Laie_20.gif', 'Laie_21.gif', 'Laie_22.gif', 'Laie_23.gif', 'Laie_24.gif', 'Laie_25.gif', 'Laie_26.gif', 'Laie_27.gif', 'Laie_28.gif', 'Laie_29.gif', 'Laie_3.gif', 'Laie_30A.gif', 'Laie_30B.gif', 'Laie_31.gif', 'Laie_32.gif', 'Laie_33.gif', 'Laie_34.gif', 'Laie_35.gif', 'Laie_36.gif', 'Laie_37.gif', 'Laie_38.gif', 'Laie_39.gif', 'Laie_4.gif', 'Laie_40.gif', 'Laie_42.gif', 'Laie_43.gif', 'Laie_cyclist.gif', 'LorDeR_ahgm.gif', 'LorDeR_haps.gif', 'MG_04.gif', 'MG_05.gif', 'MG_06.gif', 'MG_07.gif', 'MG_08.gif', 'MG_09.gif', 'MG_10.gif', 'MG_100.gif', 'MG_102.gif', 'MG_103.gif', 'MG_104.gif', 'MG_105.gif', 'MG_106.gif', 'MG_107.gif', 'MG_108.gif', 'MG_109.gif', 'MG_11.gif', 'MG_110.gif', 'MG_111.gif', 'MG_112.gif', 'MG_113.gif', 'MG_114.gif', 'MG_115.gif', 'MG_116.gif', 'MG_118.gif', 'MG_119.gif', 'MG_12.gif', 'MG_120.gif', 'MG_121.gif', 'MG_122.gif', 'MG_123.gif', 'MG_124.gif', 'MG_125.gif', 'MG_126.gif', 'MG_127.gif', 'MG_128.gif', 'MG_129.gif', 'MG_13.gif', 'Police.gif', 'Policeman.gif', 'Rulezz_alcoman1.gif', 'Rulezz_alcoman2.gif', 'Rulezz_heart-break.gif', 'Viannen_loungelizard.gif', 'Viannen_moi-boy.gif', 'Viannen_moi-girl.gif', 'Viannen_nudge-boy.gif', 'Viannen_nudge-girl.gif', 'aaa.gif', 'acute.gif', 'adr.gif', 'aggressive.gif', 'aggressive_mini.gif', 'agree.gif', 'aikido.gif', 'air_kiss.gif', 'alc.gif', 'alcoholic.gif', 'aleksey_01.gif', 'alyur_mini_01.gif', 'amut_01.gif', 'angel.gif', 'angel_mini.gif', 'angry2.gif', 'anna-horosho_01.gif', 'apl.gif', 'appl.gif', 'assassin.gif', 'astronomer1.gif', 'astronomer2.gif', 'att.gif', 'au.gif', 'bad.gif', 'bam.gif', 'ban.gif', 'banned.gif', 'basketball.gif', 'bath.gif', 'bb.gif', 'bb2.gif', 'beach.gif', 'bee.gif', 'beee.gif', 'beee_mini.gif', 'beta.gif', 'big_boss.gif', 'big_madhouse_crazy.gif', 'biggrin.gif', 'biggrin_mini.gif', 'biggrin_mini2.gif', 'bird.gif', 'bis.gif', 'bl.gif', 'black_eye.gif', 'blind.gif', 'blum.gif', 'blum1.gif', 'blum2.gif', 'blum3.gif', 'blum_mini.gif', 'blush.gif', 'blush2.gif', 'blush_mini.gif', 'bo_mini.gif', 'boast.gif', 'bobsleigh.gif', 'bomb.gif', 'bomb_mini.gif', 'boredom.gif', 'bot.gif', 'box.gif', 'box2.gif', 'brsh.gif', 'brsh1.gif', 'brunette.gif', 'buba.gif', 'buba_phone.gif', 'bubu.gif', 'bud.gif', 'budo.gif', 'bur2.gif', 'butcher.gif', 'bye.gif', 'bye2.gif', 'bye_mini.gif', 'cards.gif', 'cava.gif', 'censored.gif', 'chameleon_01.gif', 'chicken.gif', 'chiffa.gif', 'chok_mini.gif', 'clapping.gif', 'clapping_mini.gif', 'close_tema.gif', 'coffee.gif', 'coffee_L.gif', 'comando.gif', 'congratulate.gif', 'connie_07.gif', 'connie_08.gif', 'connie_09.gif', 'connie_1.gif', 'connie_10.gif', 'connie_11.gif', 'connie_13.gif', 'connie_14.gif', 'connie_16.gif', 'connie_17.gif', 'connie_18.gif', 'connie_19.gif', 'connie_2.gif', 'connie_20.gif', 'connie_21.gif', 'connie_22.gif', 'connie_23.gif', 'connie_24.gif', 'connie_25.gif', 'connie_26.gif', 'connie_27.gif', 'connie_28.gif', 'connie_29.gif', 'connie_3.gif', 'connie_30.gif', 'connie_31.gif', 'connie_32.gif', 'connie_33.gif', 'connie_34.gif', 'connie_35.gif', 'connie_36.gif', 'connie_37.gif', 'connie_38.gif', 'connie_39.gif', 'connie_4.gif', 'connie_40.gif', 'connie_41.gif', 'connie_42.gif', 'connie_43.gif', 'connie_43b.gif', 'connie_mini_alien.gif', 'connie_mini_angeldevil.gif', 'connie_mini_babyduck.gif', 'connie_mini_babyduckflly.gif', 'connie_mini_boybye.gif', 'connie_mini_boycleanglasses.gif', 'connie_mini_boycry.gif', 'connie_mini_boytongue.gif', 'connie_mini_boywinky.gif', 'connie_mini_buck.gif', 'connie_mini_bump.gif', 'connie_mini_byebye.gif', 'connie_mini_caveman-1.gif', 'connie_mini_caveman-2.gif', 'connie_mini_clownballoon.gif', 'connie_mini_cool.gif', 'connie_mini_cry.gif', 'connie_mini_dance-1.gif', 'connie_mini_dance-2.gif', 'connie_mini_eatbug.gif', 'connie_mini_eatfishy.gif', 'connie_mini_foxvsie.gif', 'connie_mini_friends.gif', 'connie_mini_girl_smelly.gif', 'connie_mini_girlbyebye.gif', 'connie_mini_girlcleanglasses.gif', 'connie_mini_girlcrazyeyes.gif', 'connie_mini_girlcry.gif', 'connie_mini_girlcry2.gif', 'connie_mini_girlsmile-2.gif', 'connie_mini_girlsnore.gif', 'connie_mini_girlspin.gif', 'connie_mini_girltapfingers.gif', 'connie_mini_girltongue.gif', 'connie_mini_girlwinky.gif', 'connie_mini_glasses.gif', 'connie_mini_goof.gif', 'connie_mini_hearspeaksee.gif', 'connie_mini_hotairballoonmini.gif', 'cook.gif', 'cool.gif', 'cowb.gif', 'cray.gif', 'cray_mini.gif', 'cray_mini2.gif', 'crazy.gif', 'crazy_mini.gif', 'crazy_pilot.gif', 'crigon_01.gif', 'crigon_02.gif', 'crigon_03.gif', 'crigon_04.gif', 'croc.gif', 'cry2.gif', 'curtsey.gif', 'd_Pocket_PC.gif', 'd_birthday.gif', 'd_book.gif', 'd_bubble.gif', 'd_canon.gif', 'd_clock.gif', 'd_coffee.gif', 'd_daisy.gif', 'd_dance.gif', 'd_girl_kiss.gif', 'd_good_luck.gif', 'd_guess.gif', 'd_happy_tired.gif', 'd_hug.gif', 'd_ice.gif', 'd_kiss.gif', 'd_kiss_hand.gif', 'd_lovers.gif', 'd_martini.gif', 'd_roller.gif', 'd_sunny.gif', 'd_sweet.gif', 'd_teddy.gif', 'd_tickle.gif', 'd_training.gif', 'd_turn.gif', 'd_upset.gif', 'd_wash.gif', 'dan.gif', 'dance.gif', 'dance2.gif', 'dance3.gif', 'dance4.gif', 'dance_mini.gif', 'dash1.gif', 'dash2.gif', 'dash3.gif', 'daz.gif', 'ddd_01.gif', 'declare.gif', 'ded_moroz.gif', 'ded_snegurochka.gif', 'ded_snegurochka2.gif', 'derisive.gif', 'diablo.gif', 'diablo_mini.gif', 'dinamo.gif', 'dirol.gif', 'dirol_mini.gif', 'disobedient.gif', 'dntknw.gif', 'dog.gif', 'don-t_mention.gif', 'download.gif', 'dozor.gif', 'drag.gif', 'drag_01.gif', 'drag_02.gif', 'drag_03.gif', 'drag_04.gif', 'drag_05.gif', 'drag_06.gif', 'drag_07.gif', 'drag_08.gif', 'drag_09.gif', 'drag_10.gif', 'drink2_mini.gif', 'drink_mini.gif', 'drinks.gif', 'drug.gif', 'drv.gif', 'dsv.gif', 'duel.gif', 'dvgmax_01.gif', 'dwarf.gif', 'elf.gif', 'empathy.gif', 'empathy2.gif', 'empathy3.gif', 'end.gif', 'english_en.gif', 'fan_1.gif', 'fans.gif', 'fart.gif', 'feminist.gif', 'feminist_en.gif', 'fie.gif', 'figa.gif', 'fire.gif', 'first_move.gif', 'flag_of_truce.gif', 'flirt.gif', 'flood.gif', 'focus.gif', 'fool.gif', 'fool2.gif', 'fool3.gif', 'fool_mini.gif', 'fool_mini2.gif', 'friends.gif', 'gamer.gif', 'gamer1.gif', 'gamer2.gif', 'gamer3.gif', 'gamer4.gif', 'girl_angel.gif', 'girl_blum.gif', 'girl_blum2.gif', 'girl_blush.gif', 'girl_blush2.gif', 'girl_bye.gif', 'girl_bye2.gif', 'girl_claping.gif', 'girl_cool.gif', 'girl_cray.gif', 'girl_cray2.gif', 'girl_cray3.gif', 'girl_crazy.gif', 'girl_curtsey.gif', 'girl_dance.gif', 'girl_devil.gif', 'girl_drink1.gif', 'girl_drink2.gif', 'girl_drink3.gif', 'girl_drink4.gif', 'girl_emo.gif', 'girl_feminist.gif', 'girl_feminist_0.gif', 'girl_feminist_en.gif', 'girl_flag_of_truce.gif', 'girl_flirt.gif', 'girl_haha.gif', 'girl_hide.gif', 'girl_hospital.gif', 'girl_hospital2.gif', 'girl_hysteric.gif', 'girl_impossible.gif', 'girl_in_dreams.gif', 'girl_in_love.gif', 'girl_mad.gif', 'girl_nea.gif', 'girl_pardon.gif', 'girl_phone1.gif', 'girl_phone2.gif', 'girl_phone3.gif', 'girl_pinkglassesf.gif', 'girl_prepare_fish.gif', 'girl_sad.gif', 'girl_sigh.gif', 'girl_smile.gif', 'girl_spruce_up.gif', 'girl_to_take_umbrage.gif', 'girl_to_take_umbrage2.gif', 'girl_wacko.gif', 'girl_werewolf.gif', 'girl_wink.gif', 'girl_witch.gif', 'give_heart.gif', 'give_rose.gif', 'good.gif', 'good2.gif', 'good3.gif', 'good_mini.gif', 'greeting.gif', 'greeting_mini.gif', 'grin.gif', 'haha.gif', 'hang1.gif', 'hang2.gif', 'hang3.gif', 'happy_mini.gif', 'he_and_she_girl_blum.gif', 'he_and_she_girl_cray.gif', 'he_and_she_girl_dance.gif', 'he_and_she_girl_devil.gif', 'he_and_she_girl_haha.gif', 'he_and_she_girl_impossible.gif', 'he_and_she_girl_in_love.gif', 'he_and_she_girl_mad.gif', 'he_and_she_girl_sad.gif', 'he_and_she_girl_smile.gif', 'he_and_she_girl_wink.gif', 'he_and_she_give_heart.gif', 'he_and_she_give_rose.gif', 'he_and_she_kiss3.gif', 'heart.gif', 'heart_mini.gif', 'heat.gif', 'help.gif', 'hi.gif', 'hunter.gif', 'hysteric.gif', 'i-m_so_happy.gif', 'i_am_so_happy.gif', 'icq_air_kiss.gif', 'icq_bad.gif', 'icq_biggrin.gif', 'icq_blum1.gif', 'icq_blush.gif', 'icq_bomb.gif', 'icq_bye2.gif', 'icq_cool.gif', 'icq_cray.gif', 'icq_crazy.gif', 'icq_dance.gif', 'icq_diablo.gif', 'icq_drinks.gif', 'icq_gamer.gif', 'icq_girl_angel.gif', 'icq_give_heart.gif', 'icq_give_rose.gif', 'icq_good.gif', 'icq_hang1.gif', 'icq_hi.gif', 'icq_i_am_so_happy.gif', 'icq_ireful.gif', 'icq_kiss3.gif', 'icq_lol.gif', 'icq_mad.gif', 'icq_mocking.gif', 'icq_music.gif', 'icq_nea.gif', 'icq_wacko1.gif', 'ireful.gif', 'ireful1.gif', 'ireful2.gif', 'ireful3.gif', 'jester.gif', 'king.gif', 'king2.gif', 'kiss.gif', 'kiss2.gif', 'kiss3.gif', 'kiss_mini.gif', 'koo-koo.gif', 'l_birthday.gif', 'l_book.gif', 'l_bubble.gif', 'l_canon.gif', 'l_cherry.gif', 'l_clock.gif', 'l_coffee.gif', 'l_daisy.gif', 'l_dance.gif', 'l_diver.gif', 'l_girl_kiss.gif', 'l_good_luck.gif', 'laie_01.gif', 'laie_14.gif', 'laie_18.gif', 'laugh1.gif', 'laugh_mini.gif', 'laugh_mini2.gif', 'light_skin_acute.gif', 'light_skin_air_kiss.gif', 'light_skin_bad.gif', 'light_skin_biggrin.gif', 'light_skin_blush.gif', 'light_skin_bomb.gif', 'light_skin_boredom.gif', 'light_skin_buba_phone.gif', 'light_skin_bye.gif', 'light_skin_clapping.gif', 'light_skin_cray.gif', 'light_skin_crazy.gif', 'light_skin_curtsey.gif', 'light_skin_dance.gif', 'light_skin_dance2.gif', 'light_skin_dash1.gif', 'light_skin_dash2.gif', 'light_skin_diablo.gif', 'light_skin_drinks.gif', 'light_skin_feminist.gif', 'light_skin_feminist_en.gif', 'light_skin_first_move.gif', 'light_skin_girl_in_love.gif', 'likeff_girl.gif', 'likeff_man.gif', 'likeopera_girl.gif', 'likeopera_man.gif', 'locomotive.gif', 'lol.gif', 'lol_mini.gif', 'lol_mini2.gif', 'look.gif', 'mad.gif', 'mad_mini.gif', 'madhouse_dash1.gif', 'madhouse_dash2.gif', 'madhouse_dash3.gif', 'madhouse_focus.gif', 'madhouse_girl_crazy.gif', 'madhouse_girl_hospital.gif', 'madhouse_hang1.gif', 'madhouse_hunter.gif', 'madhouse_mail1.gif', 'madhouse_man_in_love.gif', 'madhouse_sarcastic.gif', 'madhouse_tease.gif', 'mafia.gif', 'mail1.gif', 'man_in_love.gif', 'man_in_love_mini.gif', 'medal.gif', 'medal_L.gif', 'meowth.gif', 'mitsu.gif', 'mocking.gif', 'mocking_mini.gif', 'moderator.gif', 'moil.gif', 'morning1.gif', 'morning2.gif', 'morpheus.gif', 'moto.gif', 'music.gif', 'music2.gif', 'music_mini.gif', 'music_mini2.gif', 'my_name_is_grisha.gif', 'nea.gif', 'nea_mini.gif', 'negative.gif', 'neo.gif', 'new_russian.gif', 'news_bomb.gif', 'nhl.gif', 'nhl2.gif', 'nhl3.gif', 'nhl_checking.gif', 'nhl_crach.gif', 'nhl_fight.gif', 'no.gif', 'nono.gif', 'nyam.gif', 'nyam1.gif', 'nyam2.gif', 'on_the_quiet.gif', 'on_the_quiet2.gif', 'orc.gif', 'other_bomb.gif', 'padonak.gif', 'paint.gif', 'paint2.gif', 'paint3.gif', 'paladin.gif', 'pardon.gif', 'pardon_mini.gif', 'parting.gif', 'parting2.gif', 'party.gif', 'patsak.gif', 'pepper.gif', 'personal_angel.gif', 'personal_beach.gif', 'personal_big_boss.gif', 'personal_buba.gif', 'personal_diablo.gif', 'personal_hi.gif', 'personal_music.gif', 'phi.gif', 'phil_01.gif', 'phil_02.gif', 'phil_03.gif', 'phil_04.gif', 'phil_05.gif', 'phil_06.gif', 'phil_07.gif', 'phil_08.gif', 'phil_09.gif', 'phil_10.gif', 'phil_11.gif', 'phil_12.gif', 'phil_13.gif', 'phil_14.gif', 'phil_15.gif', 'phil_16.gif', 'phil_17.gif', 'phil_18.gif', 'phil_19.gif', 'phil_20.gif', 'phil_21.gif', 'phil_22.gif', 'phil_23.gif', 'phil_24.gif', 'phil_25.gif', 'phil_26.gif', 'phil_27.gif', 'phil_28.gif', 'phil_29.gif', 'phil_30.gif', 'phil_31.gif', 'phil_32.gif', 'phil_33.gif', 'phil_34.gif', 'phil_35.gif', 'phil_36.gif', 'phil_37.gif', 'phil_38.gif', 'phil_39.gif', 'phil_40.gif', 'pig_ball.gif', 'pilot.gif', 'pioneer.gif', 'pioneer_smoke.gif', 'pirate.gif', 'pogranichnik.gif', 'pooh.gif', 'pooh_birth_day.gif', 'pooh_door.gif', 'pooh_go.gif', 'pooh_honey.gif', 'pooh_lol.gif', 'pooh_on_ball.gif', 'prankster.gif', 'prankster2.gif', 'preved.gif', 'protest.gif', 'puzzle.gif', 'queen.gif', 'rabbi.gif', 'rainingsmile.gif', 'rap.gif', 'remake_bb.gif', 'remake_biggrin.gif', 'remake_cool.gif', 'remake_crazy.gif', 'remake_lol.gif', 'remake_mad.gif', 'remake_shok.gif', 'rofl.gif', 'rofl_mini.gif', 'rolleyes_mini.gif', 'rose_mini.gif', 'rtfm.gif', 'russian.gif', 'russian_roulette.gif', 'sad.gif', 'santa.gif', 'sarcastic.gif', 'sarcastic_blum.gif', 'sarcastic_hand.gif', 'scratch_one-s_head.gif', 'scratch_one-s_head_mini.gif', 'shablon_01.gif', 'shablon_02.gif', 'shablon_03.gif', 'shablon_04.gif', 'shok.gif', 'shout.gif', 'skull.gif', 'slow.gif', 'slow_en.gif', 'smile.gif', 'snoozer_likelinux_man.gif', 'sorry.gif', 'spaceman.gif', 'spam.gif', 'spam_en.gif', 'spam_light.gif', 'spam_light_en.gif', 'spartak.gif', 'spiteful.gif', 'spruce_up.gif', 'standart_acute.gif', 'standart_aggressive.gif', 'standart_air_kiss.gif', 'standart_bad.gif', 'standart_beee.gif', 'standart_blum2.gif', 'standart_blum3.gif', 'standart_blush.gif', 'standart_boast.gif', 'standart_boredom.gif', 'standart_clapping.gif', 'standart_cray.gif', 'standart_dance.gif', 'standart_dance2.gif', 'standart_dance3.gif', 'standart_dance4.gif', 'standart_declare.gif', 'standart_dirol.gif', 'standart_don-t_mention.gif', 'standart_download.gif', 'standart_drinks.gif', 'standart_fool.gif', 'standart_good.gif', 'standart_good2.gif', 'stinker.gif', 'suba.gif', 'suicide2.gif', 'suicide_fool-edit.gif', 'tease.gif', 'telephone.gif', 'tender.gif', 'to_become_senile.gif', 'to_pick_ones_nose.gif', 'tomato.gif', 'tomato2.gif', 'training1.gif', 'unknown.gif', 'unknw_mini.gif', 'unseen.gif', 'vampire.gif', 'viannen_01.gif', 'viannen_02.gif', 'viannen_03.gif', 'viannen_04.gif', 'viannen_05.gif', 'viannen_06.gif', 'viannen_07.gif', 'viannen_08.gif', 'viannen_09.gif', 'viannen_10.gif', 'viannen_100.gif', 'viannen_101.gif', 'viannen_102.gif', 'viannen_103.gif', 'viannen_104.gif', 'viannen_105.gif', 'viannen_106.gif', 'viannen_107.gif', 'viannen_108.gif', 'viannen_109.gif', 'viannen_11.gif', 'viannen_110.gif', 'viannen_111.gif', 'viannen_112.gif', 'viannen_113.gif', 'viannen_114.gif', 'viannen_115.gif', 'viannen_116.gif', 'viannen_12.gif', 'viannen_13.gif', 'viannen_14.gif', 'viannen_15.gif', 'viannen_16.gif', 'viannen_17.gif', 'viannen_18.gif', 'viannen_19.gif', 'viannen_20.gif', 'viannen_21.gif', 'viannen_22.gif', 'viannen_23.gif', 'wacko.gif', 'wacko1.gif', 'wacko2.gif', 'wacko3.gif', 'warning.gif', 'warning2.gif', 'wink.gif', 'wizard.gif', 'yahoo.gif', 'zagruz.gif', 'zomby.gif']

def attach_html(m):
    try:
        a=m["attach"]; k=m["attach_kind"]
    except Exception:
        return ""
    if not a: return ""
    url=file_url(a)
    if k=="photo":
        if '/kolobki/' in url: return f'<img src="{esc(url)}" style="width:72px;height:72px;object-fit:contain;display:block;margin-top:4px">'
        return f'<a href="{esc(url)}" target="_blank"><img src="{esc(url)}" style="max-width:260px;width:100%;border-radius:8px;margin-top:6px;display:block"></a>'
    if k=="video": return f'<video src="{esc(url)}" controls style="max-width:300px;width:100%;border-radius:8px;margin-top:6px"></video>'
    if k=="audio": return f'<audio src="{esc(url)}" controls style="width:260px;max-width:100%;margin-top:6px"></audio>'
    return f'<a href="{esc(url)}" target="_blank" style="color:#45688e">📎 Файл</a>'

def dialogs_html(u, active=None):
    rows=db().execute("""SELECT users.*, MAX(messages.id) mid FROM messages JOIN users ON users.id=CASE WHEN messages.frm=? THEN messages.dst ELSE messages.frm END WHERE messages.frm=? OR messages.dst=? GROUP BY users.id ORDER BY mid DESC""",(u["id"],u["id"],u["id"])).fetchall()
    out='<div style="padding:10px;border-bottom:1px solid #e7e8ec"><input placeholder="Поиск" style="width:100%;box-sizing:border-box;padding:8px 12px;border:1px solid #d3d9de;border-radius:8px;background:#f0f2f5"></div>'
    for r in rows:
        last=db().execute("SELECT text,created,frm FROM messages WHERE (frm=? AND dst=?) OR (frm=? AND dst=?) ORDER BY id DESC LIMIT 1",(u["id"],r["id"],r["id"],u["id"])).fetchone()
        unread=db().execute("SELECT COUNT(*) c FROM messages WHERE frm=? AND dst=? AND read=0",(r["id"],u["id"])).fetchone()["c"]
        bg="#5181b8" if active==r["id"] else "#fff"; fg="#fff" if active==r["id"] else "#222"; sub="#dbe7f5" if active==r["id"] else "#818c99"
        out+=f'<a href="/messages/{r["id"]}" style="display:flex;gap:10px;align-items:center;padding:10px 12px;text-decoration:none;background:{bg};color:{fg};border-bottom:1px solid #e7e8ec"><img src="{esc(file_url(r["avatar"])) if r["avatar"] else "/static/swan.jpg"}" style="width:48px;height:48px;border-radius:4px;object-fit:cover;flex:none"><span style="min-width:0;flex:1"><b style="display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{esc(r["name"])}</b><span style="display:block;color:{sub};font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{esc((last["text"] or "")[:60]) if last else ""}</span></span><span style="color:{sub};font-size:12px">{when(last["created"]) if last else ""}{f"<br><b style=\"background:#5181b8;color:#fff;border-radius:50%;padding:1px 7px\">{unread}</b>" if unread and active!=r["id"] else ""}</span></a>'
    if not rows: out+='<p style="padding:14px;color:#818c99">Пока нет сообщений</p>'
    return out

@app.route("/messages")
@login_required
def messages():
    u=me()
    body=f'<style>body.dark .vkmsg,body.dark-theme .vkmsg{{background:#1c1d1f!important;border-color:#333!important;color:#eee}}body.dark .vkmsg .dlg-list,body.dark-theme .vkmsg .dlg-list{{border-color:#333}}body.dark .vkmsg a,body.dark-theme .vkmsg a{{color:#eee}}body.dark .vkmsg input,body.dark-theme .vkmsg input{{background:#2a2b2e;color:#eee;border-color:#444}}</style><div class="vkmsg" style="display:flex;background:#fff;border:1px solid #dce1e6;border-radius:8px;overflow:hidden;min-height:70vh"><div class="dlg-list" style="width:320px;max-width:100%;border-right:1px solid #e7e8ec">{dialogs_html(u)}</div><div style="flex:1;display:flex;align-items:center;justify-content:center;color:#818c99;padding:30px;text-align:center">Выберите диалог слева</div></div>'
    return page("Сообщения", body)

@app.route("/messages/<int:uid>", methods=["GET","POST"])
@login_required
def dialog(uid):
    u = me(); p = db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not p: abort(404)
    if p["banned"]:
        return page("Страница заблокирована", f'<div class="card" style="text-align:center;padding:40px"><div style="font-size:90px">🦢</div><h1>{esc(p["name"])}</h1><p>Мы обнаружили на странице подозрительную активность и временно заморозили её, чтобы вырвать из рук злоумышленников.</p><p class="small">Страница заблокирована в связи с возможным нарушением правил сайта.</p></div>')
    if request.method == "POST":
        text = request.form.get("text","").strip()
        attach=""; kind=""
        if request.form.get("sticker"):
            attach="/static/kolobki/"+request.form["sticker"].split("/")[-1]; kind="photo"
        f=request.files.get("attach")
        if f and f.filename:
            ext=f.filename.rsplit(".",1)[-1].lower() if "." in f.filename else ""
            if ext in {"jpg","jpeg","png","gif","webp"}: kind="photo"
            elif ext in {"mp4","webm","mov"}: kind="video"
            elif ext in {"mp3","wav","ogg","m4a"}: kind="audio"
            else: kind="file"
            attach=save_file(f,{"jpg","jpeg","png","gif","webp","mp4","webm","mov","mp3","wav","ogg","m4a","pdf","zip"}) or ""
        if (text or attach) and can(uid,"messages",u["id"]):
            db().execute("INSERT INTO messages(frm,dst,text,created,attach,attach_kind) VALUES(?,?,?,?,?,?)", (u["id"],uid,text,int(time.time()),attach,kind)); db().commit()
        return redirect(f"/messages/{uid}")
    db().execute("UPDATE messages SET read=1 WHERE frm=? AND dst=?", (uid,u["id"])); db().commit()
    rows = db().execute("SELECT * FROM messages WHERE (frm=? AND dst=?) OR (frm=? AND dst=?) ORDER BY id", (u["id"],uid,uid,u["id"])).fetchall()
    msgs="".join(f'<div style="display:flex;gap:8px;margin:12px 0;{"flex-direction:row-reverse;justify-content:flex-start" if m["frm"]==u["id"] else ""}"><img src="{esc(file_url((p if m["frm"]!=u["id"] else u)["avatar"])) if (p if m["frm"]!=u["id"] else u)["avatar"] else "/static/swan.jpg"}" style="width:36px;height:36px;border-radius:4px;object-fit:cover;flex:none"><div style="max-width:72%;background:{"#d9e8f7" if m["frm"]==u["id"] else "#f0f2f5"};color:#222;border-radius:12px;padding:9px 13px"><b style="color:#45688e;font-size:13px">{esc(p["name"] if m["frm"]!=u["id"] else u["name"])}</b><div>{esc(m["text"])}</div>{attach_html(m)}<div style="color:#818c99;font-size:11px;text-align:right">{when(m["created"])}</div></div></div>' for m in rows)
    body=f'<style>body.dark .vkmsg,body.dark-theme .vkmsg{{background:#1c1d1f!important;border-color:#333!important;color:#eee}}body.dark .vkmsg .dlg-list,body.dark-theme .vkmsg .dlg-list{{border-color:#333}}body.dark .vkmsg a,body.dark-theme .vkmsg a{{color:#eee}}body.dark .vkmsg input,body.dark-theme .vkmsg input{{background:#2a2b2e;color:#eee;border-color:#444}}</style><div class="vkmsg" style="display:flex;background:#fff;border:1px solid #dce1e6;border-radius:8px;overflow:hidden;min-height:70vh"><div class="dlg-list" style="width:320px;border-right:1px solid #e7e8ec">{dialogs_html(u,uid)}</div><div style="flex:1;display:flex;flex-direction:column;min-width:0"><div style="padding:12px 16px;border-bottom:1px solid #e7e8ec;display:flex;gap:10px;align-items:center"><a href="/messages" style="color:#45688e;text-decoration:none;font-size:20px">‹</a><img src="{esc(file_url(p["avatar"])) if p["avatar"] else "/static/swan.jpg"}" style="width:40px;height:40px;border-radius:4px;object-fit:cover"><a href="/id{uid}" style="color:inherit;text-decoration:none"><b>{esc(p["name"])}</b></a></div><div style="flex:1;overflow-y:auto;padding:6px 16px;max-height:62vh">{msgs or "<p style=\"color:#818c99;text-align:center\">Напишите первое сообщение</p>"}</div><div id="kolobki" style="display:none;border-top:1px solid #e7e8ec;padding:10px;max-height:260px;overflow-y:auto;background:#fff"><div style="display:grid;grid-template-columns:repeat(auto-fill,52px);gap:6px">{"".join(f'<form method="post" style="margin:0"><input type="hidden" name="sticker" value="{n}"><button style="background:none;border:0;cursor:pointer;padding:2px"><img src="/static/kolobki/{n}" loading="lazy" style="width:48px;height:48px;object-fit:contain"></button></form>' for n in KOLOBKI)}</div></div><form method="post" enctype="multipart/form-data" style="display:flex;gap:8px;padding:12px;border-top:1px solid #e7e8ec;background:transparent;align-items:center"><button type="button" title="Смайлики-колобки" onclick="var k=document.getElementById(&quot;kolobki&quot;);k.style.display=k.style.display==&quot;none&quot;?&quot;block&quot;:&quot;none&quot;" style="background:none;border:0;font-size:24px;cursor:pointer;padding:4px">😊</button><label title="Прикрепить фото, видео или музыку" style="cursor:pointer;font-size:24px;color:#45688e;padding:4px">📎<input type="file" name="attach" accept="image/*,video/*,audio/*" style="display:none" onchange="this.title=this.files[0].name"></label><input name="text" placeholder="Написать сообщение..." style="flex:1;padding:11px 14px;border:1px solid #d3d9de;border-radius:8px;min-width:0"><button style="background:#5181b8;color:#fff;border:0;border-radius:8px;padding:11px 22px;font-weight:bold;cursor:pointer">Отправить</button></form></div></div><style>@media(max-width:760px){{.dlg-list{{display:none}}}}</style>'
    return page("Сообщения", body)

@app.route("/photos", methods=["GET","POST"])
@login_required
def photos():
    u = me()
    if request.method == "POST":
        is_av = 1 if request.form.get("as_avatar") else 0
        for f in request.files.getlist("photo"):
            name = save_file(f, {"jpg","jpeg","png","gif","webp"})
            if name:
                db().execute("INSERT INTO photos(user,file,created,is_avatar) VALUES(?,?,?,?)", (u["id"],name,int(time.time()),is_av))
                if is_av:
                    db().execute("UPDATE users SET avatar=? WHERE id=?", (name,u["id"]))
        db().commit()
        return redirect("/photos")
    rows = db().execute("SELECT * FROM photos WHERE user=? ORDER BY id DESC", (u["id"],)).fetchall()
    body = """<div class="card"><h1>Мои Фотографии</h1><form method="post" enctype="multipart/form-data"><input type="file" name="photo" accept="image/*" multiple required><label style="display:block;margin:8px 0"><input type="checkbox" name="as_avatar" value="1"> Поставить на аватарку (можно сколько хочешь фото, листаются)</label><button class="btn">Загрузить фото</button></form></div><div class="grid">"""
    body += "".join(f'<div class="card"><a href="/photo/{r["id"]}"><img src="{esc(file_url(r["file"]))}"></a>{"<p class=small>Фото профиля</p>" if r["is_avatar"] else ""}<form method="post" action="/photos/{r["id"]}/avatar"><button class="btn light">Сделать аватаркой</button></form><form method="post" action="/photos/{r["id"]}/delete"><button class="btn">Удалить фото</button></form></div>' for r in rows)
    return page("Фотографии", body + "</div>")

@app.route("/photos/<int:pid>/avatar", methods=["POST"])
@login_required
def photo_avatar(pid):
    r = db().execute("SELECT * FROM photos WHERE id=? AND user=?", (pid,me()["id"])).fetchone()
    if r:
        db().execute("UPDATE photos SET is_avatar=1 WHERE id=?", (pid,)); db().execute("UPDATE users SET avatar=? WHERE id=?", (r["file"],me()["id"])); db().commit()
    return redirect(f"/id{me()['id']}")

@app.route("/photos/<int:pid>/delete", methods=["POST"])
@login_required
def photo_delete(pid):
    db().execute("DELETE FROM photos WHERE id=? AND user=?", (pid,me()["id"])); db().commit()
    return redirect("/photos")


@app.route("/avatars/<int:uid>")
@login_required
def avatars(uid):
    r = db().execute("SELECT * FROM photos WHERE user=? AND is_avatar=1 ORDER BY id DESC", (uid,)).fetchone()
    if r: return redirect(f"/photo/{r['id']}")
    r = db().execute("SELECT * FROM photos WHERE user=? ORDER BY id DESC", (uid,)).fetchone()
    if r: return redirect(f"/photo/{r['id']}")
    return redirect(f"/id{uid}")

@app.route("/photo/<int:pid>")
@login_required
def photo_view(pid):
    u = me()
    r = db().execute("SELECT photos.*, users.name owner_name, users.avatar owner_avatar FROM photos JOIN users ON users.id=photos.user WHERE photos.id=?", (pid,)).fetchone()
    if not r: abort(404)
    if r["is_avatar"]:
        rows = db().execute("SELECT * FROM photos WHERE user=? AND is_avatar=1 ORDER BY id DESC", (r["user"],)).fetchall()
    else:
        rows = db().execute("SELECT * FROM photos WHERE user=? ORDER BY id DESC", (r["user"],)).fetchall()
    ids = [x["id"] for x in rows]
    idx = ids.index(pid) if pid in ids else 0
    prev_id = ids[idx-1] if idx > 0 else ids[-1]
    next_id = ids[idx+1] if idx+1 < len(ids) else ids[0]
    likes = db().execute("SELECT COUNT(*) c FROM photo_likes WHERE photo=?", (pid,)).fetchone()["c"]
    liked = db().execute("SELECT 1 FROM photo_likes WHERE photo=? AND user=?", (pid,u["id"])).fetchone()
    comments = db().execute("SELECT photo_comments.*, users.name, users.avatar FROM photo_comments JOIN users ON users.id=photo_comments.author WHERE photo=? ORDER BY photo_comments.id", (pid,)).fetchall()
    ch = "".join(f'<div style="display:flex;gap:10px;padding:10px 0;border-top:1px solid #e5e5e5"><a href="/id{c["author"]}"><img src="{esc(file_url(c["avatar"])) if c["avatar"] else "/static/swan.jpg"}" style="width:40px;height:40px;object-fit:cover;border-radius:50%"></a><div><a href="/id{c["author"]}"><b>{esc(c["name"])}</b></a><div>{esc(c["text"])}</div><div class="small">{when(c["created"])}</div></div></div>' for c in comments)
    own = ''
    if r["user"] == u["id"]:
        own = f'<form method="post" action="/photos/{pid}/avatar" style="display:inline"><button class="btn light">Сделать аватаркой</button></form> <form method="post" action="/photos/{pid}/delete" style="display:inline"><button class="btn">Удалить фото</button></form>'
    body = f"""<div style="background:rgba(0,0,0,.82);margin:-16px;padding:18px 10px 30px;min-height:100vh">
    <div style="max-width:760px;margin:0 auto;background:#fff;color:#111;border-radius:4px;overflow:hidden">
    <div style="display:flex;justify-content:space-between;padding:12px 16px;color:#555"><span>Фотография {idx+1} из {len(ids)}</span><a href="/id{r['user']}">Закрыть ✕</a></div>
    <div id="phwrap" style="position:relative;text-align:center;background:#fff">
      <a href="/photo/{prev_id}" style="position:absolute;left:6px;top:45%;font-size:42px;color:#45688e;text-decoration:none;background:rgba(255,255,255,.75);border-radius:50%;width:52px;height:52px;line-height:48px">‹</a>
      <img id="phimg" src="{esc(file_url(r['file']))}" style="max-width:100%;max-height:72vh;object-fit:contain">
      <a href="/photo/{next_id}" style="position:absolute;right:6px;top:45%;font-size:42px;color:#45688e;text-decoration:none;background:rgba(255,255,255,.75);border-radius:50%;width:52px;height:52px;line-height:48px">›</a>
    </div>
    <div style="padding:14px 16px">
      <div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap">
        <div><b>{'Фото профиля' if r['is_avatar'] else 'Фотография'}</b><div class="small">Дата загрузки: {when(r['created'])}</div></div>
        <div style="text-align:right"><a href="/id{r['user']}"><b>{esc(r['owner_name'])}</b></a><br><a href="{esc(file_url(r['file']))}" target="_blank">Открыть оригинал</a></div>
      </div>
      <div style="margin:12px 0;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
        <form method="post" action="/photo/{pid}/like"><button class="btn {'light' if liked else ''}">{'❤' if liked else '♡'} {likes}</button></form>
        {own}
      </div>
      <h3>Комментарии ({len(comments)})</h3>
      {ch or '<p class="small">Будьте первым, кто оставит комментарий</p>'}
      <form method="post" action="/photo/{pid}/comment" style="display:flex;gap:8px;margin-top:12px">
        <input name="text" placeholder="Написать комментарий..." required style="flex:1;padding:10px">
        <button class="btn">Отправить</button>
      </form>
    </div></div></div>
    <script>
    var x0=null;
    document.getElementById('phwrap').addEventListener('touchstart',function(e){{x0=e.touches[0].clientX}});
    document.getElementById('phwrap').addEventListener('touchend',function(e){{if(x0===null)return;var dx=e.changedTouches[0].clientX-x0;if(dx>50)location='/photo/{prev_id}';if(dx<-50)location='/photo/{next_id}';x0=null}});
    document.addEventListener('keydown',function(e){{if(e.key=='ArrowLeft')location='/photo/{prev_id}';if(e.key=='ArrowRight')location='/photo/{next_id}';if(e.key=='Escape')location='/id{r['user']}'}});
    </script>"""
    return page("Фотография", body)

@app.route("/photo/<int:pid>/like", methods=["POST"])
@login_required
def photo_like(pid):
    u = me()
    old = db().execute("SELECT 1 FROM photo_likes WHERE photo=? AND user=?", (pid,u["id"])).fetchone()
    if old: db().execute("DELETE FROM photo_likes WHERE photo=? AND user=?", (pid,u["id"]))
    else: db().execute("INSERT INTO photo_likes(photo,user) VALUES(?,?)", (pid,u["id"]))
    db().commit(); return redirect(f"/photo/{pid}")

@app.route("/photo/<int:pid>/comment", methods=["POST"])
@login_required
def photo_comment(pid):
    text = request.form.get("text","").strip()
    if text:
        db().execute("INSERT INTO photo_comments(photo,author,text,created) VALUES(?,?,?,?)", (pid,me()["id"],text,int(time.time()))); db().commit()
    return redirect(f"/photo/{pid}")

@app.route("/audios", methods=["GET","POST"])
@login_required
def audios():
    u = me()
    if request.method == "POST":
        name = save_file(request.files.get("file"), {"mp3","ogg","wav","m4a"})
        if name:
            db().execute("INSERT INTO media(user,kind,file,title,created) VALUES(?,?,?,?,?)",
                (u["id"],"audio",name,request.form.get("title","Аудиозапись"),int(time.time()))); db().commit()
        return redirect("/audios")
    rows = db().execute("SELECT * FROM media WHERE kind='audio' ORDER BY id DESC").fetchall()
    body = """<div class="card"><h1>Мои Аудиозаписи</h1><form method="post" enctype="multipart/form-data"><input name="title" placeholder="Название"><input type="file" name="file" accept="audio/*" required><button class="btn">Загрузить музыку</button></form></div>"""
    body += "".join(f'<div class="card"><b>{esc(r["title"])}</b><br><audio controls src="{esc(file_url(r["file"]))}"></audio></div>' for r in rows)
    return page("Аудиозаписи", body)

@app.route("/videos", methods=["GET","POST"])
@login_required
def videos():
    u = me()
    if request.method == "POST" and request.form.get("youtube"):
        import re as _re
        m = _re.search(r"(?:v=|youtu\.be/|embed/)([A-Za-z0-9_-]{6,})", request.form["youtube"])
        if m:
            db().execute("INSERT INTO media(user,kind,file,title,created) VALUES(?,?,?,?,?)", (u["id"],"youtube",m.group(1),request.form.get("title","Видео с YouTube"),int(time.time()))); db().commit()
        return redirect("/videos")
    if request.method == "POST":
        name = save_file(request.files.get("file"), {"mp4","webm","mov"})
        if name:
            db().execute("INSERT INTO media(user,kind,file,title,created) VALUES(?,?,?,?,?)",
                (u["id"],"video",name,request.form.get("title","Видеозапись"),int(time.time()))); db().commit()
        return redirect("/videos")
    rows = db().execute("SELECT * FROM media WHERE kind IN ('video','youtube') ORDER BY id DESC").fetchall()
    body = """<div class="card"><h1>Мои Видеозаписи</h1><form method="post" enctype="multipart/form-data"><input name="title" placeholder="Название"><input type="file" name="file" accept="video/*" required><button class="btn">Загрузить видео</button></form><p class="small">Или вставь ссылку YouTube:</p>
    <form method="post"><input name="youtube" placeholder="Ссылка YouTube"><input name="title" placeholder="Название"><button class="btn">Добавить видео с YouTube</button></form></div>"""
    body += "".join((f'<div class="card"><b>{esc(r["title"])}</b><br><iframe width="100%" height="315" src="https://www.youtube.com/embed/{esc(r["file"])}" frameborder="0" allowfullscreen></iframe></div>' if r["kind"]=="youtube" else f'<div class="card"><b>{esc(r["title"])}</b><br><video controls style="width:100%" src="{esc(file_url(r["file"]))}"></video></div>') for r in rows)
    return page("Видеозаписи", body)

@app.route("/groups", methods=["GET","POST"])
@login_required
def groups():
    u = me()
    if request.method == "POST":
        name = (request.form.get("name","").strip() + " " + request.form.get("surname","").strip()).strip()
        if name:
            cur = db().execute("INSERT INTO groups(name,descr,owner,created) VALUES(?,?,?,?)",
                (name,request.form.get("descr",""),u["id"],int(time.time())))
            db().execute("INSERT INTO group_members(group_id,user) VALUES(?,?)", (cur.lastrowid,u["id"])); db().commit()
            return redirect(f"/group/{cur.lastrowid}")
    rows = db().execute("SELECT * FROM groups ORDER BY id DESC").fetchall()
    body = """<div class="card"><h1>Мои Группы</h1><form method="post"><input name="name" placeholder="Название группы" required>
    <textarea name="descr" placeholder="Описание"></textarea><button class="btn">Создать группу</button></form></div>"""
    body += "".join(f'<div class="card"><a href="/group/{r["id"]}"><b>{esc(r["name"])}</b></a><p>{esc(r["descr"])}</p></div>' for r in rows)
    return page("Группы", body)

@app.route("/group/<int:gid>", methods=["GET","POST"])
@login_required
def group(gid):
    u = me(); gr = db().execute("SELECT * FROM groups WHERE id=?", (gid,)).fetchone()
    if not gr: abort(404)
    if request.method == "POST":
        if request.form.get("join"):
            db().execute("INSERT OR IGNORE INTO group_members(group_id,user) VALUES(?,?)", (gid,u["id"])); db().commit()
        else:
            text = request.form.get("text","").strip()
            if text:
                db().execute("INSERT INTO posts(author,group_id,text,created) VALUES(?,?,?,?)", (u["id"],gid,text,int(time.time()))); db().commit()
        return redirect(f"/group/{gid}")
    member = db().execute("SELECT * FROM group_members WHERE group_id=? AND user=?", (gid,u["id"])).fetchone()
    posts = db().execute("SELECT * FROM posts WHERE group_id=? ORDER BY id DESC", (gid,)).fetchall()
    body = f"<div class='card'><h1>{esc(gr['name'])}</h1><p>{esc(gr['descr'])}</p>"
    if not member:
        body += '<form method="post"><button class="btn" name="join" value="1">Вступить в группу</button></form>'
    body += f"""</div><div class="card"><form method="post"><textarea name="text" placeholder="Написать на стене группы" required></textarea>
    <button class="btn">Опубликовать</button></form></div>""" + "".join(post_html(p) for p in posts)
    return page(gr["name"], body)

@app.route("/relation/confirm/<int:uid>", methods=["POST"])
@login_required
def relation_confirm(uid):
    u = me()
    db().execute("UPDATE users SET relation_confirmed=1 WHERE id=? AND relation_partner=?", (uid, u["id"]))
    db().commit()
    return redirect(f"/id{uid}")

@app.route("/settings", methods=["GET","POST"])
@login_required
def settings():
    u = me()
    if request.method == "POST":
        avatar = u["avatar"]
        f = request.files.get("avatar")
        if f and f.filename:
            name = save_file(f, {"jpg","jpeg","png","gif","webp"})
            if name:
                avatar = name
                db().execute("INSERT INTO photos(user,file,created,is_avatar) VALUES(?,?,?,1)", (u["id"],name,int(time.time())))
        db().execute("UPDATE users SET name=?,status=?,city=?,relation=?,birthday=?,work=?,langs=?,birthday_vis=?,interests=?,about=?,relation_partner=?,relation_confirmed=CASE WHEN relation_partner=? THEN relation_confirmed ELSE 0 END,avatar=? WHERE id=?",
            (request.form.get("name",u["name"]),request.form.get("status",""),request.form.get("city",""),
             request.form.get("relation",""),request.form.get("birthday",""),request.form.get("work",""),request.form.get("langs",""),request.form.get("birthday_vis","all"),request.form.get("interests",""),request.form.get("about",""),int(request.form.get("relation_partner") or 0),int(request.form.get("relation_partner") or 0),avatar,u["id"])); db().commit()
        return redirect(f"/id{u['id']}")
    others = db().execute("SELECT id,name FROM users WHERE id<>? ORDER BY id", (u["id"],)).fetchall()
    partner_opts = '<option value="0">— никого —</option>' + "".join(f'<option value="{x["id"]}" {"selected" if u["relation_partner"]==x["id"] else ""}>{esc(x["name"])}</option>' for x in others)
    tab = request.args.get("tab","")
    tab_html = ""
    if tab == "privacy":
        db().execute("CREATE TABLE IF NOT EXISTS privacy(user INTEGER, k TEXT, v TEXT, PRIMARY KEY(user,k))"); db().commit()
        saved={r["k"]:r["v"] for r in db().execute("SELECT * FROM privacy WHERE user=?", (u["id"],)).fetchall()}
        rows=[("main","Кто видит основную информацию моей страницы:"),("audio","Кто может видеть мои аудиозаписи:"),("friends","Кто может видеть моих друзей:"),("gifts","Кто может видеть мои подарки:"),("groups","Кто может видеть список моих групп:"),("wall","Кто видит чужие записи на моей стене:"),("wallpost","Кто может оставлять сообщения на моей стене:"),("comment","Кто может комментировать мои записи:"),("messages","Кто может писать мне личные сообщения:"),("lastseen","Кто видит, когда я был на сайте:")]
        tab_html="<h2>Приватность</h2><h3>Моя страница</h3>"
        for k,label in rows:
            if k=="wall": tab_html+="<h3>Записи на странице</h3>"
            if k=="messages": tab_html+="<h3>Связь со мной</h3>"
            cur=saved.get(k,"Все пользователи")
            opts="".join(f'<option {"selected" if cur==o else ""}>{o}</option>' for o in ["Все пользователи","Только друзья","Только я"])
            tab_html+=f'<form method="post" action="/settings/privacy" class="info-row"><b>{label}</b><input type="hidden" name="k" value="{k}"><select name="v" onchange="this.form.submit()">{opts}</select></form>'
        tab_html+="<hr>"
    elif tab == "security":
        tab_html = """<h2>Безопасность</h2>
        <form method="post" action="/settings/password">
        <label>Старый пароль:</label><input type="password" name="old" required>
        <label>Новый пароль:</label><input type="password" name="new" required>
        <label>Повторите пароль:</label><input type="password" name="new2" required>
        <button class="btn light">Изменить пароль</button></form>
        <p style="background:#2b2b2e;padding:12px;text-align:center">Вы можете <b>удалить свою страницу</b>.</p>
        <h3>Активные сеансы</h3>
        <div style="background:#2b2b2e;padding:10px"><b>Chrome, Linux</b> <span style="float:right;color:#7ac74f">Текущий сеанс</span><div class="small">только что</div></div>
        <p class="small">Других активных сеансов нет.</p><p class="small">Других сеансов с входом в аккаунт: 0</p><hr>"""
    elif tab == "blacklist":
        blocked = db().execute("SELECT users.* FROM blacklist JOIN users ON users.id=blacklist.blocked WHERE blacklist.owner=?", (u["id"],)).fetchall()
        tab_html = "<h2>Чёрный список</h2>" + ("".join(f'<div class="person">{ava(x)}<a href="/id{x["id"]}">{esc(x["name"])}</a><form method="post" action="/blacklist/remove/{x["id"]}"><button class="btn light">Убрать</button></form></div>' for x in blocked) or '<p class="small">В чёрном списке пока никого нет.</p>') + "<hr>"
    elif tab == "coins":
        tab_html = f"""<h2>Баланс</h2><p style="text-align:center;font-size:34px"><b>{u['coins'] or 0} лебединок</b></p><p class="small" style="text-align:center">Ваш текущий баланс</p>
        <h3>Возможности лебединок</h3><p><b>Рейтинг</b><br>Поднимите свой рейтинг на сайте</p>
        <form method="post" action="/coins/rating"><button class="btn">Поднять рейтинг на 100% за 10 лебединок</button></form>
        <h3>Реферальная ссылка</h3><p>Приглашай друзей и получай 10 лебединок за каждого нового человека 🦢</p><input readonly value="https://eriksocial.alwaysdata.net/ref/{u['id']}" onclick="this.select()"><p><b>Подарки</b><br>Отправляйте подарки друзьям</p><p><a href="/people">Выбрать друга и отправить подарок</a></p><hr>"""
    if tab:
        tabs = '<p style="display:flex;gap:6px;flex-wrap:wrap"><a href="/settings" style="padding:6px 12px">⚙️ Настройки</a><a href="/settings?tab=privacy" style="padding:6px 12px">Приватность</a><a href="/settings?tab=security" style="padding:6px 12px">Безопасность</a><a href="/settings?tab=blacklist" style="padding:6px 12px">Чёрный список</a><a href="/settings?tab=coins" style="padding:6px 12px">Лебединки</a></p>'
        return page("Настройки", f'<div class="card">{tabs}{tab_html}</div>')
    body = f"""<div class="card"><p style="display:flex;gap:6px;flex-wrap:wrap"><a href="/settings" style="background:#e8edf2;padding:6px 12px"><b>Настройки</b></a><a href="/settings?tab=privacy" style="padding:6px 12px">Приватность</a><a href="/settings?tab=security" style="padding:6px 12px">Безопасность</a><a href="/settings?tab=blacklist" style="padding:6px 12px">Чёрный список</a><a href="/settings?tab=coins" style="padding:6px 12px">Лебединки</a></p>
    {tab_html}
    <h2>Изменить пароль</h2><form method="post" action="/settings/password">
    <label>Старый пароль:</label><input type="password" name="old" required>
    <label>Новый пароль:</label><input type="password" name="new" required>
    <label>Повторите пароль:</label><input type="password" name="new2" required>
    <button class="btn light">Изменить пароль</button></form>
    <hr><h2>Изменить имя</h2><form method="post" enctype="multipart/form-data">
    <label>Ваше имя и фамилия:</label><input name="name" value="{esc(u['name'])}">
    <label>Статус</label><input name="status" value="{esc(u['status'])}">
    <label>Город</label><input name="city" value="{esc(u['city'])}">
    <label>Семейное положение</label><input name="relation" value="{esc(u['relation'])}">
    <label>День рождения</label><input name="birthday" value="{esc(u['birthday'])}" placeholder="2 февраля 1990 г.">
    <label>С кем семейное положение (СП)</label><select name="relation_partner">{partner_opts}</select>
    <label>Кто видит дату рождения</label><select name="birthday_vis">
    <option value="all" {'selected' if u['birthday_vis']=='all' or not u['birthday_vis'] else ''}>Все</option>
    <option value="friends" {'selected' if u['birthday_vis']=='friends' else ''}>Только друзья</option>
    <option value="me" {'selected' if u['birthday_vis']=='me' else ''}>Только я</option></select>
    <label>Интересы</label><input name="interests" value="{esc(u['interests'])}">
    <label>О себе</label><input name="about" value="{esc(u['about'])}">
    <label>Место работы</label><input name="work" value="{esc(u['work'])}">
    <label>Языки</label><input name="langs" value="{esc(u['langs'])}" placeholder="Русский, Українська">
    <label>Фотография профиля</label><input type="file" name="avatar" accept="image/*">
    <button class="btn">Сохранить</button></form>
    <hr><h2>Адрес Вашей страницы</h2><p class="small">Адрес страницы: eriksocial.alwaysdata.net/id{u['id']}</p>
    <hr><h2>Отображение пунктов меню</h2>
    <label style="display:block;margin:4px 0"><input type="checkbox" checked style="width:auto"> Мои Друзья</label><br><label style="display:block;margin:4px 0"><input type="checkbox" checked style="width:auto"> Мои Фотографии</label><br>
    <label style="display:block;margin:4px 0"><input type="checkbox" checked style="width:auto"> Мои Видеозаписи</label><br><label style="display:block;margin:4px 0"><input type="checkbox" checked style="width:auto"> Мои Аудиозаписи</label><br>
    <label style="display:block;margin:4px 0"><input type="checkbox" checked style="width:auto"> Мои Сообщения</label><br><label style="display:block;margin:4px 0"><input type="checkbox" checked style="width:auto"> Мои Группы</label><br>
    <label style="display:block;margin:4px 0"><input type="checkbox" checked style="width:auto"> Мои Новости</label><br><label style="display:block;margin:4px 0"><input type="checkbox" checked style="width:auto"> Мои Закладки</label>
    <hr><h2>Адрес Вашей электронной почты</h2><p class="small">Текущий адрес: {esc(u['username'])}</p><label>Новый адрес:</label><input><button class="btn light">Сохранить адрес</button>
    <hr><h2>Региональные настройки</h2><label>Часовой пояс</label><select><option>Europe/Kiev</option><option>GMT+3</option></select>
    <label>Язык</label><p>Русский · Українська · English</p>
    <label>Тема оформления</label><p><label style="display:block"><input type="radio" name="theme" id="th-light" style="width:auto" onclick="localStorage.oldvkdark='0';document.body.classList.remove('dark')"> Светлая</label>
    <label style="display:block"><input type="radio" name="theme" id="th-dark" style="width:auto" onclick="localStorage.oldvkdark='1';document.body.classList.add('dark')"> Тёмная</label>
    <label style="display:block"><input type="radio" name="theme" id="th-sys" style="width:auto" onclick="localStorage.oldvkdark=matchMedia('(prefers-color-scheme: dark)').matches?'1':'0';document.body.classList.toggle('dark',localStorage.oldvkdark=='1')"> Как в системе</label></p><p class="small">«Как в системе» — светлая или тёмная, как настроено на устройстве.</p>
    <h2>Письма</h2><label style="display:block"><input type="checkbox" checked style="width:auto"> Присылать редкие письма-напоминания, если я давно не заходил(а)</label><p><a href="#" onclick="localStorage.oldvkdark='0';document.body.classList.remove('dark');return false">Светлая</a> · <a href="#" onclick="localStorage.oldvkdark='1';document.body.classList.add('dark');return false">Тёмная</a></p>
    <hr><h2>Лебединки</h2><p>🪙 У Вас <b>{u['coins'] or 0}</b> лебединок</p><p class="small">Монеты дарит администратор за активность.</p>
    <hr><form method="post" action="/settings/delete" onsubmit="return confirm('Удалить свою страницу навсегда?')"><button class="btn light">Удалить свою страницу</button></form></div><script>document.getElementById(localStorage.oldvkdark=='1'?'th-dark':'th-light').checked=true</script>"""
    return page("Настройки", body)

@app.route("/blacklist/remove/<int:uid>", methods=["POST"])
@login_required
def blacklist_remove(uid):
    db().execute("DELETE FROM blacklist WHERE owner=? AND blocked=?", (me()["id"],uid)); db().commit()
    return redirect("/settings?tab=blacklist")

@app.route("/settings/privacy", methods=["POST"])
@login_required
def settings_privacy():
    db().execute("CREATE TABLE IF NOT EXISTS privacy(user INTEGER, k TEXT, v TEXT, PRIMARY KEY(user,k))")
    db().execute("INSERT OR REPLACE INTO privacy(user,k,v) VALUES(?,?,?)", (me()["id"],request.form.get("k",""),request.form.get("v",""))); db().commit()
    return redirect("/settings?tab=privacy")

@app.route("/coins/rating", methods=["POST"])
@login_required
def coins_rating():
    u = me()
    if (u["coins"] or 0) >= 10:
        db().execute("UPDATE users SET coins=coins-10, rating=rating+100 WHERE id=?", (u["id"],)); db().commit()
    return redirect("/settings?tab=coins")

@app.route("/settings/password", methods=["POST"])
@login_required
def settings_password():
    u = me()
    if check_password_hash(u["pass"], request.form.get("old","")) and request.form.get("new") and request.form.get("new") == request.form.get("new2"):
        db().execute("UPDATE users SET pass=? WHERE id=?", (generate_password_hash(request.form["new"]), u["id"])); db().commit()
    return redirect("/settings")

@app.route("/settings/delete", methods=["POST"])
@login_required
def settings_delete():
    u = me()
    if not u["admin"]:
        db().execute("DELETE FROM users WHERE id=?", (u["id"],)); db().commit(); session.clear()
    return redirect("/")

@app.route("/static/uploads_oldvk/<path:name>")
def uploaded(name):
    return send_from_directory(UP, name)


@app.route("/online")
@login_required
def online_page():
    rows=db().execute("SELECT * FROM users WHERE last_seen>? ORDER BY last_seen DESC", (int(time.time())-300,)).fetchall()
    body="<div class='card'><h1>🟢 Сейчас онлайн</h1>"+("".join(f'<div class="person">{ava(x)}<div><a href="/id{x["id"]}"><b>{esc(x["name"])}</b></a> <span class="small">Online</span></div></div>' for x in rows) or '<p class="small">Сейчас никого нет</p>')+"</div>"
    return page("Сейчас онлайн", body)


# --- Облачные сохранения игр E.Y.L Games ---
@app.route("/api/gamesave/<game>/<user>", methods=["GET","POST","OPTIONS"])
def api_gamesave(game,user):
    from flask import jsonify, make_response
    import re as _re, json as _json
    if not _re.fullmatch(r"[a-z0-9_-]{1,40}",game) or not _re.fullmatch(r"[A-Za-z0-9_-]{1,40}",user):
        return make_response("bad",400)
    d=db(); d.execute("CREATE TABLE IF NOT EXISTS gamesaves(game TEXT,user TEXT,data TEXT,updated INTEGER,PRIMARY KEY(game,user))"); d.commit()
    if request.method=="OPTIONS":
        r=make_response("",204)
    elif request.method=="POST":
        data=request.get_data(as_text=True)[:200000]
        try: _json.loads(data)
        except Exception: return make_response("bad json",400)
        d.execute("INSERT INTO gamesaves(game,user,data,updated) VALUES(?,?,?,?) ON CONFLICT(game,user) DO UPDATE SET data=excluded.data,updated=excluded.updated",(game,user,data,int(time.time()))); d.commit()
        r=jsonify({"ok":True})
    else:
        row=d.execute("SELECT data,updated FROM gamesaves WHERE game=? AND user=?",(game,user)).fetchone()
        r=jsonify({"data":_json.loads(row[0]) if row else None,"updated":row[1] if row else 0})
    r.headers["Access-Control-Allow-Origin"]="*"; r.headers["Access-Control-Allow-Methods"]="GET,POST,OPTIONS"; r.headers["Access-Control-Allow-Headers"]="Content-Type"
    return r

@app.route("/admin")
def admin_panel():
    u = current_user()
    if not u or not u["admin"]:
        return redirect("/")
    users = db().execute("SELECT * FROM users ORDER BY id").fetchall()
    posts = db().execute("SELECT COUNT(*) c FROM posts").fetchone()["c"]
    groups = db().execute("SELECT COUNT(*) c FROM groups").fetchone()["c"]
    rows = ""
    for x in users:
        cnt = db().execute("SELECT COUNT(*) c FROM posts WHERE author=?", (x["id"],)).fetchone()["c"]
        role = "Администратор" if x["admin"] else "Пользователь"
        rows += f"""<tr><td><input type="checkbox" style="width:auto"></td>
        <td>{ava(x)} <a href="/id{x['id']}"><b>{esc(x['name'])}</b></a> {'✓' if x['verified'] else ''}<div class="wp-actions">
        <form method="post" action="/admin/verified/{x['id']}"><button>{'Убрать галочку' if x['verified'] else 'Дать галочку ✓'}</button></form>
        <form method="post" action="/admin/toggle/{x['id']}"><button>{'Убрать админа' if x['admin'] else 'Сделать админом'}</button></form>
        <form method="post" action="/admin/ban/{x['id']}"><button>🚫 Бан / Разбан</button></form><form method="post" action="/admin/delete/{x['id']}" onsubmit="return confirm('Удалить пользователя?')"><button class="wp-del">Удалить</button></form></div></td>
        <td>{esc(x['name'])}</td><td><a href="mailto:{esc(x['username'])}">{esc(x['username'])}</a></td><td>{role}</td><td>{cnt}</td>
        <td><form method="post" action="/admin/coins/{x['id']}" style="display:flex;gap:6px;margin-bottom:6px"><input name="coins" type="number" min="0" value="{x['coins'] or 0}" style="width:80px;margin:0;padding:4px"><button class="wp-btn">Лебединки</button></form><form method="post" action="/admin/info/{x['id']}"><input name="interests" placeholder="Интересы" style="width:180px;margin:0 0 6px;padding:4px"><input name="about" placeholder="О себе" style="width:180px;margin:0 0 6px;padding:4px"><button class="wp-btn">Интересы и о себе</button></form><form method="post" action="/admin/rating/{x['id']}" style="display:flex;gap:6px"><input name="rating" type="number" min="0" max="10000" value="{x['rating'] or 0}" style="width:80px;margin:0;padding:4px"><button class="wp-btn">Рейтинг %</button></form></td></tr>"""
    html = f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Пользователи — Админка Влебедине</title>
    <style>body{{margin:0;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;background:#000;color:#fff;font-size:14px}}
    .wp-top{{height:36px;background:#1d2327;color:#eee;display:flex;align-items:center;gap:18px;padding:0 14px}} .wp-top a{{color:#eee;text-decoration:none}}
    .wp-wrap{{display:flex;min-height:calc(100vh - 36px)}} .wp-side{{width:180px;background:#1d2327;color:#eee;padding:10px 0;flex:none}}
    .wp-side a{{display:block;color:#eee;text-decoration:none;padding:9px 14px}} .wp-side a.on{{background:#2271b1}} .wp-side a:hover{{background:#2c3338}}
    .wp-main{{flex:1;padding:22px;min-width:0}} h1{{font-size:24px;font-weight:400;margin:0 0 14px}}
    .wp-tools{{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}} select,input{{padding:5px;border:1px solid #8c8f94;border-radius:3px;background:#fff}}
    .wp-btn{{background:#2271b1;color:#fff;border:1px solid #2271b1;border-radius:3px;padding:6px 12px;cursor:pointer}}
    table{{width:100%;border-collapse:collapse;background:#111;border:1px solid #444;color:#fff}} th,td{{text-align:left;padding:10px;border-bottom:1px solid #333;vertical-align:top}}
    th{{font-weight:600}} .ava{{width:32px;height:32px;object-fit:cover;vertical-align:middle}} .wp-actions{{display:flex;gap:8px;margin-top:6px;flex-wrap:wrap}}
    .wp-actions button{{background:none;border:0;color:#2271b1;cursor:pointer;padding:0}} .wp-actions .wp-del{{color:#b32d2e}}
    .wp-stats{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:14px}} .wp-stat{{background:#111;border:1px solid #444;color:#fff;border-left:4px solid #2271b1;padding:12px 18px}} .wp-stat b{{font-size:24px}}
    .wp-main h1{{font-size:30px;font-weight:900}}.wp-stat{{border:2px solid rgba(255,255,255,.4)!important;border-radius:16px;color:#fff!important;min-width:110px;text-align:center;box-shadow:0 5px 16px rgba(0,0,0,.35)}}.wp-stat:nth-child(1){{background:linear-gradient(160deg,#00c853,#007e33)}}.wp-stat:nth-child(2){{background:linear-gradient(160deg,#29b6f6,#0277bd)}}.wp-stat:nth-child(3){{background:linear-gradient(160deg,#ab47bc,#6a1b9a)}}.wp-main h2{{background:linear-gradient(90deg,#ff7043,#d84315);color:#fff;border-radius:14px;padding:12px 16px;font-weight:900}}.wp-btn{{background:linear-gradient(160deg,#29b6f6,#0277bd)!important;border:0!important;border-radius:10px!important;font-weight:800;padding:9px 14px!important}}input,select{{border-radius:10px!important;padding:9px!important;font-weight:700}}table{{border-radius:16px;overflow:hidden}}th{{background:linear-gradient(90deg,#00c853,#007e33);color:#fff;font-weight:900}}.wp-actions button{{background:#263238!important;color:#fff!important;border-radius:9px;padding:7px 10px;font-weight:800}}.wp-actions .wp-del{{background:#b71c1c!important;color:#fff!important}}@media(max-width:760px){{table{{display:block;background:transparent;border:0}}table tr{{display:block;background:#15181c;border:2px solid rgba(0,200,83,.5);border-radius:16px;padding:12px;margin-bottom:12px}}table tr:first-child{{display:none}}table td{{display:block;border:0;padding:6px 0}}table td input{{width:100%!important;box-sizing:border-box}}}}@media(max-width:760px){{.wp-side{{width:54px}} .wp-side a{{font-size:0;padding:12px}} .wp-main{{padding:12px}} table{{display:block;overflow-x:auto}}}}
    </style></head><body>
    <div class="wp-top"><b>🦢 Влебедине</b><a href="/">+ На сайт</a><span style="margin-left:auto">Привет, {esc(u['name'])}</span></div>
    <div class="wp-wrap"><nav class="wp-side">
    <a href="/admin">🏠 Консоль</a><a href="/news">📌 Записи</a><a href="/photos">🖼 Медиафайлы</a><a href="/groups">📄 Группы</a>
    <a href="/messages">💬 Сообщения</a><a class="on" href="/admin">👥 Пользователи</a><a href="/settings">⚙ Настройки</a><a href="/id{u['id']}">👤 Моя страница</a>
    </nav><main class="wp-main"><h1>Пользователи</h1>
    <div class="wp-stats"><div class="wp-stat"><b>{len(users)}</b><br>Людей</div><div class="wp-stat"><b>{posts}</b><br>Записей</div><div class="wp-stat"><b>{groups}</b><br>Групп</div></div>
    <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:12px;margin:14px 0">
<a href="#users" style="background:linear-gradient(160deg,#00c853,#007e33);color:#fff;border-radius:16px;padding:18px;text-align:center;text-decoration:none;font-weight:900">👥<br>Пользователи</a>
<a href="#gifts" style="background:linear-gradient(160deg,#ef5350,#b71c1c);color:#fff;border-radius:16px;padding:18px;text-align:center;text-decoration:none;font-weight:900">🎁<br>Подарки</a>
<a href="#chats" style="background:linear-gradient(160deg,#00bfa5,#00695c);color:#fff;border-radius:16px;padding:18px;text-align:center;text-decoration:none;font-weight:900">💬<br>Чаты</a>
<a href="/" style="background:linear-gradient(160deg,#29b6f6,#0277bd);color:#fff;border-radius:16px;padding:18px;text-align:center;text-decoration:none;font-weight:900">🦢<br>На сайт</a></div><p>Все ({len(users)}) | Администратор ({sum(1 for x in users if x['admin'])})</p>
    <h2 id="chats">💬 Переписки пользователей</h2>
    {''.join(f'<div style="background:#111;border:1px solid #444;color:#fff;padding:8px 12px;margin-bottom:6px"><b>{esc(m["sender"])}</b> → <b>{esc(m["receiver"])}</b> <span style="color:#646970">{when(m["created"])}</span><br>{esc(m["text"])}</div>' for m in db().execute("SELECT messages.*, a.name sender, b.name receiver FROM messages JOIN users a ON a.id=messages.frm JOIN users b ON b.id=messages.dst ORDER BY messages.id DESC LIMIT 100").fetchall()) or '<p>Переписок пока нет</p>'}
    <h2 id="gifts">🎁 Подарки</h2>
    <form method="post" action="/admin/gifts/add" enctype="multipart/form-data" style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px">
    <input name="gift" placeholder="Эмодзи подарка, например 🦄" style="padding:6px">
    <input name="name" placeholder="Название подарка" style="padding:6px">
    <input type="file" name="gift_file" accept="image/*" style="padding:6px">
    <button class="wp-btn">Добавить подарок</button></form>
    <p style="color:#646970">Картинка подарка загружается прямо на сайте в облако ZXC, без Telegram-бота.</p>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:18px">{''.join(f'<span style="background:#111;border:1px solid #444;color:#fff;border-radius:6px;padding:8px 12px;font-size:24px">{gift_html(r["gift"],32)} <span style="font-size:13px">{esc(r["name"])}</span><form method="post" action="/admin/gifts/price/{r['id']}" style="display:flex;gap:4px;margin-top:4px"><input name="price" type="number" min="0" value="{r['price'] if r['price'] is not None else 5}" style="width:60px"><button class="wp-btn">Цена</button></form><form method="post" action="/admin/gifts/delete/{r['id']}" onsubmit="return confirm(&quot;Удалить этот подарок из каталога?&quot;)"><button class="wp-btn" style="background:#b71c1c!important;margin-top:4px">Удалить подарок</button></form></span>' for r in db().execute("SELECT * FROM gift_catalog ORDER BY id").fetchall())}</div>
<h3 style="color:#fff">Подарки у людей</h3>{''.join(f'<div style="background:#111;border:1px solid #444;color:#fff;padding:8px 12px;margin-bottom:6px;display:flex;gap:10px;align-items:center">{gift_html(g["gift"],44)}<span><b>{esc(g["sender"])}</b> → <b>{esc(g["receiver"])}</b><br><span style="color:#646970">{when(g["created"])}</span></span><form method="post" action="/admin/gifts/sent/delete/{g["id"]}" onsubmit="return confirm(&quot;Удалить этот подарок у человека?&quot;)" style="margin-left:auto"><button class="wp-btn" style="background:#b71c1c!important">Удалить</button></form></div>' for g in db().execute("SELECT gifts.*, a.name sender, b.name receiver FROM gifts JOIN users a ON a.id=gifts.frm JOIN users b ON b.id=gifts.dst ORDER BY gifts.id DESC LIMIT 100").fetchall()) or '<p>Подарков пока нет</p>'}
        <h2 id="users">👥 Пользователи</h2><table><tr><th></th><th>Имя пользователя</th><th>Имя</th><th>Email</th><th>Роль</th><th>Записи</th><th>Рейтинг</th></tr>{rows}</table>
    </main></div></body></html>"""
    return html

@app.route("/admin/toggle/<int:uid>", methods=["POST"])
def admin_toggle(uid):
    u = current_user()
    if not u or not u["admin"] or uid == u["id"]:
        return redirect("/admin")
    db().execute("UPDATE users SET admin=1-admin WHERE id=?", (uid,))
    db().commit()
    return redirect("/admin")

@app.route("/admin/ban/<int:uid>", methods=["POST"])
def admin_ban(uid):
    u=current_user()
    if not u or not u["admin"] or uid==u["id"]: return redirect("/admin")
    d=db(); d.execute("UPDATE users SET banned=1-banned WHERE id=?", (uid,)); d.commit(); return redirect("/admin")
@app.route("/admin/verified/<int:uid>", methods=["POST"])
def admin_verified(uid):
    u = current_user()
    if not u or not u["admin"]:
        return redirect("/admin")
    db().execute("UPDATE users SET verified=1-verified WHERE id=?", (uid,))
    db().commit()
    return redirect("/admin")

BOT_SECRET = "6996251a52af11b76ea11fdcc0ae1473"

@app.route("/api/move-id3", methods=["POST"])
def api_move_id3():
    if request.headers.get("X-Bot-Secret") != BOT_SECRET: return "no",403
    d=db()
    u3=d.execute("SELECT name FROM users WHERE id=3").fetchone()
    u4=d.execute("SELECT name FROM users WHERE id=4").fetchone()
    if not u3 or not u4: return "missing"
    if "Cheliks" not in u3["name"]: return "already"
    for q in ['UPDATE posts SET author=9999 WHERE author=4', 'UPDATE posts SET wall_user=9999 WHERE wall_user=4', 'UPDATE comments SET author=9999 WHERE author=4', 'UPDATE likes SET user=9999 WHERE user=4', 'UPDATE friends SET a=9999 WHERE a=4', 'UPDATE friends SET b=9999 WHERE b=4', 'UPDATE messages SET frm=9999 WHERE frm=4', 'UPDATE messages SET dst=9999 WHERE dst=4', 'UPDATE photos SET user=9999 WHERE user=4', 'UPDATE media SET user=9999 WHERE user=4', 'UPDATE groups SET owner=9999 WHERE owner=4', 'UPDATE group_members SET user=9999 WHERE user=4', 'UPDATE bookmarks SET user=9999 WHERE user=4', 'UPDATE blacklist SET owner=9999 WHERE owner=4', 'UPDATE blacklist SET blocked=9999 WHERE blocked=4', 'UPDATE gifts SET frm=9999 WHERE frm=4', 'UPDATE gifts SET dst=9999 WHERE dst=4', 'UPDATE privacy SET user=9999 WHERE user=4', 'UPDATE users SET relation_partner=9999 WHERE relation_partner=4', 'UPDATE posts SET author=4 WHERE author=3', 'UPDATE posts SET wall_user=4 WHERE wall_user=3', 'UPDATE comments SET author=4 WHERE author=3', 'UPDATE likes SET user=4 WHERE user=3', 'UPDATE friends SET a=4 WHERE a=3', 'UPDATE friends SET b=4 WHERE b=3', 'UPDATE messages SET frm=4 WHERE frm=3', 'UPDATE messages SET dst=4 WHERE dst=3', 'UPDATE photos SET user=4 WHERE user=3', 'UPDATE media SET user=4 WHERE user=3', 'UPDATE groups SET owner=4 WHERE owner=3', 'UPDATE group_members SET user=4 WHERE user=3', 'UPDATE bookmarks SET user=4 WHERE user=3', 'UPDATE blacklist SET owner=4 WHERE owner=3', 'UPDATE blacklist SET blocked=4 WHERE blocked=3', 'UPDATE gifts SET frm=4 WHERE frm=3', 'UPDATE gifts SET dst=4 WHERE dst=3', 'UPDATE privacy SET user=4 WHERE user=3', 'UPDATE users SET relation_partner=4 WHERE relation_partner=3', 'UPDATE posts SET author=3 WHERE author=9999', 'UPDATE posts SET wall_user=3 WHERE wall_user=9999', 'UPDATE comments SET author=3 WHERE author=9999', 'UPDATE likes SET user=3 WHERE user=9999', 'UPDATE friends SET a=3 WHERE a=9999', 'UPDATE friends SET b=3 WHERE b=9999', 'UPDATE messages SET frm=3 WHERE frm=9999', 'UPDATE messages SET dst=3 WHERE dst=9999', 'UPDATE photos SET user=3 WHERE user=9999', 'UPDATE media SET user=3 WHERE user=9999', 'UPDATE groups SET owner=3 WHERE owner=9999', 'UPDATE group_members SET user=3 WHERE user=9999', 'UPDATE bookmarks SET user=3 WHERE user=9999', 'UPDATE blacklist SET owner=3 WHERE owner=9999', 'UPDATE blacklist SET blocked=3 WHERE blocked=9999', 'UPDATE gifts SET frm=3 WHERE frm=9999', 'UPDATE gifts SET dst=3 WHERE dst=9999', 'UPDATE privacy SET user=3 WHERE user=9999', 'UPDATE users SET relation_partner=3 WHERE relation_partner=9999']:
        try: d.execute(q)
        except Exception: pass
    d.execute("UPDATE users SET id=9999 WHERE id=4")
    d.execute("UPDATE users SET id=4 WHERE id=3")
    d.execute("UPDATE users SET id=3 WHERE id=9999")
    d.commit()
    return "swapped3and4"

@app.route("/api/bot/upload", methods=["POST"])
def bot_upload():
    if request.headers.get("X-Bot-Secret") != BOT_SECRET:
        return "no", 403
    f = request.files.get("file")
    kind = request.form.get("kind","audio")
    title = request.form.get("title","Без названия")
    if not f:
        return "no file", 400
    ext = os.path.splitext(f.filename or "")[1].lower() or ".bin"
    name = f"bot{int(time.time())}{ext}"
    f.save(os.path.join(UPLOAD_DIR, name))
    if kind == "gift":
        db().execute("INSERT INTO gift_catalog(gift,name) VALUES(?,?)", (title, title))
    else:
        db().execute("INSERT INTO media(user,kind,file,title,created) VALUES(?,?,?,?,?)", (1, kind, name, title, int(time.time())))
    db().commit()
    return {"ok": True, "file": name}

TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "")
@app.route("/api/bot/fileid", methods=["POST"])
def bot_fileid():
    if request.headers.get("X-Bot-Secret") != BOT_SECRET:
        return "no", 403
    kind = request.form.get("kind","audio"); title = request.form.get("title","Без названия"); fid = request.form.get("file_id","")
    if kind == "gift":
        db().execute("INSERT INTO gift_catalog(gift,name) VALUES(?,?)", ("tg:"+fid, title))
    elif kind == "photo":
        db().execute("INSERT INTO photos(user,file,created) VALUES(?,?,?)", (1, "tg:"+fid, int(time.time())))
    else:
        db().execute("INSERT INTO media(user,kind,file,title,created) VALUES(?,?,?,?,?)", (1, kind, "tg:"+fid, title, int(time.time())))
    db().commit(); return {"ok": True}
@app.route("/api/bot/info", methods=["POST"])
def bot_info():
    if request.headers.get("X-Bot-Secret") != BOT_SECRET: return "no",403
    d=db(); d.execute("UPDATE users SET interests=?,about=? WHERE id=1",(request.form.get("interests",""),request.form.get("about",""))); d.commit(); return {"ok":True}
@app.route("/tgfile/<path:fid>")
def tgfile(fid):
    import urllib.request, json as _json
    from flask import Response
    info = _json.loads(urllib.request.urlopen(f"https://api.telegram.org/bot{TG_BOT_TOKEN}/getFile?file_id={fid}", timeout=20).read())
    path = info["result"]["file_path"]
    data = urllib.request.urlopen(f"https://api.telegram.org/file/bot{TG_BOT_TOKEN}/{path}", timeout=60).read()
    return Response(data, mimetype="application/octet-stream")

@app.route("/admin/gifts/delete/<int:gid>", methods=["POST"])
@login_required
def admin_gift_delete(gid):
    u=me()
    if not u["admin"]: abort(403)
    db().execute("DELETE FROM gift_catalog WHERE id=?",(gid,));db().commit()
    return redirect("/admin#gifts")

@app.route("/admin/gifts/sent/delete/<int:gid>", methods=["POST"])
@login_required
def admin_sent_gift_delete(gid):
    u=me()
    if not u["admin"]: abort(403)
    db().execute("DELETE FROM gifts WHERE id=?",(gid,));db().commit()
    return redirect("/admin#gifts")

@app.route("/admin/gifts/price/<int:gid>", methods=["POST"])
def admin_gift_price(gid):
    u=current_user()
    if not u or not u["admin"]: return redirect("/")
    db().execute("UPDATE gift_catalog SET price=? WHERE id=?", (max(0,int(request.form.get("price",5) or 5)),gid)); db().commit(); return redirect("/admin")

@app.route("/admin/gifts/add", methods=["POST"])
@login_required
def admin_gifts_add():
    if me()["admin"]:
        gift = request.form.get("gift","").strip()
        f = request.files.get("gift_file")
        if f and f.filename:
            saved = save_file(f, {"jpg","jpeg","png","gif","webp"})
            if saved: gift = saved
        if gift:
            db().execute("INSERT INTO gift_catalog(gift,name) VALUES(?,?)", (gift, request.form.get("name","").strip() or gift)); db().commit()
    return redirect("/admin")

@app.route("/admin/info/<int:uid>", methods=["POST"])
def admin_info(uid):
    u=me()
    if not u or not u["admin"]: return redirect("/")
    d=db(); d.execute("UPDATE users SET interests=?,about=? WHERE id=?",(request.form.get("interests",""),request.form.get("about",""),uid)); d.commit(); return redirect("/admin")
@app.route("/admin/coins/<int:uid>", methods=["POST"])
@login_required
def admin_coins(uid):
    if me()["admin"]:
        try: val = max(0, int(request.form.get("coins") or 0))
        except Exception: val = 0
        db().execute("UPDATE users SET coins=? WHERE id=?", (val,uid)); db().commit()
    return redirect("/admin")

@app.route("/admin/rating/<int:uid>", methods=["POST"])
def admin_rating(uid):
    u = current_user()
    if not u or not u["admin"]:
        return redirect("/admin")
    try: val = max(0, min(10000, int(request.form.get("rating") or 0)))
    except Exception: val = 0
    db().execute("UPDATE users SET rating=? WHERE id=?", (val, uid)); db().commit()
    return redirect("/admin")

@app.route("/admin/delete/<int:uid>", methods=["POST"])
def admin_delete(uid):
    u = current_user()
    if not u or not u["admin"] or uid == u["id"]:
        return redirect("/admin")
    for table, col in [("posts","author"),("comments","author"),("messages","frm"),("messages","dst"),("friends","a"),("friends","b"),("photos","user"),("media","user"),("likes","user"),("bookmarks","user")]:
        try:
            db().execute(f"DELETE FROM {table} WHERE {col}=?", (uid,))
        except Exception:
            pass
    db().execute("DELETE FROM users WHERE id=?", (uid,))
    db().commit()
    return redirect("/admin")

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8765)
