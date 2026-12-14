"""
Voice Dictation - ядро приложения для голосового ввода текста (в стиле Aqua Voice).
Обеспечивает запись звука с низкой задержкой, быструю локальную транскрибацию
через faster-whisper, приятные синтезированные звуки, гибкие горячие клавиши
(одиночные и комбинации) и надёжную вставку текста в любое активное окно.
"""

import sys
import os
import io
import wave
import struct
import math
import time
import threading
import json
import logging
import ctypes
from pathlib import Path
from dataclasses import dataclass, asdict, fields
from typing import Optional, Callable, List, Set, Tuple
import queue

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

import numpy as np

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
log = logging.getLogger(__name__)

# Поддерживаемые одиночные клавиши и модификаторы
SINGLE_KEYS = {
    'ctrl', 'ctrl_l', 'ctrl_r',
    'shift', 'shift_l', 'shift_r',
    'alt', 'alt_l', 'alt_r', 'alt_gr',
    'cmd', 'cmd_l', 'cmd_r',
    'caps_lock', 'space', 'tab', 'insert', 'pause', 'scroll_lock', 'num_lock',
    'f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7', 'f8', 'f9', 'f10', 'f11', 'f12',
}

# Популярные пресеты для быстрого выбора в настройках
PRESET_TRIGGERS = [
    'ctrl',
    'ctrl_r',
    'ctrl_l',
    'alt_r',
    'shift_r',
    'caps_lock',
    'ctrl+space',
    'alt+space',
    'ctrl+shift',
    'f9',
    'f10',
    'insert',
]

VALID_TRIGGERS = SINGLE_KEYS | set(PRESET_TRIGGERS)

_KEY_LABELS = {
    'ctrl': 'Ctrl (любой)',
    'ctrl_l': 'Левый Ctrl',
    'ctrl_r': 'Правый Ctrl',
    'shift': 'Shift (любой)',
    'shift_l': 'Левый Shift',
    'shift_r': 'Правый Shift',
    'alt': 'Alt (любой)',
    'alt_l': 'Левый Alt',
    'alt_r': 'Правый Alt',
    'alt_gr': 'AltGr',
    'cmd': 'Win',
    'cmd_l': 'Левый Win',
    'cmd_r': 'Правый Win',
    'caps_lock': 'Caps Lock',
    'space': 'Space',
    'tab': 'Tab',
    'insert': 'Insert',
    'pause': 'Pause',
    'scroll_lock': 'Scroll Lock',
    'num_lock': 'Num Lock',
}

_MODIFIER_ALIASES = {
    'ctrl_l': 'ctrl',
    'ctrl_r': 'ctrl',
    'shift_l': 'shift',
    'shift_r': 'shift',
    'alt_l': 'alt',
    'alt_r': 'alt',
    'alt_gr': 'alt',
    'cmd_l': 'cmd',
    'cmd_r': 'cmd',
}


def normalize_trigger_key(key: str) -> str:
    """Нормализовать строку горячей клавиши или комбинации."""
    if not key or not isinstance(key, str):
        return "ctrl"
    parts = [p.strip().lower() for p in key.split('+') if p.strip()]
    if not parts:
        return "ctrl"
    # Убираем дубликаты, сохраняя порядок
    seen = []
    for p in parts:
        if p not in seen:
            seen.append(p)
    return '+'.join(seen)


_VK = {0xA0:'shift_l',0xA1:'shift_r',0xA2:'ctrl_l',0xA3:'ctrl_r',
       0xA4:'alt_l',0xA5:'alt_r',91:'cmd_l',92:'cmd_r',27:'esc',32:'space',
       9:'tab',20:'caps_lock',45:'insert',19:'pause',144:'num_lock',145:'scroll_lock'}
_VK.update({112+i:f'f{i+1}' for i in range(24)})
_VK.update({i:chr(i).lower() for i in [*range(48,58),*range(65,91)]})
SINGLE_KEYS.update(set(_VK.values()) - {'esc'})


def vk_name(code):
    return _VK.get(code, f'vk_{code}')


def vk_label(code):
    scan = ctypes.windll.user32.MapVirtualKeyW(code, 4)
    data = ((scan & 255) << 16) | (0x1000000 if scan > 255 else 0)
    buf = ctypes.create_unicode_buffer(64)
    ctypes.windll.user32.GetKeyNameTextW(data, buf, 64)
    return buf.value or f'VK {code}'


def is_valid_trigger(key: str) -> bool:
    """Проверить, что строка горячей клавиши корректна."""
    norm = normalize_trigger_key(key)
    parts = norm.split('+')
    if not key or not parts:
        return False
    for part in parts:
        if part in SINGLE_KEYS:
            continue
        if part.startswith('vk_') and part[3:].isdigit() and 0 < int(part[3:]) < 255:
            continue
        if len(part) == 1 and part.isalnum():
            continue
        return False
    return True


