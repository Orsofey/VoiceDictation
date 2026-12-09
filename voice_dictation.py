"""
Voice Dictation - приложение для голосового ввода текста
Зажмите Ctrl или Shift, говорите, отпустите - текст вставится в активное окно
"""

import sys
import os
import time
import threading
import queue
import json
import logging
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional, Callable, List
import ctypes
from ctypes import wintypes

import webview
import numpy as np

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
log = logging.getLogger(__name__)

# Константы Windows
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x8
WS_EX_TOOLWINDOW = 0x80
WS_EX_NOACTIVATE = 0x08000000
WS_EX_APPWINDOW = 0x40000
SWP_NOACTIVATE = 0x10
SWP_SHOWWINDOW = 0x40
SWP_NOSIZE = 0x1
SWP_NOZORDER = 0x4
HWND_TOPMOST = -1

OFFSCREEN = -20000


@dataclass
class Settings:
    """Настройки приложения"""
    trigger_key: str = "ctrl"  # 'ctrl' или 'shift'
    language: str = "ru"
    show_popup: bool = True
    auto_paste: bool = True
    play_sounds: bool = True
    model_size: str = "base"  # tiny, base, small, medium
    device: str = "cpu"  # cpu или cuda
    popup_opacity: float = 0.95
    history_enabled: bool = True
    
    def to_dict(self):
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data):
        return cls(**data)


class AudioRecorder:
    """Запись аудио с микрофона"""
    
    def __init__(self, sample_rate=16000, chunk_duration=0.5):
        self.sample_rate = sample_rate
        self.chunk_duration = chunk_duration
        self.chunk_samples = int(sample_rate * chunk_duration)
        self.is_recording = False
        self.audio_buffer = []
        self.stream = None
        self._pa = None
        
    def start(self):
        """Начать запись"""
        import pyaudio
        
        self._pa = pyaudio.PyAudio()
        self.audio_buffer = []
        self.is_recording = True
        
        def callback(in_data, frame_count, time_info, status):
            if self.is_recording:
                audio_data = np.frombuffer(in_data, dtype=np.int16)
                self.audio_buffer.append(audio_data.astype(np.float32) / 32768.0)
            return (in_data, pyaudio.paContinue)
        
        self.stream = self._pa.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=self.sample_rate,
            input=True,
            frames_per_buffer=self.chunk_samples,
            stream_callback=callback
        )
        
        self.stream.start_stream()
        log.info("Аудио запись начата")
        
    def stop(self):
        """Остановить запись и вернуть аудио данные"""
        self.is_recording = False
        
        if self.stream:
            self.stream.stop_stream()
            self.stream.close()
            self.stream = None
            
        if self._pa:
            self._pa.terminate()
            self._pa = None
            
        if self.audio_buffer:
            audio = np.concatenate(self.audio_buffer)
            self.audio_buffer = []
            log.info(f"Аудио запись завершена: {len(audio)/self.sample_rate:.1f} сек")
            return audio
        
        return np.array([], dtype=np.float32)


class TextInserter:
    """Вставка текста в активное окно"""
    
    def __init__(self):
        self.clipboard_lock = threading.Lock()
        
    def insert(self, text: str, press_enter: bool = False) -> dict:
        """
        Вставить текст в активное окно
        Использует буфер обмена + Ctrl+V для надежности
        """
        if sys.platform != 'win32':
            return {'success': False, 'error': 'Поддерживается только Windows'}
            
        try:
            import pyperclip
            from pynput.keyboard import Controller, Key
            
            # Сохранить текущий буфер
            original = pyperclip.paste()
            
            # Копировать текст
            pyperclip.copy(text)
            
            # Небольшая задержка для стабильности
            time.sleep(0.1)
            
            # Отправить Ctrl+V
            keyboard = Controller()
            with keyboard.pressed(Key.ctrl):
                keyboard.press('v')
                keyboard.release('v')
                
            time.sleep(0.1)
            
            if press_enter:
                keyboard.press(Key.enter)
                keyboard.release(Key.enter)
                
            # Восстановить буфер через небольшую задержку
            def restore_clipboard():
                time.sleep(0.5)
                try:
                    pyperclip.copy(original)
                except:
                    pass
                    
            threading.Thread(target=restore_clipboard, daemon=True).start()
            
            return {'success': True, 'method': 'paste'}
            
        except Exception as e:
            log.error(f"Ошибка вставки текста: {e}")
            return {'success': False, 'error': str(e)}


