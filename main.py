"""
Voice Dictation - Фоновое приложение для голосового ввода
Дизайн и плавная анимация в стиле Aqua Voice (тёмная тема)
"""

import sys
import os
import time
import threading
import json
import logging
import ctypes
from pathlib import Path
import math

# Фикс кодировки в Windows
if sys.platform == 'win32':
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding='utf-8')
        except Exception:
            pass
    try:
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
    except Exception:
        pass

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
log = logging.getLogger(__name__)

from voice_dictation import (
    VoiceDictationCore,
    Settings,
    format_trigger_key,
    normalize_trigger_key,
    pynput_key_to_name,
    PRESET_TRIGGERS,
)

# Цветовая палитра в стиле Aqua Voice (тёмная тема)
COLORS = {
    'bg_dark': '#090d16',           # Основной фон
    'bg_card': '#111827',           # Фон карточек
    'bg_pill': '#0d1322',           # Фон плавающей пилюли
    'bg_hover': '#1a2438',          # Фон при наведении
    'accent': '#4992ff',            # Основной акцент
    'accent_cyan': '#5eead4',       # Бирюзовый отблеск
    'accent_hover': '#6bb5ff',      # Акцент при наведении
    'accent_glow': '#2563eb',       # Свечение
    'processing': '#818cf8',        # Индиго для обработки
    'success': '#10b981',           # Зелёный
    'warning': '#f59e0b',           # Оранжевый
    'error': '#ef4444',             # Красный
    'text_primary': '#f8fafc',      # Основной текст
    'text_secondary': '#94a3b8',    # Вторичный текст
    'text_muted': '#64748b',        # Приглушённый текст
    'border': '#1e293b',            # Границы
    'orb_blue': '#54a7fa',          # Голубой orb
    'orb_light': '#bfe4ff',         # Блик orb
}


def _apply_win32_pill_style(window: tk.Toplevel, width: int, height: int, radius: int):
    """Сделать окно пилюлей с закруглёнными краями и без перехвата фокуса (WS_EX_NOACTIVATE)."""
    if sys.platform != 'win32':
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            hwnd = window.winfo_id()

        # Закруглённые края
        rgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, width + 1, height + 1, radius, radius)
        ctypes.windll.user32.SetWindowRgn(hwnd, rgn, True)

        # WS_EX_NOACTIVATE | WS_EX_TOPMOST | WS_EX_TOOLWINDOW — не крадёт фокус у активного окна!
        GWL_EXSTYLE = -20
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_TOPMOST = 0x00000008
        WS_EX_NOACTIVATE = 0x08000000
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ctypes.windll.user32.SetWindowLongW(
            hwnd, GWL_EXSTYLE, style | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE
        )
    except Exception as e:
        log.debug(f"Не удалось применить Win32 стиль пилюли: {e}")


def _lerp_color(c1: str, c2: str, t: float) -> str:
    """Линейная интерполяция между двумя hex-цветами."""
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


