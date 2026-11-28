import os
import json
import datetime
import traceback
import math
import shutil
import uuid

from kivy.core.window import Window
from kivy.metrics import dp
from kivymd.app import MDApp
from kivymd.uix.screen import MDScreen
from kivymd.uix.screenmanager import MDScreenManager
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.floatlayout import MDFloatLayout
from kivymd.uix.relativelayout import MDRelativeLayout
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText
from kivymd.uix.button import MDButton, MDButtonText, MDButtonIcon, MDIconButton
from kivymd.uix.label import MDLabel, MDIcon
from kivymd.uix.scrollview import MDScrollView
from kivymd.uix.appbar import (
    MDTopAppBar, MDTopAppBarTitle, MDTopAppBarLeadingButtonContainer, MDActionTopAppBarButton,
)
from kivymd.uix.dialog import (
    MDDialog, MDDialogHeadlineText, MDDialogSupportingText, MDDialogButtonContainer,
)
from kivy.uix.scrollview import ScrollView
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget
from kivy.uix.behaviors import ButtonBehavior
from kivy.graphics import Color, RoundedRectangle
from kivy.clock import Clock
from kivy.base import ExceptionHandler, ExceptionManager
from kivy.animation import Animation
from kivy.utils import platform

import database
import notifier

# Mobil Ekran Boyutu Simülasyonu (Masaüstü için)
if platform not in ("android", "ios"):
    Window.size = (390, 800)

try:
    from plyer import vibrator
except Exception:
    vibrator = None

BLUE = (0, 0.48, 1, 1)
RED = (1, 0.23, 0.19, 1)
DARK = (0.1, 0.1, 0.1, 1)
GREY = (0.3, 0.3, 0.3, 1)

ANDROID_PICK_REQUEST = 4242


def haptic_feedback():
    try:
        if vibrator:
            vibrator.vibrate(time=0.03)
    except Exception:
        pass


class Toast(Label):
    """Ekranın altında birkaç saniye görünen mesaj kutusu.
    (KivyMD 2.0'daki MDSnackbar ilk açılışta 0 yükseklikle oluştuğu için uygulamayı çökertiyordu.)"""

    current = None

    def __init__(self, text, **kwargs):
        width = Window.width * 0.9
        super().__init__(
            text=text,
            color=(1, 1, 1, 1),
            font_size="14sp",
            halign="left",
            valign="middle",
            size_hint=(None, None),
            width=width,
            text_size=(width - dp(32), None),
            opacity=0,
            **kwargs
        )
        with self.canvas.before:
            Color(0.13, 0.13, 0.15, 0.95)
            self._bg = RoundedRectangle(radius=[dp(8)])
        self.bind(texture_size=self._resize, pos=self._redraw, size=self._redraw)

    def _resize(self, *args):
        self.height = self.texture_size[1] + dp(28)
        self.x = (Window.width - self.width) / 2
        self.y = dp(96)  # sol alttaki + butonunun üstünde kalsın

    def _redraw(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def show(self, duration=2.5):
        if Toast.current is not None and Toast.current.parent:
            Window.remove_widget(Toast.current)
        Toast.current = self
        Window.add_widget(self)
        anim = Animation(opacity=1, d=0.15) + Animation(d=duration) + Animation(opacity=0, d=0.3)
        anim.bind(on_complete=lambda *a: self.parent and Window.remove_widget(self))
        anim.start(self)


def show_message(text):
    try:
        Toast(text).show()
    except Exception as e:  # Bir mesaj gösterilemedi diye uygulama kapanmasın
        print("Mesaj gösterilemedi:", e)


class CrashLogger(ExceptionHandler):
    """Beklenmeyen bir hata olursa uygulamayı kapatmak yerine hatayı hata_kaydi.txt dosyasına yazar."""

    def handle_exception(self, inst):
        try:
            path = os.path.join(database.get_data_dir(), "hata_kaydi.txt")
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"\n--- {datetime.datetime.now():%Y-%m-%d %H:%M:%S} ---\n")
                f.write("".join(traceback.format_exception(type(inst), inst, inst.__traceback__)))
            print("Hata kaydedildi:", path)
        except Exception:
            pass
        if isinstance(inst, (KeyboardInterrupt, SystemExit)):
            return ExceptionManager.RAISE
        Clock.schedule_once(lambda dt: show_message("Bir hata oluştu, hata_kaydi.txt dosyasına yazıldı"))
        return ExceptionManager.PASS


ExceptionManager.add_handler(CrashLogger())


def schedule_summary(schedule):
    """{"Pzt": ["09:00"], "Çar": ["14:00", "18:30"]} -> "Pzt 09:00 · Çar 14:00, 18:30" """
    parts = [f"{day} {', '.join(schedule[day])}" for day in database.DAYS if schedule.get(day)]
    return " · ".join(parts) if parts else "Saat seçilmedi"


# --- DOSYA EKLEME ---
def _unique_attachment_path(original_name):
    name = os.path.basename(original_name) or "dosya"
    return os.path.join(database.get_attachments_dir(), f"{uuid.uuid4().hex[:8]}_{name}")


def copy_into_app(src_path):
    """Seçilen dosyayı uygulamanın kendi klasörüne kopyalar.
    Böylece orijinal dosya taşınsa/silinse bile not eki kaybolmaz."""
    try:
        dst = _unique_attachment_path(src_path)
        shutil.copy2(src_path, dst)
        return dst
    except OSError:
        return src_path


def pick_files(on_picked):
    """Bir veya birden fazla dosya seçtirir; uygulama içine kopyalanan yolların listesiyle on_picked(paths) çağrılır."""
    if platform == "android":
        _android_pick_files(on_picked)
        return
    try:
        from tkinter import Tk, filedialog
        root = Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        file_paths = filedialog.askopenfilenames(
            title="Dosya Seç (birden fazla seçebilirsin)",
            filetypes=[("Belge ve Resim", "*.pdf *.docx *.doc *.jpg *.jpeg *.png"), ("Tüm Dosyalar", "*.*")]
        )
        root.destroy()
    except Exception:
        file_paths = ()
    if file_paths:
        on_picked([copy_into_app(p) for p in file_paths])


