"""
Notas do Ser Humano — Android (Kivy)
Silhueta com água animada + blocos de anotações + exportar PDF
"""
import math
import datetime
import os

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.uix.widget import Widget
from kivy.uix.popup import Popup
from kivy.uix.image import Image as KivyImage
from kivy.uix.filechooser import FileChooserListView
from kivy.graphics import Color, Rectangle
from kivy.graphics.texture import Texture
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.core.window import Window
from kivy.utils import get_color_from_hex

# ── optional deps ─────────────────────────────────────────────────────────────
try:
    from PIL import Image as PILImage, ImageDraw as PILDraw
    PIL_OK = True
except ImportError:
    PIL_OK = False

try:
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.units import cm
    from reportlab.lib import colors as rl_colors
    RL_OK = True
except ImportError:
    RL_OK = False

try:
    from android.permissions import request_permissions, Permission  # type: ignore
    from android.storage import primary_external_storage_path         # type: ignore
    IS_ANDROID = True
except ImportError:
    IS_ANDROID = False

# ── palette ───────────────────────────────────────────────────────────────────
BG        = get_color_from_hex("#1a1a2e")
PANEL     = get_color_from_hex("#16213e")
HEADER    = get_color_from_hex("#0f3460")
ACCENT    = get_color_from_hex("#e94560")
TEXT_FG   = get_color_from_hex("#dce1e7")
WATER_PIL = (22, 120, 220)
WSHINE_PIL= (140, 210, 255)
BODY_PIL  = (200, 168, 122)
BODYLN_PIL= (122, 92,  48)
FILLED_C  = get_color_from_hex("#4caf50")
EMPTY_C   = get_color_from_hex("#555555")
BTN_ADD   = get_color_from_hex("#0f3460")
BTN_DEL   = get_color_from_hex("#3a0020")
BTN_IMG   = get_color_from_hex("#1a4a2e")

DEFAULTS = ["Compras", "Saúde + Mente", "Trabalho + Financeiro",
            "Relacionamentos", "Lazer / Hobbies"]


# ── drawing helpers (same logic as desktop) ───────────────────────────────────
def clip_below(pts, wy):
    out = []
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        a_in, b_in = a[1] >= wy, b[1] >= wy
        if a_in:
            out.append(a)
        if a_in != b_in:
            dy = b[1] - a[1]
            t  = (wy - a[1]) / dy if dy else 0
            out.append((a[0] + t * (b[0] - a[0]), wy))
    return out


