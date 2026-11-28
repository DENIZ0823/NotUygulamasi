"""Not alarmlarının SQLite veritabanı katmanı.

Mantık:
- Her not, haftanın günlerine göre bir veya birden fazla hatırlatma saatine sahiptir.
- Saati gelen not "aktif" olur ve bildirimi gönderilir.
- Kullanıcı notu "Okudum" diyene kadar aktif kalır (bildirim silinmez).
- "Okudum" sadece o anki bildirimi kapatır; plan devam eder, bir sonraki saatte tekrar hatırlatılır.
- "Sil" notu tamamen kaldırır.

Bu modül hem uygulama hem de Android arka plan servisi tarafından kullanılır,
bu yüzden Kivy'ye bağımlı değildir.
"""

import os
import json
import sqlite3
import datetime
from contextlib import closing

DAYS = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]  # datetime.weekday() sırası

# Servis birkaç dakika uyutulsa bile (Android Doze) kaçan hatırlatmaları yakalamak için
# geriye doğru bakılan süre.
LOOKBACK_MINUTES = 15

SCHEMA_VERSION = 2


def get_data_dir():
    """Veritabanı ve eklerin tutulacağı klasör."""
    android_private = os.environ.get("ANDROID_PRIVATE")  # p4a: uygulama ve servis için aynı
    if android_private:
        return android_private
    return os.path.dirname(os.path.abspath(__file__))


def get_db_path():
    return os.path.join(get_data_dir(), "notes.db")


def get_attachments_dir():
    path = os.path.join(get_data_dir(), "attachments")
    os.makedirs(path, exist_ok=True)
    return path


def _connect():
    conn = sqlite3.connect(get_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with closing(_connect()) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_name TEXT NOT NULL,
                topic_title TEXT NOT NULL,
                content TEXT NOT NULL,
                file_path TEXT,                -- Eski sürümden kalma (tek ek), artık attachments_json
                schedule_json TEXT NOT NULL,   -- Örn: {"Pzt": ["09:00", "14:00"], "Sal": ["10:30"]}
                last_triggered_date TEXT,      -- Son tetiklenen saat: "YYYY-MM-DD HH:MM"
                is_active_notification INTEGER DEFAULT 0,
                is_read INTEGER DEFAULT 0,     -- Eski sürümden kalma, artık kullanılmıyor
                attachments_json TEXT NOT NULL DEFAULT '[]'  -- Ek dosyaların yolları (liste)
            )
        """)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(notes)")}
        if "attachments_json" not in columns:
            conn.execute("ALTER TABLE notes ADD COLUMN attachments_json TEXT NOT NULL DEFAULT '[]'")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            # Eski sürümde "silme" notu is_read=1 yapıyordu. Bunlar kullanıcının sildiği notlar.
            conn.execute("DELETE FROM notes WHERE is_read = 1")
        if version < 2:
            # Tek dosyalık eski eki yeni listeye taşı
            for row in conn.execute("SELECT id, file_path FROM notes WHERE file_path IS NOT NULL AND file_path != ''").fetchall():
                conn.execute("UPDATE notes SET attachments_json = ?, file_path = '' WHERE id = ?",
                             (json.dumps([row[1]], ensure_ascii=False), row[0]))
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _row_to_dict(row):
    note = dict(row)
    try:
        note["schedule"] = json.loads(note.get("schedule_json") or "{}")
    except (ValueError, TypeError):
        note["schedule"] = {}
    note["is_active"] = bool(note.get("is_active_notification"))
    try:
        note["attachments"] = [p for p in json.loads(note.get("attachments_json") or "[]") if p]
    except (ValueError, TypeError):
        note["attachments"] = []
    return note


def _attachments_json(attachments):
    seen, clean = set(), []
    for path in attachments or []:
        if path and path not in seen:
            seen.add(path)
            clean.append(path)
    return json.dumps(clean, ensure_ascii=False)


def _clean_schedule(schedule_dict):
    clean = {}
    for day in DAYS:
        times = sorted(set(schedule_dict.get(day, [])))
        if times:
            clean[day] = times
    return clean


def add_note(course_name, topic_title, content, attachments, schedule_dict):
    """Yeni not ekler ve id'sini döndürür. attachments: dosya yollarının listesi."""
    schedule_json = json.dumps(_clean_schedule(schedule_dict), ensure_ascii=False)
    with closing(_connect()) as conn, conn:
        cur = conn.execute("""
            INSERT INTO notes (course_name, topic_title, content, file_path, schedule_json,
                               last_triggered_date, is_active_notification, is_read, attachments_json)
            VALUES (?, ?, ?, '', ?, '', 0, 0, ?)
        """, (course_name, topic_title, content, schedule_json, _attachments_json(attachments)))
        return cur.lastrowid