def _android_pick_files(on_picked):
    """Android'in kendi dosya seçicisi (izin gerektirmez). Seçilen dosyalar uygulama klasörüne kopyalanır."""
    from android import activity
    from jnius import autoclass

    Intent = autoclass("android.content.Intent")
    PythonActivity = autoclass("org.kivy.android.PythonActivity")

    def on_result(request_code, result_code, data):
        if request_code != ANDROID_PICK_REQUEST:
            return
        activity.unbind(on_activity_result=on_result)
        if result_code != -1 or data is None:  # -1 = RESULT_OK
            return
        uris = []
        clip = data.getClipData()
        if clip is not None:
            uris = [clip.getItemAt(i).getUri() for i in range(clip.getItemCount())]
        elif data.getData() is not None:
            uris = [data.getData()]
        paths = []
        for uri in uris:
            try:
                paths.append(_copy_android_uri(uri))
            except Exception as e:
                print("Dosya kopyalanamadı:", e)
        if paths:
            Clock.schedule_once(lambda dt: on_picked(paths))
        if len(paths) < len(uris):
            Clock.schedule_once(lambda dt: show_message("Bazı dosyalar eklenemedi"))

    activity.bind(on_activity_result=on_result)
    intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
    intent.addCategory(Intent.CATEGORY_OPENABLE)
    intent.setType("*/*")
    intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, True)
    PythonActivity.mActivity.startActivityForResult(intent, ANDROID_PICK_REQUEST)


def _copy_android_uri(uri):
    from jnius import autoclass
    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    OpenableColumns = autoclass("android.provider.OpenableColumns")
    resolver = PythonActivity.mActivity.getContentResolver()

    name = "dosya"
    cursor = resolver.query(uri, None, None, None, None)
    if cursor is not None:
        try:
            if cursor.moveToFirst():
                idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if idx >= 0:
                    name = cursor.getString(idx) or name
        finally:
            cursor.close()

    dst = _unique_attachment_path(name)
    pfd = resolver.openFileDescriptor(uri, "r")
    with os.fdopen(pfd.detachFd(), "rb") as src, open(dst, "wb") as out:
        shutil.copyfileobj(src, out)
    return dst


def display_name(path):
    """Uygulama klasörüne kopyalarken başa eklenen "xxxxxxxx_" kısmını gizler."""
    name = os.path.basename(path)
    if len(name) > 9 and name[8] == "_" and all(c in "0123456789abcdef" for c in name[:8]):
        return name[9:]
    return name


def open_media_file(file_path):
    if not file_path or not os.path.exists(file_path):
        show_message("Ekli dosya bulunamadı")
        return
    if platform == "android":
        try:
            _android_open_file(file_path)
        except Exception as e:
            print("Dosya açılamadı:", e)
            show_message("Bu dosyayı açacak uygulama bulunamadı")
    elif platform == "win":
        os.startfile(file_path)
    elif platform == "macosx":
        os.system(f'open "{file_path}"')
    else:
        os.system(f'xdg-open "{file_path}"')


def _android_open_file(file_path):
    """Eki telefondaki uygun bir uygulamayla (PDF okuyucu, galeri...) açar.

    Uygulamanın kendi klasörü başka uygulamalara kapalı olduğu için dosyanın bir kopyası
    İndirilenler/NotAlarmi klasörüne konur ve oradan açtırılır. Aynı dosya tekrar açılırsa
    yeni kopya oluşturulmaz.
    """
    from jnius import autoclass
    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    Intent = autoclass("android.content.Intent")
    MimeTypeMap = autoclass("android.webkit.MimeTypeMap")
    Build = autoclass("android.os.Build$VERSION")

    ctx = PythonActivity.mActivity
    ext = os.path.splitext(file_path)[1].replace(".", "").lower()
    mime_type = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext) or "*/*"

    if Build.SDK_INT >= 29:
        uri = _android_shared_copy_uri(ctx, file_path, mime_type)
    else:
        uri = _android_legacy_file_uri(ctx, file_path)

    intent = Intent(Intent.ACTION_VIEW)
    intent.setDataAndType(uri, mime_type)
    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION)
    ctx.startActivity(intent)


def _android_shared_copy_uri(ctx, file_path, mime_type):
    """Android 10+: dosyayı MediaStore üzerinden İndirilenler/NotAlarmi'ye kopyalar, content:// adresini döndürür."""
    from jnius import autoclass
    Downloads = autoclass("android.provider.MediaStore$Downloads")
    ContentValues = autoclass("android.content.ContentValues")
    ContentUris = autoclass("android.content.ContentUris")

    resolver = ctx.getContentResolver()
    collection = Downloads.EXTERNAL_CONTENT_URI
    name = os.path.basename(file_path)  # başındaki kısa kod aynı adlı farklı dosyaları ayırır
    folder = "Download/NotAlarmi/"

    cursor = resolver.query(collection, ["_id"], "_display_name=? AND relative_path=?", [name, folder], None)
    if cursor is not None:
        try:
            if cursor.moveToFirst():
                return ContentUris.withAppendedId(collection, cursor.getLong(0))
        finally:
            cursor.close()

    values = ContentValues()
    values.put("_display_name", name)
    values.put("mime_type", mime_type)
    values.put("relative_path", folder)
    uri = resolver.insert(collection, values)
    pfd = resolver.openFileDescriptor(uri, "w")
    with open(file_path, "rb") as src, os.fdopen(pfd.detachFd(), "wb") as out:
        shutil.copyfileobj(src, out)
    return uri