class AquaPopup:
    """Плавающая пилюля записи в стиле Aqua Voice с 60 FPS анимацией."""

    WIDTH = 340
    HEIGHT = 54

    def __init__(self, root: tk.Tk, opacity: float = 0.95):
        self.root = root
        self.opacity = opacity
        self.window: tk.Toplevel | None = None
        self.canvas: tk.Canvas | None = None
        self.mode = 'idle'  # 'recording' | 'processing' | 'done' | 'error'
        self.status_text = ''
        self.start_time = 0.0
        self.smooth_level = 0.0
        self._anim_after_id = None
        self._hide_after_id = None
        self._fade_after_id = None
        self._get_level_cb = None

    def show_recording(self, get_level_cb, opacity: float):
        self.opacity = opacity
        self._get_level_cb = get_level_cb
        self._cancel_timers()
        self.mode = 'recording'
        self.status_text = ''
        self.start_time = time.perf_counter()
        self.smooth_level = 0.05
        self._ensure_window()
        self.window.attributes('-alpha', self.opacity)
        self._animate()

    def show_processing(self):
        if not self.window:
            return
        self._cancel_hide_timers()
        self.mode = 'processing'
        self.status_text = 'Распознаю...'

    def show_result(self, text: str, ok: bool = True, delay_ms: int = 1100):
        if not self.window:
            return
        self._cancel_hide_timers()
        self.mode = 'done' if ok else 'error'
        self.status_text = (text[:32] + '...') if len(text) > 32 else text
        self._hide_after_id = self.root.after(delay_ms, self._start_fade_out)

    def hide_immediate(self):
        self._cancel_timers()
        self.mode = 'idle'
        if self.window:
            try:
                self.window.destroy()
            except Exception:
                pass
            self.window = None
            self.canvas = None

    def _ensure_window(self):
        if self.window and self.window.winfo_exists():
            return
        self.window = tk.Toplevel(self.root)
        self.window.title("")
        self.window.configure(bg=COLORS['bg_pill'])
        self.window.resizable(False, False)
        self.window.overrideredirect(True)
        self.window.attributes('-topmost', True)
        self.window.attributes('-alpha', self.opacity)

        sw = self.window.winfo_screenwidth()
        sh = self.window.winfo_screenheight()
        x = (sw - self.WIDTH) // 2
        y = sh - 104
        self.window.geometry(f"{self.WIDTH}x{self.HEIGHT}+{x}+{y}")

        self.canvas = tk.Canvas(
            self.window,
            width=self.WIDTH,
            height=self.HEIGHT,
            bg=COLORS['bg_pill'],
            highlightthickness=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        _apply_win32_pill_style(self.window, self.WIDTH, self.HEIGHT, self.HEIGHT)

    def _cancel_hide_timers(self):
        if self._hide_after_id:
            try:
                self.root.after_cancel(self._hide_after_id)
            except Exception:
                pass
            self._hide_after_id = None
        if self._fade_after_id:
            try:
                self.root.after_cancel(self._fade_after_id)
            except Exception:
                pass
            self._fade_after_id = None

    def _cancel_timers(self):
        self._cancel_hide_timers()
        if self._anim_after_id:
            try:
                self.root.after_cancel(self._anim_after_id)
            except Exception:
                pass
            self._anim_after_id = None

    def _start_fade_out(self, step: int = 0):
        if not self.window or not self.window.winfo_exists():
            return
        steps = 10
        if step >= steps:
            self.hide_immediate()
            return
        alpha = self.opacity * (1.0 - (step + 1) / steps)
        try:
            self.window.attributes('-alpha', max(0.0, alpha))
        except Exception:
            self.hide_immediate()
            return
        self._fade_after_id = self.root.after(20, lambda: self._start_fade_out(step + 1))

    def _animate(self):
        if not self.window or not self.canvas or self.mode == 'idle':
            return
        try:
            if not self.window.winfo_exists():
                return
        except Exception:
            return

        c = self.canvas
        c.delete('all')
        t = time.perf_counter()

        # Тонкая внутренняя рамка пилюли
        c.create_rectangle(1, 1, self.WIDTH - 2, self.HEIGHT - 2, outline='#1e293b', width=1)

        # 1. Левый светящийся Orb
        orb_cx, orb_cy = 30, self.HEIGHT // 2
        if self.mode == 'recording':
            raw = self._get_level_cb() if self._get_level_cb else 0.0
            # Быстрая атака, плавное затухание для живой речи
            alpha_s = 0.45 if raw > self.smooth_level else 0.22
            self.smooth_level = self.smooth_level * (1.0 - alpha_s) + raw * alpha_s
            pulse = 1.0 + 0.14 * math.sin(t * 5.0) + self.smooth_level * 0.35
            glow_r = 14 * pulse
            core_r = 9.5 + self.smooth_level * 2.5
            c.create_oval(
                orb_cx - glow_r, orb_cy - glow_r, orb_cx + glow_r, orb_cy + glow_r,
                fill='#1a3a6e', outline=''
            )
            c.create_oval(
                orb_cx - core_r, orb_cy - core_r, orb_cx + core_r, orb_cy + core_r,
                fill=COLORS['orb_blue'], outline=''
            )
            c.create_oval(
                orb_cx - core_r * 0.48, orb_cy - core_r * 0.52,
                orb_cx + core_r * 0.18, orb_cy + core_r * 0.08,
                fill=COLORS['orb_light'], outline=''
            )
        elif self.mode == 'processing':
            pulse = 1.0 + 0.16 * math.sin(t * 8.0)
            r = 10.5 * pulse
            c.create_oval(orb_cx - r - 3, orb_cy - r - 3, orb_cx + r + 3, orb_cy + r + 3, fill='#2b2a6b', outline='')
            c.create_oval(orb_cx - r, orb_cy - r, orb_cx + r, orb_cy + r, fill=COLORS['processing'], outline='')
        elif self.mode == 'done':
            c.create_oval(orb_cx - 11, orb_cy - 11, orb_cx + 11, orb_cy + 11, fill='#064e3b', outline='')
            c.create_oval(orb_cx - 8, orb_cy - 8, orb_cx + 8, orb_cy + 8, fill=COLORS['success'], outline='')
        else:
            c.create_oval(orb_cx - 8, orb_cy - 8, orb_cx + 8, orb_cy + 8, fill=COLORS['error'], outline='')

        # 2. Центр: живая волна (при записи), шиммер (при обработке) или текст результата
        if self.mode == 'recording':
            self._draw_waveform(c, t, x_start=60, x_end=self.WIDTH - 64, cy=self.HEIGHT // 2)
            elapsed = max(0, int(t - self.start_time))
            mins, secs = divmod(elapsed, 60)
            c.create_text(
                self.WIDTH - 32, self.HEIGHT // 2,
                text=f"{mins}:{secs:02d}",
                font=('Segoe UI', 9, 'bold'),
                fill=COLORS['text_secondary']
            )
        elif self.mode == 'processing':
            self._draw_shimmer_wave(c, t, x_start=60, x_end=195, cy=self.HEIGHT // 2)
            c.create_text(
                205, self.HEIGHT // 2,
                text=self.status_text,
                anchor='w',
                font=('Segoe UI', 10, 'bold'),
                fill=COLORS['text_primary']
            )
        else:
            color = COLORS['text_primary'] if self.mode == 'done' else COLORS['warning']
            c.create_text(
                56, self.HEIGHT // 2,
                text=self.status_text,
                anchor='w',
                font=('Segoe UI', 10),
                fill=color
            )

        self._anim_after_id = self.root.after(16, self._animate)

    def _draw_waveform(self, c: tk.Canvas, t: float, x_start: int, x_end: int, cy: int):
        num_bars = 22
        span = x_end - x_start
        step = span / num_bars
        lvl = max(0.06, self.smooth_level)

        for i in range(num_bars):
            norm_i = i / (num_bars - 1)
            # Колоколообразная огибающая как в Aqua Voice
            bell = math.sin(norm_i * math.pi) ** 0.75
            wave1 = math.sin(t * 9.5 - i * 0.45)
            wave2 = math.cos(t * 5.2 + i * 0.75)
            amp = (0.35 + 0.65 * (0.5 + 0.5 * (0.65 * wave1 + 0.35 * wave2)))
            half_h = max(2.2, (3.0 + lvl * 16.5 * amp) * (0.3 + 0.7 * bell))

            x = x_start + (i + 0.5) * step
            color = _lerp_color(COLORS['accent_cyan'], COLORS['accent'], norm_i)
            c.create_line(
                x, cy - half_h, x, cy + half_h,
                fill=color, width=3.5, capstyle=tk.ROUND
            )

    def _draw_shimmer_wave(self, c: tk.Canvas, t: float, x_start: int, x_end: int, cy: int):
        num_bars = 14
        step = (x_end - x_start) / num_bars
        for i in range(num_bars):
            phase = (t * 6.0 - i * 0.4)
            half_h = 3.0 + 7.5 * (0.5 + 0.5 * math.sin(phase))
            x = x_start + (i + 0.5) * step
            color = _lerp_color(COLORS['accent'], COLORS['processing'], i / (num_bars - 1))
            c.create_line(x, cy - half_h, x, cy + half_h, fill=color, width=3.2, capstyle=tk.ROUND)


class VoiceDictationApp:
    """Фоновое приложение с дизайном в стиле Aqua Voice"""

    def __init__(self):
        self.core = VoiceDictationCore()
        self.core.on_status_change = self._on_status_change
        self.root = tk.Tk()
        self.is_minimized = False
        self.popup = AquaPopup(self.root, opacity=self.core.settings.popup_opacity)
        self.current_text = ""
        self.tray_icon = None
        self._tray_started = False
        self._orb_phase = 0.0

        self._build_ui()

    def _build_ui(self):
        """Построить главное окно приложения"""
        self.root.title("Voice Dictation")
        self.root.geometry("440x600")
        self.root.configure(bg=COLORS['bg_dark'])
        self.root.resizable(False, False)

        try:
            icon_path = Path(__file__).parent / 'icon.ico'
            if icon_path.exists():
                self.root.iconbitmap(str(icon_path))
        except Exception:
            pass

        self.root.protocol('WM_DELETE_WINDOW', self._minimize_to_tray)
        self._setup_tray()

        container = tk.Frame(self.root, bg=COLORS['bg_dark'])
        container.pack(fill=tk.BOTH, expand=True, padx=28, pady=24)

        # Заголовок с анимированным orb
        header = tk.Frame(container, bg=COLORS['bg_dark'])
        header.pack(fill=tk.X, pady=(0, 20))

        self.orb_canvas = tk.Canvas(header, width=88, height=88, bg=COLORS['bg_dark'], highlightthickness=0)
        self.orb_canvas.pack()
        self._animate_orb()

        title_frame = tk.Frame(header, bg=COLORS['bg_dark'])
        title_frame.pack(pady=(12, 0))

        tk.Label(
            title_frame,
            text="Voice Dictation",
            font=('Segoe UI', 22, 'bold'),
            bg=COLORS['bg_dark'],
            fg=COLORS['text_primary']
        ).pack()

        tk.Label(
            title_frame,
            text="Быстрый голосовой ввод в стиле Aqua",
            font=('Segoe UI', 10),
            bg=COLORS['bg_dark'],
            fg=COLORS['text_muted']
        ).pack(pady=(4, 0))

        # Карточка статуса
        status_card = tk.Frame(container, bg=COLORS['bg_card'], padx=20, pady=16)
        status_card.pack(fill=tk.X, pady=(0, 14))

        self.status_dot = tk.Canvas(status_card, width=16, height=16, bg=COLORS['bg_card'], highlightthickness=0)
        self.status_dot.pack(side=tk.LEFT)
        self._set_status_dot(COLORS['warning'])

        status_text_frame = tk.Frame(status_card, bg=COLORS['bg_card'])
        status_text_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(12, 0))

        self.status_label = tk.Label(
            status_text_frame,
            text="Загрузка модели...",
            font=('Segoe UI', 12, 'bold'),
            bg=COLORS['bg_card'],
            fg=COLORS['text_primary'],
            anchor='w'
        )
        self.status_label.pack(fill=tk.X)

        self.status_detail = tk.Label(
            status_text_frame,
            text=f"Клавиша: {format_trigger_key(self.core.settings.trigger_key)}",
            font=('Segoe UI', 10),
            bg=COLORS['bg_card'],
            fg=COLORS['text_muted'],
            anchor='w'
        )
        self.status_detail.pack(fill=tk.X, pady=(2, 0))

        # Инструкция
        instruction_card = tk.Frame(container, bg=COLORS['bg_card'], padx=20, pady=16)
        instruction_card.pack(fill=tk.X, pady=(0, 16))

        tk.Label(
            instruction_card,
            text="Как использовать",
            font=('Segoe UI', 11, 'bold'),
            bg=COLORS['bg_card'],
            fg=COLORS['text_primary'],
            anchor='w'
        ).pack(fill=tk.X, pady=(0, 10))

        self.step1_label = self._add_instruction_row(instruction_card, "1", "")
        self._add_instruction_row(instruction_card, "2", "Говорите в микрофон (Esc — отмена)")
        self._add_instruction_row(instruction_card, "3", "Текст вставится в активное окно")
        self._refresh_instruction_text()

        # Кнопки
        buttons_frame = tk.Frame(container, bg=COLORS['bg_dark'])
        buttons_frame.pack(fill=tk.X, pady=(6, 0))

        self._create_button(
            buttons_frame, "⚙️  Настройки и клавиши", COLORS['bg_card'], COLORS['text_primary'], self._open_settings
        ).pack(fill=tk.X, pady=(0, 10))

        self._create_button(
            buttons_frame, "📜  История диктовок", COLORS['bg_card'], COLORS['text_primary'], self._open_history
        ).pack(fill=tk.X, pady=(0, 10))

        self._create_button(
            buttons_frame, "✕  Выход", COLORS['bg_card'], COLORS['error'], self._quit_app
        ).pack(fill=tk.X)

        self.model_info_label = tk.Label(
            container,
            text="",
            font=('Segoe UI', 9),
            bg=COLORS['bg_dark'],
            fg=COLORS['text_muted']
        )
        self.model_info_label.pack(side=tk.BOTTOM, pady=(14, 0))
        self._refresh_model_info()

    def _add_instruction_row(self, parent, num: str, text: str) -> tk.Label:
        row = tk.Frame(parent, bg=COLORS['bg_card'])
        row.pack(fill=tk.X, pady=4)
        num_canvas = tk.Canvas(row, width=24, height=24, bg=COLORS['bg_card'], highlightthickness=0)
        num_canvas.pack(side=tk.LEFT)
        num_canvas.create_oval(2, 2, 22, 22, fill=COLORS['accent'], outline='')
        num_canvas.create_text(12, 12, text=num, font=('Segoe UI', 10, 'bold'), fill='white')
        lbl = tk.Label(
            row, text=text, font=('Segoe UI', 10), bg=COLORS['bg_card'], fg=COLORS['text_secondary'], anchor='w'
        )
        lbl.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(12, 0))
        return lbl

    def _refresh_instruction_text(self):
        key_str = format_trigger_key(self.core.settings.trigger_key)
        if self.core.settings.activation_mode == "toggle":
            self.step1_label.config(text=f"Нажмите {key_str} для старта/стопа")
        else:
            self.step1_label.config(text=f"Зажмите {key_str} и говорите")

    def _refresh_model_info(self):
        s = self.core.settings
        mode_lbl = "удержание" if s.activation_mode == "hold" else "переключатель"
        self.model_info_label.config(text=f"{s.model_size} • {s.device} • {s.language} • {mode_lbl}")

    def _set_status_dot(self, color: str):
        self.status_dot.delete('all')
        self.status_dot.create_oval(2, 2, 14, 14, fill=color, outline='')

    def _animate_orb(self):
        """Плавная дыхательная анимация orb в главном окне."""
        try:
            if not self.root.winfo_exists():
                return
        except Exception:
            return

        if not self.is_minimized:
            self._orb_phase += 0.08
            pulse = math.sin(self._orb_phase)
            c = self.orb_canvas
            c.delete('all')
            cx, cy = 44, 44

            if self.core.is_recording:
                lvl = self.core.recorder.get_level()
                r_outer = 34 + lvl * 8 + pulse * 2
                r_mid = 26 + lvl * 5
                outer_col = '#1d4ed8'
                mid_col = COLORS['accent_cyan']
            else:
                r_outer = 33 + pulse * 3.0
                r_mid = 25 + pulse * 1.2
                outer_col = '#172e5c'
                mid_col = COLORS['orb_blue']

            c.create_oval(cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer, fill=outer_col, outline='')
            c.create_oval(cx - r_mid, cy - r_mid, cx + r_mid, cy + r_mid, fill=mid_col, outline='')
            c.create_oval(cx - 18, cy - 18, cx + 18, cy + 18, fill=COLORS['accent'], outline='')
            c.create_oval(cx - 11, cy - 13, cx + 4, cy + 1, fill=COLORS['orb_light'], outline='')

        self.root.after(33, self._animate_orb)

    def _create_button(self, parent, text, bg_color, fg_color, command):
        btn = tk.Frame(parent, bg=bg_color, padx=18, pady=12)
        btn.pack_propagate(False)
        btn.configure(height=46)

        label = tk.Label(
            btn, text=text, font=('Segoe UI', 11), bg=bg_color, fg=fg_color, cursor='hand2'
        )
        label.pack(expand=True)

        def on_enter(_e):
            btn.configure(bg=COLORS['bg_hover'])
            label.configure(bg=COLORS['bg_hover'])

        def on_leave(_e):
            btn.configure(bg=bg_color)
            label.configure(bg=bg_color)

        for w in (btn, label):
            w.bind('<Enter>', on_enter)
            w.bind('<Leave>', on_leave)
            w.bind('<Button-1>', lambda _e: command())

        return btn

    def _setup_tray(self):
        try:
            import pystray
            from PIL import Image, ImageDraw

            def create_image():
                image = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
                dc = ImageDraw.Draw(image)
                dc.ellipse([6, 6, 58, 58], fill=(73, 146, 255, 110))
                dc.ellipse([12, 12, 52, 52], fill=(84, 167, 250, 255))
                dc.ellipse([20, 18, 36, 32], fill=(216, 240, 255, 220))
                return image

            self.tray_icon = pystray.Icon(
                'Voice Dictation',
                create_image(),
                'Voice Dictation',
                menu=pystray.Menu(
                    pystray.MenuItem('Показать окно', lambda _i, _item: self.root.after(0, self._restore_window), default=True),
                    pystray.MenuItem('Настройки', lambda _i, _item: self.root.after(0, self._open_settings)),
                    pystray.MenuItem('История', lambda _i, _item: self.root.after(0, self._open_history)),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem('Выход', lambda _i, _item: self.root.after(0, self._quit_app)),
                )
            )
        except Exception as e:
            log.warning(f"pystray недоступен: {e}")
            self.tray_icon = None

    def _minimize_to_tray(self):
        if self.tray_icon:
            self.root.withdraw()
            self.is_minimized = True
        else:
            self._quit_app()

    def _restore_window(self):
        self.is_minimized = False
        self.root.deiconify()
        self.root.lift()
        self.root.attributes('-topmost', True)
        self.root.attributes('-topmost', False)

    def _on_status_change(self, status):
        """Потокобезопасная пересылка статуса из фонового потока в главный поток Tkinter."""
        try:
            self.root.after(0, self._handle_status, status)
        except Exception:
            pass

    def _handle_status(self, status):
        """Обработка статусов ядра в главном потоке GUI."""
        status_type = status.get('type')

        if status_type == 'model_loading':
            self._set_status_dot(COLORS['warning'])
            self.status_label.config(text="Загрузка модели...", fg=COLORS['warning'])
            self.status_detail.config(text=f"Whisper {self.core.settings.model_size}")

        elif status_type == 'model_ready':
            self._set_status_dot(COLORS['success'])
            self.status_label.config(text="Готово к работе", fg=COLORS['text_primary'])
            self.status_detail.config(text=f"Клавиша: {format_trigger_key(self.core.settings.trigger_key)}")

        elif status_type == 'model_error':
            self._set_status_dot(COLORS['error'])
            self.status_label.config(text="Ошибка модели", fg=COLORS['error'])
            self.status_detail.config(text="Проверьте настройки модели")

        elif status_type == 'recording_started':
            self._set_status_dot(COLORS['error'])
            self.status_label.config(text="Запись...", fg=COLORS['error'])
            self.status_detail.config(text="Говорите в микрофон")
            if self.core.settings.show_popup:
                self.popup.show_recording(self.core.recorder.get_level, self.core.settings.popup_opacity)

        elif status_type == 'processing':
            self._set_status_dot(COLORS['processing'])
            self.status_label.config(text="Распознавание...", fg=COLORS['processing'])
            self.status_detail.config(text="Почти готово")
            if self.core.settings.show_popup:
                self.popup.show_processing()

        elif status_type == 'text_ready':
            text = status.get('text', '')
            self._set_status_dot(COLORS['success'])
            self.status_label.config(text="Готово!", fg=COLORS['success'])
            self.status_detail.config(text=text[:40] + "..." if len(text) > 40 else text)
            self.current_text = text
            if self.core.settings.show_popup:
                self.popup.show_result(text, ok=True, delay_ms=1100)

        elif status_type == 'too_short':
            self._set_status_dot(COLORS['warning'])
            self.status_label.config(text="Слишком коротко", fg=COLORS['warning'])
            self.status_detail.config(text="Удерживайте клавишу дольше")
            if self.core.settings.show_popup:
                self.popup.show_result("Слишком коротко", ok=False, delay_ms=800)

        elif status_type == 'not_recognized':
            self._set_status_dot(COLORS['warning'])
            self.status_label.config(text="Речь не распознана", fg=COLORS['warning'])
            self.status_detail.config(text="Попробуйте ещё раз")
            if self.core.settings.show_popup:
                self.popup.show_result("Речь не распознана", ok=False, delay_ms=1000)

        elif status_type == 'recording_cancelled':
            self._set_status_dot(COLORS['text_muted'])
            self.status_label.config(text="Отменено", fg=COLORS['text_muted'])
            self.status_detail.config(text=f"Клавиша: {format_trigger_key(self.core.settings.trigger_key)}")
            self.popup.hide_immediate()

        elif status_type == 'error':
            self._set_status_dot(COLORS['error'])
            self.status_label.config(text="Ошибка", fg=COLORS['error'])
            self.status_detail.config(text="Проверьте микрофон")
            if self.core.settings.show_popup:
                self.popup.show_result("Ошибка микрофона", ok=False, delay_ms=1400)

    def _open_settings(self):
        self._restore_window()
        SettingsWindow(self)

    def _open_history(self):
        self._restore_window()
        HistoryWindow(self)

    def _quit_app(self):
        self.popup.hide_immediate()
        self.core.stop()
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass
        sys.exit(0)

    def run(self):
        threading.Thread(target=self.core.start, daemon=True).start()
        if self.tray_icon and not self._tray_started:
            self._tray_started = True
            threading.Thread(target=self.tray_icon.run, daemon=True).start()
        self.root.mainloop()


class SettingsWindow:
    """Окно настроек с интерактивным захватом горячих клавиш."""

    def __init__(self, app: VoiceDictationApp):
        self.app = app
        self.core = app.core
        self.settings = self.core.settings
        self._capture_listener = None
        self._capturing = False
        self._captured_keys = set()
        self._best_combo = self.settings.trigger_key

        self.window = tk.Toplevel(app.root)
        self.window.title("Настройки")
        self.window.geometry("490x660")
        self.window.configure(bg=COLORS['bg_dark'])
        self.window.resizable(False, False)
        self.window.transient(app.root)
        self.window.grab_set()
        self.window.protocol('WM_DELETE_WINDOW', self._close)

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self.window, bg=COLORS['bg_dark'])
        container.pack(fill=tk.BOTH, expand=True, padx=28, pady=24)

        tk.Label(
            container, text="Настройки", font=('Segoe UI', 20, 'bold'),
            bg=COLORS['bg_dark'], fg=COLORS['text_primary']
        ).pack(pady=(0, 18))

        # Клавиша активации + захват
        key_section = tk.Frame(container, bg=COLORS['bg_card'], padx=16, pady=14)
        key_section.pack(fill=tk.X, pady=(0, 14))

        tk.Label(
            key_section, text="Горячая клавиша (или комбинация)",
            font=('Segoe UI', 11, 'bold'), bg=COLORS['bg_card'], fg=COLORS['text_primary'], anchor='w'
        ).pack(fill=tk.X, pady=(0, 8))

        key_row = tk.Frame(key_section, bg=COLORS['bg_card'])
        key_row.pack(fill=tk.X)

        self.key_var = tk.StringVar(value=self.settings.trigger_key)
        preset_values = list(PRESET_TRIGGERS)
        if self.settings.trigger_key not in preset_values:
            preset_values.insert(0, self.settings.trigger_key)

        self.key_combo = ttk.Combobox(
            key_row, textvariable=self.key_var, values=preset_values,
            state='readonly', font=('Segoe UI', 10), width=20
        )
        self.key_combo.pack(side=tk.LEFT)
        self.key_combo.bind('<<ComboboxSelected>>', self._on_key_change)

        self.capture_btn = tk.Button(
            key_row, text="⌨️ Назначить...", font=('Segoe UI', 10, 'bold'),
            bg=COLORS['accent'], fg='white', relief=tk.FLAT, cursor='hand2',
            padx=12, pady=4, command=self._toggle_capture
        )
        self.capture_btn.pack(side=tk.LEFT, padx=(10, 0))

        self.key_hint = tk.Label(
            key_section,
            text=f"Активно: {format_trigger_key(self.key_var.get())}",
            font=('Segoe UI', 9), bg=COLORS['bg_card'], fg=COLORS['accent_hover'], anchor='w'
        )
        self.key_hint.pack(anchor='w', pady=(8, 0))

        # Режим активации
        mode_row = tk.Frame(key_section, bg=COLORS['bg_card'])
        mode_row.pack(fill=tk.X, pady=(10, 0))
        tk.Label(
            mode_row, text="Режим:", font=('Segoe UI', 10),
            bg=COLORS['bg_card'], fg=COLORS['text_secondary'], width=12, anchor='w'
        ).pack(side=tk.LEFT)
        self.mode_var = tk.StringVar(value=self.settings.activation_mode)
        ttk.Radiobutton(mode_row, text="Удерживать", variable=self.mode_var, value="hold").pack(side=tk.LEFT, padx=(0, 12))
        ttk.Radiobutton(mode_row, text="Нажать / Нажать", variable=self.mode_var, value="toggle").pack(side=tk.LEFT)

        # Распознавание
        recog_section = tk.Frame(container, bg=COLORS['bg_card'], padx=16, pady=14)
        recog_section.pack(fill=tk.X, pady=(0, 14))

        tk.Label(
            recog_section, text="Распознавание (Whisper)",
            font=('Segoe UI', 11, 'bold'), bg=COLORS['bg_card'], fg=COLORS['text_primary'], anchor='w'
        ).pack(fill=tk.X, pady=(0, 8))

        self.lang_var = self._add_combo_row(recog_section, "Язык:", self.settings.language, ['ru', 'en', 'auto'])
        self.model_var = self._add_combo_row(
            recog_section, "Модель:", self.settings.model_size, ['tiny', 'base', 'small', 'medium']
        )
        self.device_var = self._add_combo_row(recog_section, "Устройство:", self.settings.device, ['cpu', 'cuda'])

        # Поведение
        behavior_section = tk.Frame(container, bg=COLORS['bg_card'], padx=16, pady=14)
        behavior_section.pack(fill=tk.X, pady=(0, 14))

        tk.Label(
            behavior_section, text="Поведение и звуки",
            font=('Segoe UI', 11, 'bold'), bg=COLORS['bg_card'], fg=COLORS['text_primary'], anchor='w'
        ).pack(fill=tk.X, pady=(0, 6))

        self.show_popup_var = tk.BooleanVar(value=self.settings.show_popup)
        self._create_checkbox(behavior_section, "Показывать анимацию записи (пилюлю)", self.show_popup_var)

        self.auto_paste_var = tk.BooleanVar(value=self.settings.auto_paste)
        self._create_checkbox(behavior_section, "Автоматически вставлять в активное окно", self.auto_paste_var)

        self.play_sounds_var = tk.BooleanVar(value=self.settings.play_sounds)
        self._create_checkbox(behavior_section, "Звуковые эффекты (старт / стоп / готово)", self.play_sounds_var)

        self.history_var = tk.BooleanVar(value=self.settings.history_enabled)
        self._create_checkbox(behavior_section, "Сохранять историю диктовок", self.history_var)

        opacity_row = tk.Frame(behavior_section, bg=COLORS['bg_card'])
        opacity_row.pack(fill=tk.X, pady=(8, 0))
        tk.Label(
            opacity_row, text="Прозрачность:", font=('Segoe UI', 10),
            bg=COLORS['bg_card'], fg=COLORS['text_secondary'], anchor='w'
        ).pack(side=tk.LEFT)

        self.opacity_var = tk.DoubleVar(value=self.settings.popup_opacity)
        tk.Scale(
            opacity_row, variable=self.opacity_var, from_=0.5, to=1.0, resolution=0.05,
            orient=tk.HORIZONTAL, bg=COLORS['bg_card'], fg=COLORS['text_primary'],
            troughcolor=COLORS['bg_dark'], highlightthickness=0, length=210
        ).pack(side=tk.LEFT, padx=(10, 0))

        # Кнопки
        buttons_frame = tk.Frame(container, bg=COLORS['bg_dark'])
        buttons_frame.pack(fill=tk.X, pady=(6, 0))

        self._create_button(buttons_frame, "Сохранить", COLORS['accent'], 'white', self._save_settings).pack(
            side=tk.LEFT, padx=(0, 8), fill=tk.X, expand=True
        )
        self._create_button(buttons_frame, "Отмена", COLORS['bg_card'], COLORS['text_secondary'], self._close).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )

    def _add_combo_row(self, parent, label_text: str, initial: str, values: list) -> tk.StringVar:
        row = tk.Frame(parent, bg=COLORS['bg_card'])
        row.pack(fill=tk.X, pady=4)
        tk.Label(
            row, text=label_text, font=('Segoe UI', 10),
            bg=COLORS['bg_card'], fg=COLORS['text_secondary'], anchor='w', width=14
        ).pack(side=tk.LEFT)
        var = tk.StringVar(value=initial)
        ttk.Combobox(row, textvariable=var, values=values, state='readonly', width=18).pack(side=tk.LEFT)
        return var

    def _create_checkbox(self, parent, text, variable):
        frame = tk.Frame(parent, bg=COLORS['bg_card'])
        frame.pack(fill=tk.X, pady=2)
        tk.Checkbutton(
            frame, text=text, variable=variable, font=('Segoe UI', 10),
            bg=COLORS['bg_card'], fg=COLORS['text_primary'],
            selectcolor=COLORS['bg_dark'], activebackground=COLORS['bg_card'],
            activeforeground=COLORS['text_primary']
        ).pack(anchor='w')

    def _create_button(self, parent, text, bg_color, fg_color, command):
        btn = tk.Frame(parent, bg=bg_color, padx=18, pady=12)
        btn.pack_propagate(False)
        btn.configure(height=46)
        label = tk.Label(btn, text=text, font=('Segoe UI', 11, 'bold'), bg=bg_color, fg=fg_color, cursor='hand2')
        label.pack(expand=True)

        def on_enter(_e):
            btn.configure(bg=COLORS['bg_hover'])
            label.configure(bg=COLORS['bg_hover'])

        def on_leave(_e):
            btn.configure(bg=bg_color)
            label.configure(bg=bg_color)

        for w in (btn, label):
            w.bind('<Enter>', on_enter)
            w.bind('<Leave>', on_leave)
            w.bind('<Button-1>', lambda _e: command())
        return btn

    def _on_key_change(self, _event=None):
        self.key_hint.config(text=f"Активно: {format_trigger_key(self.key_var.get())}")

    def _toggle_capture(self):
        if self._capturing:
            self._stop_capture()
            return
        self._capturing = True
        self._captured_keys.clear()
        self._best_combo = ""
        self.capture_btn.config(text="Нажмите клавишу...", bg=COLORS['warning'])
        self.key_hint.config(text="Нажмите любую клавишу или комбинацию (Esc — отмена)")

        from pynput import keyboard

        def on_press(key):
            if not self._capturing:
                return False
            name = pynput_key_to_name(key)
            if not name:
                return True
            if name == 'esc':
                self.window.after(0, self._stop_capture)
                return False
            self._captured_keys.add(name)
            combo = normalize_trigger_key('+'.join(sorted(
                self._captured_keys,
                key=lambda k: (0 if k.startswith(('ctrl', 'shift', 'alt', 'cmd')) else 1, k)
            )))
            self._best_combo = combo
            self.window.after(0, lambda c=combo: self.key_hint.config(text=f"Захвачено: {format_trigger_key(c)}"))
            return True

        def on_release(key):
            if not self._capturing:
                return False
            if self._best_combo:
                combo = self._best_combo
                self.window.after(0, lambda c=combo: self._finish_capture(c))
                return False
            return True

        self._capture_listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self._capture_listener.daemon = True
        self._capture_listener.start()

    def _finish_capture(self, combo: str):
        self._stop_capture()
        self.key_var.set(combo)
        vals = list(self.key_combo['values'])
        if combo not in vals:
            self.key_combo['values'] = [combo] + vals
        self._on_key_change()

    def _stop_capture(self):
        self._capturing = False
        if self._capture_listener:
            try:
                self._capture_listener.stop()
            except Exception:
                pass
            self._capture_listener = None
        self.capture_btn.config(text="⌨️ Назначить...", bg=COLORS['accent'])
        self._on_key_change()

    def _save_settings(self):
        self._stop_capture()
        self.core.update_settings(
            trigger_key=self.key_var.get(),
            activation_mode=self.mode_var.get(),
            language=self.lang_var.get(),
            model_size=self.model_var.get(),
            device=self.device_var.get(),
            show_popup=self.show_popup_var.get(),
            auto_paste=self.auto_paste_var.get(),
            play_sounds=self.play_sounds_var.get(),
            history_enabled=self.history_var.get(),
            popup_opacity=self.opacity_var.get(),
        )
        self.app.status_label.config(text="Настройки сохранены", fg=COLORS['success'])
        self.app.status_detail.config(text=f"Клавиша: {format_trigger_key(self.core.settings.trigger_key)}")
        self.app._refresh_instruction_text()
        self.app._refresh_model_info()
        messagebox.showinfo("Готово", "Настройки сохранены!", parent=self.window)
        self.window.destroy()

    def _close(self):
        self._stop_capture()
        self.window.destroy()