def format_trigger_key(key: str) -> str:
    """Отформатировать клавишу/комбинацию для отображения пользователю."""
    norm = normalize_trigger_key(key)
    parts = norm.split('+')
    formatted = []
    for p in parts:
        if p in _KEY_LABELS:
            formatted.append(_KEY_LABELS[p])
        elif p.startswith('vk_') and p[3:].isdigit():
            formatted.append(vk_label(int(p[3:])))
        else:
            formatted.append(p.upper())
    return ' + '.join(formatted)


def pynput_key_to_name(key) -> Optional[str]:
    """Преобразовать объект клавиши pynput в каноническое имя."""
    try:
        from pynput import keyboard as kb
    except ImportError:
        return None

    special_map = {
        kb.Key.ctrl: 'ctrl',
        kb.Key.ctrl_l: 'ctrl_l',
        kb.Key.ctrl_r: 'ctrl_r',
        kb.Key.shift: 'shift',
        kb.Key.shift_l: 'shift_l',
        kb.Key.shift_r: 'shift_r',
        kb.Key.alt: 'alt',
        kb.Key.alt_l: 'alt_l',
        kb.Key.alt_r: 'alt_r',
        kb.Key.alt_gr: 'alt_gr',
        kb.Key.cmd: 'cmd',
        kb.Key.cmd_l: 'cmd_l',
        kb.Key.cmd_r: 'cmd_r',
        kb.Key.caps_lock: 'caps_lock',
        kb.Key.space: 'space',
        kb.Key.tab: 'tab',
        kb.Key.esc: 'esc',
    }
    for attr in ('insert', 'pause', 'scroll_lock', 'num_lock'):
        k = getattr(kb.Key, attr, None)
        if k is not None:
            special_map[k] = attr
    for n in range(1, 13):
        k = getattr(kb.Key, f'f{n}', None)
        if k is not None:
            special_map[k] = f'f{n}'

    if key in special_map:
        return special_map[key]

    char = getattr(key, 'char', None)
    if char and len(char) == 1:
        # Обработка управляющих символов (Ctrl+A..Z -> \x01..\x1a)
        code = ord(char)
        if 1 <= code <= 26:
            return chr(code + 96)
        if char.isalnum():
            return char.lower()

    vk = getattr(key, 'vk', None)
    if vk is not None:
        if 65 <= vk <= 90:
            return chr(vk + 32)
        if 48 <= vk <= 57:
            return chr(vk)
    return None


def _matches_part(expected_part: str, pressed_names: Set[str]) -> bool:
    """Проверить, нажата ли требуемая клавиша с учётом общих модификаторов."""
    if expected_part in pressed_names:
        return True
    if expected_part in ('ctrl', 'shift', 'alt', 'cmd'):
        for p in pressed_names:
            if _MODIFIER_ALIASES.get(p) == expected_part:
                return True
    return False


def _make_trigger_checker(trigger_name: str):
    """Создать функцию проверки одиночной клавиши для совместимости."""
    norm = normalize_trigger_key(trigger_name)

    def checker(key) -> bool:
        name = pynput_key_to_name(key)
        if not name:
            return False
        return _matches_part(norm, {name})

    return checker


TRIGGERS = {k: _make_trigger_checker(k) for k in VALID_TRIGGERS}


# ============================================================================
# Синтез приятных UI-звуков в памяти (без внешних файлов и блокировки)
# ============================================================================

