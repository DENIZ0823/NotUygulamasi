# Not Alarmı

Öğrenciler için ders notu hatırlatma uygulaması. Bir ders notu (ve istediğin kadar PDF, Word ya da resim eki) kaydedersin, hangi günler ve saatlerde hatırlatılacağını seçersin. Saati geldiğinde bildirim gelir ve **notu okuyana kadar bildirim kaybolmaz**.

Python, [Kivy](https://kivy.org) ve [KivyMD](https://github.com/kivymd/KivyMD) ile yazıldı. Android'de ve masaüstünde çalışır.

## Özellikler

- Ders adı, konu başlığı, not içeriği ve birden fazla dosya eki (tek tek eklenip çıkarılabilir)
- Her gün için birden fazla hatırlatma saati (iOS tarzı saat çarkı ile)
- Kalıcı bildirim: "Okudum" denene kadar kapanmaz. Android'de kaydırılıp atılsa bile geri gelir.
- "Okudum" sadece o anki bildirimi kapatır, plan bir sonraki saatte tekrar hatırlatır
- Notları düzenleme ve silme (onaylı)
- Android'de uygulama kapalıyken de çalışan arka plan servisi
- Bildirime dokununca ilgili not açılır

## Nasıl çalışır?

| Durum | Ne olur |
|---|---|
| Hatırlatma saati gelir | Not "aktif" olur, bildirim gönderilir, listede kırmızı zil ile en üstte görünür |
| Bildirim kaydırılıp atılır (Android) | Servis en geç 30 saniye içinde yeniden gösterir |
| Notun detayında **Okudum** | Bildirim kapanır, not ve planı durur |
| **Sil** | Not, planı ve uygulamaya kopyalanmış ekleri tamamen silinir |

Telefon birkaç dakika uyku modunda kalıp bir saati kaçırırsa, son 15 dakika içinde kaçan hatırlatma yine gönderilir.

## Masaüstünde çalıştırma

```bash
python -m venv venv
venv\Scripts\activate        # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python main.py
```

Masaüstünde pencere telefon boyutunda açılır. Bildirimler, uygulama açıkken sistem bildirimi olarak gelir.

## Android APK oluşturma

**En kolayı (GitHub Actions):** Repoya her push'ta APK GitHub sunucularında otomatik derlenir. Repo sayfasında **Actions** → son çalışma → **Artifacts** → `NotAlarmi-apk` ile indirilir. İlk derleme 30-40 dakika sürebilir.

**Kendi bilgisayarında:** APK [Buildozer](https://buildozer.readthedocs.io) ile Linux'ta (Windows'ta WSL ile) derlenir:

```bash
pip install buildozer
buildozer android debug
```

Çıkan APK `bin/` klasörüne düşer. İlk açılışta bildirim izni istenir. Servis çalışırken bildirim alanında "Hatırlatmalar takip ediliyor" yazısı görünür, Android bunu arka planda çalışan uygulamalar için zorunlu tutuyor.

## Proje yapısı

```
main.py                    Arayüz (ekranlar, saat çarkı, liste)
database.py                SQLite veritabanı ve hatırlatma zamanlaması
notifier.py                Android ve masaüstü bildirimleri
service/alarm_service.py   Android arka plan servisi
buildozer.spec             Android derleme ayarları
```

## Hata kaydı

Beklenmeyen bir hata olursa uygulama kapanmaz. Hatanın ayrıntısı uygulama klasöründeki `hata_kaydi.txt` dosyasına yazılır.

## Bilinen kısıtlar

- Telefon yeniden başlatıldıktan sonra hatırlatmaların devam etmesi için uygulamanın bir kez açılması gerekir.
- Android 14 ve sonrasında kullanıcı kalıcı bildirimleri de kaydırabilir. Uygulama bu durumda bildirimi yeniden gösterir.
- Android'de bir eki açınca dosyanın bir kopyası **İndirilenler/NotAlarmi** klasörüne konur, çünkü diğer uygulamalar (PDF okuyucu, galeri) uygulamanın kendi klasörüne erişemiyor.
- APK yalnızca 64-bit ARM (arm64-v8a) telefonlar için derleniyor.
