"""
RSS 阅读器后端 — SQLite + Flask
依赖: Flask, feedparser, requests
运行: pip install -r requirements.txt && python app.py
"""

import sqlite3
import gzip
import feedparser
import requests
from datetime import datetime, timezone
from werkzeug.utils import secure_filename
from flask import Flask, request, jsonify, g, render_template, Response, redirect, send_file
from threading import Thread, Lock
import math
import json
import os
import re
import sys
import inspect
import html
import hashlib
import logging
import threading
import time
import zhconv

# 定时刷新控制
_refresh_lock = Lock()
_last_refresh = 0
_REFRESH_INTERVAL = 30 * 60  # 30分钟刷新一次所有订阅源

app = Flask(__name__)
# 模板改动后无需重启即可生效（Jinja 默认会缓存已编译模板）
app.config["TEMPLATES_AUTO_RELOAD"] = True

# 反代（Nginx/Caddy）场景下还原真实协议与 Host，保证 canonical / sitemap 用 https
try:
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
except Exception:
    pass

# ── 响应后处理：缓存策略 + gzip 压缩 ───────────────────────────────
# 带内容哈希的构建产物（assets/main-<hash>.js 等）文件名即版本，可以永久强缓存；
# HTML 与未哈希的 CSS 仍走不缓存，避免发版后看到旧页面。
_HASHED_ASSET_PREFIX = "/static/vue/assets/"
_COMPRESSIBLE_TYPES = (
    "text/",
    "application/json",
    "application/javascript",
    "application/xml",
    "image/svg+xml",
    "application/manifest+json",
)


def _maybe_gzip(response):
    """对文本类响应做 gzip，省掉 70%~85% 的传输量（JSON 尤甚）。"""
    if response.status_code < 200 or response.status_code in (204, 304):
        return
    if response.headers.get("Content-Encoding"):
        return
    if "gzip" not in request.headers.get("Accept-Encoding", "").lower():
        return
    if not (response.content_type or "").lower().startswith(_COMPRESSIBLE_TYPES):
        return
    try:
        if response.direct_passthrough:
            response.direct_passthrough = False
            data = b"".join(response.iter_encoded())
        else:
            data = response.get_data()
    except Exception:
        return
    if len(data) < 800:
        return
    body = gzip.compress(data, 6)
    if len(body) >= len(data) * 0.9:
        return
    response.set_data(body)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(body))
    if "Vary" in response.headers:
        response.headers["Vary"] = response.headers["Vary"] + ", Accept-Encoding"
    else:
        response.headers["Vary"] = "Accept-Encoding"


@app.after_request
def optimize_response(response):
    if request.path.startswith(_HASHED_ASSET_PREFIX):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif response.content_type and ("html" in response.content_type or "css" in response.content_type):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    _maybe_gzip(response)
    return response

# ── Jinja2 繁简转换过滤器 ───────────────────────────────────────────

@app.template_filter('t2s')
def traditional_to_simplified(text):
    """繁体转简体（渲染时转换，不存库）"""
    if not text:
        return ''
    return zhconv.convert(text, 'zh-cn')


@app.template_filter('note_last')
def note_last(note_str):
    """从笔记 JSON 中取出最新一条 → {'note': str, 'text': str} 或 None"""
    if not note_str:
        return None
    try:
        arr = json.loads(note_str)
    except Exception:
        return {"note": note_str, "text": ""}
    if isinstance(arr, dict):
        arr = [arr]
    if not isinstance(arr, list) or not arr:
        return None
    n = arr[-1]
    if not isinstance(n, dict):
        return {"note": str(n), "text": ""}
    note = (n.get("note") or "").strip()
    text = (n.get("text") or "").strip()
    if not note and not text:
        return None
    return {"note": note, "text": text}


@app.template_filter('ts_date')
def ts_date(ts):
    """Unix 时间戳 → YYYY-MM-DD（服务端渲染用）"""
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return ""


def _site_base() -> str:
    """站点根 URL：优先 SITE_URL 环境变量，否则用请求头推断（兼容反代）"""
    env = os.environ.get("SITE_URL", "").rstrip("/")
    if env:
        return env
    proto = request.headers.get("X-Forwarded-Proto", request.scheme)
    host = request.headers.get("X-Forwarded-Host", request.host)
    return f"{proto}://{host}"

# Resolve DB path relative to this script file (works even when cwd differs from script dir)
def _get_script_dir():
    return os.path.dirname(os.path.abspath(inspect.getfile(sys.modules[__name__])))
# 默认数据库放在 data/ 目录（Docker 场景由 DB_PATH=/data/rss.db 环境变量覆盖）
_DATA_DIR = os.path.join(_get_script_dir(), "data")
os.makedirs(_DATA_DIR, exist_ok=True)
DB_NAME = os.environ.get("DB_PATH", os.path.join(_DATA_DIR, "rss.db"))
app.config["DATABASE"] = DB_NAME

# ── 工具函数 ────────────────────────────────────────────────────

def _parse_rfc_time(s: str) -> datetime:
    """解析 RFC 2822 格式时间（含 / 不含时区偏移）→ 始终返回 UTC"""
    if not s:
        return datetime.now(timezone.utc)
    # 优先 email.utils（正确处理时区）
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(s).astimezone(timezone.utc)
    except Exception:
        pass
    # fallback: 手动解析（需强制标为 UTC）
    for fmt in (
        "%a, %d %b %Y %H:%M:%S %z",
        "%a, %d %b %Y %H:%M:%S +0000",
        "%a, %d %b %Y %H:%M:%S GMT",
    ):
        try:
            dt = datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)  # 无时区信息时强制 UTC
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    return datetime.now(timezone.utc)


def _auto_refresh_all():
    """后台定时刷新所有订阅源（每 30 分钟一次）"""
    global _last_refresh
    print("[auto-refresh] 线程开始运行")
    
    # 首次刷新：通过 HTTP API 触发（避免子线程 SQLite 阻塞问题）
    print("[auto-refresh] 等待 60 秒后执行首次刷新...")
    time.sleep(60)  # 等服务完全启动后再刷新
    
    try:
        import urllib.request
        print("[auto-refresh] 通过 API 触发刷新...")
        req = urllib.request.Request("http://127.0.0.1:5321/api/feeds/refresh-all")
        with urllib.request.urlopen(req, timeout=30) as resp:
            print(f"[auto-refresh] 刷新 API 响应: {resp.status}")
        _last_refresh = time.time()
    except Exception as e:
        print(f"[auto-refresh] 首次刷新失败: {e}")
    
    # 后续定时刷新
    while True:
        print(f"[auto-refresh] 等待 {_REFRESH_INTERVAL} 秒...")
        time.sleep(_REFRESH_INTERVAL)
        try:
            import urllib.request
            req = urllib.request.Request("http://127.0.0.1:5321/api/feeds/refresh-all")
            with urllib.request.urlopen(req, timeout=30) as resp:
                print(f"[auto-refresh] 定时刷新完成: {resp.status}")
            _last_refresh = time.time()
        except Exception as e:
            print(f"[auto-refresh] 定时刷新失败: {e}")