def _synthesize_wav(notes: List[Tuple[float, float, float]], sample_rate: int = 44100) -> bytes:
    """Сгенерировать мягкий полифонический WAV в памяти.
    notes: список кортежей (start_sec, duration_sec, freq_hz)
    """
    total_dur = max(s + d for s, d, _ in notes) + 0.02
    num_samples = int(total_dur * sample_rate)
    buf = np.zeros(num_samples, dtype=np.float32)

    for start_s, dur_s, freq in notes:
        i0 = int(start_s * sample_rate)
        n = int(dur_s * sample_rate)
        if i0 + n > num_samples:
            n = num_samples - i0
        if n <= 0:
            continue
        t = np.linspace(0.0, dur_s, n, endpoint=False, dtype=np.float32)
        # Мягкая огибающая: быстрая атака 8мс и плавное экспоненциальное затухание
        attack = np.minimum(1.0, t / 0.008)
        decay = np.exp(-t * (5.5 / max(dur_s, 0.05)))
        env = attack * decay
        # Основной тон + лёгкая октавная гармоника для "стеклянного" тембра как в Aqua
        wave_sig = 0.82 * np.sin(2.0 * np.pi * freq * t) + 0.18 * np.sin(2.0 * np.pi * (freq * 2.0) * t)
        buf[i0:i0 + n] += 0.28 * env * wave_sig

    buf = np.clip(buf, -0.95, 0.95)
    pcm = (buf * 32767.0).astype(np.int16)

    out = io.BytesIO()
    with wave.open(out, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return out.getvalue()


_SOUND_CACHE: dict = {}


def _get_sound_bytes(kind: str) -> Optional[bytes]:
    if kind in _SOUND_CACHE:
        return _SOUND_CACHE[kind]
    specs = {
        'start': [(0.0, 0.075, 587.33), (0.045, 0.11, 880.0)],        # D5 -> A5 (мягкий подъём)
        'stop': [(0.0, 0.07, 659.25), (0.04, 0.09, 493.88)],          # E5 -> B4 (мягкий спуск)
        'done': [(0.0, 0.09, 1046.50)],                               # C6 (короткий кристальный клик)
        'cancel': [(0.0, 0.08, 392.00), (0.05, 0.09, 329.63)],        # G4 -> E4
        'error': [(0.0, 0.09, 293.66), (0.11, 0.12, 261.63)],         # D4 -> C4
    }
    notes = specs.get(kind)
    if not notes:
        return None
    data = _synthesize_wav(notes)
    _SOUND_CACHE[kind] = data
    return data


def _play_beep(kind: str):
    """Асинхронно воспроизвести мягкий UI-звук (не блокирует поток)."""
    if sys.platform != 'win32':
        return
    try:
        import winsound
        wav_bytes = _get_sound_bytes(kind)
        if wav_bytes:
            threading.Thread(target=winsound.PlaySound, args=(wav_bytes, winsound.SND_MEMORY), daemon=True).start()
    except Exception as e:
        log.debug(f"Не удалось воспроизвести звук {kind}: {e}")


# ============================================================================
# Настройки
# ============================================================================

@dataclass
class Settings:
    trigger_key: str = "f9"
    activation_mode: str = "hybrid"
    microphone: str = ""
    language: str = "ru"
    show_popup: bool = True
    auto_paste: bool = True
    play_sounds: bool = True
    model_size: str = "turbo"
    vocabulary: str = ''
    device: str = "cpu"
    popup_opacity: float = 0.95
    history_enabled: bool = True
    show_waveform: bool = True

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        known = {f.name for f in fields(cls)}
        filtered = {k: v for k, v in data.items() if k in known}
        inst = cls(**filtered)
        inst.trigger_key = normalize_trigger_key(inst.trigger_key)
        if not is_valid_trigger(inst.trigger_key):
            inst.trigger_key = "f9"
        if inst.activation_mode not in ("hold", "toggle", "hybrid"):
            inst.activation_mode = "hybrid"
        if inst.popup_opacity < 0.5:
            inst.popup_opacity = 0.5
        if inst.popup_opacity > 1.0:
            inst.popup_opacity = 1.0
        return inst


# ============================================================================
# Запись аудио с низкой задержкой
# ============================================================================

class AudioRecorder:
    def __init__(self, sample_rate=16000, chunk_duration=0.032):
        self.sample_rate = sample_rate
        self.chunk_duration = chunk_duration
        # 512 сэмплов при 16кГц = 32мс: плавная анимация ~31 FPS и минимальная задержка остановки
        self.chunk_samples = max(256, int(sample_rate * chunk_duration))
        self.is_recording = False
        self.audio_buffer = []
        self.stream = None
        self._pa = None
        self._level_lock = threading.Lock()
        self._latest_level = 0.0

    def devices(self):
        import pyaudio
        if self._pa is None:
            self._pa = pyaudio.PyAudio()
        devices = {}
        for i in range(self._pa.get_device_count()):
            info = self._pa.get_device_info_by_index(i)
            if info['maxInputChannels'] and info['hostApi'] == 0:
                devices[info['name']] = i
        return devices

    def start(self, microphone=''):
        import pyaudio
        devices = self.devices()
        index = devices[microphone] if microphone else None
        self.audio_buffer = []
        self.is_recording = True

        def callback(in_data, frame_count, time_info, status):
            if self.is_recording:
                audio_data = np.frombuffer(in_data, dtype=np.int16)
                float_chunk = audio_data.astype(np.float32) / 32768.0
                self.audio_buffer.append(float_chunk)
                if len(float_chunk) > 0:
                    rms = float(np.sqrt(np.mean(float_chunk * float_chunk)))
                    # Небольшая нормализация для визуализации речи
                    norm_level = min(1.0, rms * 5.5)
                    with self._level_lock:
                        self._latest_level = norm_level
            return (in_data, pyaudio.paContinue)

        self.stream = self._pa.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=self.sample_rate,
            input=True,
            input_device_index=index,
            frames_per_buffer=self.chunk_samples,
            stream_callback=callback
        )
        log.info("Аудио запись начата")

    def stop(self):
        self.is_recording = False
        with self._level_lock:
            self._latest_level = 0.0

        if self.stream:
            try:
                self.stream.stop_stream()
                self.stream.close()
            except Exception:
                pass
            finally:
                self.stream = None

        if self.audio_buffer:
            audio = np.concatenate(self.audio_buffer)
            self.audio_buffer = []
            log.info(f"Аудио запись завершена: {len(audio) / self.sample_rate:.2f} сек")
            return audio
        return np.array([], dtype=np.float32)

    def get_level(self) -> float:
        with self._level_lock:
            return self._latest_level


