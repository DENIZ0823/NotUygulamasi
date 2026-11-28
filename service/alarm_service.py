"""Android arka plan servisi: uygulama kapalıyken de hatırlatmaları gönderir.

buildozer.spec içinde şöyle tanımlıdır:
    services = Alarm:service/alarm_service.py:foreground:sticky

Her CHECK_SECONDS saniyede bir:
1. Saati gelen notların bildirimini gönderir.
2. Okunmamış (aktif) bir notun bildirimi kaydırılıp atılmışsa yeniden gösterir.
"""

import os
import sys
import time

# Uygulama kök klasöründeki database.py ve notifier.py'yi bulabilmek için
APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

import database  # noqa: E402
import notifier  # noqa: E402

CHECK_SECONDS = 30


def tick():
    for note, slot in database.get_due_alarms():
        notifier.show(note)
        database.mark_as_triggered(note["id"], slot)

    for note in database.get_active_notes():
        if not notifier.is_showing(note["id"]):
            notifier.show(note)


def main():
    database.init_db()
    while True:
        try:
            tick()
        except Exception as e:  # Servis tek bir hata yüzünden ölmesin
            print("Alarm servisi hatası:", e)
        time.sleep(CHECK_SECONDS)


if __name__ == "__main__":
    main()