def _android_legacy_file_uri(ctx, file_path):
    """Android 9 ve öncesi: dosyayı uygulamanın dış klasörüne kopyalayıp file:// adresiyle açar."""
    from jnius import autoclass
    File = autoclass("java.io.File")
    StrictMode = autoclass("android.os.StrictMode")
    VmPolicyBuilder = autoclass("android.os.StrictMode$VmPolicy$Builder")

    target_dir = ctx.getExternalFilesDir(None).getAbsolutePath()
    target = os.path.join(target_dir, os.path.basename(file_path))
    if not os.path.exists(target):
        shutil.copy2(file_path, target)
    StrictMode.setVmPolicy(VmPolicyBuilder().build())
    return autoclass("android.net.Uri").fromFile(File(target))


def make_topbar(title, on_back=None):
    widgets = []
    if on_back:
        widgets.append(MDTopAppBarLeadingButtonContainer(
            MDActionTopAppBarButton(icon="arrow-left", on_release=lambda x: on_back())
        ))
    widgets.append(MDTopAppBarTitle(text=title))
    return MDTopAppBar(*widgets, theme_bg_color="Custom", md_bg_color=(1, 1, 1, 1))


def confirm_delete(note, on_confirm):
    dialog = None

    def do_delete(*_):
        dialog.dismiss()
        on_confirm()

    dialog = MDDialog(
        MDDialogHeadlineText(text="Not silinsin mi?"),
        MDDialogSupportingText(
            text=f"\"{note['course_name']} - {note['topic_title']}\" ve tüm hatırlatmaları silinecek."
        ),
        MDDialogButtonContainer(
            Widget(),
            MDButton(MDButtonText(text="Vazgeç"), style="text", on_release=lambda x: dialog.dismiss()),
            MDButton(MDButtonText(text="Sil", theme_text_color="Custom", text_color=RED),
                     style="text", on_release=do_delete),
            spacing="8dp",
        ),
    )
    dialog.open()