class WhisperTranscriber:
    """Распознавание речи с помощью Whisper"""
    
    def __init__(self, model_size="base", device="cpu"):
        self.model_size = model_size
        self.device = device
        self.model = None
        self._lock = threading.Lock()
        
    def load_model(self):
        """Загрузить модель (ленивая загрузка)"""
        if self.model is not None:
            return
            
        try:
            from faster_whisper import WhisperModel
            log.info(f"Загрузка модели Whisper {self.model_size}...")
            
            # Определяем вычислительное устройство
            compute_type = "int8" if self.device == "cpu" else "float16"
            
            self.model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=compute_type,
                download_root=os.path.join(os.path.expanduser("~"), ".cache", "whisper")
            )
            log.info("Модель Whisper загружена")
            
        except Exception as e:
            log.error(f"Ошибка загрузки модели: {e}")
            raise
            
    def transcribe(self, audio: np.ndarray, language: str = "ru") -> str:
        """Распознать аудио в текст"""
        if len(audio) == 0:
            return ""
            
        self.load_model()
        
        try:
            with self._lock:
                segments, info = self.model.transcribe(
                    audio, 
                    language=language if language != "auto" else None,
                    task="transcribe",
                    beam_size=5,
                    best_of=5,
                    condition_on_previous_text=True
                )
                
                text = " ".join([segment.text for segment in segments]).strip()
                log.info(f"Распознано: '{text[:50]}...'" if len(text) > 50 else f"Распознано: '{text}'")
                return text
                
        except Exception as e:
            log.error(f"Ошибка распознавания: {e}")
            return ""