# ── 数据库初始化 ────────────────────────────────────────────────

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_NAME)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """建库 + 建表"""
    db = sqlite3.connect(DB_NAME)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            username     TEXT    NOT NULL UNIQUE,
            password_md5 TEXT    NOT NULL,
            api_key      TEXT    NOT NULL,
            display_name TEXT    DEFAULT NULL,
            avatar       TEXT    DEFAULT NULL,
            created_at   TEXT    NOT NULL
        );

        CREATE TABLE IF NOT EXISTS groups (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL,
            sort_order INTEGER DEFAULT 0,
            created_at TEXT    NOT NULL
        );

        CREATE TABLE IF NOT EXISTS feeds (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            url         TEXT    NOT NULL UNIQUE,
            title       TEXT,
            custom_title TEXT,
            description TEXT,
            icon_url    TEXT,
            site_url    TEXT,
            group_id    INTEGER DEFAULT NULL,
            added_at    TEXT    NOT NULL,
            updated_at  TEXT,
            FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS items (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            feed_id     INTEGER NOT NULL,
            guid        TEXT    NOT NULL,
            title       TEXT,
            link        TEXT,
            author      TEXT,
            content     TEXT,
            summary     TEXT,
            published   TEXT,
            is_read     INTEGER DEFAULT 0,
            is_starred  INTEGER DEFAULT 0,
            fetched_at  TEXT,
            FOREIGN KEY (feed_id) REFERENCES feeds(id) ON DELETE CASCADE,
            UNIQUE(feed_id, guid)
        );

        CREATE INDEX IF NOT EXISTS idx_items_feed   ON items(feed_id);
        CREATE INDEX IF NOT EXISTS idx_items_read   ON items(is_read);
        CREATE INDEX IF NOT EXISTS idx_items_pub    ON items(published DESC);
        CREATE INDEX IF NOT EXISTS idx_feeds_group  ON feeds(group_id);

        CREATE TABLE IF NOT EXISTS user_items (
            user_id    INTEGER NOT NULL,
            item_id    INTEGER NOT NULL,
            is_read    INTEGER DEFAULT 0,
            is_starred INTEGER DEFAULT 0,
            note       TEXT    DEFAULT NULL,
            PRIMARY KEY (user_id, item_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_user_items_user    ON user_items(user_id);
        CREATE INDEX IF NOT EXISTS idx_user_items_starred ON user_items(user_id, is_starred);
        CREATE INDEX IF NOT EXISTS idx_user_items_read    ON user_items(user_id, is_read);

        CREATE TABLE IF NOT EXISTS site_settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
    """)
    
    # 插入默认配置：0 为关闭注册，1 为开放注册
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('allow_registration', '1')")
    
    # AI总结功能默认配置
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('ai_enabled', '0')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('ai_api_url', '')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('ai_api_key', '')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('ai_model', '')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('ai_min_length', '500')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('ai_provider', 'aliyun')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('ai_providers_json', '{}')")

    # TTS 语音合成配置（小米 MiMo，可在 AI 设置 → 语音合成 中修改）
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('tts_enabled', '1')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('tts_api_url', '')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('tts_api_key', '')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('tts_model', 'mimo-v2.5-tts')")
    db.execute("INSERT OR IGNORE INTO site_settings (key, value) VALUES ('tts_voice', 'mimo_default')")
    # 迁移：给旧表添加 site_url / created_on_time 列
    try:
        db.execute("ALTER TABLE feeds ADD COLUMN site_url TEXT")
    except Exception:
        pass  # 列已存在
    try:
        db.execute("ALTER TABLE items ADD COLUMN created_on_time INT")
    except Exception:
        pass  # 列已存在

    # 列表默认排序 created_on_time DESC, published DESC：没有这条索引时 SQLite
    # 要 SCAN 全表再建临时 B 树排序，1.2 万条就要 200ms 以上。
    # 必须放在 created_on_time 迁移之后，否则旧库/新库缺列时会建索引失败。
    try:
        db.execute("CREATE INDEX IF NOT EXISTS idx_items_created_pub ON items(created_on_time DESC, published DESC)")
    except Exception:
        pass
    try:
        db.execute("ALTER TABLE items ADD COLUMN note TEXT")
    except Exception:
        pass  # 列已存在
    try:
        db.execute("ALTER TABLE users ADD COLUMN default_view TEXT DEFAULT 'list'")
    except Exception:
        pass  # 列已存在
    try:
        db.execute("ALTER TABLE users ADD COLUMN open_registration INTEGER DEFAULT 0")
    except Exception:
        pass  # 列已存在
    
    # 迁移：给旧表添加 custom_title 列
    try:
        db.execute("ALTER TABLE feeds ADD COLUMN custom_title TEXT")
    except Exception:
        pass  # 列已存在
    
    # 创建文章摘要缓存表
    try:
        db.execute("""
            CREATE TABLE IF NOT EXISTS article_summaries (
                item_id INTEGER PRIMARY KEY,
                summary TEXT NOT NULL,
                created_at TEXT NOT NULL,
                audio_status TEXT DEFAULT NULL,  -- pending | ready | error
                audio_path TEXT DEFAULT NULL,   -- 本地文件路径
                FOREIGN KEY (item_id) REFERENCES items(id) ON DELETE CASCADE
            )
        """)
    except Exception:
        pass  # 表已存在

    # 迁移：将 items 表中的全局 is_read/is_starred/note 迁移到 user_items
    # 分配给最早注册的用户（通常是管理员/所有者）
    try:
        count = db.execute("SELECT COUNT(*) FROM user_items").fetchone()[0]
        if count == 0:
            # 检查是否有全局星标/已读/笔记数据需要迁移
            has_data = db.execute("SELECT COUNT(*) FROM items WHERE is_read=1 OR is_starred=1 OR (note IS NOT NULL AND note != '')").fetchone()[0]
            if has_data > 0:
                # 找到最早注册的用户作为数据归属者
                owner = db.execute("SELECT id FROM users ORDER BY id ASC LIMIT 1").fetchone()
                if owner:
                    owner_id = owner[0]
                    db.execute("""
                        INSERT OR IGNORE INTO user_items (user_id, item_id, is_read, is_starred, note)
                        SELECT ?, id, is_read, is_starred, note FROM items
                    """, (owner_id,))
                    print(f"[migration] 已将 {has_data} 条全局数据迁移到 user_items (user_id={owner_id})")
    except Exception as e:
        print(f"[migration] user_items 迁移失败（可忽略）: {e}")

    db.commit()
    db.close()


# ── 辅助函数 ───────────────────────────────────────────────────

def _current_user_id():
    """从请求头 X-API-Key 或 query param k 获取当前用户 ID，未认证返回 None"""
    api_key = request.headers.get("X-API-Key", "") or request.args.get("k", "")
    if not api_key:
        return None
    db = get_db()
    user = db.execute("SELECT id FROM users WHERE api_key=?", (api_key,)).fetchone()
    return user[0] if user else None


def _get_user_item_state(db, user_id, item_id):
    """获取用户对某篇文章的阅读/收藏/笔记状态，无记录则返回默认值"""
    row = db.execute(
        "SELECT is_read, is_starred, note FROM user_items WHERE user_id=? AND item_id=?",
        (user_id, item_id)
    ).fetchone()
    if row:
        return {"is_read": row[0], "is_starred": row[1], "note": row[2] or ""}
    return {"is_read": 0, "is_starred": 0, "note": ""}


def _ensure_user_item(db, user_id, item_id):
    """确保 user_items 中有该用户的记录，无则插入默认行"""
    db.execute(
        "INSERT OR IGNORE INTO user_items (user_id, item_id, is_read, is_starred, note) VALUES (?, ?, 0, 0, NULL)",
        (user_id, item_id)
    )


def _is_admin(db, user_id):
    """检查是否管理员（第一个注册的用户即为管理员）"""
    first_user = db.execute("SELECT id FROM users ORDER BY id ASC LIMIT 1").fetchone()
    return first_user and first_user[0] == user_id


def _extract_favicon_from_page(url):
    """从网站首页 HTML 的 <link rel="icon"> 提取真实 favicon URL"""
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        if r.status_code != 200:
            return ""
        import re
        match = re.search(r'<link[^>]+rel=["\'](?:shortcut\s+)?icon["\'][^>]+href=["\']([^"\'>]+)["\']', r.text, re.I)
        if not match:
            match = re.search(r'<link[^>]+href=["\']([^"\'>]+)["\'][^>]+rel=["\'](?:shortcut\s+)?icon["\']', r.text, re.I)
        if match:
            href = match.group(1)
            if href.startswith("//"):
                from urllib.parse import urlparse
                o = urlparse(url)
                href = f"{o.scheme}:{href}"
            elif href.startswith("/"):
                from urllib.parse import urlparse
                o = urlparse(url)
                href = f"{o.scheme}://{o.netloc}{href}"
            elif not href.startswith("http"):
                href = url.rstrip("/") + "/" + href
            return href
    except Exception:
        pass
    return ""


def _build_content(entry):
    """构建文章正文：原 content + 图片型 enclosure 内联"""
    content = (entry.get("content") or [{}])[0].get("value", "") or entry.get("summary", "")
    for enc in getattr(entry, "enclosures", []):
        enc_type = enc.get("type", "")
        enc_url = enc.get("href", "") or enc.get("url", "")
        if enc_type.startswith("image/") and enc_url:
            content += f'<img src="{enc_url}" alt="" loading="lazy">'
    return content


def _normalize_guid(guid: str) -> str:
    """规范化 GUID，去重别名域名等造成的假差异"""
    g = html.unescape(guid)
    # Telegram: t.me == telegram.me
    g = g.replace("//telegram.me/", "//t.me/")
    return g


def fetch_feed(url: str) -> dict:
    """抓取并解析 RSS/Atom，返回 feed 元信息和条目列表"""
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; RSSReader/1.0)",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    }
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    parsed = feedparser.parse(resp.content)

    feed_info = parsed.feed or {}

    icon_url = ""
    site_url = ""
    if feed_info.get("icon"):
        icon_url = feed_info["icon"]
    elif feed_info.get("logo"):
        icon_url = feed_info["logo"]
    # 从 feed 的 link 提取源站首页（对 RSSHub 等聚合源特别重要）
    if feed_info.get("link"):
        try:
            from urllib.parse import urlparse
            o = urlparse(feed_info["link"])
            site_url = f"{o.scheme}://{o.netloc}"
            # favicon：从网站首页 <link rel=icon> 提取真实路径
            if not icon_url and site_url:
                icon_url = _extract_favicon_from_page(site_url)
            if not icon_url:
                icon_url = f"{o.scheme}://{o.netloc}/favicon.ico"
        except Exception:
            pass

    return {
        "title":       feed_info.get("title", url),
        "description": feed_info.get("subtitle", ""),
        "icon_url":    icon_url,
        "site_url":    site_url,
        "entries": [
            {
                "guid":      _normalize_guid(e.get("id") or e.get("link") or hashlib.md5(e.get("title","").encode()).hexdigest()),
                "title":     e.get("title", "(无标题)"),
                "link":      e.get("link", ""),
                "author":    e.get("author", ""),
                "content":   _build_content(e),
                "summary":   e.get("summary", ""),
                "published": e.get("published") or e.get("updated", ""),
            }
            for e in parsed.entries
        ],
    }


def background_refresh(feed_id: int, url: str):
    """后台线程：抓取 feed 并入库"""
    db = sqlite3.connect(DB_NAME)
    db.row_factory = sqlite3.Row
    try:
        data = fetch_feed(url)
        now = datetime.now(timezone.utc).isoformat()
        # custom_title survives refresh — only overwrite the raw feed title
        db.execute(
            "UPDATE feeds SET title=?, description=?, icon_url=?, site_url=?, updated_at=? WHERE id=?",
            (data["title"], data["description"], data["icon_url"], data["site_url"], now, feed_id)
        )
        for item in data["entries"]:
            pub_ts = int(_parse_rfc_time(item.get("published", "")).timestamp())
            db.execute("""
                INSERT OR IGNORE INTO items
                (feed_id, guid, title, link, author, content, summary, published, fetched_at, created_on_time)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (feed_id, item["guid"], item["title"], item["link"],
                  item["author"], item["content"], item["summary"],
                  item["published"], now, pub_ts))
        db.commit()
    except Exception as e:
        print(f"[refresh feed {feed_id}] error: {e}")
    finally:
        db.close()


# ── 路由 ───────────────────────────────────────────────────────

def _vue_assets():
    """读取 Vite 入口清单；未构建或产物不完整时返回 None。"""
    manifest_path = os.path.join(app.static_folder, "vue", ".vite", "manifest.json")
    try:
        with open(manifest_path, encoding="utf-8") as file:
            manifest = json.load(file)
        entry = manifest.get("src/main.js")
        if not isinstance(entry, dict) or not entry.get("file"):
            return None
        vite_js = entry["file"]
        vite_css = entry.get("css", [])
        if not isinstance(vite_css, list):
            return None
        paths = [vite_js, *vite_css]
        if not all(isinstance(path, str) and os.path.isfile(os.path.join(app.static_folder, "vue", path)) for path in paths):
            return None
        return {"vite_js": vite_js, "vite_css": vite_css}
    except (OSError, ValueError, TypeError):
        return None


def _render_vue_page(fallback_template):
    """优先使用 Vue 构建产物，同时保留原模板作为零构建回退。"""
    assets = _vue_assets()
    if assets:
        return render_template("vue-app.html", site_url=_site_base(), **assets)
    return render_template(fallback_template, site_url=_site_base())


@app.route("/login")
def login_page():
    return _render_vue_page("login.html")


@app.route("/")
def index():
    return _render_vue_page("index.html")


@app.route("/newspaper")
def newspaper():
    return _render_vue_page("newspaper.html")


# ── 个人主页数据（页面 SSR 与 API 共用同一套查询）────────────────

PEOPLE_PAGE_SIZE = 20

_STARRED_WHERE = "ui.user_id=? AND ui.is_starred=1"
_NOTES_WHERE = "ui.user_id=? AND ui.note IS NOT NULL AND ui.note != '' AND ui.note != '[]'"

_PROFILE_ITEM_SQL = """
    SELECT i.id, i.title, i.link, i.author, i.content, i.summary, i.published, i.created_on_time,
           COALESCE(f.custom_title, f.title) AS feed_title, f.icon_url AS feed_icon, f.site_url AS feed_site_url,
           ui.is_read, ui.is_starred{extra_note}
    FROM user_items ui
    JOIN items i ON i.id=ui.item_id
    JOIN feeds f ON f.id=i.feed_id
    WHERE {where}
    ORDER BY i.created_on_time DESC
    LIMIT ? OFFSET ?
"""


def _profile_counts(db, uid):
    """返回 (收藏数, 笔记数)；笔记数与列表口径保持一致（排除空数组）"""
    starred = db.execute(
        f"SELECT COUNT(*) FROM user_items ui WHERE {_STARRED_WHERE}", (uid,)
    ).fetchone()[0]
    notes = db.execute(
        f"SELECT COUNT(*) FROM user_items ui WHERE {_NOTES_WHERE}", (uid,)
    ).fetchone()[0]
    return starred, notes


def _profile_items(db, uid, tab="starred", limit=PEOPLE_PAGE_SIZE, offset=0):
    """取某用户某个 tab 下的分页文章列表"""
    if tab == "notes":
        sql = _PROFILE_ITEM_SQL.format(where=_NOTES_WHERE, extra_note=", ui.note")
    else:
        sql = _PROFILE_ITEM_SQL.format(where=_STARRED_WHERE, extra_note="")
    rows = db.execute(sql, (uid, limit, offset)).fetchall()
    return [dict(r) for r in rows]


def _profile_seo(display_name, username, starred_count, notes_count, tab, items, canonical, avatar=""):
    """构造 description / og / JSON-LD"""
    tab_label = "笔记" if tab == "notes" else "收藏"
    base_desc = (
        f"{display_name}（@{username}）在階上悦读的{tab_label}："
        f"{starred_count} 篇收藏、{notes_count} 条笔记。"
    )
    desc = base_desc
    pool = [it["title"].strip() for it in items[:3] if it.get("title")]
    picked = []
    for t in pool:  # 逐个尝试塞标题，保证描述不超长也不截断书名号
        trial = picked + [t]
        if len(base_desc + "包括《" + "》《".join(trial) + "》。") <= 100:
            picked = trial
    if picked:
        desc = base_desc + "包括《" + "》《".join(picked) + "》。"

    person = {
        "@type": "Person",
        "name": display_name,
        "alternateName": username,
        "url": canonical,
    }
    if avatar:
        person["image"] = avatar

    item_list = {
        "@type": "ItemList",
        "numberOfItems": len(items),
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i + 1,
                "name": it.get("title") or "无标题",
                **({"url": it["link"]} if it.get("link") else {}),
            }
            for i, it in enumerate(items)
        ],
    } if items else None

    ld = {
        "@context": "https://schema.org",
        "@type": "ProfilePage",
        "url": canonical,
        "name": f"{display_name} - 階上悦读",
        "description": desc,
        "inLanguage": "zh-CN",
        "mainEntity": person,
    }
    if item_list:
        ld["hasPart"] = item_list
    return desc, ld


def _json_ld_tag(obj) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


@app.route("/people/<username>")
def people_page(username):
    """个人主页（服务端渲染，可被搜索引擎收录）"""
    db = get_db()
    user = db.execute(
        "SELECT id, username, display_name, avatar, created_at FROM users WHERE username=?",
        (username,)
    ).fetchone()
    if not user:
        return render_template("404.html", username=username), 404

    uid = user["id"]
    display_name = user["display_name"] or user["username"]

    tab = request.args.get("tab", "starred")
    if tab not in ("starred", "notes"):
        tab = "starred"

    starred_count, notes_count = _profile_counts(db, uid)
    total = starred_count if tab == "starred" else notes_count
    total_pages = max(1, math.ceil(total / PEOPLE_PAGE_SIZE))
    page = request.args.get("page", 1, type=int) or 1
    page = min(max(page, 1), total_pages)
    offset = (page - 1) * PEOPLE_PAGE_SIZE
    items = _profile_items(db, uid, tab, PEOPLE_PAGE_SIZE, offset)

    base = _site_base()
    path = f"/people/{user['username']}"
    qs = []
    if tab != "starred":
        qs.append(f"tab={tab}")
    if page > 1:
        qs.append(f"page={page}")
    canonical = base + path + ("?" + "&".join(qs) if qs else "")

    desc, ld = _profile_seo(display_name, user["username"], starred_count, notes_count,
                            tab, items, canonical, user["avatar"] or "")

    def _page_url(p):
        parts = []
        if tab != "starred":
            parts.append(f"tab={tab}")
        if p > 1:
            parts.append(f"page={p}")
        return path + ("?" + "&".join(parts) if parts else "")

    # 参数归一化：越界页码/未知 tab/冗余参数 → 301 到规范 URL，避免重复内容
    canonical_qs = _page_url(page).split("?", 1)[1] if "?" in _page_url(page) else ""
    if request.query_string.decode() != canonical_qs:
        return redirect(_page_url(page), code=301)

    return render_template(
        "people.html",
        profile_user=dict(user),
        items=items,
        tab=tab,
        page=page,
        total=total,
        total_pages=total_pages,
        starred_count=starred_count,
        notes_count=notes_count,
        page_size=PEOPLE_PAGE_SIZE,
        canonical=canonical,
        meta_description=desc,
        og_image=(user["avatar"] or (base + "/static/logo_big.png")),
        json_ld=_json_ld_tag(ld),
        page_url=_page_url,
        base_url=base,
        last_updated=(items[0]["created_on_time"] if items else None),
    )