# ============================================================================
# Надёжная вставка текста в любое активное окно Windows
# ============================================================================

class TextInserter:
    """Вставка текста в активное окно через SendInput (с корректной структурой INPUT) + fallback."""

    def __init__(self):
        self._lock = threading.Lock()
        self._use_win32 = self._check_win32()

    def _check_win32(self) -> bool:
        try:
            import win32clipboard  # noqa: F401
            import win32con  # noqa: F401
            import win32api  # noqa: F401
            import win32gui  # noqa: F401
            return True
        except ImportError:
            return sys.platform == 'win32'

    def insert(self, text: str, press_enter: bool = False) -> dict:
        if sys.platform != 'win32':
            return {'success': False, 'error': 'Поддерживается только Windows'}
        if not text:
            return {'success': False, 'error': 'Пустой текст'}
        try:
            import pyperclip

            with self._lock:
                try:
                    original = pyperclip.paste()
                except Exception:
                    original = ""

                pyperclip.copy(text)
                time.sleep(0.05)

                # Отпустить возможные залипшие модификаторы перед Ctrl+V
                self._release_modifiers()

                success = False
                method = 'sendinput'

                if self._use_win32:
                    success = self._insert_send_input()
                    if success:
                        log.info("Текст вставлен через SendInput Ctrl+V")

                if not success:
                    method = 'pynput'
                    success = self._insert_ctrl_v()
                    if success:
                        log.info("Текст вставлен через pynput Ctrl+V")

                if not success:
                    method = 'unicode'
                    success = self._insert_unicode_typing(text)
                    if success:
                        log.info("Текст вставлен через SendInput Unicode")

                if press_enter and success:
                    try:
                        from pynput.keyboard import Controller, Key
                        kb = Controller()
                        kb.press(Key.enter)
                        kb.release(Key.enter)
                    except Exception:
                        pass

                def restore():
                    time.sleep(0.7)
                    try:
                        current = pyperclip.paste()
                        if current == text:
                            pyperclip.copy(original)
                    except Exception:
                        pass

                threading.Thread(target=restore, daemon=True).start()
                return {'success': success, 'method': method}
        except Exception as e:
            log.error(f"Ошибка вставки текста: {e}")
            return {'success': False, 'error': str(e)}

    def _release_modifiers(self):
        """Убедиться, что модификаторы (Alt/Shift/Win) не мешают Ctrl+V."""
        try:
            user32 = ctypes.windll.user32
            KEYEVENTF_KEYUP = 0x0002
            for vk in (0x12, 0xA4, 0xA5, 0x10, 0xA0, 0xA1, 0x5B, 0x5C):
                if user32.GetAsyncKeyState(vk) & 0x8000:
                    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        except Exception:
            pass

    def _insert_ctrl_v(self) -> bool:
        try:
            from pynput.keyboard import Controller, Key
            keyboard = Controller()
            with keyboard.pressed(Key.ctrl):
                keyboard.press('v')
                keyboard.release('v')
            return True
        except Exception as e:
            log.warning(f"Ctrl+V не сработал: {e}")
            return False

    @staticmethod
    def _build_input_types():
        from ctypes import wintypes
        ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [
                ("dx", wintypes.LONG),
                ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ULONG_PTR),
            ]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [
                ("wVk", wintypes.WORD),
                ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ULONG_PTR),
            ]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [
                ("uMsg", wintypes.DWORD),
                ("wParamL", wintypes.WORD),
                ("wParamH", wintypes.WORD),
            ]

        class _INPUT_UNION(ctypes.Union):
            _fields_ = [
                ("mi", MOUSEINPUT),
                ("ki", KEYBDINPUT),
                ("hi", HARDWAREINPUT),
            ]

        class INPUT(ctypes.Structure):
            _anonymous_ = ("_union",)
            _fields_ = [
                ("type", wintypes.DWORD),
                ("_union", _INPUT_UNION),
            ]

        return INPUT

    def _insert_send_input(self) -> bool:
        """Вставка через Win32 SendInput (Ctrl+V) с корректным sizeof(INPUT)."""
        try:
            INPUT = self._build_input_types()
            INPUT_KEYBOARD = 1
            KEYEVENTF_KEYUP = 0x0002
            VK_CONTROL = 0x11
            VK_V = 0x56

            inputs = (INPUT * 4)()
            inputs[0].type = INPUT_KEYBOARD
            inputs[0].ki.wVk = VK_CONTROL
            inputs[0].ki.dwFlags = 0

            inputs[1].type = INPUT_KEYBOARD
            inputs[1].ki.wVk = VK_V
            inputs[1].ki.dwFlags = 0

            inputs[2].type = INPUT_KEYBOARD
            inputs[2].ki.wVk = VK_V
            inputs[2].ki.dwFlags = KEYEVENTF_KEYUP

            inputs[3].type = INPUT_KEYBOARD
            inputs[3].ki.wVk = VK_CONTROL
            inputs[3].ki.dwFlags = KEYEVENTF_KEYUP

            sent = ctypes.windll.user32.SendInput(4, ctypes.byref(inputs), ctypes.sizeof(INPUT))
            if sent != 4:
                log.warning(f"SendInput отправил {sent}/4 событий (err={ctypes.GetLastError()})")
                return False
            return True
        except Exception as e:
            log.warning(f"SendInput не сработал: {e}")
            return False

    def _insert_unicode_typing(self, text: str) -> bool:
        """Прямой ввод Unicode-символов через SendInput (fallback для терминалов/особых окон)."""
        try:
            INPUT = self._build_input_types()
            INPUT_KEYBOARD = 1
            KEYEVENTF_UNICODE = 0x0004
            KEYEVENTF_KEYUP = 0x0002

            events = []
            for ch in text:
                code = ord(ch)
                ev_down = INPUT()
                ev_down.type = INPUT_KEYBOARD
                ev_down.ki.wVk = 0
                ev_down.ki.wScan = code
                ev_down.ki.dwFlags = KEYEVENTF_UNICODE
                events.append(ev_down)

                ev_up = INPUT()
                ev_up.type = INPUT_KEYBOARD
                ev_up.ki.wVk = 0
                ev_up.ki.wScan = code
                ev_up.ki.dwFlags = KEYEVENTF_UNICODE | KEYEVENTF_KEYUP
                events.append(ev_up)

            if not events:
                return False
            arr = (INPUT * len(events))(*events)
            sent = ctypes.windll.user32.SendInput(len(events), ctypes.byref(arr), ctypes.sizeof(INPUT))
            return sent == len(events)
        except Exception as e:
            log.warning(f"Unicode SendInput не сработал: {e}")
            return False


