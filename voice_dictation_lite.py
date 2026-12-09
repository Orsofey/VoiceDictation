"""
Voice Dictation Lite - упрощенная версия
Использует Google Speech Recognition (требует интернет)
"""

import sys
import os
import time
import threading
import json
import logging
from pathlib import Path
from dataclasses import dataclass

import webview
import numpy as np
import speech_recognition as sr
from pynput import keyboard
from pynput.keyboard import Controller, Key
import pyperclip

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)


@dataclass
class Settings:
    trigger_key: str = "ctrl"
    language: str = "ru-RU"
    show_popup: bool = True
    auto_paste: bool = True


class AudioRecorder:
    def __init__(self):
        self.recognizer = sr.Recognizer()
        self.microphone = sr.Microphone()
        self.is_recording = False
        
    def record_and_transcribe(self, language="ru-RU") -> str:
        """Записать и распознать за один раз"""
        with self.microphone as source:
            log.info("Слушаю...")
            self.recognizer.adjust_for_ambient_noise(source, duration=0.5)
            audio = self.recognizer.listen(source, timeout=None, phrase_time_limit=30)
            
        try:
            text = self.recognizer.recognize_google(audio, language=language)
            log.info(f"Распознано: {text}")
            return text
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as e:
            log.error(f"Ошибка распознавания: {e}")
            return ""


class VoiceDictationLite:
    """Упрощенная версия с Google Speech"""
    
    def __init__(self):
        self.settings = Settings()
        self.recorder = AudioRecorder()
        self.is_recording = False
        self.window = None
        
    def start(self):
        log.info("Запуск Voice Dictation Lite...")
        self._start_keyboard_listener()
        webview.start()
        
    def _start_keyboard_listener(self):
        def on_press(key):
            if self._is_trigger_key(key) and not self.is_recording:
                self.is_recording = True
                self._start_recording()
                
        def on_release(key):
            if self._is_trigger_key(key) and self.is_recording:
                self.is_recording = False
                
        listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        listener.daemon = True
        listener.start()
        
    def _is_trigger_key(self, key):
        if self.settings.trigger_key == 'ctrl':
            return key in (keyboard.Key.ctrl_l, keyboard.Key.ctrl_r)
        return key in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r)
        
    def _start_recording(self):
        log.info("Начало записи")
        
        # Показать окно
        self._show_window("Запись...", "Говорите...")
        
        # Запись в отдельном потоке
        threading.Thread(target=self._record_and_process, daemon=True).start()
        
    def _record_and_process(self):
        # Распознать
        text = self.recorder.record_and_transcribe(self.settings.language)
        
        if text:
            self._show_window("Готово!", text)
            time.sleep(0.5)
            
            if self.settings.auto_paste:
                self._insert_text(text)
                
        self._hide_window()
        self.is_recording = False
        
    def _show_window(self, title, text):
        html = f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
body {{
    font-family: system-ui, sans-serif;
    background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
    color: #eaeaea;
    margin: 0;
    padding: 20px;
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
}}
.icon {{
    width: 50px;
    height: 50px;
    border-radius: 50%;
    background: linear-gradient(135deg, #e94560 0%, #ff6b6b 100%);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 24px;
    margin-bottom: 15px;
    {'animation: pulse 1s infinite;' if 'Запись' in title else ''}
}}
@keyframes pulse {{
    0%, 100% {{ transform: scale(1); opacity: 1; }}
    50% {{ transform: scale(1.1); opacity: 0.8; }}
}}
.title {{ font-size: 16px; color: #888; margin-bottom: 10px; }}
.text {{ 
    font-size: 18px; 
    text-align: center;
    background: rgba(255,255,255,0.1);
    padding: 15px 25px;
    border-radius: 10px;
    max-width: 400px;
}}
</style>
</head>
<body>
    <div class="icon">🎤</div>
    <div class="title">{title}</div>
    <div class="text">{text}</div>
</body>
</html>
        """
        
        if self.window is None:
            self.window = webview.create_window(
                'Voice Dictation',
                html,
                width=400,
                height=200,
                x=-20000,
                y=-20000,
                frameless=True,
                on_top=True,
                background_color='#1a1a2e'
            )
            webview.start()
        else:
            self.window.load_html(html)
            
        # Позиционировать по центру экрана
        self._center_window()
        
    def _center_window(self):
        """Центрировать окно"""
        if sys.platform == 'win32' and self.window:
            try:
                import ctypes
                user32 = ctypes.windll.user32
                screen_width = user32.GetSystemMetrics(0)
                screen_height = user32.GetSystemMetrics(1)
                
                x = (screen_width - 400) // 2
                y = screen_height - 250
                
                # Найти hwnd и переместить
                # Упрощенно - просто скрыть/показать
            except:
                pass
                
    def _hide_window(self):
        if self.window:
            self.window.hide()
            
    def _insert_text(self, text):
        """Вставить текст в активное окно"""
        try:
            # Сохранить буфер
            original = pyperclip.paste()
            
            # Копировать текст
            pyperclip.copy(text)
            time.sleep(0.1)
            
            # Отправить Ctrl+V
            k = Controller()
            with k.pressed(Key.ctrl):
                k.press('v')
                k.release('v')
                
            # Восстановить буфер
            def restore():
                time.sleep(0.5)
                pyperclip.copy(original)
            threading.Thread(target=restore, daemon=True).start()
            
        except Exception as e:
            log.error(f"Ошибка вставки: {e}")


def main():
    app = VoiceDictationLite()
    app.start()


if __name__ == '__main__':
    main()