def wave_polygon(clipped, wy, wave_t):
    if len(clipped) < 3:
        return clipped
    lx = min(clipped[0][0], clipped[-1][0])
    rx = max(clipped[0][0], clipped[-1][0])
    steps = max(20, int(rx - lx) // 4)
    wave = []
    for i in range(steps + 1):
        x = rx - (rx - lx) * i / steps
        y = wy - 6 * math.sin((x + wave_t) * 0.07)
        wave.append((x, y))
    return list(clipped) + wave[1:-1]


def ellipse_segment_below(cx, cy, rx, ry, wy, wave_t):
    pts = []
    for i in range(49):
        angle = math.pi * i / 48
        x = cx + rx * math.cos(math.pi - angle)
        y = cy + ry * math.sin(angle)
        if y >= wy:
            pts.append((x, y))
    if not pts:
        return []
    dyr = max(-1.0, min(1.0, (wy - cy) / ry))
    hw  = rx * math.sqrt(max(0.0, 1 - dyr ** 2))
    wsteps = max(16, int(hw * 2) // 3)
    wave = []
    for i in range(wsteps + 1):
        x = (cx + hw) - 2 * hw * i / wsteps
        y = wy - 6 * math.sin((x + wave_t) * 0.07)
        wave.append((x, y))
    return pts + wave[1:-1]


def draw_silhouette_pil(w, h, ratio, wave_t, user_img_path=None):
    """Render the full silhouette frame to a PIL Image (RGBA)."""
    if not PIL_OK:
        return None
    img  = PILImage.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = PILDraw.Draw(img)

    cx = w // 2
    cy = int(h * 0.52)
    scale = min(w, h) / 290

    raw = [
        (-12,-95),(-45,-80),(-65,-60),(-72,-22),(-64,24),
        (-50,20),(-45,15),(-40,20),(-35,90),(-32,100),
        (-10,100),(-8,90),(-5,25),(5,25),(8,90),
        (10,100),(32,100),(35,90),(40,20),(45,15),
        (50,20),(64,24),(72,-22),(65,-60),(45,-80),(12,-95),
    ]
    body = [(cx + x * scale, cy + y * scale) for x, y in raw]
    hx, hy, hrx, hry = cx, cy - 118*scale, 32*scale, 38*scale

    body_ys  = [p[1] for p in body]
    body_bot = max(body_ys)
    head_top = hy - hry
    full_h   = body_bot - head_top
    wy       = body_bot - ratio * full_h

    # ── body fill ──
    body_i = [(int(x), int(y)) for x, y in body]
    draw.polygon(body_i, fill=BODY_PIL + (255,))
    draw.ellipse([hx-hrx, hy-hry, hx+hrx, hy+hry], fill=BODY_PIL + (255,))

    # ── user image (behind water) ──
    if user_img_path and os.path.exists(user_img_path):
        try:
            mask = PILImage.new("L", (w, h), 0)
            md   = PILDraw.Draw(mask)
            md.polygon(body_i, fill=255)
            md.ellipse([hx-hrx, hy-hry, hx+hrx, hy+hry], fill=255)
            xs   = [p[0] for p in body]
            bx1, bx2 = int(min(xs)), int(max(xs))
            by1, by2 = int(head_top), int(body_bot)
            bw,  bh  = bx2 - bx1, by2 - by1
            uimg = PILImage.open(user_img_path).convert("RGBA")
            sc   = max(bw / uimg.width, bh / uimg.height)
            uimg = uimg.resize((int(uimg.width*sc), int(uimg.height*sc)),
                               PILImage.LANCZOS)
            lf   = (uimg.width - bw) // 2
            tp   = (uimg.height - bh) // 2
            uimg = uimg.crop((lf, tp, lf+bw, tp+bh))
            tmp  = PILImage.new("RGBA", (w, h), (0,0,0,0))
            tmp.paste(uimg, (bx1, by1))
            tmp.putalpha(mask)
            img.alpha_composite(tmp)
        except Exception:
            pass

    # ── water in body ──
    if ratio > 0.005:
        body_top_y = min(body_ys)
        bwy = max(wy, body_top_y)
        clipped = clip_below(body, bwy)
        if len(clipped) >= 3:
            add_wave = bwy > body_top_y + 4
            poly = wave_polygon(clipped, bwy, wave_t) if add_wave else clipped
            draw.polygon([(int(p[0]), int(p[1])) for p in poly],
                         fill=WATER_PIL + (220,))
            if add_wave:
                lx = min(clipped[0][0], clipped[-1][0])
                rx = max(clipped[0][0], clipped[-1][0])
                for phase in (0, 18):
                    steps = max(20, int(rx - lx) // 4)
                    sp_pts = []
                    for i in range(steps + 1):
                        x = lx + (rx - lx) * i / steps
                        y = bwy - 6 * math.sin((x + wave_t + phase) * 0.07)
                        sp_pts.extend([int(x), int(y)])
                    if len(sp_pts) >= 4:
                        draw.line(sp_pts, fill=WSHINE_PIL + (210,), width=2)

    # ── water in head ──
    if ratio > 0.005 and wy < hy + hry:
        hpts = ellipse_segment_below(hx, hy, hrx, hry, max(wy, head_top), wave_t)
        if len(hpts) >= 3:
            draw.polygon([(int(p[0]), int(p[1])) for p in hpts],
                         fill=WATER_PIL + (220,))

    # ── outlines on top ──
    lw = max(2, int(scale * 1.5))
    for i in range(len(body_i)):
        a = body_i[i]
        b = body_i[(i+1) % len(body_i)]
        draw.line([a, b], fill=BODYLN_PIL + (255,), width=lw)
    draw.ellipse([hx-hrx, hy-hry, hx+hrx, hy+hry],
                 outline=BODYLN_PIL + (255,), width=lw)

    # ── percentage label ──
    if ratio > 0:
        pct = f"{int(ratio * 100)}%"
        lbl_y = int(max(wy + 18, cy + 15))
        if lbl_y < body_bot - 5:
            draw.text((cx, lbl_y), pct, fill=(255, 255, 255, 220), anchor="mm")

    return img


# ── Silhouette canvas widget ──────────────────────────────────────────────────
class SilhouetteView(Widget):
    def __init__(self, app_ref, **kwargs):
        super().__init__(**kwargs)
        self.app_ref   = app_ref
        self.wave_t    = 0
        self._texture  = None
        self.bind(size=self._refresh, pos=self._refresh)
        Clock.schedule_interval(self._tick, 1 / 20)

    def _tick(self, dt):
        self.wave_t += 3
        self._refresh()

    def _refresh(self, *_):
        w, h = int(self.width), int(self.height)
        if w < 10 or h < 10 or not PIL_OK:
            return
        ratio = self.app_ref.get_fill_ratio()
        pil_img = draw_silhouette_pil(w, h, ratio, self.wave_t,
                                      self.app_ref.user_image_path)
        if pil_img is None:
            return
        data = pil_img.tobytes()
        tex  = Texture.create(size=(w, h), colorfmt='rgba')
        tex.blit_buffer(data, colorfmt='rgba', bufferfmt='ubyte')
        tex.flip_vertical()
        self._texture = tex
        self.canvas.clear()
        with self.canvas:
            Rectangle(texture=tex, pos=self.pos, size=self.size)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self.app_ref.export_pdf()
            return True
        return super().on_touch_down(touch)


# ── Note block ────────────────────────────────────────────────────────────────
class NoteBlock(BoxLayout):
    def __init__(self, cat, app_ref, **kwargs):
        super().__init__(orientation='vertical', spacing=0,
                         size_hint_y=None, **kwargs)
        self.cat     = cat
        self.app_ref = app_ref
        self.height  = dp(160)

        # Header
        hdr = BoxLayout(size_hint_y=None, height=dp(36),
                        padding=[dp(8), 0])
        with hdr.canvas.before:
            Color(*HEADER)
            self._hdr_rect = Rectangle(pos=hdr.pos, size=hdr.size)
        hdr.bind(pos=self._upd_hdr, size=self._upd_hdr)

        self.dot = Label(text="●", font_size=sp(12), size_hint_x=None,
                         width=dp(18), color=EMPTY_C)
        cat_lbl  = Label(text=cat, font_size=sp(11), bold=True,
                         color=TEXT_FG, halign='left', text_size=(None, None))

        # Action buttons (···)
        menu_btn = Button(text="···", font_size=sp(13), size_hint_x=None,
                          width=dp(36), background_color=(0,0,0,0),
                          color=get_color_from_hex("#7a9abd"))
        menu_btn.bind(on_release=self._show_menu)

        hdr.add_widget(self.dot)
        hdr.add_widget(cat_lbl)
        hdr.add_widget(menu_btn)

        # Text area
        self.txt = TextInput(
            hint_text=f"Anotações de {cat}...",
            background_color=get_color_from_hex("#0d1b2a"),
            foreground_color=TEXT_FG,
            cursor_color=TEXT_FG,
            font_size=sp(11),
            multiline=True,
            size_hint_y=1,
        )
        self.txt.bind(text=self._on_text)

        self.add_widget(hdr)
        self.add_widget(self.txt)

    def _upd_hdr(self, inst, val):
        self._hdr_rect.pos  = inst.pos
        self._hdr_rect.size = inst.size

    def _on_text(self, inst, val):
        self.app_ref.notes[self.cat] = val.strip()
        self.dot.color = FILLED_C if val.strip() else EMPTY_C
        self.app_ref.update_status()

    def _show_menu(self, *_):
        content = BoxLayout(orientation='vertical', padding=dp(12), spacing=dp(8))
        popup = Popup(title=self.cat, content=content,
                      size_hint=(0.8, None), height=dp(200))

        def rename(*_):
            popup.dismiss()
            self.app_ref.rename_cat(self.cat)

        def delete(*_):
            popup.dismiss()
            self.app_ref.delete_cat(self.cat)

        content.add_widget(self._menu_btn("Renomear bloco", HEADER, rename))
        content.add_widget(self._menu_btn("Deletar bloco", BTN_DEL, delete))
        content.add_widget(self._menu_btn("Fechar", BTN_ADD,
                                          lambda *_: popup.dismiss()))
        popup.open()

    @staticmethod
    def _menu_btn(text, bg, cb):
        b = Button(text=text, size_hint_y=None, height=dp(44),
                   background_color=bg, color=TEXT_FG)
        b.bind(on_release=cb)
        return b


# ── Main App ──────────────────────────────────────────────────────────────────
class NotasApp(App):

    def build(self):
        if IS_ANDROID:
            request_permissions([
                Permission.READ_EXTERNAL_STORAGE,
                Permission.WRITE_EXTERNAL_STORAGE,
            ])

        Window.clearcolor = BG

        self.title_str      = "Notas do Ser Humano"
        self.categories     = list(DEFAULTS)
        self.notes          = {}
        self.user_image_path = None
        self._note_blocks   = {}

        root = BoxLayout(orientation='vertical')

        # ── title bar ──
        title_row = BoxLayout(size_hint_y=None, height=dp(50),
                              padding=[dp(10), dp(6)])
        with title_row.canvas.before:
            Color(*get_color_from_hex("#12122a"))
            self._title_bg = Rectangle(pos=title_row.pos, size=title_row.size)
        title_row.bind(pos=lambda i,v: setattr(self._title_bg,'pos',v),
                       size=lambda i,v: setattr(self._title_bg,'size',v))

        self.title_lbl = Label(text=self.title_str, font_size=sp(16), bold=True,
                               color=ACCENT, halign='center')
        edit_btn = Button(text="✏", font_size=sp(14), size_hint_x=None,
                          width=dp(40), background_color=(0,0,0,0), color=TEXT_FG)
        edit_btn.bind(on_release=self._edit_title)

        title_row.add_widget(self.title_lbl)
        title_row.add_widget(edit_btn)

        # Accent line
        accent_line = Widget(size_hint_y=None, height=dp(2))
        with accent_line.canvas:
            Color(*ACCENT)
            Rectangle(pos=accent_line.pos, size=accent_line.size)
        accent_line.bind(pos=lambda i,v: None, size=lambda i,v: None)

        # ── silhouette ──
        self.sil_view = SilhouetteView(self, size_hint_y=None, height=dp(280))

        # ── status + image button row ──
        ctrl_row = BoxLayout(size_hint_y=None, height=dp(40),
                             spacing=dp(8), padding=[dp(8), dp(4)])
        self.status_lbl = Label(text="0/5 blocos (0%)", font_size=sp(10),
                                color=get_color_from_hex("#7a9abd"))
        img_btn = Button(text="+ Imagem", font_size=sp(11),
                         size_hint_x=None, width=dp(100),
                         background_color=BTN_IMG, color=TEXT_FG)
        img_btn.bind(on_release=self._pick_image)
        self.rm_img_btn = Button(text="✕ Img", font_size=sp(11),
                                 size_hint_x=None, width=dp(70),
                                 background_color=BTN_DEL, color=TEXT_FG,
                                 opacity=0, disabled=True)
        self.rm_img_btn.bind(on_release=self._remove_image)

        ctrl_row.add_widget(self.status_lbl)
        ctrl_row.add_widget(img_btn)
        ctrl_row.add_widget(self.rm_img_btn)

        # ── notes scroll ──
        self.notes_grid = GridLayout(cols=2, spacing=dp(6),
                                     padding=[dp(6), dp(6)],
                                     size_hint_y=None)
        self.notes_grid.bind(minimum_height=self.notes_grid.setter('height'))
        notes_scroll = ScrollView(size_hint_y=1)
        notes_scroll.add_widget(self.notes_grid)

        # ── action bar ──
        action_bar = BoxLayout(size_hint_y=None, height=dp(52),
                               spacing=dp(6), padding=[dp(6), dp(6)])
        def abtn(text, bg, cb):
            b = Button(text=text, font_size=sp(10), background_color=bg,
                       color=TEXT_FG)
            b.bind(on_release=cb)
            return b

        action_bar.add_widget(abtn("+ Bloco",    BTN_ADD, self._add_cat))
        action_bar.add_widget(abtn("Limpar",      BTN_DEL, self._clear))
        action_bar.add_widget(abtn("Importar",
                                   get_color_from_hex("#1a5c3a"), self._import))
        action_bar.add_widget(abtn("Exportar PDF", ACCENT,  self._export_btn))

        root.add_widget(title_row)
        root.add_widget(accent_line)
        root.add_widget(self.sil_view)
        root.add_widget(ctrl_row)
        root.add_widget(notes_scroll)
        root.add_widget(action_bar)

        self._rebuild_blocks()
        return root

    # ── helpers ──────────────────────────────────────────────────────────────
    def get_fill_ratio(self):
        filled = sum(1 for c in self.categories if self.notes.get(c, "").strip())
        return filled / max(len(self.categories), 1)

    def update_status(self):
        filled = sum(1 for c in self.categories if self.notes.get(c, "").strip())
        total  = len(self.categories)
        pct    = int(filled / max(total, 1) * 100)
        self.status_lbl.text = f"{filled}/{total} blocos ({pct}%)"

    def _rebuild_blocks(self):
        self.notes_grid.clear_widgets()
        self._note_blocks = {}
        for cat in self.categories:
            nb = NoteBlock(cat, self)
            saved = self.notes.get(cat, "")
            if saved:
                nb.txt.text = saved
            self._note_blocks[cat] = nb
            self.notes_grid.add_widget(nb)
        self.update_status()

    # ── title ─────────────────────────────────────────────────────────────────
    def _edit_title(self, *_):
        self._input_popup("Renomear", "Novo título:",
                          self.title_str, self._apply_title)

    def _apply_title(self, val):
        if val.strip():
            self.title_str = val.strip()
            self.title_lbl.text = self.title_str

    # ── categories ────────────────────────────────────────────────────────────
    def _add_cat(self, *_):
        self._input_popup("Novo Bloco", "Nome da categoria:", "", self._do_add_cat)

    def _do_add_cat(self, name):
        name = name.strip()
        if name and name not in self.categories:
            self.categories.append(name)
            self._rebuild_blocks()

    def rename_cat(self, old):
        self._input_popup("Renomear Bloco", "Novo nome:", old,
                          lambda new: self._do_rename(old, new))

    def _do_rename(self, old, new):
        new = new.strip()
        if not new or new == old or new in self.categories:
            return
        idx = self.categories.index(old)
        self.categories[idx] = new
        if old in self.notes:
            self.notes[new] = self.notes.pop(old)
        self._rebuild_blocks()

    def delete_cat(self, cat):
        self._confirm(f"Deletar '{cat}'?", lambda: self._do_delete(cat))

    def _do_delete(self, cat):
        if cat in self.categories:
            self.categories.remove(cat)
            self.notes.pop(cat, None)
            self._rebuild_blocks()

    def _clear(self, *_):
        self._confirm("Limpar todas as anotações?", self._do_clear)

    def _do_clear(self):
        self.notes = {}
        for nb in self._note_blocks.values():
            nb.txt.text = ""
        self.update_status()

    # ── image ─────────────────────────────────────────────────────────────────
    def _pick_image(self, *_):
        content = BoxLayout(orientation='vertical', padding=dp(8), spacing=dp(8))
        fc = FileChooserListView(
            filters=['*.png', '*.jpg', '*.jpeg', '*.bmp', '*.webp'],
            path=primary_external_storage_path() if IS_ANDROID else os.path.expanduser("~"),
        )
        popup = Popup(title="Selecionar Imagem", content=content,
                      size_hint=(0.95, 0.9))

        def select(*_):
            if fc.selection:
                self.user_image_path = fc.selection[0]
                self.rm_img_btn.opacity = 1
                self.rm_img_btn.disabled = False
            popup.dismiss()

        btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        ok_btn  = Button(text="Selecionar", background_color=ACCENT, color=TEXT_FG)
        ok_btn.bind(on_release=select)
        cn_btn  = Button(text="Cancelar", background_color=BTN_ADD, color=TEXT_FG)
        cn_btn.bind(on_release=popup.dismiss)
        btn_row.add_widget(ok_btn)
        btn_row.add_widget(cn_btn)

        content.add_widget(fc)
        content.add_widget(btn_row)
        popup.open()

    def _remove_image(self, *_):
        self.user_image_path = None
        self.rm_img_btn.opacity = 0
        self.rm_img_btn.disabled = True

    # ── export PDF ────────────────────────────────────────────────────────────
    def export_pdf(self, *_):
        self._export_btn()

    def _export_btn(self, *_):
        has = any(self.notes.get(c, "").strip() for c in self.categories)
        if not has:
            self._alert("Vazio", "Preencha pelo menos um bloco antes de exportar.")
            return
        if not RL_OK:
            self._alert("Erro", "ReportLab não encontrado.\npip install reportlab")
            return

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M")
        if IS_ANDROID:
            base = primary_external_storage_path()
            out_dir = os.path.join(base, "Download")
        else:
            out_dir = os.path.expanduser("~/Documents")
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, f"notas_{ts}.pdf")

        try:
            doc    = SimpleDocTemplate(path, pagesize=A4,
                                       topMargin=2*cm, bottomMargin=2*cm,
                                       leftMargin=2*cm, rightMargin=2*cm)
            styles = getSampleStyleSheet()
            story  = []

            title_style = ParagraphStyle("t", parent=styles["Title"],
                                         textColor=rl_colors.HexColor("#e94560"))
            date_style  = ParagraphStyle("d", parent=styles["Normal"],
                                         textColor=rl_colors.gray, fontSize=9,
                                         alignment=1)
            head_style  = ParagraphStyle("h", parent=styles["Heading1"],
                                         textColor=rl_colors.HexColor("#0f3460"))

            story.append(Paragraph(self.title_str, title_style))
            story.append(Spacer(1, 0.3*cm))
            story.append(Paragraph(
                f"Exportado em {datetime.datetime.now():%d/%m/%Y às %H:%M}",
                date_style))
            story.append(Spacer(1, 0.6*cm))

            for cat in self.categories:
                text = self.notes.get(cat, "").strip()
                if text:
                    story.append(Paragraph(cat, head_style))
                    story.append(Paragraph(text, styles["Normal"]))
                    story.append(Spacer(1, 0.4*cm))

            doc.build(story)
            self._alert("Exportado!", f"PDF salvo em:\n{path}")
        except Exception as e:
            self._alert("Erro", str(e))

    # ── import (from exported PDF — text extraction) ──────────────────────────
    def _import(self, *_):
        self._alert("Importar",
                    "Para importar, selecione um PDF exportado por este app.\n"
                    "(Em desenvolvimento — use Exportar para salvar suas notas.)")

    # ── popup helpers ─────────────────────────────────────────────────────────
    def _input_popup(self, title, hint, initial, callback):
        content = BoxLayout(orientation='vertical', padding=dp(12), spacing=dp(10))
        ti = TextInput(text=initial, hint_text=hint, multiline=False,
                       size_hint_y=None, height=dp(44),
                       background_color=get_color_from_hex("#0d1b2a"),
                       foreground_color=TEXT_FG)
        popup = Popup(title=title, content=content,
                      size_hint=(0.85, None), height=dp(200))

        def ok(*_):
            callback(ti.text)
            popup.dismiss()

        btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        ok_btn  = Button(text="OK", background_color=ACCENT, color=TEXT_FG)
        ok_btn.bind(on_release=ok)
        ti.bind(on_text_validate=ok)
        cn_btn  = Button(text="Cancelar", background_color=BTN_ADD, color=TEXT_FG)
        cn_btn.bind(on_release=popup.dismiss)
        btn_row.add_widget(ok_btn)
        btn_row.add_widget(cn_btn)

        content.add_widget(ti)
        content.add_widget(btn_row)
        popup.open()
        ti.focus = True

    def _confirm(self, msg, callback):
        content = BoxLayout(orientation='vertical', padding=dp(12), spacing=dp(10))
        content.add_widget(Label(text=msg, color=TEXT_FG, halign='center'))
        popup = Popup(title="Confirmar", content=content,
                      size_hint=(0.8, None), height=dp(180))

        btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        yes = Button(text="Sim", background_color=ACCENT, color=TEXT_FG)

        def do_yes(*_):
            callback()
            popup.dismiss()

        yes.bind(on_release=do_yes)
        no = Button(text="Não", background_color=BTN_ADD, color=TEXT_FG)
        no.bind(on_release=popup.dismiss)
        btn_row.add_widget(yes)
        btn_row.add_widget(no)
        content.add_widget(btn_row)
        popup.open()

    def _alert(self, title, msg):
        content = BoxLayout(orientation='vertical', padding=dp(12), spacing=dp(10))
        content.add_widget(Label(text=msg, color=TEXT_FG, halign='center',
                                 text_size=(Window.width * 0.7, None)))
        popup = Popup(title=title, content=content,
                      size_hint=(0.85, None), height=dp(220))
        ok = Button(text="OK", size_hint_y=None, height=dp(44),
                    background_color=ACCENT, color=TEXT_FG)
        ok.bind(on_release=popup.dismiss)
        content.add_widget(ok)
        popup.open()


if __name__ == "__main__":
    NotasApp().run()
