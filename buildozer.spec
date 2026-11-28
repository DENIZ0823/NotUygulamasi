[app]
title = Not Alarmı
package.name = notuygulamasi
package.domain = org.deniz
source.dir = .
source.include_exts = py,png,jpg,kv,atlas
source.exclude_dirs = venv, tests, bin, .buildozer, attachments, _eski_surum, __pycache__
source.exclude_patterns = notes.db
version = 1.0

# materialshapes/pycairo bilerek yok: Android'de derlenmiyor ve uygulama kullanmıyor.
requirements = python3,kivy==2.3.1,kivymd==2.0.0,materialyoucolor,asynckivy,asyncgui,exceptiongroup,pillow,plyer,android

orientation = portrait
fullscreen = 0

# Uygulama kapalıyken hatırlatmaları gönderen arka plan servisi
services = Alarm:service/alarm_service.py:foreground:sticky

android.permissions = POST_NOTIFICATIONS, FOREGROUND_SERVICE, VIBRATE, WAKE_LOCK

# 33 (Android 13) hedefleniyor: 34+ ön plan servisi için ek manifest ayarı gerektiriyor.
# Play Store'a koymak istenirse güncellenmeli; APK olarak kurmak için sorun değil.
android.api = 33
android.minapi = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.enable_androidx = True
android.gradle_dependencies = androidx.core:core:1.9.0

[buildozer]
log_level = 2
warn_on_root = 1