class DictationPopup:
    """Управление всплывающим окном диктовки"""
    
    def __init__(self, app):
        self.app = app
        self.window = None
        self.hwnd = None
        
    def create(self):
        """Создать окно"""
        if sys.platform != 'win32':
            return
            
        self.window = webview.create_window(
            'Voice Dictation',
            self._get_html(),
            width=500,
            height=120,
            x=OFFSCREEN,
            y=OFFSCREEN,
            frameless=True,
            on_top=True,
            resizable=False,
            background_color='#1a1a2e'
        )
        
    def _get_html(self) -> str:
        """HTML для окна"""
        return f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            color: #eaeaea;
            height: 100vh;
            display: flex;
            flex-direction: column;
            padding: 16px;
            overflow: hidden;
        }}
        .header {{
            display: flex;
            align-items: center;
            gap: 10px;
            margin-bottom: 12px;
        }}
        .icon {{
            width: 24px;
            height: 24px;
            border-radius: 50%;
            background: linear-gradient(135deg, #e94560 0%, #ff6b6b 100%);
            display: flex;
            align-items: center;
            justify-content: center;
            animation: pulse 1.5s ease-in-out infinite;
        }}
        .icon::before {{
            content: '';
            width: 10px;
            height: 10px;
            background: white;
            border-radius: 50%;
        }}
        @keyframes pulse {{
            0%, 100% {{ transform: scale(1); opacity: 1; }}
            50% {{ transform: scale(1.1); opacity: 0.8; }}
        }}
        .title {{
            font-size: 14px;
            font-weight: 500;
            color: #a0a0a0;
        }}
        .timer {{
            margin-left: auto;
            font-size: 12px;
            color: #e94560;
            font-variant-numeric: tabular-nums;
        }}
        .text-container {{
            flex: 1;
            background: rgba(255,255,255,0.05);
            border-radius: 8px;
            padding: 12px;
            overflow: hidden;
        }}
        .text {{
            font-size: 16px;
            line-height: 1.4;
            color: #eaeaea;
            min-height: 1.4em;
        }}
        .text:empty::before {{
            content: 'Говорите...';
            color: #666;
        }}
        .tail {{
            color: #888;
        }}
    </style>
</head>
<body>
    <div class="header">
        <div class="icon"></div>
        <span class="title">Запись...</span>
        <span class="timer" id="timer">0:00</span>
    </div>
    <div class="text-container">
        <div class="text" id="text"></div>
    </div>
    <script>
        let startTime = Date.now();
        let timerInterval = setInterval(() => {{
            const elapsed = Math.floor((Date.now() - startTime) / 1000);
            const minutes = Math.floor(elapsed / 60);
            const seconds = elapsed % 60;
            document.getElementById('timer').textContent = 
                minutes + ':' + seconds.toString().padStart(2, '0');
        }}, 100);
        
        window.updateText = function(committed, tail) {{
            const textEl = document.getElementById('text');
            if (tail) {{
                textEl.innerHTML = committed + '<span class="tail">' + tail + '</span>';
            }} else {{
                textEl.textContent = committed || '';
            }}
        }};
        
        window.setRecording = function(recording) {{
            document.querySelector('.title').textContent = recording ? 'Запись...' : 'Обработка...';
            document.querySelector('.icon').style.animation = recording ? 'pulse 1.5s ease-in-out infinite' : 'none';
        }};
    </script>
</body>
</html>
        """
        
    def show(self):
        """Показать окно"""
        if not self.window or sys.platform != 'win32':
            return
            
        try:
            import ctypes
            user32 = ctypes.windll.user32
            
            # Получить hwnd окна
            if not self.hwnd:
                self.hwnd = self._find_window()
                if self.hwnd:
                    self._setup_window()
                    
            if self.hwnd:
                # Позиционировать окно
                x, y = self._get_position()
                user32.SetWindowPos(
                    self.hwnd, HWND_TOPMOST,
                    x, y, 500, 120,
                    SWP_SHOWWINDOW | SWP_NOACTIVATE | SWP_NOSIZE | SWP_NOZORDER
                )
                
        except Exception as e:
            log.error(f"Ошибка показа окна: {e}")
            
    def hide(self):
        """Скрыть окно"""
        if not self.hwnd or sys.platform != 'win32':
            return
            
        try:
            ctypes.windll.user32.SetWindowPos(
                self.hwnd, HWND_TOPMOST,
                OFFSCREEN, OFFSCREEN, 0, 0,
                SWP_NOACTIVATE | SWP_NOSIZE | SWP_NOZORDER
            )
        except Exception as e:
            log.error(f"Ошибка скрытия окна: {e}")
            
    def update_text(self, committed: str, tail: str = ""):
        """Обновить текст в окне"""
        if self.window:
            try:
                self.window.evaluate_js(f"updateText({json.dumps(committed)}, {json.dumps(tail)})")
            except:
                pass
                
    def set_recording(self, recording: bool):
        """Установить статус записи"""
        if self.window:
            try:
                self.window.evaluate_js(f"setRecording({str(recording).lower()})")
            except:
                pass
                
    def _find_window(self) -> int:
        """Найти hwnd окна"""
        import ctypes
        from ctypes import wintypes
        
        user32 = ctypes.windll.user32
        found = []
        
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def check(hwnd, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == os.getpid():
                length = user32.GetWindowTextLengthW(hwnd)
                buffer = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buffer, length + 1)
                if buffer.value == 'Voice Dictation':
                    found.append(hwnd)
                    return False
            return True
            
        user32.EnumWindows(check, 0)
        return found[0] if found else None
        
    def _setup_window(self):
        """Настроить стили окна"""
        if not self.hwnd:
            return
            
        import ctypes
        user32 = ctypes.windll.user32
        
        # Получить текущие стили
        style = user32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        # Добавить TOOLWINDOW и NOACTIVATE, убрать APPWINDOW
        style = (style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE) & ~WS_EX_APPWINDOW
        user32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style)
        
    def _get_position(self) -> tuple:
        """Получить позицию окна (центр внизу экрана)"""
        import ctypes
        from ctypes import wintypes
        
        user32 = ctypes.windll.user32
        
        class RECT(ctypes.Structure):
            _fields_ = [('left', wintypes.LONG), ('top', wintypes.LONG),
                       ('right', wintypes.LONG), ('bottom', wintypes.LONG)]
            
        # Получить разрешение экрана
        width = user32.GetSystemMetrics(0)
        height = user32.GetSystemMetrics(1)
        
        # Центрировать окно
        window_width = 500
        x = (width - window_width) // 2
        y = height - 150  # Отступ снизу
        
        return x, y


class VoiceDictationApp:
    """Главное приложение"""
    
    def __init__(self):
        self.settings = self._load_settings()
        self.recorder = AudioRecorder()
        self.transcriber = WhisperTranscriber(
            model_size=self.settings.model_size,
            device=self.settings.device
        )
        self.inserter = TextInserter()
        self.popup = DictationPopup(self)
        
        self.is_recording = False
        self.is_pressed = False
        self.text_queue = queue.Queue()
        self.preview_text = ""
        self.committed_text = ""
        
        self.keyboard_listener = None
        self.webview_window = None
        
        # Загрузить модель заранее
        threading.Thread(target=self.transcriber.load_model, daemon=True).start()
        
    def _load_settings(self) -> Settings:
        """Загрузить настройки из файла"""
        config_path = Path.home() / ".voice_dictation" / "settings.json"
        if config_path.exists():
            try:
                data = json.loads(config_path.read_text(encoding='utf-8'))
                return Settings.from_dict(data)
            except:
                pass
        return Settings()
        
    def _save_settings(self):
        """Сохранить настройки"""
        config_path = Path.home() / ".voice_dictation" / "settings.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(self.settings.to_dict(), indent=2), encoding='utf-8')
        
    def start(self):
        """Запустить приложение"""
        log.info("Запуск Voice Dictation...")
        
        # Создать popup окно
        self.popup.create()
        
        # Запустить слушатель клавиатуры
        self._start_keyboard_listener()
        
        # Запустить поток обработки
        threading.Thread(target=self._process_loop, daemon=True).start()
        
        # Запустить webview
        webview.start(self._on_webview_ready, debug=False)
        
    def _on_webview_ready(self):
        """Callback при готовности webview"""
        log.info("Webview готов")
        
    def _start_keyboard_listener(self):
        """Запустить слушатель клавиатуры"""
        from pynput import keyboard
        
        def on_press(key):
            if self._is_trigger_key(key) and not self.is_pressed:
                self.is_pressed = True
                if not self.is_recording:
                    self._start_recording()
                    
        def on_release(key):
            if self._is_trigger_key(key) and self.is_pressed:
                self.is_pressed = False
                if self.is_recording:
                    self._stop_recording()
                    
        self.keyboard_listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.keyboard_listener.daemon = True
        self.keyboard_listener.start()
        log.info(f"Слушатель клавиатуры запущен (клавиша: {self.settings.trigger_key})")
        
    def _is_trigger_key(self, key) -> bool:
        """Проверить, является ли клавиша триггером"""
        if self.settings.trigger_key == 'ctrl':
            return key in (keyboard.Key.ctrl_l, keyboard.Key.ctrl_r)
        elif self.settings.trigger_key == 'shift':
            return key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r)
        return False
        
    def _start_recording(self):
        """Начать запись"""
        self.is_recording = True
        self.preview_text = ""
        self.committed_text = ""
        
        log.info("Начало записи")
        
        # Показать окно
        if self.settings.show_popup:
            self.popup.set_recording(True)
            self.popup.show()
            
        # Начать запись аудио
        self.recorder.start()
        
    def _stop_recording(self):
        """Остановить запись и обработать"""
        self.is_recording = False
        
        log.info("Остановка записи")
        
        # Обновить UI
        self.popup.set_recording(False)
        self.popup.update_text("Обработка...", "")
        
        # Получить аудио
        audio = self.recorder.stop()
        
        if len(audio) > 0:
            # Распознать в отдельном потоке
            threading.Thread(
                target=self._transcribe_and_insert,
                args=(audio,),
                daemon=True
            ).start()
        else:
            self.popup.hide()
            
    def _transcribe_and_insert(self, audio: np.ndarray):
        """Распознать и вставить текст"""
        try:
            # Распознать
            text = self.transcriber.transcribe(audio, self.settings.language)
            
            if text:
                self.popup.update_text(text, "")
                time.sleep(0.3)  # Показать результат
                
                # Вставить текст
                if self.settings.auto_paste:
                    result = self.inserter.insert(text)
                    log.info(f"Результат вставки: {result}")
                    
                # Сохранить в историю
                self._save_to_history(text)
                
            else:
                self.popup.update_text("Не удалось распознать", "")
                time.sleep(1)
                
        except Exception as e:
            log.error(f"Ошибка обработки: {e}")
            self.popup.update_text("Ошибка", "")
            time.sleep(1)
            
        finally:
            self.popup.hide()
            
    def _process_loop(self):
        """Цикл обработки"""
        while True:
            try:
                task = self.text_queue.get(timeout=1.0)
                # Обработка задач
            except queue.Empty:
                continue
                
    def _save_to_history(self, text: str):
        """Сохранить в историю"""
        if not self.settings.history_enabled:
            return
            
        history_path = Path.home() / ".voice_dictation" / "history.json"
        history_path.parent.mkdir(parents=True, exist_ok=True)
        
        history = []
        if history_path.exists():
            try:
                history = json.loads(history_path.read_text(encoding='utf-8'))
            except:
                pass
                
        history.insert(0, {
            'text': text,
            'timestamp': time.time(),
            'date': time.strftime('%Y-%m-%d %H:%M:%S')
        })
        
        # Ограничить до 100 записей
        history = history[:100]
        
        history_path.write_text(json.dumps(history, indent=2, ensure_ascii=False), encoding='utf-8')
        
    def update_settings(self, **kwargs):
        """Обновить настройки"""
        for key, value in kwargs.items():
            if hasattr(self.settings, key):
                setattr(self.settings, key, value)
        self._save_settings()
        
    def stop(self):
        """Остановить приложение"""
        if self.keyboard_listener:
            self.keyboard_listener.stop()
        if self.is_recording:
            self.recorder.stop()


def main():
    """Главная функция"""
    app = VoiceDictationApp()
    
    try:
        app.start()
    except KeyboardInterrupt:
        log.info("Приложение остановлено пользователем")
    finally:
        app.stop()


if __name__ == '__main__':
    main()