# ============================================================================
# Быстрая транскрибация через faster-whisper
# ============================================================================

class WhisperTranscriber:
    def __init__(self, model_size="base", device="cpu"):
        self.model_size = model_size
        self.device = device
        self.model = None
        self._lock = threading.Lock()

    def configure(self, model_size=None, device=None):
        with self._lock:
            if model_size is not None:
                self.model_size = model_size
            if device is not None:
                self.device = device
            self.model = None
            log.info(f"Транскрибер переконфигурирован: {self.model_size}/{self.device}")

    def load_model(self):
        if self.model is not None:
            return
        with self._lock:
            if self.model is not None:
                return
            try:
                from faster_whisper import WhisperModel
                log.info(f"Загрузка модели Whisper {self.model_size} ({self.device})...")
                compute_type = "int8" if self.device == "cpu" else "float16"
                cpu_threads = min(8, os.cpu_count() or 4)
                cache = Path.home() / '.cache' / 'whisper'
                snapshots = cache / f'models--Systran--faster-whisper-{self.model_size}' / 'snapshots'
                local = next((str(p) for p in snapshots.glob('*') if all((p / f).is_file() for f in ('model.bin','config.json','tokenizer.json','vocabulary.txt'))), None)
                if self.model_size == 'turbo' and (cache/'turbo-int8'/'model.bin').is_file():
                    local = str(cache/'turbo-int8')
                model = WhisperModel(
                    local or self.model_size,
                    device=self.device,
                    compute_type=compute_type,
                    cpu_threads=cpu_threads,
                    download_root=str(cache),
                )
                # Прогрев модели коротким тихим буфером, чтобы первая диктовка была мгновенной
                try:
                    silent = np.zeros(3200, dtype=np.float32)
                    segs, _ = model.transcribe(silent, language='ru', beam_size=1, vad_filter=False)
                    list(segs)
                    from faster_whisper.vad import get_vad_model
                    get_vad_model()
                except Exception:
                    pass
                self.model = model
                log.info("Модель Whisper загружена и прогрета")
            except Exception as e:
                log.error(f"Ошибка загрузки модели: {e}")
                raise

    @staticmethod
    def _trim_silence(audio: np.ndarray, sample_rate: int = 16000, threshold: float = 0.008) -> np.ndarray:
        """Обрезать тишину в начале и конце записи с запасом 120мс для ускорения Whisper."""
        if len(audio) < sample_rate // 2:
            return audio
        abs_audio = np.abs(audio)
        active = np.where(abs_audio > threshold)[0]
        if len(active) == 0:
            return audio
        pad = int(0.12 * sample_rate)
        start = max(0, int(active[0]) - pad)
        end = min(len(audio), int(active[-1]) + pad)
        return audio[start:end]

    def transcribe(self, audio: np.ndarray, language: str = "ru", vocabulary='') -> str:
        if len(audio) == 0:
            return ""
        self.load_model()
        t0 = time.perf_counter()
        peak = float(np.max(np.abs(audio)))
        if peak < .001:
            return ''
        precise = self.model_size == 'turbo'
        scaled = audio * min(6., .85 / peak) if peak < .1 else audio
        trimmed = scaled if precise else self._trim_silence(scaled)
        try:
            with self._lock:
                segments, _info = self.model.transcribe(
                    trimmed,
                    language=language if language != "auto" else None,
                    task="transcribe",
                    beam_size=1 if self.model_size == 'base' else 5,
                    hotwords=vocabulary.strip()[:300] or None,
                    temperature=0.0,
                    vad_filter=True,
                    vad_parameters={'min_silence_duration_ms': 550, 'speech_pad_ms': 350, 'threshold': .4},
                    condition_on_previous_text=precise,
                    without_timestamps=not precise,
                )
                text = " ".join(segment.text.strip() for segment in segments if segment.text).strip()
                dt = time.perf_counter() - t0
                log.info(f"Распознано за {dt:.2f}с")
                return text
        except Exception as e:
            log.error(f"Ошибка распознавания: {e}")
            raise


