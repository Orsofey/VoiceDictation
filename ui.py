"""
UI для Voice Dictation - настройки и системный трей
"""

import sys
import os
import json
from pathlib import Path

import webview
from webview import Window


class SettingsWindow:
    """Окно настроек"""
    
    def __init__(self, settings, on_save=None):
        self.settings = settings
        self.on_save = on_save
        self.window = None
        
    def show(self):
        """Показать окно настроек"""
        html = self._generate_html()
        
        self.window = webview.create_window(
            'Voice Dictation - Настройки',
            html,
            width=600,
            height=700,
            resizable=False,
            background_color='#1a1a2e'
        )
        
        # Экспортируем функции в JS
        self.window.expose(self.save_settings, self.close, self.select_model_path)
        
    def _generate_html(self) -> str:
        """Сгенерировать HTML"""
        return f"""
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Настройки Voice Dictation</title>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif;
            background: linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%);
            color: #eaeaea;
            min-height: 100vh;
            padding: 30px;
        }}
        
        .container {{
            max-width: 540px;
            margin: 0 auto;
        }}
        
        h1 {{
            font-size: 28px;
            font-weight: 600;
            margin-bottom: 8px;
            background: linear-gradient(135deg, #ff6b6b 0%, #ee5a24 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }}
        
        .subtitle {{
            color: #888;
            font-size: 14px;
            margin-bottom: 30px;
        }}
        
        .card {{
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba(255, 255, 255, 0.1);
            border-radius: 16px;
            padding: 24px;
            margin-bottom: 20px;
            transition: transform 0.2s, box-shadow 0.2s;
        }}
        
        .card:hover {{
            transform: translateY(-2px);
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
        }}
        
        .card-title {{
            font-size: 16px;
            font-weight: 600;
            margin-bottom: 16px;
            color: #fff;
            display: flex;
            align-items: center;
            gap: 10px;
        }}
        
        .card-title svg {{
            width: 20px;
            height: 20px;
            color: #e94560;
        }}
        
        .setting {{
            margin-bottom: 20px;
        }}
        
        .setting:last-child {{
            margin-bottom: 0;
        }}
        
        label {{
            display: block;
            font-size: 13px;
            font-weight: 500;
            margin-bottom: 8px;
            color: #ccc;
        }}
        
        select, input[type="text"], input[type="number"] {{
            width: 100%;
            padding: 12px 16px;
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba(255, 255, 255, 0.1);
            border-radius: 10px;
            color: #fff;
            font-size: 14px;
            transition: all 0.2s;
        }}
        
        select:focus, input:focus {{
            outline: none;
            border-color: #e94560;
            background: rgba(255, 255, 255, 0.08);
        }}
        
        select option {{
            background: #1a1a2e;
            color: #fff;
        }}
        
        .radio-group {{
            display: flex;
            gap: 12px;
        }}
        
        .radio-option {{
            flex: 1;
            position: relative;
        }}
        
        .radio-option input {{
            position: absolute;
            opacity: 0;
        }}
        
        .radio-option label {{
            display: block;
            padding: 14px 16px;
            background: rgba(255, 255, 255, 0.05);
            border: 2px solid transparent;
            border-radius: 10px;
            text-align: center;
            cursor: pointer;
            transition: all 0.2s;
            margin: 0;
        }}
        
        .radio-option input:checked + label {{
            border-color: #e94560;
            background: rgba(233, 69, 96, 0.1);
        }}
        
        .radio-option label:hover {{
            background: rgba(255, 255, 255, 0.08);
        }}
        
        .toggle {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 16px;
            background: rgba(255, 255, 255, 0.05);
            border-radius: 10px;
            cursor: pointer;
            transition: background 0.2s;
        }}
        
        .toggle:hover {{
            background: rgba(255, 255, 255, 0.08);
        }}
        
        .toggle-label {{
            font-size: 14px;
            font-weight: 500;
        }}
        
        .toggle-desc {{
            font-size: 12px;
            color: #888;
            margin-top: 4px;
        }}
        
        .toggle-switch {{
            position: relative;
            width: 48px;
            height: 26px;
        }}
        
        .toggle-switch input {{
            opacity: 0;
            width: 0;
            height: 0;
        }}
        
        .toggle-slider {{
            position: absolute;
            cursor: pointer;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: rgba(255, 255, 255, 0.1);
            border-radius: 26px;
            transition: 0.3s;
        }}
        
        .toggle-slider::before {{
            position: absolute;
            content: "";
            height: 20px;
            width: 20px;
            left: 3px;
            bottom: 3px;
            background: #fff;
            border-radius: 50%;
            transition: 0.3s;
        }}
        
        .toggle-switch input:checked + .toggle-slider {{
            background: linear-gradient(135deg, #e94560 0%, #ff6b6b 100%);
        }}
        
        .toggle-switch input:checked + .toggle-slider::before {{
            transform: translateX(22px);
        }}
        
        .buttons {{
            display: flex;
            gap: 12px;
            margin-top: 30px;
        }}
        
        .btn {{
            flex: 1;
            padding: 14px 24px;
            border: none;
            border-radius: 12px;
            font-size: 15px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.2s;
        }}
        
        .btn-primary {{
            background: linear-gradient(135deg, #e94560 0%, #ff6b6b 100%);
            color: #fff;
        }}
        
        .btn-primary:hover {{
            transform: translateY(-2px);
            box-shadow: 0 8px 20px rgba(233, 69, 96, 0.4);
        }}
        
        .btn-secondary {{
            background: rgba(255, 255, 255, 0.1);
            color: #fff;
        }}
        
        .btn-secondary:hover {{
            background: rgba(255, 255, 255, 0.15);
        }}
        
        .shortcut-hint {{
            background: rgba(233, 69, 96, 0.1);
            border: 1px solid rgba(233, 69, 96, 0.3);
            border-radius: 10px;
            padding: 16px;
            margin-bottom: 20px;
            display: flex;
            align-items: center;
            gap: 12px;
        }}
        
        .shortcut-hint svg {{
            width: 24px;
            height: 24px;
            color: #e94560;
        }}
        
        .shortcut-hint-text {{
            font-size: 14px;
            line-height: 1.5;
        }}
        
        .key {{
            display: inline-block;
            padding: 2px 8px;
            background: rgba(233, 69, 96, 0.2);
            border-radius: 4px;
            font-weight: 600;
            color: #ff6b6b;
        }}
        
        .status {{
            position: fixed;
            bottom: 30px;
            left: 50%;
            transform: translateX(-50%) translateY(100px);
            background: #22c55e;
            color: #fff;
            padding: 12px 24px;
            border-radius: 10px;
            font-weight: 500;
            opacity: 0;
            transition: all 0.3s;
        }}
        
        .status.show {{
            transform: translateX(-50%) translateY(0);
            opacity: 1;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>⚡ Voice Dictation</h1>
        <div class="subtitle">Настройки голосового ввода</div>
        
        <div class="shortcut-hint">
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            <div class="shortcut-hint-text">
                Зажмите <span class="key" id="current-key">{self.settings.trigger_key.upper()}</span> и говорите. 
                Отпустите — текст вставится в активное окно.
            </div>
        </div>
        
        <div class="card">
            <div class="card-title">
                <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9l-1-2.5A6 6 0 012 11V9a2 2 0 012-2h11.172a3 3 0 010 6H15z" />
                </svg>
                Клавиша активации
            </div>
            <div class="radio-group">
                <div class="radio-option">
                    <input type="radio" id="key-ctrl" name="trigger_key" value="ctrl" {'checked' if self.settings.trigger_key == 'ctrl' else ''}>
                    <label for="key-ctrl">Control (Ctrl)</label>
                </div>
                <div class="radio-option">
                    <input type="radio" id="key-shift" name="trigger_key" value="shift" {'checked' if self.settings.trigger_key == 'shift' else ''}>
                    <label for="key-shift">Shift</label>
                </div>
            </div>
        </div>
        
        <div class="card">
            <div class="card-title">
                <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 5h12M9 3v2m1.048 9.5A18.022 18.022 0 016.412 9m6.088 9h7M11 21l5-10 5 10M12.751 5C11.783 10.77 8.07 15.61 3 18.129" />
                </svg>
                Распознавание речи
            </div>
            <div class="setting">
                <label for="language">Язык распознавания</label>
                <select id="language">
                    <option value="ru" {'selected' if self.settings.language == 'ru' else ''}>Русский</option>
                    <option value="en" {'selected' if self.settings.language == 'en' else ''}>English</option>
                    <option value="auto" {'selected' if self.settings.language == 'auto' else ''}>Автоопределение</option>
                </select>
            </div>
            <div class="setting">
                <label for="model-size">Размер модели Whisper</label>
                <select id="model-size">
                    <option value="tiny" {'selected' if self.settings.model_size == 'tiny' else ''}>Tiny (39 МБ) — быстро, менее точно</option>
                    <option value="base" {'selected' if self.settings.model_size == 'base' else ''}>Base (74 МБ) — рекомендуется</option>
                    <option value="small" {'selected' if self.settings.model_size == 'small' else ''}>Small (244 МБ) — точнее, медленнее</option>
                    <option value="medium" {'selected' if self.settings.model_size == 'medium' else ''}>Medium (769 МБ) — самая точная</option>
                </select>
            </div>
            <div class="setting">
                <label for="device">Устройство вычислений</label>
                <select id="device">
                    <option value="cpu" {'selected' if self.settings.device == 'cpu' else ''}>CPU</option>
                    <option value="cuda" {'selected' if self.settings.device == 'cuda' else ''}>GPU (CUDA)</option>
                </select>
            </div>
        </div>
        
        <div class="card">
            <div class="card-title">
                <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" />
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
                </svg>
                Поведение
            </div>
            
            <label class="toggle">
                <div>
                    <div class="toggle-label">Показывать окно записи</div>
                    <div class="toggle-desc">Всплывающее окно с распознаваемым текстом</div>
                </div>
                <div class="toggle-switch">
                    <input type="checkbox" id="show-popup" {'checked' if self.settings.show_popup else ''}>
                    <span class="toggle-slider"></span>
                </div>
            </label>
            
            <label class="toggle">
                <div>
                    <div class="toggle-label">Автоматическая вставка</div>
                    <div class="toggle-desc">Автоматически вставлять распознанный текст</div>
                </div>
                <div class="toggle-switch">
                    <input type="checkbox" id="auto-paste" {'checked' if self.settings.auto_paste else ''}>
                    <span class="toggle-slider"></span>
                </div>
            </label>
            
            <label class="toggle">
                <div>
                    <div class="toggle-label">Звуковые эффекты</div>
                    <div class="toggle-desc">Воспроизводить звуки при начале/окончании</div>
                </div>
                <div class="toggle-switch">
                    <input type="checkbox" id="play-sounds" {'checked' if self.settings.play_sounds else ''}>
                    <span class="toggle-slider"></span>
                </div>
            </label>
            
            <label class="toggle">
                <div>
                    <div class="toggle-label">Сохранять историю</div>
                    <div class="toggle-desc">Сохранять последние диктовки в файл</div>
                </div>
                <div class="toggle-switch">
                    <input type="checkbox" id="history-enabled" {'checked' if self.settings.history_enabled else ''}>
                    <span class="toggle-slider"></span>
                </div>
            </label>
        </div>
        
        <div class="buttons">
            <button class="btn btn-primary" onclick="saveSettings()">Сохранить</button>
            <button class="btn btn-secondary" onclick="pywebview.api.close()">Отмена</button>
        </div>
    </div>
    
    <div class="status" id="status">Настройки сохранены!</div>
    
    <script>
        function getSettings() {{
            return {{
                trigger_key: document.querySelector('input[name="trigger_key"]:checked')?.value || 'ctrl',
                language: document.getElementById('language').value,
                model_size: document.getElementById('model-size').value,
                device: document.getElementById('device').value,
                show_popup: document.getElementById('show-popup').checked,
                auto_paste: document.getElementById('auto-paste').checked,
                play_sounds: document.getElementById('play-sounds').checked,
                history_enabled: document.getElementById('history-enabled').checked
            }};
        }}
        
        function saveSettings() {{
            const settings = getSettings();
            pywebview.api.save_settings(JSON.stringify(settings));
            
            const status = document.getElementById('status');
            status.classList.add('show');
            setTimeout(() => status.classList.remove('show'), 2000);
        }}
    </script>
</body>
</html>
        """
        
    def save_settings(self, json_data):
        """Сохранить настройки"""
        try:
            data = json.loads(json_data)
            for key, value in data.items():
                if hasattr(self.settings, key):
                    setattr(self.settings, key, value)
                    
            if self.on_save:
                self.on_save(self.settings)
                
        except Exception as e:
            print(f"Error saving settings: {e}")
            
    def close(self):
        """Закрыть окно"""
        if self.window:
            self.window.destroy()
            
    def select_model_path(self):
        """Выбрать путь к модели"""
        pass


