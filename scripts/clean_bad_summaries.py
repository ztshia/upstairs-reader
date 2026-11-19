# -*- coding: utf-8 -*-
"""清理 article_summaries 中的无效摘要（空串 / 过短 / 模型拒答话术）。

这些都是历史版本「无条件缓存」留下的脏数据：命中缓存后前端永远拿到空盒子，
用户点多少次都刷不出来。删除后文章恢复为「未总结」，可重新生成。

用法：
    python scripts/clean_bad_summaries.py            # 只扫描，列出将要删除的行
    python scripts/clean_bad_summaries.py --apply    # 备份数据库后执行删除
    python scripts/clean_bad_summaries.py --apply --db /data/rss.db
"""

import argparse
import os
import re
import shutil
import sqlite3
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.environ.get("DB_PATH", os.path.join(ROOT, "data", "rss.db"))
AUDIO_DIR = os.path.join(ROOT, "audio_cache")

MIN_CHARS = 60
REFUSAL_MARKERS = (
    "无法给到相关内容", "无法提供相关内容", "我无法提供", "抱歉，我无法", "作为一个AI",
)


def is_bad(summary):
    """返回 (是否无效, 原因)"""
    body = re.sub(r"\s+", "", summary or "")
    if not body:
        return True, "空摘要"
    if len(body) < MIN_CHARS:
        return True, f"过短({len(body)}字)"
    if any(m in body for m in REFUSAL_MARKERS):
        return True, "模型拒答"
    return False, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB, help="数据库路径")
    ap.add_argument("--apply", action="store_true", help="实际执行删除（默认仅扫描）")
    args = ap.parse_args()

    if not os.path.exists(args.db):
        print(f"找不到数据库: {args.db}")
        return 1

    conn = sqlite3.connect(args.db)
    rows = conn.execute(
        """SELECT s.item_id, s.summary, i.title
             FROM article_summaries s
             LEFT JOIN items i ON i.id = s.item_id"""
    ).fetchall()

    bad = []
    for item_id, summary, title in rows:
        invalid, reason = is_bad(summary)
        if invalid:
            bad.append((item_id, reason, (title or "(无标题)")[:40], len(summary or "")))

    print(f"共 {len(rows)} 条摘要，无效 {len(bad)} 条")
    for item_id, reason, title, length in bad:
        print(f"  - item={item_id} [{reason}, 原始长度 {length}] {title}")

    if not bad:
        print("无需清理")
        return 0

    if not args.apply:
        print("\n以上为扫描结果。加 --apply 执行删除（会先备份数据库）。")
        return 0

    backup = f"{args.db}.bak-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    shutil.copy2(args.db, backup)
    print(f"\n已备份数据库 -> {backup}")

    removed_audio = 0
    for item_id, _reason, _title, _length in bad:
        conn.execute("DELETE FROM article_summaries WHERE item_id=?", (item_id,))
        audio = os.path.join(AUDIO_DIR, f"{item_id}.wav")
        if os.path.exists(audio):
            try:
                os.remove(audio)
                removed_audio += 1
            except OSError as e:
                print(f"  音频删除失败 {audio}: {e}")
    conn.commit()
    conn.close()

    print(f"已删除 {len(bad)} 条无效摘要，清理音频文件 {removed_audio} 个")
    print("重启服务后，这些文章再次点击 AI 总结即可重新生成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