# ============================================================================
# Ядро приложения
# ============================================================================

class VoiceDictationCore:
    """Ядро приложения без привязки к конкретному GUI"""

    def __init__(self):
        self.settings = self._load_settings()
        self.recorder = AudioRecorder()
        self.transcriber = WhisperTranscriber(
            model_size=self.settings.model_size,
            device=self.settings.device
        )
        self.inserter = TextInserter()

        self.is_recording = False
        self.is_pressed = False
        self._recording_gen = 0
        self._pending_start_timer = None
        self._combo_pressed = False
        self._pressed_keys: Set[str] = set()
        self._state_lock = threading.Lock()
        self._history_lock = threading.Lock()

        self.keyboard_listener = None
        self._stop_requested = threading.Event()
        self._events = queue.SimpleQueue()
        self.busy = False
        self.microphones = []
        self.capture = None
        self._physical = set()
        self._blocked = set()
        self._pending_modifier = None
        self._status_queue = queue.Queue()
        self.on_status_change = None
        self.on_text_ready = None

    def _load_settings(self) -> Settings:
        config_path = Path.home() / ".voice_dictation" / "settings.json"
        if config_path.exists():
            try:
                data = json.loads(config_path.read_text(encoding='utf-8'))
                return Settings.from_dict(data)
            except Exception as e:
                log.warning(f"Ошибка загрузки настроек: {e}")
        return Settings()

    def save_settings(self):
        config_path = Path.home() / ".voice_dictation" / "settings.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            config_path.write_text(json.dumps(self.settings.to_dict(), indent=2, ensure_ascii=False), encoding='utf-8')
        except Exception as e:
            log.error(f"Ошибка сохранения настроек: {e}")

    def update_settings(self, **kwargs):
        old_model = self.settings.model_size
        old_device = self.settings.device
        for k, v in kwargs.items():
            if hasattr(self.settings, k):
                if k == 'trigger_key':
                    v = normalize_trigger_key(v)
                    if not is_valid_trigger(v):
                        continue
                setattr(self.settings, k, v)
        if self.settings.model_size != old_model or self.settings.device != old_device:
            self.transcriber.configure(model_size=self.settings.model_size, device=self.settings.device)
            threading.Thread(target=self._preload_model, daemon=True).start()
        self.save_settings()
        log.info('Настройки обновлены')

    def start(self):
        log.info("Запуск Voice Dictation...")
        self._start_keyboard_listener()
        threading.Thread(target=self._preload_model, daemon=True).start()
        threading.Thread(target=self._input_loop, daemon=True).start()
        self._run_status_loop()

    def _input_loop(self):
        try:
            self.microphones = list(self.recorder.devices())
        except Exception:
            log.exception('Микрофоны недоступны')
        while not self._stop_requested.is_set():
            try:
                timeout = max(0, self._pending_modifier - time.monotonic()) if self._pending_modifier else None
                event = self._events.get(timeout=timeout)
            except queue.Empty:
                self._finish_modifier()
                continue
            if event is None:
                break
            callback, key, self._event_time = event
            try:
                callback(key)
            except Exception:
                log.exception('Ошибка записи')
                self._status_queue.put({'type':'error'})
        self._cancel_recording()
        if self.recorder._pa:
            self.recorder._pa.terminate()

    def _run_status_loop(self):
        while not self._stop_requested.is_set():
            try:
                status = self._status_queue.get(timeout=0.1)
                if self.on_status_change:
                    self.on_status_change(status)
            except queue.Empty:
                pass

    def _preload_model(self):
        self._status_queue.put({'type': 'model_loading'})
        try:
            self.transcriber.load_model()
            self._status_queue.put({'type': 'model_ready'})
        except Exception as e:
            log.warning(f"Предзагрузка модели не удалась: {e}")
            self._status_queue.put({'type': 'model_error', 'error': str(e)})

    def _start_keyboard_listener(self):
        from pynput import keyboard
        self.keyboard_listener = keyboard.Listener(win32_event_filter=self._filter_key)
        self.keyboard_listener.daemon = True
        self.keyboard_listener.start()
        log.info(f"Слушатель клавиатуры запущен (клавиша: {format_trigger_key(self.settings.trigger_key)}, режим: {self.settings.activation_mode})")

    def _filter_key(self, msg, data):
        # Skip synthetic Ctrl+V and use physical VKs independent of the layout.
        if data.flags & 0x10 or data.scanCode == 0x21d:
            return False
        name = vk_name(data.vkCode)
        down = msg in (0x100, 0x104)
        repeat = down and name in self._physical
        (self._physical.add if down else self._physical.discard)(name)
        callback = self.capture
        if not repeat:
            if callback:
                callback(name, down)
                if down:
                    self._blocked.add(name)
            else:
                parts = self.settings.trigger_key.split('+')
                if down and (name == 'esc' and self.is_recording or
                             name in parts and name not in _MODIFIER_ALIASES and
                             not self.busy and
                             all(_matches_part(p,self._physical) for p in parts)):
                    self._blocked.add(name)
                self._events.put((self._handle_press if down else self._handle_release, name, time.monotonic()))
        if name in self._blocked:
            if not down:
                self._blocked.discard(name)
            self.keyboard_listener.suppress_event()
        return False

    def _finish_modifier(self):
        self._pending_modifier = None
        if self.is_recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _is_trigger_key(self, key) -> bool:
        name = pynput_key_to_name(key)
        if not name:
            return False
        parts = normalize_trigger_key(self.settings.trigger_key).split('+')
        return any(_matches_part(p, {name}) for p in parts)

    def _is_trigger_active(self) -> bool:
        parts = normalize_trigger_key(self.settings.trigger_key).split('+')
        return all(_matches_part(p, self._pressed_keys) for p in parts)

    def _handle_press(self, key):
        name = key if isinstance(key,str) else pynput_key_to_name(key)
        if not name:
            return

        # Escape отменяет активную запись
        if name == 'esc' and self.is_recording:
            self._pending_modifier = None
            self._cancel_recording()
            return

        was_already_down = name in self._pressed_keys
        self._pressed_keys.add(name)

        parts = normalize_trigger_key(self.settings.trigger_key).split('+')
        is_combo = len(parts) > 1

        if self.settings.activation_mode == 'hybrid':
            if not is_combo and parts[0] in _MODIFIER_ALIASES:
                if name != parts[0]:
                    if self._pending_modifier:
                        self._pending_modifier = None
                        self.is_pressed = False
                    elif self.is_pressed and self.is_recording:
                        self._cancel_recording()
                    return
                if not self.busy and not was_already_down and len(self._pressed_keys)==1:
                    self._down_at = self._event_time
                    self.is_pressed = True
                    self._pending_modifier = self._event_time + .095
                return
            if self.busy or was_already_down or self.is_pressed or name not in parts or not self._is_trigger_active():
                return
            self.is_pressed = True
            self._down_at = self._event_time
            if self.is_recording:
                self._stop_recording()
            else:
                self._start_recording()
            return

        if self.settings.activation_mode == "toggle":
            if not was_already_down and self._is_trigger_active() and not self.is_pressed:
                self.is_pressed = True
                if self.is_recording:
                    self._stop_recording()
                else:
                    self._start_recording()
            return

        # Режим "hold" (удерживать)
        if is_combo:
            if self._is_trigger_active() and not self.is_pressed:
                self.is_pressed = True
                self._start_recording()
        else:
            if not self._is_trigger_key(key):
                if self.is_pressed and not self.is_recording and self._pending_start_timer:
                    self._combo_pressed = True
                    self._cancel_pending_start()
                return
            if self.is_pressed:
                return
            self.is_pressed = True
            self._combo_pressed = False
            # Небольшая задержка 90мс для одиночных модификаторов, чтобы Ctrl+C/Ctrl+V не запускали диктовку
            delay = 0.09 if parts[0] in ('ctrl', 'shift', 'alt', 'cmd') else 0.02
            self._pending_start_timer = threading.Timer(delay, self._on_start_timer)
            self._pending_start_timer.daemon = True
            self._pending_start_timer.start()

    def _on_start_timer(self):
        if not self.is_pressed or self._combo_pressed:
            return
        self._start_recording()

    def _cancel_pending_start(self):
        if self._pending_start_timer:
            self._pending_start_timer.cancel()
            self._pending_start_timer = None

    def _start_recording(self):
        with self._state_lock:
            if self.is_recording:
                return
            self._recording_gen += 1
            self.is_recording = True
            gen = self._recording_gen
        try:
            self.recorder.start(self.settings.microphone)
        except Exception as e:
            log.error(f"Ошибка старта записи: {e}")
            self.recorder.stop()
            self.is_recording = False
            self._status_queue.put({'type': 'error', 'gen': gen})
            if self.settings.play_sounds:
                _play_beep('error')
            return

        self._status_queue.put({'type': 'recording_started', 'gen': gen})
        if self.settings.play_sounds:
            _play_beep('start')
        log.info(f"Начало записи (gen={gen})")

    def _cancel_recording(self):
        self._cancel_pending_start()
        if self.is_recording:
            self.is_recording = False
            self.recorder.stop()
            self.is_pressed = False
            self._status_queue.put({'type': 'recording_cancelled'})
            if self.settings.play_sounds:
                _play_beep('cancel')
            log.info("Запись отменена")

    def _handle_release(self, key):
        name = key if isinstance(key,str) else pynput_key_to_name(key)
        if name:
            self._pressed_keys.discard(name)
            # Также очистить общие алиасы если отпущен левый/правый
            alias = _MODIFIER_ALIASES.get(name)
            if alias:
                self._pressed_keys.discard(alias)

        if self.settings.activation_mode == 'hybrid':
            if self.is_pressed and not self._is_trigger_active():
                if getattr(self, '_pending_modifier', None):
                    self._finish_modifier()
                self.is_pressed = False
                if self.is_recording and self._event_time - self._down_at >= 0.32:
                    self._stop_recording()
            return

        if self.settings.activation_mode == "toggle":
            if not self._is_trigger_active():
                self.is_pressed = False
            return

        # Режим "hold"
        if not self._is_trigger_active():
            self._cancel_pending_start()
            self.is_pressed = False
            if self.is_recording:
                self._stop_recording()

    def popup_action(self, cancel):
        if self.is_recording:
            self._events.put((self._popup_action, (self._recording_gen, cancel), time.monotonic()))

    def _popup_action(self, request):
        generation, cancel = request
        if generation != self._recording_gen or not self.is_recording:
            return
        self._pending_modifier = None
        self.is_pressed = False
        if cancel:
            self._cancel_recording()
        else:
            self._stop_recording()

    def _stop_recording(self):
        with self._state_lock:
            if not self.is_recording:
                return
            self.is_recording = False
            gen = self._recording_gen

        self._status_queue.put({'type': 'processing', 'gen': gen})
        if self.settings.play_sounds:
            _play_beep('stop')
        audio = self.recorder.stop()

        if len(audio) < int(0.25 * self.recorder.sample_rate):
            self._status_queue.put({'type': 'too_short', 'gen': gen})
            if self.settings.play_sounds:
                _play_beep('cancel')
            return

        self.busy = True
        self._target = ctypes.windll.user32.GetForegroundWindow()
        threading.Thread(target=self._transcribe_and_insert, args=(audio, gen), daemon=True).start()

    def _transcribe_and_insert(self, audio: np.ndarray, gen: int):
        try:
            text = self.transcriber.transcribe(audio, self.settings.language, self.settings.vocabulary)
            if self._stop_requested.is_set():
                return
            if text:
                self._save_to_history(text)
                result = 'text_ready'
                if self._target != ctypes.windll.user32.GetForegroundWindow() or not self.inserter.insert(text)['success']:
                    import pyperclip
                    pyperclip.copy(text)
                    result = 'copied'
                self._status_queue.put({'type': result, 'gen': gen})
            else:
                self._status_queue.put({'type': 'not_recognized', 'gen': gen})
        except Exception as e:
            log.error(f"Ошибка транскрибации: {e}")
            if self.settings.play_sounds:
                _play_beep('error')
            self._status_queue.put({'type': 'error', 'gen': gen})

        finally:
            self.busy = False

    def _save_to_history(self, text: str):
        if not self.settings.history_enabled:
            return
        with self._history_lock:
            history_path = Path.home() / ".voice_dictation" / "history.json"
            history_path.parent.mkdir(parents=True, exist_ok=True)
            history = []
            if history_path.exists():
                try:
                    history = json.loads(history_path.read_text(encoding='utf-8'))
                except Exception:
                    pass
            history.insert(0, {
                'text': text,
                'timestamp': time.time(),
                'date': time.strftime('%Y-%m-%d %H:%M:%S')
            })
            history = history[:100]
            try:
                history_path.write_text(json.dumps(history, indent=2, ensure_ascii=False), encoding='utf-8')
            except Exception as e:
                log.error(f"Ошибка сохранения истории: {e}")

    def stop(self):
        self._stop_requested.set()
        self._events.put(None)
        if self.keyboard_listener:
            try:
                self.keyboard_listener.stop()
            except Exception:
                pass


if __name__ == '__main__':
    core = VoiceDictationCore()
    core.start()