# --- EK DOSYA SATIRI ---
class AttachmentRow(ButtonBehavior, BoxLayout):
    """Ekli dosya satırı: ataç ikonu + dosya adı (+ isteğe bağlı kaldırma butonu).
    on_open verilirse satıra dokununca dosya açılır."""

    def __init__(self, path, on_open=None, on_remove=None, **kwargs):
        super().__init__(orientation="horizontal", size_hint_y=None, height=dp(40),
                         spacing=dp(8), padding=[dp(12), 0, dp(4), 0], **kwargs)
        self.path = path
        self.on_open_cb = on_open
        missing = not os.path.exists(path)
        with self.canvas.before:
            Color(0.94, 0.95, 0.97, 1)
            self._bg = RoundedRectangle(radius=[dp(8)])
        self.bind(pos=self._redraw, size=self._redraw)

        self.add_widget(MDIcon(
            icon="paperclip", theme_text_color="Custom", text_color=GREY if missing else BLUE,
            size_hint_x=None, width=dp(24), pos_hint={"center_y": 0.5},
        ))
        name = Label(
            text=display_name(path) + ("  (bulunamadı)" if missing else ""),
            color=GREY if missing else DARK, font_size="14sp",
            halign="left", valign="middle", shorten=True, shorten_from="center",
        )
        name.bind(size=name.setter("text_size"))
        self.add_widget(name)
        if on_remove:
            self.add_widget(MDIconButton(
                icon="close", style="standard", theme_icon_color="Custom", icon_color=GREY,
                pos_hint={"center_y": 0.5}, on_release=lambda x: on_remove(path),
            ))

    def _redraw(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def on_release(self):
        if self.on_open_cb and os.path.exists(self.path):
            self.on_open_cb(self.path)


# --- GÜN SEÇİM BUTONU ---
class DayChip(ButtonBehavior, Label):
    """Eşit genişlikte gün butonu. Seçiliyse mavi dolu; o güne saat eklendiyse altında nokta var."""

    def __init__(self, **kwargs):
        super().__init__(font_size="14sp", **kwargs)
        with self.canvas.before:
            self._bg_color = Color(*BLUE)
            self._bg = RoundedRectangle(radius=[dp(20)])
            self._dot_color = Color(*BLUE)
            self._dot = RoundedRectangle(radius=[dp(2)], size=(dp(4), dp(4)))
        self.bind(pos=self._redraw, size=self._redraw)
        self.set_state(False, False)

    def _redraw(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._dot.pos = (self.center_x - dp(2), self.y + dp(4))

    def set_state(self, selected, has_times):
        self._bg_color.rgba = BLUE if selected else (0.94, 0.95, 0.97, 1)
        self.color = (1, 1, 1, 1) if selected else DARK
        self.bold = selected
        dot = (1, 1, 1, 1) if selected else BLUE
        self._dot_color.rgba = dot if has_times else (0, 0, 0, 0)


# --- iOS WHEEL TIME PICKER ---
class WheelColumn(ScrollView):
    ITEM_HEIGHT = 44

    def __init__(self, items, default_val=0, **kwargs):
        super().__init__(**kwargs)
        self.do_scroll_x = False
        self.do_scroll_y = True
        self.bar_width = 0
        self.base_items = items
        self.num_base = len(items)
        self.items = items * 7
        self.selected_index = default_val + (self.num_base * 3)

        self.container = BoxLayout(orientation='vertical', size_hint_y=None, spacing=0)
        self.container.bind(minimum_height=self.container.setter('height'))
        self.add_widget(self.container)

        self.labels = []
        pad = Label(size_hint_y=None, height=self.ITEM_HEIGHT * 2, text="")
        self.container.add_widget(pad)

        for val in self.items:
            lbl = Label(
                text=f"{val:02d}",
                size_hint_y=None,
                height=self.ITEM_HEIGHT,
                color=(0.55, 0.55, 0.58, 1),
                font_size="20sp"
            )
            self.labels.append(lbl)
            self.container.add_widget(lbl)

        pad_b = Label(size_hint_y=None, height=self.ITEM_HEIGHT * 2, text="")
        self.container.add_widget(pad_b)

        self.bind(scroll_y=self.on_scroll_transform)
        # Ekran gerçek boyutuna gelince seçili değeri tekrar ortala (yoksa bant bir satır kayık görünüyordu)
        self.bind(size=lambda *a: self.snap_to_index(self.selected_index, animate=False))
        Clock.schedule_once(lambda dt: self.snap_to_index(self.selected_index, animate=False), 0.1)

    def on_scroll_transform(self, *args):
        center_y = self.y + (self.height / 2.0)
        closest_lbl = None
        min_dist = float('inf')

        for lbl in self.labels:
            lbl_center = lbl.to_window(0, lbl.y + lbl.height / 2)[1]
            dist = abs(center_y - lbl_center)
            norm = min(dist / (self.height / 2.0), 1.0)

            alpha = max(0.12, 1.0 - math.pow(norm, 1.4))
            lbl.font_size = f"{int(26 - (norm * 8))}sp"
            lbl.color = (0.05, 0.05, 0.08, alpha)
            lbl.bold = (norm < 0.18)

            if dist < min_dist:
                min_dist = dist
                closest_lbl = lbl

        if closest_lbl and min_dist < 10:
            idx = self.labels.index(closest_lbl)
            if idx != self.selected_index:
                self.selected_index = idx
                haptic_feedback()

    def on_touch_up(self, touch):
        res = super().on_touch_up(touch)
        if self.collide_point(*touch.pos):
            Clock.schedule_once(lambda dt: self.snap_to_closest(), 0.05)
        return res

    def snap_to_closest(self):
        total_scrollable = self.container.height - self.height
        if total_scrollable <= 0:
            return
        scroll_pos = (1.0 - max(0.0, min(1.0, self.scroll_y))) * total_scrollable
        approx_idx = round(scroll_pos / self.ITEM_HEIGHT)
        self.snap_to_index(approx_idx, animate=True)

    def snap_to_index(self, index, animate=True):
        index = max(0, min(index, len(self.items) - 1))
        self.selected_index = index
        total_scrollable = self.container.height - self.height
        if total_scrollable <= 0:
            return
        target_y = 1.0 - ((index * self.ITEM_HEIGHT) / total_scrollable)
        target_y = max(0.0, min(1.0, target_y))

        Animation.stop_all(self, 'scroll_y')
        if animate:
            anim = Animation(scroll_y=target_y, d=0.18, t='out_quad')
            anim.start(self)
        else:
            self.scroll_y = target_y
            # Etiketler bir sonraki karede yerine oturuyor; stili ondan sonra hesapla
            Clock.schedule_once(lambda dt: self.on_scroll_transform(), 0)
            Clock.schedule_once(lambda dt: self.on_scroll_transform(), 0.1)

    def get_value(self):
        return self.items[self.selected_index % self.num_base]


class IOSWheelTimePicker(MDFloatLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self.size = (260, 220)
        self.pos_hint = {'center_x': 0.5}

        with self.canvas.before:
            Color(0.92, 0.93, 0.95, 1)
            self.band = RoundedRectangle(pos=(self.x + 10, self.y + 88), size=(self.width - 20, 44), radius=[10])
        self.bind(pos=self.update_canvas, size=self.update_canvas)

        box = BoxLayout(orientation='horizontal', spacing=15, size_hint=(1, 1), pos_hint={'x': 0, 'y': 0})
        self.hours_wheel = WheelColumn(items=list(range(24)), default_val=8)
        self.minutes_wheel = WheelColumn(items=list(range(60)), default_val=0)

        box.add_widget(self.hours_wheel)
        box.add_widget(self.minutes_wheel)
        self.add_widget(box)

    def update_canvas(self, *args):
        self.band.pos = (self.x + 10, self.y + 88)
        self.band.size = (self.width - 20, 44)

    def get_time_string(self):
        return f"{self.hours_wheel.get_value():02d}:{self.minutes_wheel.get_value():02d}"


# --- LİSTE KARTI (SAĞINDA SİL BUTONU) ---
class AlarmListItem(MDRelativeLayout):
    def __init__(self, note, on_click_callback, on_delete_callback, **kwargs):
        super().__init__(**kwargs)
        self.note = note
        self.on_click_callback = on_click_callback
        self.on_delete_callback = on_delete_callback
        self.size_hint_y = None
        self.height = 76

        # Beyaz Kart Zemin
        bg = (1, 0.96, 0.95, 1) if note["is_active"] else (1, 1, 1, 1)
        self.card_bg = MDFloatLayout(size_hint=(1, 1), pos_hint={'x': 0, 'y': 0}, md_bg_color=bg)
        with self.card_bg.canvas.before:
            Color(0.92, 0.92, 0.94, 1)
            self.bottom_line = RoundedRectangle(pos=(20, 0), size=(self.width - 20, 1))
        self.card_bg.bind(size=self._update_line, pos=self._update_line)

        # Okunmamış bildirim varsa solda kırmızı zil ikonu
        text_x = 0.05
        if note["is_active"]:
            self.card_bg.add_widget(MDIcon(
                icon="bell-ring",
                theme_text_color="Custom",
                text_color=RED,
                pos_hint={'x': 0.03, 'center_y': 0.5},
            ))
            text_x = 0.13
        self.title_lbl = Label(
            text=f"{note['course_name']} - {note['topic_title']}",
            bold=True,
            color=DARK,
            font_size="16sp",
            size_hint=(0.82 - text_x, 0.45),
            halign="left",
            valign="bottom",
            shorten=True,
            shorten_from="right",
            pos_hint={'x': text_x, 'y': 0.5}
        )
        self.title_lbl.bind(size=self.title_lbl.setter('text_size'))
        self.card_bg.add_widget(self.title_lbl)

        # Alt satır: hatırlatma saatleri
        self.sub_lbl = Label(
            text=schedule_summary(note["schedule"]),
            color=(0.45, 0.45, 0.48, 1),
            font_size="13sp",
            size_hint=(0.82 - text_x, 0.4),
            halign="left",
            valign="top",
            shorten=True,
            shorten_from="right",
            pos_hint={'x': text_x, 'y': 0.1}
        )
        self.sub_lbl.bind(size=self.sub_lbl.setter('text_size'))
        self.card_bg.add_widget(self.sub_lbl)

        # Sağdaki Kırmızı Silme / Çöp Kutusu Butonu
        self.delete_btn = MDIconButton(
            icon="trash-can-outline",
            style="standard",
            theme_icon_color="Custom",
            icon_color=RED,
            pos_hint={'right': 0.96, 'center_y': 0.5},
            on_release=lambda x: self.on_delete_callback(self.note)
        )
        self.card_bg.add_widget(self.delete_btn)

        self.add_widget(self.card_bg)

    def _update_line(self, *args):
        self.bottom_line.pos = (self.card_bg.x + 20, self.card_bg.y)
        self.bottom_line.size = (self.card_bg.width - 20, 1)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            # Eğer çöp kutusu butonuna tıklandıysa önce onu çalıştır
            if self.delete_btn.collide_point(*self.to_local(*touch.pos)):
                return super().on_touch_down(touch)
            # Kartın diğer herhangi bir yerine basıldıysa detaya git
            haptic_feedback()
            self.on_click_callback(self.note["id"])
            return True
        return super().on_touch_down(touch)


# --- ALARM DETAY EKRANI ---
class DetailScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.md_bg_color = (1, 1, 1, 1)
        self.current_note = None

        layout = MDBoxLayout(orientation='vertical')
        layout.add_widget(make_topbar("Alarm Detayı", on_back=self.go_back))

        scroll = MDScrollView()
        content_box = MDBoxLayout(orientation='vertical', padding=25, spacing=16, adaptive_height=True)

        self.course_lbl = MDLabel(text="", font_style="Headline", role="small", bold=True, theme_text_color="Custom", text_color=BLUE, adaptive_height=True)
        self.topic_lbl = MDLabel(text="", font_style="Title", role="large", theme_text_color="Custom", text_color=DARK, adaptive_height=True)
        self.content_lbl = MDLabel(text="", font_style="Body", role="large", theme_text_color="Custom", text_color=GREY, adaptive_height=True)
        self.schedule_lbl = MDLabel(text="", font_style="Body", role="medium", bold=True, theme_text_color="Custom", text_color=DARK, adaptive_height=True)

        # Okunmamış bildirim varsa görünen buton: bildirimi kapatır
        self.read_btn = MDButton(
            MDButtonIcon(icon="check", theme_icon_color="Custom", icon_color=(1, 1, 1, 1)),
            MDButtonText(text="Okudum", color=(1, 1, 1, 1), bold=True),
            style="filled",
            theme_bg_color="Custom",
            md_bg_color=(0.2, 0.7, 0.35, 1),
            on_release=self.mark_read
        )

        self.attachments_title = MDLabel(text="", font_style="Body", role="medium", bold=True,
                                         theme_text_color="Custom", text_color=DARK, adaptive_height=True)
        self.attachments_box = MDBoxLayout(orientation='vertical', spacing=6, adaptive_height=True)

        actions = MDBoxLayout(orientation='horizontal', spacing=12, adaptive_height=True)
        actions.add_widget(MDButton(
            MDButtonText(text="Düzenle", color=DARK),
            style="outlined",
            on_release=self.edit_note
        ))
        actions.add_widget(MDButton(
            MDButtonText(text="Sil", color=RED),
            style="outlined",
            on_release=self.delete_note
        ))

        content_box.add_widget(self.course_lbl)
        content_box.add_widget(self.topic_lbl)
        content_box.add_widget(self.content_lbl)
        content_box.add_widget(self.schedule_lbl)
        content_box.add_widget(self.read_btn)
        content_box.add_widget(self.attachments_title)
        content_box.add_widget(self.attachments_box)
        content_box.add_widget(actions)

        scroll.add_widget(content_box)
        layout.add_widget(scroll)
        self.add_widget(layout)

    def load_data(self, note_id):
        note = database.get_note(note_id)
        if note is None:
            self.go_back()
            return
        self.current_note = note
        self.course_lbl.text = note["course_name"]
        self.topic_lbl.text = note["topic_title"]
        self.content_lbl.text = f"Not:\n{note['content']}" if note["content"] else "Not içeriği yok."

        lines = [f"{day}: {', '.join(note['schedule'][day])}" for day in database.DAYS if note["schedule"].get(day)]
        self.schedule_lbl.text = "Hatırlatma Saatleri:\n" + ("\n".join(lines) if lines else "Tanımlı saat yok.")

        self._set_visible(self.read_btn, note["is_active"])

        self.attachments_box.clear_widgets()
        count = len(note["attachments"])
        self.attachments_title.text = f"Ekli Dosyalar ({count}):" if count else ""
        for path in note["attachments"]:
            self.attachments_box.add_widget(AttachmentRow(path, on_open=open_media_file))

    @staticmethod
    def _set_visible(widget, visible):
        widget.opacity = 1 if visible else 0
        widget.disabled = not visible
        widget.size_hint_y = None
        widget.height = dp(40) if visible else 0

    def go_back(self):
        self.manager.get_screen("list").refresh_list()
        self.manager.current = "list"

    def mark_read(self, instance):
        haptic_feedback()
        database.mark_as_read(self.current_note["id"])
        notifier.cancel(self.current_note["id"])
        show_message("Bildirim kapatıldı, sonraki saatte tekrar hatırlatılacak")
        self.go_back()

    def edit_note(self, instance):
        self.manager.get_screen("content").load_for_edit(self.current_note)
        self.manager.current = "content"

    def delete_note(self, instance):
        note = self.current_note

        def do_delete():
            database.delete_note(note["id"])
            notifier.cancel(note["id"])
            self.go_back()

        confirm_delete(note, do_delete)


# --- 1. EKRAN: İÇERİK & MEDYA (ORTALANMIŞ) ---
class ContentScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.attachments = []          # Bu notun ekleri (sırasıyla)
        self.session_added = set()     # Bu düzenleme sırasında yeni kopyalanan dosyalar
        self.editing_note = None
        self.md_bg_color = (1, 1, 1, 1)

        root_layout = MDFloatLayout(size_hint=(1, 1))

        back_btn = MDIconButton(
            icon="arrow-left",
            style="standard",
            pos_hint={'x': 0.02, 'top': 0.98},
            on_release=lambda x: self.cancel()
        )

        form = MDBoxLayout(
            orientation='vertical',
            padding=[24, 0, 24, 0],
            spacing=16,
            adaptive_height=True,
            size_hint_x=0.9,
            pos_hint={'center_x': 0.5, 'center_y': 0.5}
        )

        self.title_lbl = MDLabel(
            text="Yeni Not Alarmı",
            font_style="Headline",
            role="small",
            bold=True,
            halign="center",
            theme_text_color="Custom",
            text_color=DARK,
            size_hint_y=None,
            height=40
        )

        self.course_input = MDTextField()
        self.course_input.add_widget(MDTextFieldHintText(text="Ders Adı"))

        self.topic_input = MDTextField()
        self.topic_input.add_widget(MDTextFieldHintText(text="Konu Başlığı"))

        self.content_input = MDTextField(multiline=True)
        self.content_input.add_widget(MDTextFieldHintText(text="Not İçeriği"))

        attach_btn = MDButton(
            MDButtonText(text="Medya Ekle", color=(1, 1, 1, 1), bold=True),
            style="filled",
            theme_bg_color="Custom",
            md_bg_color=BLUE,
            pos_hint={'center_x': 0.5},
            on_release=self.attach_file
        )

        self.media_title_label = MDLabel(
            text="Eklenen Medya: Yok",
            halign="center",
            theme_text_color="Custom",
            text_color=GREY,
            size_hint_y=None,
            height=26
        )

        # Eklenen dosyaların listesi (3'ten fazlası kaydırılarak görülür)
        self.attachments_scroll = ScrollView(size_hint_y=None, height=0, do_scroll_x=False, bar_width=dp(3))
        self.attachments_box = BoxLayout(orientation='vertical', spacing=dp(6), size_hint_y=None)
        self.attachments_box.bind(minimum_height=self.attachments_box.setter('height'))
        self.attachments_scroll.add_widget(self.attachments_box)

        next_btn = MDButton(
            MDButtonText(text="İleri ->", color=(1, 1, 1, 1), bold=True),
            style="filled",
            theme_bg_color="Custom",
            md_bg_color=BLUE,
            pos_hint={'center_x': 0.5},
            on_release=self.go_next
        )

        form.add_widget(self.title_lbl)
        form.add_widget(self.course_input)
        form.add_widget(self.topic_input)
        form.add_widget(self.content_input)
        form.add_widget(attach_btn)
        form.add_widget(self.media_title_label)
        form.add_widget(self.attachments_scroll)
        form.add_widget(next_btn)

        root_layout.add_widget(form)
        root_layout.add_widget(back_btn)
        self.add_widget(root_layout)

    def reset(self):
        self.editing_note = None
        self.title_lbl.text = "Yeni Not Alarmı"
        self.course_input.text = ""
        self.topic_input.text = ""
        self.content_input.text = ""
        self.attachments = []
        self.session_added = set()
        self.refresh_attachments()

    def load_for_edit(self, note):
        self.reset()
        self.editing_note = note
        self.title_lbl.text = "Notu Düzenle"
        self.course_input.text = note["course_name"]
        self.topic_input.text = note["topic_title"]
        self.content_input.text = note["content"]
        self.attachments = list(note["attachments"])
        self.refresh_attachments()

    def refresh_attachments(self):
        self.attachments_box.clear_widgets()
        for path in self.attachments:
            self.attachments_box.add_widget(AttachmentRow(path, on_remove=self.remove_attachment))
        count = len(self.attachments)
        self.media_title_label.text = f"Eklenen Medya: {count} dosya" if count else "Eklenen Medya: Yok"
        self.attachments_scroll.height = min(count, 3) * dp(46)

    def attach_file(self, instance):
        def on_picked(paths):
            for path in paths:
                if path not in self.attachments:
                    self.attachments.append(path)
                    self.session_added.add(path)
            self.refresh_attachments()
            if len(paths) > 1:
                show_message(f"{len(paths)} dosya eklendi")
        pick_files(on_picked)

    def remove_attachment(self, path):
        haptic_feedback()
        if path in self.attachments:
            self.attachments.remove(path)
            self.refresh_attachments()

    def discard_unsaved_copies(self, kept):
        """Bu oturumda kopyalanıp sonunda notta kalmayan dosyaları siler (çöp birikmesin)."""
        for path in self.session_added - set(kept):
            database.remove_owned_attachment(path)
        self.session_added = set()

    def cancel(self):
        was_editing = self.editing_note
        self.discard_unsaved_copies(was_editing["attachments"] if was_editing else [])
        self.reset()
        self.manager.get_screen("schedule").reset()
        if was_editing:
            self.manager.get_screen("detail").load_data(was_editing["id"])
            self.manager.current = "detail"
        else:
            self.manager.current = "list"

    def go_next(self, instance):
        course = self.course_input.text.strip()
        topic = self.topic_input.text.strip()
        if not course or not topic:
            show_message("Ders adı ve konu başlığı boş bırakılamaz")
            return

        schedule_screen = self.manager.get_screen("schedule")
        schedule_screen.prepare({
            "course_name": course,
            "topic_title": topic,
            "content": self.content_input.text.strip(),
            "attachments": list(self.attachments),
        }, self.editing_note)
        self.manager.current = "schedule"


# --- 2. EKRAN: GÜNE ÖZEL ÇOKLU SAAT EKLEME ---
class ScheduleScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.temp_data = {}
        self.editing_note = None
        self.all_days = database.DAYS
        self.schedule_dict = {d: [] for d in self.all_days}
        self.active_day = "Pzt"

        layout = MDBoxLayout(orientation='vertical', md_bg_color=(1, 1, 1, 1))
        layout.add_widget(make_topbar("Saat ve Gün Ayarla", on_back=self.go_back))

        box = MDBoxLayout(orientation='vertical', padding=15, spacing=12, adaptive_height=True)

        days_box = BoxLayout(orientation='horizontal', spacing=dp(4), size_hint_y=None, height=dp(40))
        self.day_buttons = {}

        for d in self.all_days:
            btn = DayChip(text=d)
            btn.bind(on_release=lambda x, day=d: self.select_day(day))
            days_box.add_widget(btn)
            self.day_buttons[d] = btn

        box.add_widget(days_box)

        self.picker = IOSWheelTimePicker()
        box.add_widget(self.picker)

        add_time_box = MDBoxLayout(orientation='horizontal', spacing=8, adaptive_height=True)

        self.add_time_btn = MDIconButton(
            icon="plus",
            style="filled",
            theme_bg_color="Custom",
            md_bg_color=BLUE,
            theme_icon_color="Custom",
            icon_color=(1, 1, 1, 1),
            on_release=self.add_time_to_active_day
        )
        add_time_box.add_widget(self.add_time_btn)

        self.times_scroll = ScrollView(size_hint_y=None, height=44, do_scroll_y=False, do_scroll_x=True)
        self.times_badge_box = BoxLayout(orientation='horizontal', spacing=6, size_hint_x=None)
        self.times_badge_box.bind(minimum_width=self.times_badge_box.setter('width'))
        self.times_scroll.add_widget(self.times_badge_box)
        add_time_box.add_widget(self.times_scroll)

        box.add_widget(add_time_box)

        # Tüm günlerdeki seçimlerin özeti
        self.summary_lbl = MDLabel(
            text="",
            theme_text_color="Custom",
            text_color=GREY,
            font_style="Body",
            role="medium",
            adaptive_height=True
        )
        box.add_widget(self.summary_lbl)

        self.save_btn_text = MDButtonText(text="Kaydet ve Alarmı Kur", color=(1, 1, 1, 1), bold=True)
        save_btn = MDButton(
            self.save_btn_text,
            style="filled",
            theme_bg_color="Custom",
            md_bg_color=BLUE,
            on_release=self.save_schedule
        )
        box.add_widget(save_btn)

        layout.add_widget(box)
        self.add_widget(layout)
        self.refresh_time_badges()

    def prepare(self, temp_data, editing_note=None):
        self.temp_data = temp_data
        # Aynı not için geri-ileri yapıldıysa seçilen saatleri koru
        if editing_note is not self.editing_note:
            self.editing_note = editing_note
            self.schedule_dict = {d: list(editing_note["schedule"].get(d, [])) if editing_note else []
                                  for d in self.all_days}
        self.save_btn_text.text = "Değişiklikleri Kaydet" if editing_note else "Kaydet ve Alarmı Kur"
        self.select_day(self.active_day)

    def reset(self):
        self.temp_data = {}
        self.editing_note = None
        self.schedule_dict = {d: [] for d in self.all_days}
        self.refresh_time_badges()

    def go_back(self):
        self.manager.current = "content"

    def select_day(self, day):
        haptic_feedback()
        self.active_day = day
        for d, btn in self.day_buttons.items():
            btn.set_state(selected=(d == day), has_times=bool(self.schedule_dict.get(d)))
        self.refresh_time_badges()

    def add_time_to_active_day(self, instance):
        haptic_feedback()
        time_str = self.picker.get_time_string()
        if time_str not in self.schedule_dict[self.active_day]:
            self.schedule_dict[self.active_day].append(time_str)
            self.schedule_dict[self.active_day].sort()
            self.refresh_time_badges()

    def refresh_time_badges(self):
        self.times_badge_box.clear_widgets()
        current_times = self.schedule_dict.get(self.active_day, [])
        for t in current_times:
            badge = MDButton(
                MDButtonText(text=f"{t}  ×", color=BLUE, font_size="13sp"),
                style="outlined",
                theme_bg_color="Custom",
                md_bg_color=(0.93, 0.96, 1, 1)
            )
            badge.bind(on_release=lambda x, time_val=t: self.remove_time(time_val))
            self.times_badge_box.add_widget(badge)
        self.summary_lbl.text = "Seçilen saatler: " + schedule_summary(self.schedule_dict)
        for d, btn in self.day_buttons.items():
            btn.set_state(selected=(d == self.active_day), has_times=bool(self.schedule_dict.get(d)))

    def remove_time(self, time_val):
        haptic_feedback()
        if time_val in self.schedule_dict[self.active_day]:
            self.schedule_dict[self.active_day].remove(time_val)
            self.refresh_time_badges()

    def save_schedule(self, instance):
        has_any_time = any(len(times) > 0 for times in self.schedule_dict.values())
        if not has_any_time:
            show_message("En az bir gün için saat ekle")
            return

        data = self.temp_data
        if self.editing_note:
            # update_note, listeden çıkarılan eski ekleri kendisi siler
            database.update_note(
                self.editing_note["id"],
                course_name=data["course_name"],
                topic_title=data["topic_title"],
                content=data["content"],
                attachments=data["attachments"],
                schedule_dict=self.schedule_dict,
            )
            message = "Not güncellendi"
        else:
            database.add_note(
                course_name=data["course_name"],
                topic_title=data["topic_title"],
                content=data["content"],
                attachments=data["attachments"],
                schedule_dict=self.schedule_dict,
            )
            message = "Alarm kuruldu"

        content_screen = self.manager.get_screen("content")
        content_screen.discard_unsaved_copies(data["attachments"])
        self.reset()
        content_screen.reset()
        list_screen = self.manager.get_screen("list")
        list_screen.refresh_list()
        self.manager.current = "list"
        show_message(message)


# --- 3. EKRAN: DİNAMİK LİSTE ---
class ListScreen(MDScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.md_bg_color = (1, 1, 1, 1)

        self.root_float = MDFloatLayout()
        self.layout_box = MDBoxLayout(orientation='vertical', pos_hint={'x': 0, 'y': 0}, size_hint=(1, 1))

        self.layout_box.add_widget(make_topbar("Ders Alarmları"))

        scroll = MDScrollView()
        self.list_layout = MDBoxLayout(orientation='vertical', adaptive_height=True)
        scroll.add_widget(self.list_layout)
        self.layout_box.add_widget(scroll)

        self.root_float.add_widget(self.layout_box)

        self.center_add_btn = MDButton(
            MDButtonText(text="Yeni Not Alarmı Ekle", color=(1, 1, 1, 1), bold=True),
            style="filled",
            theme_bg_color="Custom",
            md_bg_color=BLUE,
            pos_hint={'center_x': 0.5, 'center_y': 0.5},
            size_hint=(None, None),
            on_release=lambda x: self.new_note()
        )

        self.fab_btn = MDIconButton(
            icon="plus",
            style="filled",
            theme_bg_color="Custom",
            md_bg_color=BLUE,
            theme_icon_color="Custom",
            icon_color=(1, 1, 1, 1),
            pos_hint={'x': 0.06, 'y': 0.05},
            on_release=lambda x: self.new_note()
        )

        self.root_float.add_widget(self.center_add_btn)
        self.root_float.add_widget(self.fab_btn)

        self.add_widget(self.root_float)
        self._last_snapshot = None
        self.refresh_list()

    def new_note(self):
        self.manager.get_screen("content").reset()
        self.manager.get_screen("schedule").reset()
        self.manager.current = "content"

    def refresh_list(self, only_if_changed=False):
        notes = database.get_all_notes()
        snapshot = [(n["id"], n["course_name"], n["topic_title"], n["schedule_json"], n["is_active"]) for n in notes]
        if only_if_changed and snapshot == self._last_snapshot:
            return
        self._last_snapshot = snapshot

        self.list_layout.clear_widgets()
        empty = len(notes) == 0
        self.center_add_btn.opacity = 1 if empty else 0
        self.center_add_btn.disabled = not empty
        self.fab_btn.opacity = 0 if empty else 1
        self.fab_btn.disabled = empty

        for note in notes:
            self.list_layout.add_widget(AlarmListItem(
                note=note,
                on_click_callback=self.open_detail,
                on_delete_callback=self.delete_alarm
            ))

    def open_detail(self, note_id):
        self.manager.get_screen("detail").load_data(note_id)
        self.manager.current = "detail"

    def delete_alarm(self, note):
        def do_delete():
            database.delete_note(note["id"])
            notifier.cancel(note["id"])
            self.refresh_list()
            show_message("Not silindi")
        confirm_delete(note, do_delete)


# --- ANA UYGULAMA ---
class AlarmApp(MDApp):
    def build(self):
        self.title = "Not Alarmı"
        self.theme_cls.theme_style = "Light"
        self.theme_cls.primary_palette = "Blue"
        database.init_db()

        sm = MDScreenManager()
        sm.add_widget(ListScreen(name="list"))
        sm.add_widget(ContentScreen(name="content"))
        sm.add_widget(ScheduleScreen(name="schedule"))
        sm.add_widget(DetailScreen(name="detail"))

        Window.bind(on_keyboard=self.on_back_key)
        Clock.schedule_interval(self.check_alarm_clock, 15)
        return sm

    def on_start(self):
        if platform == "android":
            self.setup_android()

    def on_resume(self):
        # Bildirime dokunup geri dönüldüğünde liste güncel olsun
        self.root.get_screen("list").refresh_list()
        self.open_note_from_intent()

    def setup_android(self):
        from android.permissions import request_permissions
        from android import activity

        # Android 13+ bildirim izni
        request_permissions(["android.permission.POST_NOTIFICATIONS"])
        self.start_alarm_service()
        activity.bind(on_new_intent=lambda intent: Clock.schedule_once(
            lambda dt: self.open_note_from_intent(intent)))
        self.open_note_from_intent()

    def start_alarm_service(self):
        from jnius import autoclass
        mActivity = autoclass("org.kivy.android.PythonActivity").mActivity
        service = autoclass(mActivity.getPackageName() + ".ServiceAlarm")
        try:
            service.start(mActivity, "", "Not Alarmı", "Hatırlatmalar takip ediliyor", "")
        except Exception:
            service.start(mActivity, "")

    def open_note_from_intent(self, intent=None):
        """Bildirime dokunulduysa ilgili notun detayını aç."""
        if platform != "android":
            return
        try:
            if intent is None:
                from jnius import autoclass
                intent = autoclass("org.kivy.android.PythonActivity").mActivity.getIntent()
            note_id = intent.getIntExtra("note_id", -1)
            if note_id != -1:
                intent.removeExtra("note_id")
                if database.get_note(note_id):
                    self.root.get_screen("list").open_detail(note_id)
        except Exception as e:
            print("Bildirimden not açılamadı:", e)

    def on_back_key(self, window, key, *args):
        """Android geri tuşu: uygulamadan çıkmak yerine bir önceki ekrana dön."""
        if key != 27:
            return False
        sm = self.root
        if sm.current == "detail":
            sm.get_screen("detail").go_back()
        elif sm.current == "content":
            sm.get_screen("content").cancel()
        elif sm.current == "schedule":
            sm.get_screen("schedule").go_back()
        else:
            return False  # Listedeyken normal davranış (uygulamayı küçült)
        return True

    def check_alarm_clock(self, dt):
        # Android'de bildirimleri arka plan servisi gönderir; uygulama sadece listeyi tazeler.
        if platform != "android":
            for note, slot in database.get_due_alarms():
                notifier.show(note)
                database.mark_as_triggered(note["id"], slot)

        if self.root.current == "list":
            self.root.get_screen("list").refresh_list(only_if_changed=True)


if __name__ == "__main__":
    AlarmApp().run()