class HistoryWindow:
    """Окно истории с дизайном в стиле Aqua Voice"""

    def __init__(self, app: VoiceDictationApp):
        self.app = app
        self.window = tk.Toplevel(app.root)
        self.window.title("История")
        self.window.geometry("520x500")
        self.window.configure(bg=COLORS['bg_dark'])
        self.window.transient(app.root)

        self._build_ui()
        self._load_history()

    def _build_ui(self):
        container = tk.Frame(self.window, bg=COLORS['bg_dark'])
        container.pack(fill=tk.BOTH, expand=True, padx=28, pady=24)

        tk.Label(
            container, text="История диктовок", font=('Segoe UI', 20, 'bold'),
            bg=COLORS['bg_dark'], fg=COLORS['text_primary']
        ).pack(pady=(0, 14))

        self.text_area = scrolledtext.ScrolledText(
            container, font=('Segoe UI', 10), bg=COLORS['bg_card'], fg=COLORS['text_primary'],
            wrap=tk.WORD, height=18, relief=tk.FLAT, padx=14, pady=14
        )
        self.text_area.pack(fill=tk.BOTH, expand=True)

        clear_btn = tk.Button(
            container, text="Очистить историю", font=('Segoe UI', 10),
            bg=COLORS['bg_card'], fg=COLORS['error'], relief=tk.FLAT, cursor='hand2',
            command=self._clear_history, padx=18, pady=10
        )
        clear_btn.pack(pady=(14, 0))
        clear_btn.bind('<Enter>', lambda _e: clear_btn.configure(bg=COLORS['bg_hover']))
        clear_btn.bind('<Leave>', lambda _e: clear_btn.configure(bg=COLORS['bg_card']))

    def _load_history(self):
        history_path = Path.home() / ".voice_dictation" / "history.json"
        if history_path.exists():
            try:
                history = json.loads(history_path.read_text(encoding='utf-8'))
                for item in history[:50]:
                    date = item.get('date', 'Неизвестно')
                    text = item.get('text', '')
                    self.text_area.insert(tk.END, f"[{date}]\n{text}\n\n")
            except Exception as e:
                self.text_area.insert(tk.END, f"Ошибка загрузки: {e}")
        else:
            self.text_area.insert(tk.END, "История пуста. Начните диктовать!")
        self.text_area.config(state=tk.DISABLED)

    def _clear_history(self):
        if messagebox.askyesno("Подтверждение", "Очистить всю историю?", parent=self.window):
            history_path = Path.home() / ".voice_dictation" / "history.json"
            try:
                if history_path.exists():
                    history_path.unlink()
                self.text_area.config(state=tk.NORMAL)
                self.text_area.delete(1.0, tk.END)
                self.text_area.insert(tk.END, "История очищена.")
                self.text_area.config(state=tk.DISABLED)
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось очистить: {e}", parent=self.window)


def _ensure_single_instance() -> bool:
    """Если приложение уже запущено — вывести его окно на передний план и вернуть False."""
    if sys.platform != 'win32':
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        mutex = kernel32.CreateMutexW(None, False, "Local\\VoiceDictation_SingleInstance_Mutex")
        ERROR_ALREADY_EXISTS = 183
        if mutex and kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            hwnd = user32.FindWindowW(None, "Voice Dictation")
            if hwnd:
                SW_RESTORE = 9
                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.SetForegroundWindow(hwnd)
            return False
        # Держим ссылку на mutex до конца работы процесса
        global _INSTANCE_MUTEX
        _INSTANCE_MUTEX = mutex
    except Exception:
        pass
    return True


def main():
    if not _ensure_single_instance():
        return
    app = VoiceDictationApp()
    app.run()


if __name__ == '__main__':
    main()