@app.route("/robots.txt")
def robots_txt():
    body = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /api/\n"
        "Disallow: /login\n"
        "Disallow: /fever\n"
        "\n"
        f"Sitemap: {_site_base()}/sitemap.xml\n"
    )
    return Response(body, mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap_xml():
    """动态 sitemap：首页 / 报纸 / 每个用户的收藏页与笔记页"""
    db = get_db()
    base = _site_base()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    urls = [
        {"loc": base + "/", "lastmod": today, "changefreq": "daily", "priority": "1.0"},
        {"loc": base + "/newspaper", "lastmod": today, "changefreq": "weekly", "priority": "0.7"},
    ]
    users = db.execute("""
        SELECT u.username,
               (SELECT MAX(i.created_on_time) FROM user_items ui
                  JOIN items i ON i.id=ui.item_id
                 WHERE ui.user_id=u.id AND ui.is_starred=1) AS last_starred,
               (SELECT COUNT(*) FROM user_items ui WHERE ui.user_id=u.id AND ui.is_starred=1) AS starred_count,
               (SELECT COUNT(*) FROM user_items ui
                 WHERE ui.user_id=u.id AND ui.note IS NOT NULL AND ui.note != '' AND ui.note != '[]') AS notes_count
        FROM users u
    """).fetchall()

    for u in users:
        uname = u["username"]
        ts = u["last_starred"]
        lastmod = (
            datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d") if ts else today
        )
        urls.append({"loc": f"{base}/people/{uname}", "lastmod": lastmod,
                     "changefreq": "daily", "priority": "0.8"})
        n_pages = max(1, math.ceil((u["starred_count"] or 0) / PEOPLE_PAGE_SIZE))
        for p in range(2, n_pages + 1):
            urls.append({"loc": f"{base}/people/{uname}?page={p}", "lastmod": lastmod,
                         "changefreq": "weekly", "priority": "0.5"})
        if u["notes_count"]:
            urls.append({"loc": f"{base}/people/{uname}?tab=notes", "lastmod": lastmod,
                         "changefreq": "weekly", "priority": "0.6"})
            n_notes = max(1, math.ceil(u["notes_count"] / PEOPLE_PAGE_SIZE))
            for p in range(2, n_notes + 1):
                urls.append({"loc": f"{base}/people/{uname}?tab=notes&page={p}", "lastmod": lastmod,
                             "changefreq": "weekly", "priority": "0.4"})

    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for it in urls:
        parts.append(
            "  <url><loc>{}</loc><lastmod>{}</lastmod>"
            "<changefreq>{}</changefreq><priority>{}</priority></url>".format(
                html.escape(it["loc"]), it["lastmod"], it["changefreq"], it["priority"])
        )
    parts.append("</urlset>")
    resp = Response("\n".join(parts), mimetype="application/xml")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.route("/api/user/<username>/profile", methods=["GET"])
def get_public_profile(username):
    """获取用户公开资料（个人信息+收藏+笔记）"""
    db = get_db()
    user = db.execute(
        "SELECT id, username, display_name, avatar, created_at FROM users WHERE username=?",
        (username,)
    ).fetchone()
    if not user:
        return jsonify({"error": "用户不存在"}), 404

    uid = user[0]
    display_name = user[2] or user[1]

    starred_count, notes_count = _profile_counts(db, uid)

    limit = min(request.args.get("limit", 20, type=int), 50)
    offset = request.args.get("offset", 0, type=int)
    tab = request.args.get("tab", "starred")  # starred or notes

    items = []
    total = 0
    if tab == "starred":
        items = _profile_items(db, uid, "starred", limit, offset)
        total = starred_count
    elif tab == "notes":
        items = _profile_items(db, uid, "notes", limit, offset)
        total = notes_count

    return jsonify({
        "username": user[1],
        "display_name": display_name,
        "avatar": user[3] or "",
        "created_at": user[4],
        "starred_count": starred_count,
        "notes_count": notes_count,
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "tab": tab,
    })



# ── Groups API ─────────────────────────────────────────────────

@app.route("/api/groups", methods=["GET"])
def list_groups():
    db = get_db()
    groups = db.execute("SELECT * FROM groups ORDER BY sort_order, id").fetchall()
    return jsonify([dict(r) for r in groups])


@app.route("/api/groups", methods=["POST"])
def create_group():
    name = request.json.get("name", "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400
    db = get_db()
    now = datetime.now(timezone.utc).isoformat()
    max_order = db.execute("SELECT MAX(sort_order) FROM groups").fetchone()[0] or 0
    cur = db.execute("INSERT INTO groups (name, sort_order, created_at) VALUES (?, ?, ?)",
                     (name, max_order + 1, now))
    db.commit()
    return jsonify({"id": cur.lastrowid, "name": name, "sort_order": max_order + 1, "created_at": now}), 201


@app.route("/api/groups/<int:group_id>", methods=["PUT"])
def update_group(group_id):
    name = request.json.get("name")
    if name is not None:
        name = name.strip()
    if not name:
        return jsonify({"error": "name is required"}), 400
    db = get_db()
    db.execute("UPDATE groups SET name=? WHERE id=?", (name, group_id))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/groups/<int:group_id>", methods=["DELETE"])
def delete_group(group_id):
    db = get_db()
    # Feeds in this group get ungrouped (group_id = NULL)
    db.execute("UPDATE feeds SET group_id=NULL WHERE group_id=?", (group_id,))
    db.execute("DELETE FROM groups WHERE id=?", (group_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/groups/<int:group_id>/feeds", methods=["PUT"])
def set_feed_group():
    """批量将一组 feeds 移入/移出分组"""
    feed_ids = request.json.get("feed_ids", [])
    group_id = request.json.get("group_id")  # None to remove from group
    db = get_db()
    if feed_ids:
        placeholders = ",".join("?" * len(feed_ids))
        db.execute(f"UPDATE feeds SET group_id=? WHERE id IN ({placeholders})",
                   [group_id, *feed_ids])
    db.commit()
    return jsonify({"ok": True})


# ── Feeds API ──────────────────────────────────────────────────

@app.route("/api/feeds", methods=["GET"])
def list_feeds():
    db = get_db()
    user_id = _current_user_id()
    if user_id:
        feeds = db.execute(
            "SELECT f.*, COUNT(i.id) AS item_count, "
            "SUM(COALESCE(ui.is_read, i.is_read)) AS read_count "
            "FROM feeds f LEFT JOIN items i ON i.feed_id=f.id "
            "LEFT JOIN user_items ui ON ui.user_id=? AND ui.item_id=i.id "
            "GROUP BY f.id ORDER BY f.added_at DESC", (user_id,)
        ).fetchall()
    else:
        feeds = db.execute(
            "SELECT f.*, COUNT(i.id) AS item_count, "
            "SUM(i.is_read) AS read_count "
            "FROM feeds f LEFT JOIN items i ON i.feed_id=f.id "
            "GROUP BY f.id ORDER BY f.added_at DESC"
        ).fetchall()
    result = []
    for r in feeds:
        d = dict(r)
        if d.get("custom_title"):
            d["title"] = d["custom_title"]
        result.append(d)
    return jsonify(result)


def _row(r):
    """sqlite3.Row → plain dict"""
    return dict(r)


@app.route("/api/feeds/<int:feed_id>", methods=["GET"])
def get_feed(feed_id):
    db = get_db()
    user_id = _current_user_id()
    if user_id:
        row = db.execute(
            "SELECT f.*, COUNT(i.id) AS item_count, "
            "SUM(COALESCE(ui.is_read, i.is_read)) AS read_count "
            "FROM feeds f LEFT JOIN items i ON i.feed_id=f.id "
            "LEFT JOIN user_items ui ON ui.user_id=? AND ui.item_id=i.id "
            "WHERE f.id=? GROUP BY f.id", (user_id, feed_id)
        ).fetchone()
    else:
        row = db.execute(
            "SELECT f.*, COUNT(i.id) AS item_count, "
            "SUM(i.is_read) AS read_count "
            "FROM feeds f LEFT JOIN items i ON i.feed_id=f.id "
            "WHERE f.id=? GROUP BY f.id", (feed_id,)
        ).fetchone()
    if not row:
        return jsonify({"error": "feed not found"}), 404
    d = dict(row)
    if d.get("custom_title"):
        d["title"] = d["custom_title"]
    return jsonify(d)


@app.route("/api/feeds", methods=["POST"])
def add_feed():
    url = request.json.get("url", "").strip()
    group_id = request.json.get("group_id")
    if not url:
        return jsonify({"error": "url is required"}), 400

    db = get_db()
    existing = db.execute("SELECT id FROM feeds WHERE url=?", (url,)).fetchone()
    if existing:
        return jsonify({"error": "feed already exists"}), 409

    try:
        data = fetch_feed(url)
    except Exception as e:
        return jsonify({"error": f"fetch failed: {e}"}), 400

    now = datetime.now(timezone.utc).isoformat()
    cur = db.execute(
        "INSERT INTO feeds (url, title, description, icon_url, site_url, group_id, added_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (url, data["title"], data["description"], data["icon_url"], data["site_url"], group_id, now, now)
    )
    feed_id = cur.lastrowid

    for item in data["entries"]:
        pub_ts = int(_parse_rfc_time(item.get("published", "")).timestamp())
        db.execute("""
            INSERT OR IGNORE INTO items
            (feed_id, guid, title, link, author, content, summary, published, fetched_at, created_on_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (feed_id, item["guid"], item["title"], item["link"],
              item["author"], item["content"], item["summary"],
              item["published"], now, pub_ts))
    db.commit()
    return jsonify({"id": feed_id, "title": data["title"]}), 201


@app.route("/api/feeds/<int:feed_id>", methods=["PUT"])
def update_feed(feed_id):
    """更新 feed 的分组或标题"""
    db = get_db()
    data = request.json or {}
    if "title" in data:
        db.execute("UPDATE feeds SET custom_title=? WHERE id=?", (data["title"], feed_id))
    if "group_id" in data:
        db.execute("UPDATE feeds SET group_id=? WHERE id=?", (data["group_id"], feed_id))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/feeds/<int:feed_id>", methods=["DELETE"])
def delete_feed(feed_id):
    db = get_db()
    db.execute("DELETE FROM items WHERE feed_id=?", (feed_id,))  # 级联删除孤立文章
    db.execute("DELETE FROM feeds WHERE id=?", (feed_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/feeds/<int:feed_id>/refresh", methods=["POST"])
def refresh_feed(feed_id):
    db = get_db()
    feed = db.execute("SELECT id, url FROM feeds WHERE id=?", (feed_id,)).fetchone()
    if not feed:
        return jsonify({"error": "not found"}), 404
    try:
        data = fetch_feed(feed["url"])
        now = datetime.now().isoformat()
        db.execute(
            "UPDATE feeds SET title=?, description=?, icon_url=?, site_url=?, updated_at=? WHERE id=?",
            (data["title"], data["description"], data["icon_url"], data["site_url"], now, feed_id)
        )
        # 也刷新文章
        Thread(target=background_refresh, args=(feed_id, feed["url"]), daemon=True).start()
        return jsonify({"ok": True, "icon_url": data["icon_url"], "site_url": data["site_url"]})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/feeds/refresh-all", methods=["GET", "POST"])
def refresh_all_feeds():
    """刷新所有订阅源"""
    db = get_db()
    feeds = db.execute("SELECT id, url FROM feeds").fetchall()
    count = 0
    for feed in feeds:
        Thread(target=background_refresh, args=(feed["id"], feed["url"]), daemon=True).start()
        count += 1
    return jsonify({"ok": True, "count": count})


# ── Items API ──────────────────────────────────────────────────

@app.route("/api/items", methods=["GET"])
def list_items():
    db = get_db()
    user_id = _current_user_id()
    feed_id   = request.args.get("feed_id", type=int)
    group_id  = request.args.get("group_id", type=int)
    search    = request.args.get("q", "")
    unread    = request.args.get("unread", "")
    limit     = min(request.args.get("limit", 50, type=int), 200)
    offset    = request.args.get("offset", 0, type=int)

    if user_id:
        # 已登录：用 LEFT JOIN user_items 获取用户级别的阅读/收藏/笔记状态
        sql = """
            SELECT i.id, i.feed_id, i.guid, i.title, i.link, i.author, i.content, i.summary, i.published, i.fetched_at, i.created_on_time,
                   COALESCE(f.custom_title, f.title) AS feed_title, f.icon_url AS feed_icon, f.site_url AS feed_site_url, f.url AS feed_url,
                   COALESCE(ui.is_read, i.is_read) AS is_read,
                   COALESCE(ui.is_starred, i.is_starred) AS is_starred,
                   COALESCE(ui.note, i.note) AS note,
                   COALESCE(s.audio_status, '') AS audio_status
            FROM items i
            JOIN feeds f ON f.id=i.feed_id
            LEFT JOIN user_items ui ON ui.user_id=? AND ui.item_id=i.id
            LEFT JOIN article_summaries s ON s.item_id=i.id
            WHERE 1=1
        """
        args = [user_id]
    else:
        sql = """
            SELECT i.id, i.feed_id, i.guid, i.title, i.link, i.author, i.content, i.summary, i.published, i.fetched_at, i.created_on_time,
                   COALESCE(f.custom_title, f.title) AS feed_title, f.icon_url AS feed_icon, f.site_url AS feed_site_url, f.url AS feed_url,
                   '' AS audio_status
            FROM items i
            JOIN feeds f ON f.id=i.feed_id
            WHERE 1=1
        """
        args = []

    if feed_id:
        sql += " AND i.feed_id=?"
        args.append(feed_id)
    if group_id:
        sql += " AND f.group_id=?"
        args.append(group_id)
    if search:
        sql += " AND (i.title LIKE ? OR i.content LIKE ?)"
        args.extend([f"%{search}%", f"%{search}%"])
    if unread == "1":
        if user_id:
            sql += " AND COALESCE(ui.is_read, i.is_read)=0"
        else:
            sql += " AND i.is_read=0"
    sql += " ORDER BY i.created_on_time DESC, i.published DESC LIMIT ? OFFSET ?"
    args.extend([limit, offset])

    items = db.execute(sql, args).fetchall()
    result = [dict(r) for r in items]
    return jsonify({
        "items": result,
        "limit": limit,
        "offset": offset,
    })


@app.route("/api/newspaper/random-items", methods=["GET"])
def newspaper_random_items():
    """返回随机选取的新闻（正文>2000字），供 newspaper.html 使用"""
    import re
    from datetime import datetime, timedelta
    db = get_db()
    limit = min(request.args.get("limit", 50, type=int), 200)
    days = request.args.get("days", 0, type=int)  # 0=不限制天数
    max_items = request.args.get("max_items", 0, type=int)  # 0=不限制数量

    # 日期过滤在客户端进行（避免数据库日期格式不一致问题）
    # 先取更多条目（Python层做精确字数过滤）
    rows = db.execute("""
        SELECT i.id, i.title, i.content, i.summary, i.published, i.created_on_time,
               COALESCE(f.custom_title, f.title) AS feed_title
        FROM items i
        JOIN feeds f ON f.id=i.feed_id
        ORDER BY RANDOM()
        LIMIT ?
    """, (limit * 3,)).fetchall()

    items = []
    seen_ids = set()
    for row in rows:
        if len(items) >= limit:
            break
        item = dict(row)
        item_id = item['id']
        if item_id in seen_ids:
            continue
        seen_ids.add(item_id)
        # 精确字数：去除HTML标签后判断
        raw = (item.get('content') or '') or (item.get('summary') or '')
        text = re.sub(r'<[^>]+>', '', raw)
        text = re.sub(r'\s+', ' ', text).strip()
        if len(text) < 2000:
            continue
        # 摘要和音频状态
        summary_row = db.execute(
            "SELECT summary, audio_status, audio_path FROM article_summaries WHERE item_id=?",
            (item_id,)
        ).fetchone()
        item['summary'] = summary_row[0] if summary_row else None
        item['audio_status'] = summary_row[1] if summary_row else None
        item['has_audio'] = bool(summary_row and summary_row[1] == 'ready' and summary_row[2]) if summary_row else False
        # 提取文章首图作为封面
        content_html = item.get('content') or ''
        img_match = re.search(r'<img[^>]+src=["\']([^"\'>]+)["\']', content_html)
        item['cover_url'] = img_match.group(1) if img_match else None
        items.append(item)

    # 限制最大数量
    if max_items > 0:
        items = items[:max_items]

    return jsonify({"items": items})


@app.route("/api/items/<int:item_id>", methods=["GET"])
def get_item(item_id):
    db = get_db()
    user_id = _current_user_id()
    if user_id:
        item = db.execute(
            """SELECT i.id, i.feed_id, i.guid, i.title, i.link, i.author, i.content, i.summary, i.published, i.fetched_at, i.created_on_time,
                      COALESCE(f.custom_title, f.title) AS feed_title,
                      COALESCE(ui.is_read, i.is_read) AS is_read,
                      COALESCE(ui.is_starred, i.is_starred) AS is_starred,
                      COALESCE(ui.note, i.note) AS note
               FROM items i
               JOIN feeds f ON f.id=i.feed_id
               LEFT JOIN user_items ui ON ui.user_id=? AND ui.item_id=i.id
               WHERE i.id=?""",
            (user_id, item_id)
        ).fetchone()
    else:
        item = db.execute(
            "SELECT i.*, COALESCE(f.custom_title, f.title) AS feed_title FROM items i JOIN feeds f ON f.id=i.feed_id WHERE i.id=?",
            (item_id,)
        ).fetchone()
    if not item:
        return jsonify({"error": "not found"}), 404
    return jsonify(dict(item))


@app.route("/api/items/<int:item_id>/read", methods=["PUT"])
def mark_item_read(item_id):
    """标记文章已读/未读"""
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401
    is_read = request.json.get("is_read", 1)
    db = get_db()
    _ensure_user_item(db, user_id, item_id)
    db.execute("UPDATE user_items SET is_read=? WHERE user_id=? AND item_id=?", (is_read, user_id, item_id))
    db.commit()
    return jsonify({"ok": True, "is_read": is_read})


@app.route("/api/items/<int:item_id>/note", methods=["PUT"])
def set_item_note(item_id):
    """设置文章笔记"""
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401
    note = request.json.get("note", "")
    # 笔记清空时存 NULL 而非空字符串或空数组 "[]"
    if not note or note in ("", "[]"):
        note = None
    db = get_db()
    _ensure_user_item(db, user_id, item_id)
    db.execute("UPDATE user_items SET note=? WHERE user_id=? AND item_id=?", (note, user_id, item_id))
    db.commit()
    return jsonify({"ok": True, "note": note or ""})


@app.route("/api/items/notes", methods=["GET"])
def list_notes():
    """返回所有写过笔记的文章，支持分页"""
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401
    db = get_db()
    limit  = min(request.args.get("limit", 50, type=int), 200)
    offset = request.args.get("offset", 0, type=int)
    items = db.execute("""
        SELECT i.id, i.title, i.link, i.author, i.content, i.summary, i.published, i.created_on_time, i.feed_id,
                   COALESCE(f.custom_title, f.title) AS feed_title, f.icon_url AS feed_icon, f.site_url AS feed_site_url, f.url AS feed_url,
                   ui.is_read, ui.is_starred, ui.note
        FROM user_items ui
        JOIN items i ON i.id=ui.item_id
        JOIN feeds f ON f.id=i.feed_id
        WHERE ui.user_id=? AND ui.note IS NOT NULL AND ui.note != '' AND ui.note != '[]'
        ORDER BY i.created_on_time DESC
        LIMIT ? OFFSET ?
    """, (user_id, limit, offset)).fetchall()
    total = db.execute(
        "SELECT COUNT(*) FROM user_items WHERE user_id=? AND note IS NOT NULL AND note != ''",
        (user_id,)
    ).fetchone()[0]
    return jsonify({"items": [dict(r) for r in items], "total": total})


@app.route("/api/items/<int:item_id>/star",  methods=["PUT"])
def mark_item_star(item_id):
    """收藏/取消收藏文章。收藏时自动触发后台 TTS 合成。"""
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401
    is_starred = request.json.get("is_starred", 1)
    db = get_db()
    _ensure_user_item(db, user_id, item_id)
    db.execute("UPDATE user_items SET is_starred=? WHERE user_id=? AND item_id=?", (is_starred, user_id, item_id))

    if is_starred == 1:
        # 收藏时：触发后台任务，确保摘要存在并合成 TTS
        # 注意：必须传递 app 实例并在子线程中创建 app context
        import threading
        def _bg_task(item_id):
            import logging
            logger = logging.getLogger()
            try:
                with app.app_context():
                    _ensure_summary_and_tts(item_id)
            except Exception:
                logger.exception(f"[BG] Unhandled error in background TTS task for item {item_id}")
        t = threading.Thread(target=_bg_task, args=(item_id,), daemon=True)
        t.start()

    db.commit()
    return jsonify({"ok": True, "is_starred": is_starred})


@app.route("/api/feeds/<int:feed_id>/read-all", methods=["PUT"])
def mark_feed_read(feed_id):
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401
    db = get_db()
    # 为该 feed 下所有文章确保 user_items 记录存在，然后标记已读
    item_ids = db.execute("SELECT id FROM items WHERE feed_id=?", (feed_id,)).fetchall()
    for row in item_ids:
        _ensure_user_item(db, user_id, row[0])
    db.execute("UPDATE user_items SET is_read=1 WHERE user_id=? AND item_id IN (SELECT id FROM items WHERE feed_id=?)", (user_id, feed_id))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/items/starred", methods=["GET"])
def list_starred():
    """返回所有收藏文章，支持分页"""
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401
    db = get_db()
    limit  = min(request.args.get("limit", 50, type=int), 200)
    offset = request.args.get("offset", 0, type=int)
    items = db.execute("""
        SELECT i.id, i.title, i.link, i.author, i.content, i.summary, i.published, i.created_on_time, i.feed_id,
                   COALESCE(f.custom_title, f.title) AS feed_title, f.icon_url AS feed_icon, f.site_url AS feed_site_url, f.url AS feed_url,
                   ui.is_read, ui.is_starred, ui.note,
                   s.audio_status, s.audio_path
        FROM user_items ui
        JOIN items i ON i.id=ui.item_id
        JOIN feeds f ON f.id=i.feed_id
        LEFT JOIN article_summaries s ON s.item_id=i.id
        WHERE ui.user_id=? AND ui.is_starred=1
        ORDER BY i.created_on_time DESC
        LIMIT ? OFFSET ?
    """, (user_id, limit, offset)).fetchall()
    return jsonify({"items": [dict(r) for r in items], "limit": limit, "offset": offset})


@app.route("/api/stats", methods=["GET"])
def stats():
    user_id = _current_user_id()
    db = get_db()
    r = db.execute("""
        SELECT
            (SELECT COUNT(*) FROM feeds)           AS feed_count,
            (SELECT COUNT(*) FROM items)            AS item_count,
            COALESCE((SELECT COUNT(*) FROM user_items WHERE user_id=? AND is_read=0), (SELECT COUNT(*) FROM items WHERE is_read=0))  AS unread_count,
            COALESCE((SELECT COUNT(*) FROM user_items WHERE user_id=? AND is_starred=1), (SELECT COUNT(*) FROM items WHERE is_starred=1)) AS starred_count
    """, (user_id, user_id)).fetchone()
    return jsonify(dict(r))


# ── 用户管理 API ───────────────────────────────────────────────

@app.route("/api/auth/register", methods=["POST"])
def register():
    """注册用户"""
    db = get_db()
    # 从 site_settings 读取是否开放注册
    setting = db.execute("SELECT value FROM site_settings WHERE key='allow_registration'").fetchone()
    if not setting or setting[0] != '1':
        return jsonify({"error": "暂停注册，请联系管理员"}), 403
    username = request.json.get("username", "").strip().lower()
    password = request.json.get("password", "")
    if not username or not password:
        return jsonify({"error": "用户名和密码不能为空"}), 400
    if len(password) < 4:
        return jsonify({"error": "密码至少 4 位"}), 400

    # 生成密码 MD5 和 API Key
    password_md5 = hashlib.md5(password.encode()).hexdigest()
    api_key = hashlib.md5(f"{username}:{password}".encode()).hexdigest()
    now = datetime.now(timezone.utc).isoformat()

    db = get_db()
    try:
        db.execute(
            "INSERT INTO users (username, password_md5, api_key, created_at) VALUES (?, ?, ?, ?)",
            (username, password_md5, api_key, now)
        )
        db.commit()
        return jsonify({"ok": True, "api_key": api_key}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "用户名已存在"}), 409


@app.route("/api/auth/login", methods=["POST"])
def login():
    """登录验证"""
    username = request.json.get("username", "").strip().lower()
    password = request.json.get("password", "")
    password_md5 = hashlib.md5(password.encode()).hexdigest()

    db = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE username=? AND password_md5=?",
        (username, password_md5)
    ).fetchone()
    if not user:
        return jsonify({"error": "用户名或密码错误"}), 401
    is_admin = bool(_is_admin(db, user["id"]))
    return jsonify({"ok": True, "api_key": user["api_key"], "username": user["username"],
                         "display_name": user["display_name"] or user["username"],
                         "avatar": user["avatar"] or "",
                         "is_admin": is_admin})




@app.route("/api/user/profile", methods=["PUT"])
def update_profile():
    """更新头像和显示名"""
    username = request.json.get("username", "")
    api_key = request.headers.get("X-API-Key", "") or request.json.get("api_key", "")
    if not username or not api_key:
        return jsonify({"error": "缺少参数"}), 400

    db = get_db()
    user = db.execute("SELECT id FROM users WHERE username=? AND api_key=?", (username, api_key)).fetchone()
    if not user:
        return jsonify({"error": "认证失败"}), 401

    display_name = request.json.get("display_name", "").strip()
    avatar = request.json.get("avatar", "").strip()
    display_name = display_name if display_name else username

    db.execute("UPDATE users SET display_name=?, avatar=? WHERE id=?", (display_name, avatar, user[0]))
    db.commit()
    return jsonify({"ok": True, "display_name": display_name, "avatar": avatar})


@app.route("/api/user/settings", methods=["PUT"])
def update_user_settings():
    """更新用户偏好设置"""
    username = request.json.get("username", "")
    api_key = request.headers.get("X-API-Key", "") or request.json.get("api_key", "")
    if not username or not api_key:
        return jsonify({"error": "缺少参数"}), 400

    db = get_db()
    user = db.execute("SELECT id FROM users WHERE username=? AND api_key=?", (username, api_key)).fetchone()
    if not user:
        return jsonify({"error": "认证失败"}), 401

    default_view = request.json.get("default_view", "list")
    if default_view not in ("list", "grid"):
        return jsonify({"error": "无效视图"}), 400

    db.execute("UPDATE users SET default_view=? WHERE id=?", (default_view, user[0]))
    db.commit()
    return jsonify({"ok": True, "default_view": default_view})


@app.route("/api/settings/registration", methods=["GET"])
def get_registration_setting():
    """获取是否开放注册状态"""
    db = get_db()
    row = db.execute("SELECT value FROM site_settings WHERE key='allow_registration'").fetchone()
    allow = row[0] == '1' if row else False
    return jsonify({"allow": allow})

@app.route("/api/settings/registration", methods=["PUT"])
def update_registration_setting():
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401

    db = get_db()
    user = db.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
    if not _is_admin(db, user_id):
        return jsonify({"error": "无权限，仅管理员可修改"}), 403

    allow = request.json.get("allow", False)
    new_value = '1' if allow else '0'
    db.execute("UPDATE site_settings SET value=? WHERE key='allow_registration'", (new_value,))
    db.commit()
    return jsonify({"ok": True, "allow": allow})


# ── AI设置 API ─────────────────────────────────────────────────────

def _mask_key(key):
    """生成 API Key 的掩码展示形式（仅供非管理员查看）"""
    if not key:
        return ''
    if len(key) > 8:
        return key[:4] + '****' + key[-4:]
    return '****'


def _is_key_placeholder(value):
    """判断提交上来的 key 是否是「未修改」的占位值。

    以下情况都视为「不要动已保存的 key」：
      - 空字符串 / None / 非字符串 —— 前端没填或清空了输入框
      - 含有 * 号 —— 前端的掩码占位（sk-a****wxyz）
    否则一次误保存就会把真实 key 覆盖成空串，导致 AI/语音合成直接失效。
    """
    if not isinstance(value, str):
        return True
    value = value.strip()
    return value == '' or '*' in value


def _chat_endpoint(api_url):
    """归一化聊天接口地址：只填根地址时自动补全 /chat/completions"""
    url = (api_url or "").strip().rstrip("/")
    if not url:
        return ""
    if url.endswith("/chat/completions"):
        return url
    return url + "/chat/completions"


def _models_endpoint(api_url):
    """由聊天接口地址推导模型列表地址：去掉 /chat/completions 后拼接 /models"""
    url = (api_url or "").strip().rstrip("/")
    if not url:
        return ""
    if url.endswith("/chat/completions"):
        url = url[:-len("/chat/completions")].rstrip("/")
    if url.endswith("/models"):
        return url
    return url + "/models"


@app.route("/api/settings/ai", methods=["GET"])
def get_ai_settings():
    """获取AI总结 / 语音合成设置

    管理员拿到明文 key（设置页需要回填真实值，否则一保存就把 key 写坏）；
    其他用户只拿到掩码，避免明文泄露。
    """
    db = get_db()
    keys = ['ai_enabled', 'ai_api_url', 'ai_api_key', 'ai_model', 'ai_min_length', 'ai_provider', 'ai_providers_json',
            'tts_enabled', 'tts_api_url', 'tts_api_key', 'tts_model', 'tts_voice']
    settings = {}
    for key in keys:
        row = db.execute("SELECT value FROM site_settings WHERE key=?", (key,)).fetchone()
        settings[key] = row[0] if row else ''
    # 掩码版本始终返回（兼容旧调用方），明文只给管理员
    user_id = _current_user_id()
    is_admin = bool(user_id) and _is_admin(db, user_id)
    for k in ('ai_api_key', 'tts_api_key'):
        real = settings.get(k) or ''
        settings[k + '_masked'] = _mask_key(real)
        if not is_admin:
            settings[k] = settings[k + '_masked']
    # ai_providers_json 里存着各厂商的明文 key，非管理员一律打码
    if not is_admin and settings.get('ai_providers_json'):
        import json as _json
        try:
            providers = _json.loads(settings['ai_providers_json'])
            for cfg in providers.values():
                if isinstance(cfg, dict) and cfg.get('api_key'):
                    cfg['api_key'] = _mask_key(cfg['api_key'])
            settings['ai_providers_json'] = _json.dumps(providers, ensure_ascii=False)
        except Exception:
            settings['ai_providers_json'] = '{}'
    return jsonify(settings)


@app.route("/api/settings/ai", methods=["PUT"])
def update_ai_settings():
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401

    db = get_db()
    user = db.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
    if not _is_admin(db, user_id):
        return jsonify({"error": "无权限，仅管理员可修改"}), 403

    data = request.json or {}
    
    # 更新各个设置项
    if 'ai_enabled' in data:
        db.execute("UPDATE site_settings SET value=? WHERE key='ai_enabled'", 
                   ('1' if data['ai_enabled'] else '0',))
    if 'ai_min_length' in data:
        db.execute("UPDATE site_settings SET value=? WHERE key='ai_min_length'", 
                   (str(data['ai_min_length']),))
    
    # 处理厂商相关配置
    provider = data.get('ai_provider', 'aliyun')
    db.execute("UPDATE site_settings SET value=? WHERE key='ai_provider'", (provider,))
    
    # 保存当前厂商的配置到 ai_providers_json
    import json
    providers_json = db.execute("SELECT value FROM site_settings WHERE key='ai_providers_json'").fetchone()
    providers = json.loads(providers_json[0] if providers_json and providers_json[0] else '{}')

    # 更新当前厂商的配置（key 为空/掩码时沿用已保存的值，避免把 key 写坏）
    prev_cfg = providers.get(provider) or {}
    new_key = data.get('ai_api_key', '')
    if _is_key_placeholder(new_key):
        new_key = prev_cfg.get('api_key', '')
    providers[provider] = {
        'api_url': data.get('ai_api_url', prev_cfg.get('api_url', '')),
        'api_key': new_key,
        'model': data.get('ai_model', prev_cfg.get('model', '')),
    }
    db.execute("UPDATE site_settings SET value=? WHERE key='ai_providers_json'", (json.dumps(providers),))
    
    # 同时更新旧字段保持兼容（当前激活的厂商配置）
    if 'ai_api_url' in data:
        db.execute("UPDATE site_settings SET value=? WHERE key='ai_api_url'", (data['ai_api_url'],))
    if 'ai_api_key' in data and not _is_key_placeholder(data['ai_api_key']):
        db.execute("UPDATE site_settings SET value=? WHERE key='ai_api_key'", (data['ai_api_key'].strip(),))
    if 'ai_model' in data:
        db.execute("UPDATE site_settings SET value=? WHERE key='ai_model'", (data['ai_model'],))

    # ── 语音合成（TTS）配置 ──
    if 'tts_enabled' in data:
        db.execute("UPDATE site_settings SET value=? WHERE key='tts_enabled'",
                   ('1' if data['tts_enabled'] else '0',))
    if 'tts_api_url' in data:
        db.execute("UPDATE site_settings SET value=? WHERE key='tts_api_url'", (data['tts_api_url'],))
    if 'tts_api_key' in data and not _is_key_placeholder(data['tts_api_key']):
        db.execute("UPDATE site_settings SET value=? WHERE key='tts_api_key'", (data['tts_api_key'].strip(),))
    if 'tts_model' in data:
        db.execute("UPDATE site_settings SET value=? WHERE key='tts_model'", (data['tts_model'],))
    if 'tts_voice' in data:
        db.execute("UPDATE site_settings SET value=? WHERE key='tts_voice'", (data['tts_voice'],))

    db.commit()
    return jsonify({"ok": True})


@app.route("/api/settings/ai/test", methods=["POST"])
def test_ai_connection():
    """测试AI连接是否正常"""
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401

    db = get_db()
    user = db.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
    if not _is_admin(db, user_id):
        return jsonify({"error": "无权限，仅管理员可测试"}), 403

    # 获取当前设置
    api_url_row = db.execute("SELECT value FROM site_settings WHERE key='ai_api_url'").fetchone()
    api_key_row = db.execute("SELECT value FROM site_settings WHERE key='ai_api_key'").fetchone()
    model_row = db.execute("SELECT value FROM site_settings WHERE key='ai_model'").fetchone()
    
    api_url = api_url_row[0] if api_url_row else ''
    api_key = api_key_row[0] if api_key_row else ''
    model = model_row[0] if model_row else ''
    
    # 如果请求中提供了新的设置，使用新设置测试
    # （key 是空串/掩码占位时，直接沿用库里已保存的真实 key）
    data = request.json or {}
    if data.get('api_url'):
        api_url = data['api_url']
    if not _is_key_placeholder(data.get('api_key')):
        api_key = data['api_key'].strip()
    if data.get('model'):
        model = data['model']
    
    if not api_url or not api_key or not model:
        return jsonify({"ok": False, "error": "请填写完整的API设置"}), 400

    api_url = _chat_endpoint(api_url)

    # 发送测试请求
    try:
        test_response = requests.post(
            api_url,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}"
            },
            json={
                "model": model,
                "messages": [
                    {"role": "user", "content": "Hello, this is a test. Please respond with 'OK'."}
                ],
                "max_tokens": 10
            },
            timeout=30
        )
        
        if test_response.status_code == 200:
            return jsonify({"ok": True, "message": "连接成功"})
        else:
            return jsonify({"ok": False, "error": f"API返回错误: {test_response.status_code}"}), 400
    except requests.exceptions.Timeout:
        return jsonify({"ok": False, "error": "连接超时"}), 400
    except requests.exceptions.ConnectionError:
        return jsonify({"ok": False, "error": "无法连接到API地址"}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/api/settings/ai/models", methods=["POST"])
def list_ai_models():
    """获取 AI 服务商的可用模型列表（管理员，供设置页勾选）"""
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401

    db = get_db()
    if not _is_admin(db, user_id):
        return jsonify({"error": "无权限，仅管理员可获取"}), 403

    data = request.json or {}
    # 摘要与语音合成各有一套已保存的 URL / Key，按 key_type 区分回退来源
    key_type = data.get('key_type')
    url_setting = 'tts_api_url' if key_type == 'tts' else 'ai_api_url'
    key_setting = 'tts_api_key' if key_type == 'tts' else 'ai_api_key'

    api_url = (data.get('api_url') or '').strip()
    if not api_url:
        row = db.execute("SELECT value FROM site_settings WHERE key=?", (url_setting,)).fetchone()
        api_url = row[0] if row else ''

    api_key = data.get('api_key')
    if _is_key_placeholder(api_key):
        row = db.execute("SELECT value FROM site_settings WHERE key=?", (key_setting,)).fetchone()
        api_key = row[0] if row else ''
    else:
        api_key = api_key.strip()

    if not api_url or not api_key:
        return jsonify({"ok": False, "error": "请先填写 API 地址和 Key"}), 400

    url = _models_endpoint(api_url)
    try:
        resp = requests.get(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30,
        )
    except requests.exceptions.Timeout:
        return jsonify({"ok": False, "error": "获取模型列表超时"}), 400
    except requests.exceptions.ConnectionError:
        return jsonify({"ok": False, "error": "无法连接到API地址"}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    if resp.status_code != 200:
        return jsonify({"ok": False, "error": f"API返回错误: {resp.status_code} {resp.text[:200]}"}), 400

    try:
        payload = resp.json()
    except Exception:
        return jsonify({"ok": False, "error": "无法解析API响应"}), 400

    # 兼容 OpenAI 的 {"data": [...]}、Ollama 的 {"models": [...]} 以及纯数组
    entries = payload.get('data') if isinstance(payload, dict) else payload
    if entries is None and isinstance(payload, dict):
        entries = payload.get('models')
    models = []
    for entry in entries or []:
        if isinstance(entry, str):
            model_id = entry
        elif isinstance(entry, dict):
            model_id = entry.get('id') or entry.get('name') or entry.get('model')
        else:
            model_id = None
        if model_id:
            models.append(str(model_id))

    return jsonify({"ok": True, "models": sorted(set(models)), "endpoint": url})


@app.route("/api/settings/tts/test", methods=["POST"])
def test_tts_connection():
    """测试 TTS 语音合成连接是否正常（小米 MiMo 格式）"""
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401

    db = get_db()
    user = db.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
    if not _is_admin(db, user_id):
        return jsonify({"error": "无权限，仅管理员可测试"}), 403

    # 获取当前已保存的 TTS 配置
    api_url_row = db.execute("SELECT value FROM site_settings WHERE key='tts_api_url'").fetchone()
    api_key_row = db.execute("SELECT value FROM site_settings WHERE key='tts_api_key'").fetchone()
    model_row   = db.execute("SELECT value FROM site_settings WHERE key='tts_model'").fetchone()

    api_url = api_url_row[0] if api_url_row else ''
    api_key = api_key_row[0] if api_key_row else ''
    model   = model_row[0] if model_row else ''

    # 如果请求中提供了新的设置，使用新设置测试（不落库）
    # （key 是空串/掩码占位时，直接沿用库里已保存的真实 key）
    data = request.json or {}
    if data.get('api_url'):
        api_url = data['api_url']
    if not _is_key_placeholder(data.get('api_key')):
        api_key = data['api_key'].strip()
    if data.get('model'):
        model = data['model']

    if not api_url or not api_key or not model:
        return jsonify({"ok": False, "error": "请填写完整的语音合成设置"}), 400

    # voiceclone 缺参考音频时自动降级，避免直接 400
    test_model, test_voice, note = _resolve_tts_params(model, 'mimo_default')

    # 发送测试请求（与 tts_speak 相同的调用格式）
    try:
        r = requests.post(
            _tts_endpoint(api_url),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": test_model,
                "modalities": ["text", "audio"],
                "audio": {"voice": test_voice, "format": "wav"},
                "messages": [
                    {"role": "user", "content": "请朗读。"},
                    {"role": "assistant", "content": "你好，这是一次语音合成连接测试。"}
                ]
            },
            timeout=30
        )
        if r.status_code != 200:
            return jsonify({"ok": False, "error": f"API返回错误: {r.status_code} {r.text[:200]}"}), 400
        data = r.json()
        audio_b64 = data["choices"][0]["message"]["audio"]["data"]
        if not audio_b64:
            return jsonify({"ok": False, "error": "响应中未包含音频数据"}), 400
        msg = "连接成功" + (f"（{note}）" if note else "")
        return jsonify({"ok": True, "message": msg, "note": note})
    except (KeyError, IndexError, TypeError):
        return jsonify({"ok": False, "error": "响应格式异常，请确认 API 地址与模型是否正确"}), 400
    except requests.exceptions.Timeout:
        return jsonify({"ok": False, "error": "连接超时"}), 400
    except requests.exceptions.ConnectionError:
        return jsonify({"ok": False, "error": "无法连接到API地址"}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


# ── AI 摘要：输出清洗 / 质量守门 / 带重试的模型调用 ─────────────────────
SUMMARY_MIN_CHARS = 60        # 有效摘要的最小字数，低于此值视为生成失败
SUMMARY_MAX_ATTEMPTS = 2      # 首次 + 一次自动兜底重试

# 模型拒答 / 兜底话术特征（这类结果不能当摘要缓存）
_SUMMARY_REFUSAL_MARKERS = (
    "无法给到相关内容", "无法提供相关内容", "我无法提供", "抱歉，我无法", "作为一个AI",
)

# 同一篇文章正在生成时，避免重复请求叠加
_summary_inflight = set()
_summary_inflight_lock = threading.Lock()


def _summary_prompt(title, text_content):
    return f"""请对以下文章进行总结，要求：
1. 用简体中文
2. 总结约400字左右的一段话，不要换行，不要带markdown
3. 提取核心观点和关键信息
4. 保持客观中立，涉及争议表述只陈述事实、不做价值判断
5. 引号要使用中文直角引号「」

文章标题：{title or '无标题'}

文章内容：
{text_content[:8000]}

请生成总结："""


def _normalize_summary(raw):
    """清洗模型输出：去 markdown 围栏、标题符号、多余换行与空白"""
    if not raw:
        return ""
    text = str(raw).strip()
    text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    text = re.sub(r"^#{1,6}\s*", "", text)
    text = text.replace("\r", "")
    text = re.sub(r"\n+", " ", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _summary_issue(text):
    """检查摘要质量，返回问题代码；返回 None 表示合格"""
    if not text or not text.strip():
        return "empty"
    body = re.sub(r"\s+", "", text)
    if len(body) < SUMMARY_MIN_CHARS:
        return "too_short"
    if any(m in body for m in _SUMMARY_REFUSAL_MARKERS):
        return "refusal"
    return None


def _call_summary_model(api_url, api_key, model, title, text_content):
    """调用模型生成摘要。空响应 / 截断 / 过短 / 拒答时自动降温度重试一次。
    返回 (summary, error_message)。"""
    api_url = _chat_endpoint(api_url)
    prompt = _summary_prompt(title, text_content)
    last_err = "生成失败，请重试"
    for attempt in range(SUMMARY_MAX_ATTEMPTS):
        # 首次 0.6；重试降到 0.2，收敛输出、降低跑偏概率
        temperature = 0.6 if attempt == 0 else 0.2
        try:
            resp = requests.post(
                api_url,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 1200,
                    "temperature": temperature,
                },
                timeout=90,
            )
        except requests.exceptions.Timeout:
            last_err = "API调用超时"
            continue
        except requests.exceptions.ConnectionError:
            last_err = "无法连接到API"
            continue
        except Exception as e:
            last_err = str(e)
            continue

        if resp.status_code != 200:
            last_err = f"API调用失败: {resp.status_code}"
            continue

        try:
            result = resp.json()
        except Exception:
            last_err = "无法解析API响应"
            continue

        raw, finish_reason = None, None
        if isinstance(result, dict) and result.get("choices"):
            choice = result["choices"][0] or {}
            raw = (choice.get("message") or {}).get("content")
            finish_reason = choice.get("finish_reason")
        elif isinstance(result, dict):
            raw = result.get("response")

        text = _normalize_summary(raw)
        issue = _summary_issue(text)
        if issue == "empty":
            last_err = "模型返回内容为空"
            continue
        if issue == "too_short" or finish_reason == "length":
            last_err = "模型返回内容不完整"
            continue
        if issue == "refusal":
            last_err = "模型未能生成该文章摘要"
            continue
        return text, None
    return None, last_err


@app.route("/api/ai/summarize/<int:item_id>", methods=["POST"])
def summarize_article(item_id):
    """生成文章摘要。

    - 默认命中缓存直接返回；缓存内容质量不合格时忽略并重新生成（自愈历史脏数据）
    - force=1 或 body {"force": true} 时强制重新生成
    """
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401

    payload = request.get_json(silent=True) or {}
    force = bool(payload.get("force")) or request.args.get("force") in ("1", "true", "yes")

    db = get_db()

    # 检查AI功能是否开启
    ai_enabled_row = db.execute("SELECT value FROM site_settings WHERE key='ai_enabled'").fetchone()
    if not ai_enabled_row or ai_enabled_row[0] != '1':
        return jsonify({"error": "AI功能未开启"}), 403

    # 获取文章内容
    item = db.execute("SELECT id, title, content, summary FROM items WHERE id=?", (item_id,)).fetchone()
    if not item:
        return jsonify({"error": "文章不存在"}), 404

    # 缓存：仅在未强制刷新且缓存质量合格时直接返回
    cached = db.execute("SELECT summary FROM article_summaries WHERE item_id=?", (item_id,)).fetchone()
    if cached and not force:
        if _summary_issue(cached[0]) is None:
            return jsonify({"ok": True, "summary": cached[0], "cached": True})
        logging.getLogger().warning(
            f"[AI] 忽略不合格的历史摘要缓存 item={item_id} len={len(cached[0] or '')}"
        )

    # 获取AI设置
    api_url_row = db.execute("SELECT value FROM site_settings WHERE key='ai_api_url'").fetchone()
    api_key_row = db.execute("SELECT value FROM site_settings WHERE key='ai_api_key'").fetchone()
    model_row = db.execute("SELECT value FROM site_settings WHERE key='ai_model'").fetchone()
    min_length_row = db.execute("SELECT value FROM site_settings WHERE key='ai_min_length'").fetchone()

    api_url = api_url_row[0] if api_url_row else ''
    api_key = api_key_row[0] if api_key_row else ''
    model = model_row[0] if model_row else ''
    min_length = int(min_length_row[0]) if min_length_row and min_length_row[0].isdigit() else 500

    if not api_url or not api_key or not model:
        return jsonify({"error": "AI设置不完整"}), 400

    # 提取纯文本内容
    content = item['content'] or item['summary'] or ''
    text_content = re.sub(r'<[^>]+>', '', content)
    text_content = re.sub(r'\s+', ' ', text_content).strip()

    if len(text_content) < min_length:
        return jsonify({"error": f"文章字数不足{min_length}字，无需总结"}), 400

    # 同一篇并发保护
    with _summary_inflight_lock:
        if item_id in _summary_inflight:
            return jsonify({"ok": False, "error": "正在生成中，请稍候", "retryable": True}), 429
        _summary_inflight.add(item_id)

    try:
        summary, err = _call_summary_model(api_url, api_key, model, item['title'], text_content)
        if not summary:
            logging.getLogger().warning(f"[AI] 摘要生成失败 item={item_id}: {err}")
            return jsonify({"ok": False, "error": err, "retryable": True}), 502

        now = datetime.now(timezone.utc).isoformat()
        # REPLACE 会重建行，audio_status / audio_path 随之清空，等下方后台重新合成
        db.execute("INSERT OR REPLACE INTO article_summaries (item_id, summary, created_at) VALUES (?, ?, ?)",
                   (item_id, summary, now))
        db.commit()

        # 旧音频与旧摘要不再匹配，直接删除，避免播放到过期内容
        stale_audio = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "audio_cache", f"{item_id}.wav"
        )
        try:
            if os.path.exists(stale_audio):
                os.remove(stale_audio)
        except OSError:
            logging.getLogger().warning(f"[AI] 旧音频删除失败 item={item_id}")

        # 摘要生成完成后，后台自动合成TTS音频
        def _bg_tts(iid, stxt):
            try:
                with app.app_context():
                    _do_tts_for_item(iid, stxt)
            except Exception:
                logging.getLogger().exception(f"[BG TTS] Error for item {iid}")
        threading.Thread(target=_bg_tts, args=(item_id, summary), daemon=True).start()

        return jsonify({"ok": True, "summary": summary, "cached": False, "regenerated": force})
    finally:
        with _summary_inflight_lock:
            _summary_inflight.discard(item_id)


    """更新头像和显示名"""
    username = request.json.get("username", "")
    api_key = request.headers.get("X-API-Key", "") or request.json.get("api_key", "")
    if not username or not api_key:
        return jsonify({"error": "缺少参数"}), 400

    db = get_db()
    user = db.execute("SELECT id FROM users WHERE username=? AND api_key=?", (username, api_key)).fetchone()
    if not user:
        return jsonify({"error": "认证失败"}), 401

    display_name = request.json.get("display_name", "").strip()
    avatar = request.json.get("avatar", "").strip()
    display_name = display_name if display_name else username

    db.execute("UPDATE users SET display_name=?, avatar=? WHERE id=?", (display_name, avatar, user[0]))
    db.commit()
    return jsonify({"ok": True, "display_name": display_name, "avatar": avatar})


def _voice_reference_data_url():
    """读取项目根目录的 voice_reference.wav，转成 DataURL；不存在返回空串"""
    import base64
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'voice_reference.wav')
    if not os.path.exists(path):
        return ''
    with open(path, 'rb') as f:
        b64 = base64.b64encode(f.read()).decode('utf-8')
    return "data:audio/wav;base64," + b64


def _resolve_tts_params(tts_model, tts_voice):
    """解析真正发给 API 的 (model, voice, note)。

    voiceclone 模型要求 audio.voice 必须是参考音频的 DataURL，缺参考音频时
    API 会直接回 400 Param Incorrect。这里自动降级为标准模型，保证能出声，
    并通过 note 告诉调用方发生了什么。
    """
    tts_model = tts_model or 'mimo-v2.5-tts'
    tts_voice = tts_voice or 'mimo_default'
    if 'voiceclone' in tts_model:
        ref = _voice_reference_data_url()
        if ref:
            return tts_model, ref, ''
        fallback = 'mimo-v2.5-tts' if tts_model.startswith('mimo') else tts_model
        note = '未找到 voice_reference.wav，已自动降级为标准模型 mimo-v2.5-tts'
        # 降级后音色必须是预置音色名，不能是 DataURL
        voice = tts_voice if not tts_voice.startswith('data:') else 'mimo_default'
        return fallback, voice, note
    return tts_model, tts_voice, ''


def _voice_param(tts_model, tts_voice):
    """兼容旧调用：只返回 voice 参数（voiceclone 缺参考音频时会降级）"""
    return _resolve_tts_params(tts_model, tts_voice)[1]


def _tts_endpoint(api_url):
    """归一化 TTS API 地址：兼容完整 /chat/completions 地址或 API 根地址"""
    return _chat_endpoint(api_url)


@app.route("/api/tts/speak", methods=["GET", "POST"])
def tts_speak():
    """TTS 语音合成（无需登录，RSS 阅读器本身已有登录保护）"""
    import logging
    logging.basicConfig(filename='/tmp/tts_debug.log', level=logging.INFO)
    logger = logging.getLogger()
    try:
        if request.method == "POST":
            data = request.get_json()
            if data is None:
                logger.error("TTS: get_json() returned None")
                return "Invalid JSON", 400
            text = (data.get("text") or "").strip()
        else:
            text = request.args.get("text", "").strip()
        logger.info(f"TTS request text length: {len(text) if text else 0}, text[:50]: {text[:50] if text else 'EMPTY'}")
        if not text:
            return "No text", 400
    except Exception as e:
        logger.error(f"TTS parse error: {e}")
        return str(e), 500

    # 取 TTS 配置（小米 MiMo，管理员在 AI 设置 → 语音合成 中配置）
    try:
        db = get_db()
        enabled_row = db.execute("SELECT value FROM site_settings WHERE key='tts_enabled'").fetchone()
        api_key_row = db.execute("SELECT value FROM site_settings WHERE key='tts_api_key'").fetchone()
        api_url_row = db.execute("SELECT value FROM site_settings WHERE key='tts_api_url'").fetchone()
        model_row   = db.execute("SELECT value FROM site_settings WHERE key='tts_model'").fetchone()
        voice_row   = db.execute("SELECT value FROM site_settings WHERE key='tts_voice'").fetchone()
        logger.info(f"DB query done: key_exists={bool(api_key_row)}, url_exists={bool(api_url_row)}")
        if enabled_row and enabled_row[0] == '0':
            logger.error("TTS 未开启")
            return "语音合成未开启，请在设置中启用", 400
        if not api_key_row or not api_key_row[0]:
            logger.error("TTS API Key 未配置")
            return "TTS API Key 未配置，请在设置中填写", 400
        tts_model = (model_row[0] if model_row and model_row[0] else 'mimo-v2.5-tts')
        tts_voice = (voice_row[0] if voice_row and voice_row[0] else 'mimo_default')
    except Exception as e:
        logger.error(f"TTS DB error: {type(e).__name__}: {e}")
        return str(e), 500

    import requests
    import base64
    # voiceclone 缺参考音频时自动降级，避免直接 400
    tts_model, tts_voice_param, _tts_note = _resolve_tts_params(tts_model, tts_voice)
    if _tts_note:
        logger.warning(f"[TTS] {_tts_note}")
    try:
        # 小米 MiMo TTS 通过 chat/completions 调用，audio 在 message 中
        logger.info(f"Calling MiMo API: url={api_url_row[0]}, key_len={len(api_key_row[0])}, text_len={len(text)}, model={tts_model}")
        r = requests.post(
            _tts_endpoint(api_url_row[0]),
            headers={
                "Authorization": f"Bearer {api_key_row[0]}",
                "Content-Type": "application/json"
            },
            json={
                "model": tts_model,
                "modalities": ["text", "audio"],
                "audio": {"voice": tts_voice_param, "format": "wav"},
                "messages": [
                    {"role": "user", "content": "请朗读。"},
                    {"role": "assistant", "content": text}
                ]
            },
            timeout=60  # 增加到60秒
        )
        logger.info(f"MiMo API response: status={r.status_code}, size={len(r.text)}")
        if r.status_code != 200:
            logger.error(f"MiMo API error: {r.text[:200]}")
            return f"TTS error: {r.text[:200]}", 502
        data = r.json()
        audio_b64 = data["choices"][0]["message"]["audio"]["data"]
        logger.info(f"Audio decoded: {len(audio_b64)} base64 chars")
        audio_bytes = base64.b64decode(audio_b64)
        logger.info(f"Audio bytes: {len(audio_bytes)} bytes")
        from flask import make_response
        resp = make_response(audio_bytes)
        resp.headers["Content-Type"] = "audio/wav"
        resp.headers["Content-Disposition"] = "inline; filename=tts.wav"
        return resp
    except Exception as e:
        logger.error(f"TTS API error: {type(e).__name__}: {e}")
        return str(e), 500


# ── 后台 TTS 合成（收藏触发）───────────────────────────────────────────────


def _generate_summary_for_item(item_id):
    """为指定文章生成 AI 摘要（后台用），返回摘要文本或 None。
    只有通过质量校验的摘要才会落库，失败不留脏数据。"""
    db = get_db()
    item = db.execute(
        "SELECT id, title, content, summary FROM items WHERE id=?", (item_id,)
    ).fetchone()
    if not item:
        return None
    content = item["content"] or item["summary"] or ""
    text_content = re.sub(r'<[^>]+>', '', content)
    text_content = re.sub(r'\s+', ' ', text_content).strip()
    if len(text_content) < 500:
        return None

    api_url_row = db.execute("SELECT value FROM site_settings WHERE key='ai_api_url'").fetchone()
    api_key_row = db.execute("SELECT value FROM site_settings WHERE key='ai_api_key'").fetchone()
    model_row = db.execute("SELECT value FROM site_settings WHERE key='ai_model'").fetchone()
    if not api_url_row or not api_key_row or not model_row:
        return None

    summary, err = _call_summary_model(
        api_url_row[0], api_key_row[0], model_row[0], item["title"], text_content
    )
    if not summary:
        logging.getLogger().error(f"[BG] 摘要生成失败 item={item_id}: {err}")
        return None

    now = datetime.now(timezone.utc).isoformat()
    db.execute("INSERT OR REPLACE INTO article_summaries (item_id, summary, created_at) VALUES (?, ?, ?)",
               (item_id, summary, now))
    db.commit()
    return summary


def _do_tts_for_item(item_id, summary_text=None):
    """调用 MiMo TTS 合成音频，保存到本地文件"""
    import logging
    import requests
    import base64
    import os
    logger = logging.getLogger()
    db = get_db()

    if summary_text is None:
        row = db.execute("SELECT summary FROM article_summaries WHERE item_id=?", (item_id,)).fetchone()
        if not row or not row[0]:
            logger.error(f"[TTS] No summary for item {item_id}")
            db.execute("UPDATE article_summaries SET audio_status='error' WHERE item_id=?", (item_id,))
            db.commit()
            return
        summary_text = row[0]

    enabled_row = db.execute("SELECT value FROM site_settings WHERE key='tts_enabled'").fetchone()
    api_key_row = db.execute("SELECT value FROM site_settings WHERE key='tts_api_key'").fetchone()
    api_url_row = db.execute("SELECT value FROM site_settings WHERE key='tts_api_url'").fetchone()
    model_row   = db.execute("SELECT value FROM site_settings WHERE key='tts_model'").fetchone()
    voice_row   = db.execute("SELECT value FROM site_settings WHERE key='tts_voice'").fetchone()
    if (enabled_row and enabled_row[0] == '0') or not api_key_row or not api_key_row[0] or not api_url_row or not api_url_row[0]:
        logger.error(f"[TTS] API not configured or disabled for item {item_id}")
        db.execute("UPDATE article_summaries SET audio_status='error' WHERE item_id=?", (item_id,))
        db.commit()
        return
    tts_model = (model_row[0] if model_row and model_row[0] else 'mimo-v2.5-tts')
    tts_voice = (voice_row[0] if voice_row and voice_row[0] else 'mimo_default')

    # voiceclone 缺参考音频时自动降级，避免直接 400
    tts_model, tts_voice_param, _tts_note = _resolve_tts_params(tts_model, tts_voice)
    if _tts_note:
        logger.warning(f"[TTS] item {item_id}: {_tts_note}")

    try:
        r = requests.post(
            _tts_endpoint(api_url_row[0]),
            headers={"Authorization": f"Bearer {api_key_row[0]}", "Content-Type": "application/json"},
            json={"model": tts_model,
                  "modalities": ["text", "audio"],
                  "audio": {"voice": tts_voice_param, "format": "wav"},
                  "messages": [{"role": "user", "content": "请朗读。"}, {"role": "assistant", "content": summary_text}]},
            timeout=60
        )
        if r.status_code != 200:
            logger.error(f"[TTS] API error for item {item_id}: {r.text[:200]}")
            db.execute("UPDATE article_summaries SET audio_status='error' WHERE item_id=?", (item_id,))
            db.commit()
            return
        data = r.json()
        audio_b64 = data["choices"][0]["message"]["audio"]["data"]
        audio_bytes = base64.b64decode(audio_b64)

        # 保存到本地文件
        audio_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audio_cache")
        os.makedirs(audio_dir, exist_ok=True)
        audio_path = os.path.join(audio_dir, f"{item_id}.wav")
        with open(audio_path, "wb") as f:
            f.write(audio_bytes)

        db.execute("UPDATE article_summaries SET audio_status='ready', audio_path=? WHERE item_id=?", (audio_path, item_id))
        db.commit()
        logger.info(f"[TTS] Success for item {item_id}: {len(audio_bytes)} bytes")
    except Exception as e:
        logger.error(f"[TTS] Failed for item {item_id}: {e}")
        db.execute("UPDATE article_summaries SET audio_status='error' WHERE item_id=?", (item_id,))
        db.commit()


def _ensure_summary_and_tts(item_id):
    """后台任务：确保摘要存在，然后合成 TTS。如果已有 ready 音频则跳过。"""
    import logging
    logger = logging.getLogger()
    logger.info(f"[BG] Starting background task for item {item_id}")
    db = get_db()
    # 快速检查：如果已有 ready 音频且文件存在，直接跳过
    existing = db.execute("SELECT audio_status, audio_path FROM article_summaries WHERE item_id=?", (item_id,)).fetchone()
    if existing and existing[0] == 'ready' and existing[1] and os.path.exists(existing[1]):
        logger.info(f"[BG] Item {item_id} already has ready audio, skipping TTS")
        return
    row = db.execute("SELECT summary FROM article_summaries WHERE item_id=?", (item_id,)).fetchone()
    if not row or not row[0]:
        summary_text = _generate_summary_for_item(item_id)
        if not summary_text:
            # 生成失败：不写空摘要行，避免下次被误判为"已有摘要"而永远拿不到内容
            logger.error(f"[BG] Could not generate summary for item {item_id}")
            return
    else:
        summary_text = row[0]
    # 先标记 pending，让前端显示加载状态
    db.execute("UPDATE article_summaries SET audio_status='pending' WHERE item_id=?", (item_id,))
    db.commit()
    _do_tts_for_item(item_id, summary_text)


@app.route("/api/items/<int:item_id>/audio", methods=["GET"])
def serve_item_audio(item_id):
    """返回已缓存的音频文件（无需登录，RSS 阅读器本身已有登录保护）"""
    db = get_db()
    row = db.execute("SELECT audio_status, audio_path FROM article_summaries WHERE item_id=?", (item_id,)).fetchone()
    if not row or not row[0]:
        return "No audio", 404
    status, audio_path = row[0], row[1]
    if status != "ready" or not audio_path or not os.path.exists(audio_path):
        return f"Audio not ready (status={status})", 404
    return send_file(
        audio_path,
        mimetype="audio/wav",
        as_attachment=False,
        download_name=f"audio_{item_id}.wav",
        conditional=True,
    )


@app.route("/api/items/<int:item_id>/tts", methods=["POST"])
def trigger_tts(item_id):
    """手动触发TTS合成（前端无缓存时调用），后台执行并保存音频文件"""
    import threading
    import logging
    logger = logging.getLogger()

    # 检查是否已有缓存
    db = get_db()
    row = db.execute("SELECT audio_status, audio_path FROM article_summaries WHERE item_id=?", (item_id,)).fetchone()
    if row and row[0] == 'ready' and row[1] and os.path.exists(row[1]):
        return jsonify({"ok": True, "status": "ready"})

    # 获取摘要文本
    summary_row = db.execute("SELECT summary FROM article_summaries WHERE item_id=?", (item_id,)).fetchone()
    if not summary_row or not summary_row[0]:
        return jsonify({"ok": False, "error": "无摘要，请先生成AI摘要"}), 400

    # 标记pending
    if not row:
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT OR REPLACE INTO article_summaries (item_id, summary, audio_status, created_at) VALUES (?, ?, 'pending', ?)",
                   (item_id, summary_row[0], now))
    else:
        db.execute("UPDATE article_summaries SET audio_status='pending' WHERE item_id=?", (item_id,))
    db.commit()

    # 后台合成
    def _bg(iid):
        try:
            with app.app_context():
                _do_tts_for_item(iid)
        except Exception:
            logger.exception(f"[TTS] Error for item {iid}")
    threading.Thread(target=_bg, args=(item_id,), daemon=True).start()

    return jsonify({"ok": True, "status": "pending"})


@app.route("/api/ai/summary-status/<int:item_id>", methods=["GET"])
def get_summary_status(item_id):
    """检查文章是否有缓存的AI摘要"""
    user_id = _current_user_id()
    if not user_id:
        return jsonify({"error": "未登录"}), 401
    
    db = get_db()
    cached = db.execute("SELECT summary FROM article_summaries WHERE item_id=?", (item_id,)).fetchone()

    # 空/过短/拒答的历史缓存视为没有摘要，让前端重新触发
    if cached and _summary_issue(cached[0]) is None:
        return jsonify({"ok": True, "has_summary": True, "summary": cached[0]})
    else:
        return jsonify({"ok": True, "has_summary": False})


@app.route("/api/user/me", methods=["GET"])
def get_me():
    """获取当前用户信息"""
    api_key = request.headers.get("X-API-Key", "")
    if not api_key:
        return jsonify({"error": "未登录"}), 401

    db = get_db()
    user = db.execute("SELECT id, username, display_name, avatar, created_at, COALESCE(default_view,'list'), COALESCE(open_registration,0) FROM users WHERE api_key=?", (api_key,)).fetchone()
    if not user:
        return jsonify({"error": "用户不存在"}), 404

    return jsonify({
        "id": user[0], "username": user[1],
        "display_name": user[2] or user[1],
        "avatar": user[3] or "",
        "created_at": user[4],
        "default_view": user[5] if len(user) > 5 else "list",
        "open_registration": bool(user[6] if len(user) > 6 else 0),
        "is_admin": _is_admin(db, user[0])
    })

@app.route("/api/auth/change-password", methods=["POST"])
def change_password():
    """修改密码"""
    username = request.json.get("username", "").strip().lower()
    old_password = request.json.get("old_password", "")
    new_password = request.json.get("new_password", "")
    if not all([username, old_password, new_password]):
        return jsonify({"error": "参数不完整"}), 400

    old_md5 = hashlib.md5(old_password.encode()).hexdigest()
    db = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE username=? AND password_md5=?",
        (username, old_md5)
    ).fetchone()
    if not user:
        return jsonify({"error": "原密码错误"}), 401

    new_md5 = hashlib.md5(new_password.encode()).hexdigest()
    new_api_key = hashlib.md5(f"{username}:{new_password}".encode()).hexdigest()
    db.execute(
        "UPDATE users SET password_md5=?, api_key=? WHERE id=?",
        (new_md5, new_api_key, user["id"])
    )
    db.commit()
    return jsonify({"ok": True, "api_key": new_api_key})



@app.route("/api/user/avatar", methods=["POST"])
def upload_avatar():
    """上传头像"""
    if "avatar" not in request.files:
        return jsonify({"error": "没有文件"}), 400
    file = request.files["avatar"]
    if file.filename == "":
        return jsonify({"error": "没有选择文件"}), 400
    
    username = request.form.get("username", "").strip().lower()
    api_key = request.form.get("api_key", "")
    
    # Verify auth
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? AND api_key=?", (username, api_key)).fetchone()
    if not user:
        return jsonify({"error": "认证失败"}), 401
    
    # Save file
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
        return jsonify({"error": "不支持的图片格式"}), 400
    
    filename = secure_filename(f"{username}{ext}")
    filepath = os.path.join(app.root_path, "static", "avatars", filename)
    file.save(filepath)
    
    avatar_url = f"/static/avatars/{filename}"
    db.execute("UPDATE users SET avatar=? WHERE id=?", (avatar_url, user["id"]))
    db.commit()
    
    return jsonify({"ok": True, "avatar": avatar_url})

# ── Fever API ────────────────────────────────────────────────────
# ── 繁简转换 API ─────────────────────────────────────────────────────

@app.route("/api/translate", methods=["POST"])
def api_translate():
    """繁<→简转换 API（不存库，按需转换）"""
    data = request.get_json()
    text = data.get("text", "")
    direction = data.get("direction", "t2s")  # t2s 或 s2t
    if not text:
        return jsonify({"result": ""})
    target = "zh-cn" if direction == "t2s" else "zh-hant"
    return jsonify({"result": zhconv.convert(text, target)})


# ── OPML 导入导出 ────────────────────────────────────────────────────

@app.route("/api/opml/export", methods=["GET"])
def opml_export():
    """导出 OPML 2.0 文件，涵盖所有订阅源与分组"""
    db = get_db()
    groups  = [_row(r) for r in db.execute("SELECT * FROM groups ORDER BY sort_order, id").fetchall()]
    feeds   = [_row(r) for r in db.execute("SELECT * FROM feeds ORDER BY title, url").fetchall()]

    def escape_xml(s):
        if not s:
            return ""
        return (str(s)
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
                .replace('"', "&quot;")
                .replace("'", "&apos;"))

    now = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<opml version="2.0">',
        '  <head>',
        '    <title>階上悦读 — 订阅导出</title>',
        '    <dateCreated>' + now + '</dateCreated>',
        '    <dateModified>' + now + '</dateModified>',
        '  </head>',
        '  <body>',
    ]

    # 按分组输出 outline
    for group in groups:
        group_feeds = [f for f in feeds if f["group_id"] == group["id"]]
        if not group_feeds:
            continue
        lines.append(f'    <outline text="{escape_xml(group["name"])}" title="{escape_xml(group["name"])}">')
        for f in group_feeds:
            title = f["title"] or f["url"]
            lines.append(
                f'      <outline type="rss" text="{escape_xml(title)}" '
                f'title="{escape_xml(title)}" '
                f'xmlUrl="{escape_xml(f["url"])}" '
                f'htmlUrl="{escape_xml(f.get("site_url") or "")}"/>'
            )
        lines.append('    </outline>')

    # 未分组 feed
    ungrouped = [f for f in feeds if not f["group_id"]]
    for f in ungrouped:
        title = f["title"] or f["url"]
        lines.append(
            f'    <outline type="rss" text="{escape_xml(title)}" '
            f'title="{escape_xml(title)}" '
            f'xmlUrl="{escape_xml(f["url"])}" '
            f'htmlUrl="{escape_xml(f.get("site_url") or "")}"/>'
        )

    lines += ['  </body>', '</opml>']

    response = app.make_response('\n'.join(lines))
    response.headers['Content-Type']        = 'application/xml; charset=utf-8'
    response.headers['Content-Disposition'] = 'attachment; filename=upstairs-rss.opml'
    return response


@app.route("/api/opml/import", methods=["POST"])
def opml_import():
    """解析 OPML 并批量导入订阅源（按需创建分组）"""
    xml_data = None

    # 支持 raw XML body 或 multipart file
    if request.content_type and 'application/xml' in request.content_type:
        xml_data = request.get_data(as_text=True)
    elif 'file' in request.files:
        xml_data = request.files['file'].read().decode('utf-8', errors='replace')
    else:
        data = request.get_json(silent=True)
        if data and 'xml' in data:
            xml_data = data['xml']

    if not xml_data:
        return jsonify({"error": "No OPML data provided"}), 400

    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError as e:
        return jsonify({"error": f"XML 解析失败: {e}"}), 400

    db = get_db()
    imported = 0
    skipped  = 0
    errors   = []

    def ensure_group(name):
        row = db.execute("SELECT id FROM groups WHERE name=?", (name,)).fetchone()
        if row:
            return row[0]
        now = datetime.now(timezone.utc).isoformat()
        max_order = db.execute("SELECT MAX(sort_order) FROM groups").fetchone()[0] or 0
        cur = db.execute("INSERT INTO groups (name, sort_order, created_at) VALUES (?, ?, ?)",
                         (name, max_order + 1, now))
        db.commit()
        return cur.lastrowid

    def parse_outlines(outlines, group_name=None):
        nonlocal imported, skipped, errors
        for outline in outlines:
            # 嵌套的 outline → 分组
            children = list(outline)
            if children:  # 含有子节点，视作分组
                node_text  = outline.get('text') or outline.get('title') or ''
                node_title = outline.get('title') or ''
                grp = ensure_group(node_text or node_title)
                parse_outlines(children, grp)
                continue

            # 单个 feed outline
            xml_url  = outline.get('xmlUrl') or outline.get('xmlurl')
            if not xml_url:
                continue

            existing = db.execute("SELECT id FROM feeds WHERE url=?", (xml_url,)).fetchone()
            if existing:
                skipped += 1
                continue

            text    = outline.get('text') or outline.get('title') or xml_url
            html_url = outline.get('htmlUrl') or outline.get('htmlurl') or ''
            gid     = group_name  # int or None

            try:
                data = fetch_feed(xml_url)
            except Exception as e:
                errors.append(f"抓取失败 {xml_url}: {e}")
                data = {
                    "title":       text,
                    "description": "",
                    "icon_url":    "",
                    "site_url":    html_url,
                    "entries":     [],
                }

            now   = datetime.now(timezone.utc).isoformat()
            cur   = db.execute(
                "INSERT INTO feeds (url, title, description, icon_url, site_url, group_id, added_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (xml_url, data["title"], data["description"], data["icon_url"],
                 data["site_url"] or html_url, gid, now, now)
            )
            feed_id = cur.lastrowid

            for item in data["entries"]:
                pub_ts = int(_parse_rfc_time(item.get("published", "")).timestamp())
                db.execute("""
                    INSERT OR IGNORE INTO items
                    (feed_id, guid, title, link, author, content, summary, published, fetched_at, created_on_time)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (feed_id, item["guid"], item["title"], item["link"],
                      item["author"], item["content"], item["summary"],
                      item["published"], now, pub_ts))

            imported += 1

    body = root.find('.//body') or root
    parse_outlines(list(body))
    db.commit()

    return jsonify({
        "ok":       True,
        "imported": imported,
        "skipped":  skipped,
        "errors":   errors,
    })


# Fever API 协议：https://feedafever.com/api

FEVER_SECRET = "fever-secret-key"  # 可改为配置文件


def fever_auth(api_key: str) -> dict:
    """验证 Fever API key，返回用户信息或 None"""
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE api_key=?", (api_key,)).fetchone()
    return dict(user) if user else None


def fever_auth_basic() -> dict:
    """验证 HTTP Basic Auth，返回用户信息或 None
    兼容两种格式：
    1. Authorization: Basic base64(username:api_key) — api_key 已是 md5 哈希
    2. Authorization: Basic base64(username:password) — 需计算 md5(username:password)
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Basic "):
        return None
    try:
        import base64
        decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
        username, secret = decoded.split(":", 1)
        db = get_db()
        # 先尝试直接匹配 api_key（API Key 模式）
        user = db.execute("SELECT * FROM users WHERE username=? AND api_key=?",
                          (username, secret)).fetchone()
        if user:
            return dict(user)
        # 再尝试 md5(username:secret) 匹配（原始密码模式）
        computed_key = hashlib.md5(f"{username}:{secret}".encode()).hexdigest()
        user = db.execute("SELECT * FROM users WHERE username=? AND api_key=?",
                          (username, computed_key)).fetchone()
        return dict(user) if user else None
    except Exception:
        return None


@app.route("/fever", methods=["GET", "POST"], strict_slashes=False)
def fever_endpoint():
    """
    Fever API 统一端点
    请求格式：/fever?api_key=xxx[&feeds][&groups][&items][&unread_item_ids]...
    """
    # 支持三种认证方式：
    # 1. URL 参数 api_key
    # 2. POST body: api_key
    # 3. HTTP Basic Auth: Authorization: Basic base64(username:api_key)
    print(f"[FEVER] {request.method} {request.url} args={dict(request.args)} form={dict(request.form)} headers_auth={request.headers.get('Authorization','NONE')[:50]}")
    api_key = request.args.get("api_key") or request.form.get("api_key") or ""
    if api_key:
        user = fever_auth(api_key)
        print(f"[FEVER] api_key auth: key={api_key[:8]}... user={'found' if user else 'NOT FOUND'}")
    else:
        user = fever_auth_basic()
        print(f"[FEVER] basic auth: user={'found' if user else 'NOT FOUND'}")
    if not user:
        print(f"[FEVER] AUTH FAILED")
        return jsonify({"auth": 0})

    result = {"api_version": 3, "auth": 1}

    # 获取最后刷新时间
    db = get_db()
    last_refresh = db.execute("SELECT MAX(updated_at) FROM feeds").fetchone()[0]
    result["last_refresh_on_time"] = int(datetime.fromisoformat(last_refresh).timestamp()) if last_refresh else 0

    # feeds
    # feeds - always include for Reeder compatibility
    feeds = db.execute("SELECT id, title, custom_title, url, icon_url, site_url, updated_at FROM feeds").fetchall()
    result["feeds"] = [{"id": f["id"], "title": f["custom_title"] or f["title"] or f["url"], "url": f["url"], "site_url": f["site_url"] or "", "is_spark": 0, "last_updated_on_time": int(datetime.fromisoformat(f["updated_at"]).timestamp()) if f["updated_at"] else 0} for f in feeds]

    # feeds_groups - Fever API format: one object per group with comma-separated feed_ids
    fg_rows = db.execute(
        "SELECT group_id, GROUP_CONCAT(id) as feed_ids FROM feeds WHERE group_id IS NOT NULL GROUP BY group_id"
    ).fetchall()
    result["feeds_groups"] = [{"group_id": fg["group_id"], "feed_ids": fg["feed_ids"]} for fg in fg_rows]

    # groups - always include for Reeder compatibility
    groups = db.execute("""
        SELECT g.id, g.name,
               COUNT(f.id) as feeds_count
        FROM groups g
        LEFT JOIN feeds f ON f.group_id = g.id
        GROUP BY g.id
        ORDER BY g.sort_order, g.id
    """).fetchall()
    result["groups"] = [{"id": g["id"], "title": g["name"], "feeds_count": g["feeds_count"]} for g in groups]

    # favicons
    if "favicons" in request.args or "favicons" in request.form:
        feeds = db.execute("SELECT id, icon_url FROM feeds").fetchall()
        result["favicons"] = [{"id": f["id"], "data": f["icon_url"] or ""} for f in feeds]

    # items
    if "items" in request.args or "items" in request.form:
        since_id = request.args.get("since_id", request.form.get("since_id", 0), type=int)
        max_id = request.args.get("max_id", request.form.get("max_id", 0), type=int)
        with_ids = request.args.get("with_ids", request.form.get("with_ids", ""))

        sql = "SELECT i.*, COALESCE(ui.is_read, i.is_read) AS user_is_read, COALESCE(ui.is_starred, i.is_starred) AS user_is_starred FROM items i LEFT JOIN user_items ui ON ui.user_id=? AND ui.item_id=i.id WHERE 1=1"
        args = [user["id"]]
        if since_id:
            sql += " AND i.id > ?"
            args.append(since_id)
        if max_id:
            sql += " AND i.id < ?"
            args.append(max_id)
        if with_ids:
            ids = [int(x) for x in with_ids.split(",") if x.strip().isdigit()]
            if ids:
                sql += f" AND i.id IN ({','.join('?'*len(ids))})"
                args.extend(ids)
        sql += " ORDER BY i.id DESC LIMIT 50"

        items = db.execute(sql, args).fetchall()
        result["items"] = [
            {
                "id": item["id"],
                "feed_id": item["feed_id"],
                "title": item["title"],
                "url": item["link"],
                "author": item["author"],
                "html": item["content"],
                "created_on_time": item["created_on_time"] or 0,
                "is_read": item["user_is_read"],
                "is_saved": item["user_is_starred"],
            }
            for item in items
        ]

    # unread_item_ids - only when requested
    if "unread_item_ids" in request.args or "unread_item_ids" in request.form:
        unread_ids = db.execute("SELECT i.id FROM items i LEFT JOIN user_items ui ON ui.user_id=? AND ui.item_id=i.id WHERE COALESCE(ui.is_read, i.is_read)=0", (user["id"],)).fetchall()
        result["unread_item_ids"] = ",".join(str(r[0]) for r in unread_ids)

    # saved_item_ids - only when requested
    if "saved_item_ids" in request.args or "saved_item_ids" in request.form:
        saved_ids = db.execute("SELECT i.id FROM items i LEFT JOIN user_items ui ON ui.user_id=? AND ui.item_id=i.id WHERE COALESCE(ui.is_starred, i.is_starred)=1", (user["id"],)).fetchall()
        result["saved_item_ids"] = ",".join(str(r[0]) for r in saved_ids)

    # 标记操作
    mark = request.args.get("mark", request.form.get("mark"))
    as_what = request.args.get("as", request.form.get("as"))
    item_id = request.args.get("id", request.form.get("id", ""))
    before = request.args.get("before", request.form.get("before", ""))

    if mark and as_what and item_id:
        uid = user["id"]
        if mark == "item":
            iid = int(item_id)
            _ensure_user_item(db, uid, iid)
            if as_what == "read":
                db.execute("UPDATE user_items SET is_read=1 WHERE user_id=? AND item_id=?", (uid, iid))
            elif as_what == "unread":
                db.execute("UPDATE user_items SET is_read=0 WHERE user_id=? AND item_id=?", (uid, iid))
            elif as_what == "saved":
                db.execute("UPDATE user_items SET is_starred=1 WHERE user_id=? AND item_id=?", (uid, iid))
            elif as_what == "unsaved":
                db.execute("UPDATE user_items SET is_starred=0 WHERE user_id=? AND item_id=?", (uid, iid))
            db.commit()
        elif mark == "feed":
            if as_what == "read":
                feed_items = db.execute("SELECT id FROM items WHERE feed_id=?", (int(item_id),)).fetchall()
                for fi in feed_items:
                    _ensure_user_item(db, uid, fi[0])
                db.execute("UPDATE user_items SET is_read=1 WHERE user_id=? AND item_id IN (SELECT id FROM items WHERE feed_id=?)", (uid, int(item_id)))
                db.commit()
        elif mark == "group":
            if as_what == "read":
                group_items = db.execute("SELECT i.id FROM items i JOIN feeds f ON f.id=i.feed_id WHERE f.group_id=?", (int(item_id),)).fetchall()
                for gi in group_items:
                    _ensure_user_item(db, uid, gi[0])
                db.execute("UPDATE user_items SET is_read=1 WHERE user_id=? AND item_id IN (SELECT i.id FROM items i JOIN feeds f ON f.id=i.feed_id WHERE f.group_id=?)", (uid, int(item_id)))
                db.commit()

    return jsonify(result)


# ── 启动 ───────────────────────────────────────────────────────

if __name__ == "__main__":
    init_db()
    # 主线程测试查询
    print("[debug] 主线程测试查询...")
    try:
        db = sqlite3.connect(DB_NAME)
        feeds = db.execute("SELECT COUNT(*) FROM feeds").fetchone()
        db.close()
        print(f"[debug] 主线程查询成功: {feeds[0]} 个订阅源")
    except Exception as e:
        print(f"[debug] 主线程查询失败: {e}")
    # 启动定时刷新守护线程
    refresh_thread = Thread(target=_auto_refresh_all, daemon=True)
    refresh_thread.start()
    print("RSS Reader Demo started at http://localhost:5321")
    print(f"[debug] 刷新线程已启动: {refresh_thread.is_alive()}")
    # threaded=True：Werkzeug 默认单线程，一个页面的静态资源 + 多个接口会排队串行，
    # 首屏因此多等好几秒。多线程后并发处理，长任务（AI 总结/TTS）也不会堵住页面。
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5321)), debug=False, threaded=True)
