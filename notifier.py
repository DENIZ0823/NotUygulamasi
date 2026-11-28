"""Bildirim katmanı. Hem uygulama hem de Android arka plan servisi kullanır.

Android'de:
- Android 8+ için bildirim kanalı oluşturulur.
- Bildirimler "ongoing" (kalıcı) gönderilir ve not okunana kadar kapanmaz.
- Kullanıcı bildirimi kaydırıp atsa bile servis bunu fark edip yeniden gösterir (bkz. service/alarm_service.py).
- Bildirime dokunmak uygulamayı açar.

Masaüstünde plyer ile sistem bildirimi gösterilir. Okunmamış not uygulama içinde 🚨 ile işaretli kalır.
"""

import os

IS_ANDROID = "ANDROID_PRIVATE" in os.environ

CHANNEL_ID = "not_alarmlari"
CHANNEL_NAME = "Not Alarmları"
# Not id'leri, servisin kendi ön plan bildirimiyle çakışmasın diye kaydırılır.
NOTIFICATION_ID_OFFSET = 1000


def _title_for(note):
    return f"{note['course_name']} - {note['topic_title']}"


def _text_for(note):
    content = (note.get("content") or "").strip()
    return content if content else "Notunu okumayı unutma."


# --------------------------------------------------------------------------- Android
if IS_ANDROID:
    from jnius import autoclass, cast

    _String = autoclass("java.lang.String")
    _Build = autoclass("android.os.Build$VERSION")
    _Context = autoclass("android.content.Context")
    _NotificationBuilder = autoclass("android.app.Notification$Builder")
    _BigTextStyle = autoclass("android.app.Notification$BigTextStyle")
    _PendingIntent = autoclass("android.app.PendingIntent")
    _Intent = autoclass("android.content.Intent")

    _FLAG_UPDATE_CURRENT = 0x08000000
    _FLAG_IMMUTABLE = 0x04000000

    def _cs(text):
        return cast("java.lang.CharSequence", _String(text))

    def _context():
        """Servis içindeysek servisin, değilsek aktivitenin context'i."""
        try:
            service = autoclass("org.kivy.android.PythonService").mService
            if service:
                return service
        except Exception:
            pass
        return autoclass("org.kivy.android.PythonActivity").mActivity

    def _manager(ctx):
        return cast("android.app.NotificationManager",
                    ctx.getSystemService(_Context.NOTIFICATION_SERVICE))

    def _ensure_channel(ctx):
        if _Build.SDK_INT < 26:
            return
        NotificationChannel = autoclass("android.app.NotificationChannel")
        NotificationManager = autoclass("android.app.NotificationManager")
        channel = NotificationChannel(CHANNEL_ID, _cs(CHANNEL_NAME), NotificationManager.IMPORTANCE_HIGH)
        channel.setDescription(_String("Ders notu hatırlatmaları"))
        _manager(ctx).createNotificationChannel(channel)

    def show(note):
        ctx = _context()
        _ensure_channel(ctx)
        title, text = _title_for(note), _text_for(note)

        if _Build.SDK_INT >= 26:
            builder = _NotificationBuilder(ctx, CHANNEL_ID)
        else:
            builder = _NotificationBuilder(ctx)
        builder.setContentTitle(_cs(title))
        builder.setContentText(_cs(text))
        builder.setStyle(_BigTextStyle().bigText(_cs(text)))
        builder.setSmallIcon(ctx.getApplicationInfo().icon)
        builder.setOngoing(True)
        builder.setAutoCancel(False)

        launch = ctx.getPackageManager().getLaunchIntentForPackage(ctx.getPackageName())
        if launch is not None:
            launch.putExtra("note_id", int(note["id"]))
            pending = _PendingIntent.getActivity(
                ctx, int(note["id"]), launch, _FLAG_UPDATE_CURRENT | _FLAG_IMMUTABLE)
            builder.setContentIntent(pending)

        _manager(ctx).notify(NOTIFICATION_ID_OFFSET + int(note["id"]), builder.build())

    def cancel(note_id):
        try:
            _manager(_context()).cancel(NOTIFICATION_ID_OFFSET + int(note_id))
        except Exception as e:
            print("Bildirim kapatılamadı:", e)

    def is_showing(note_id):
        if _Build.SDK_INT < 23:
            return True  # Eski sürümlerde kontrol edilemiyor, yeniden göndermeyelim.
        target = NOTIFICATION_ID_OFFSET + int(note_id)
        for sbn in _manager(_context()).getActiveNotifications():
            if sbn.getId() == target:
                return True
        return False

# --------------------------------------------------------------------------- Masaüstü
else:
    def show(note):
        try:
            from plyer import notification
            notification.notify(
                title=_title_for(note),
                message=_text_for(note) + "\n(Okuyana kadar uygulamada işaretli kalır)",
                app_name="Not Alarmı",
                timeout=10,
            )
        except Exception as e:
            print("Bildirim hatası:", e)

    def cancel(note_id):
        pass  # Masaüstü bildirimleri kendiliğinden kapanır.

    def is_showing(note_id):
        return True