def update_note(note_id, course_name, topic_title, content, attachments, schedule_dict):
    """Notu günceller. Listeden çıkarılan ve uygulamanın kendi klasöründe olan ekler silinir."""
    old = get_note(note_id)
    schedule_json = json.dumps(_clean_schedule(schedule_dict), ensure_ascii=False)
    with closing(_connect()) as conn, conn:
        conn.execute("""
            UPDATE notes
            SET course_name = ?, topic_title = ?, content = ?, schedule_json = ?, attachments_json = ?
            WHERE id = ?
        """, (course_name, topic_title, content, schedule_json, _attachments_json(attachments), note_id))
    if old:
        for path in set(old["attachments"]) - set(attachments or []):
            remove_owned_attachment(path)


def get_note(note_id):
    with closing(_connect()) as conn:
        row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    return _row_to_dict(row) if row else None


def get_all_notes():
    """Tüm notlar; aktif (okunmamış bildirimi olan) notlar en üstte."""
    with closing(_connect()) as conn:
        rows = conn.execute("""
            SELECT * FROM notes
            ORDER BY is_active_notification DESC, course_name COLLATE NOCASE, topic_title COLLATE NOCASE
        """).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_active_notes():
    """Bildirimi gönderilmiş ama henüz okunmamış notlar."""
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT * FROM notes WHERE is_active_notification = 1").fetchall()
    return [_row_to_dict(r) for r in rows]


def _latest_slot(schedule, now, lookback_minutes=LOOKBACK_MINUTES):
    """(now - lookback, now] aralığına düşen en son planlı saati "YYYY-MM-DD HH:MM" olarak döndürür."""
    now = now.replace(second=0, microsecond=0)
    for minutes_ago in range(lookback_minutes + 1):
        moment = now - datetime.timedelta(minutes=minutes_ago)
        day = DAYS[moment.weekday()]
        if moment.strftime("%H:%M") in schedule.get(day, []):
            return moment.strftime("%Y-%m-%d %H:%M")
    return None


def get_due_alarms(now=None):
    """Saati gelmiş ve bu saat için henüz tetiklenmemiş notları döndürür.

    Her eleman: (note_dict, slot_tag). Tetikledikten sonra mark_as_triggered(id, slot_tag) çağrılmalı.
    """
    now = now or datetime.datetime.now()
    due = []
    for note in get_all_notes():
        slot = _latest_slot(note["schedule"], now)
        if slot and slot > (note.get("last_triggered_date") or ""):
            due.append((note, slot))
    return due


def mark_as_triggered(note_id, slot_tag):
    with closing(_connect()) as conn, conn:
        conn.execute("""
            UPDATE notes SET last_triggered_date = ?, is_active_notification = 1 WHERE id = ?
        """, (slot_tag, note_id))


def mark_as_read(note_id):
    """Bildirimi kapatır. Not ve hatırlatma planı durur, sonraki saatte yine hatırlatılır."""
    with closing(_connect()) as conn, conn:
        conn.execute("UPDATE notes SET is_active_notification = 0 WHERE id = ?", (note_id,))


def delete_note(note_id):
    """Notu tamamen siler. Uygulama klasörüne kopyalanmış ekleri de siler."""
    note = get_note(note_id)
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    if note:
        for path in note["attachments"]:
            remove_owned_attachment(path)


def remove_owned_attachment(file_path):
    """Sadece uygulamanın kendi attachments klasöründeki dosyaları siler."""
    try:
        attachments = os.path.realpath(get_attachments_dir())
        target = os.path.realpath(file_path)
        if os.path.normcase(os.path.dirname(target)) == os.path.normcase(attachments) and os.path.exists(target):
            os.remove(target)
    except OSError:
        pass