class SystemTray:
    """Иконка в системном трее"""
    
    def __init__(self, app):
        self.app = app
        self.icon = None
        
    def run(self):
        """Запустить иконку в трее"""
        try:
            from pystray import Icon, Menu, MenuItem
            from PIL import Image, ImageDraw
            
            def create_image():
                """Создать иконку"""
                width = 64
                height = 64
                image = Image.new('RGB', (width, height), '#1a1a2e')
                dc = ImageDraw.Draw(image)
                
                # Нарисовать микрофон
                dc.ellipse([20, 12, 44, 36], outline='#e94560', width=3)
                dc.line([32, 36, 32, 48], fill='#e94560', width=3)
                dc.line([24, 48, 40, 48], fill='#e94560', width=3)
                dc.arc([20, 20, 44, 44], 0, 180, fill='#e94560', width=3)
                
                return image
                
            menu = Menu(
                MenuItem('Настройки', self._on_settings),
                MenuItem('История', self._on_history),
                Menu.SEPARATOR,
                MenuItem('Выход', self._on_exit)
            )
            
            self.icon = Icon('Voice Dictation', create_image(), 'Voice Dictation', menu)
            self.icon.run()
            
        except ImportError:
            log.warning("pystray не установлен, трей недоступен")
            
    def _on_settings(self):
        """Открыть настройки"""
        pass
        
    def _on_history(self):
        """Показать историю"""
        pass
        
    def _on_exit(self):
        """Выход"""
        self.app.stop()
        if self.icon:
            self.icon.stop()
            
    def stop(self):
        """Остановить иконку"""
        if self.icon:
            self.icon.stop()


if __name__ == '__main__':
    from voice_dictation import Settings
    
    settings = Settings()
    window = SettingsWindow(settings)
    window.show()
    webview.start()
