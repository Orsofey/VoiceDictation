"""
Voice Dictation - точка входа
Запускает приложение с системным треем
"""

import sys
import os
import threading
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
log = logging.getLogger(__name__)

from voice_dictation import VoiceDictationApp, Settings
from ui import SettingsWindow


def main():
    """Главная функция"""
    # Создать экземпляр приложения
    app = VoiceDictationApp()
    
    # Запустить в отдельном потоке
    app_thread = threading.Thread(target=app.start, daemon=True)
    app_thread.start()
    
    # Запустить системный трей в главном потоке
    try:
        run_tray(app)
    except KeyboardInterrupt:
        log.info("Приложение остановлено")
    finally:
        app.stop()


def run_tray(app):
    """Запустить иконку в системном трее"""
    try:
        from pystray import Icon, Menu, MenuItem
        from PIL import Image, ImageDraw
        import webview
        
        # Флаг для отслеживания состояния
        settings_window = None
        
        def create_icon_image():
            """Создать иконку для трея"""
            width = 64
            height = 64
            image = Image.new('RGB', (width, height), '#1a1a2e')
            dc = ImageDraw.Draw(image)
            
            # Нарисовать микрофон
            # Кружок головки микрофона
            dc.ellipse([20, 8, 44, 32], outline='#e94560', width=3)
            # Стержень
            dc.line([32, 32, 32, 44], fill='#e94560', width=3)
            # Ножка
            dc.line([24, 44, 40, 44], fill='#e94560', width=3)
            # Дуга
            dc.arc([16, 16, 48, 40], 0, 180, fill='#e94560', width=3)
            
            return image
        
        def on_settings(icon, item):
            """Открыть настройки"""
            nonlocal settings_window
            try:
                if settings_window is not None:
                    return
                    
                settings = app.settings
                window = SettingsWindow(
                    settings,
                    on_save=lambda s: app.update_settings(**s.to_dict())
                )
                window.show()
                
                def on_closed():
                    nonlocal settings_window
                    settings_window = None
                    
                settings_window = window
                
            except Exception as e:
                log.error(f"Ошибка открытия настроек: {e}")
        
        def on_history(icon, item):
            """Показать историю"""
            try:
                import json
                from pathlib import Path
                
                history_path = Path.home() / ".voice_dictation" / "history.json"
                if history_path.exists():
                    history = json.loads(history_path.read_text(encoding='utf-8'))
                    
                    # Показать историю в простом окне
                    html = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            color: #eaeaea;
            padding: 20px;
            margin: 0;
        }
        h2 { margin-bottom: 20px; color: #e94560; }
        .item {
            background: rgba(255,255,255,0.05);
            border-radius: 8px;
            padding: 12px 16px;
            margin-bottom: 10px;
        }
        .text { font-size: 14px; line-height: 1.4; }
        .date { font-size: 11px; color: #888; margin-top: 6px; }
        .empty { color: #666; text-align: center; padding: 40px; }
    </style>
</head>
<body>
    <h2>📜 История диктовок</h2>
"""
                    if history:
                        for item in history[:20]:
                            text = item.get('text', '')
                            date = item.get('date', 'Неизвестно')
                            html += f'''
    <div class="item">
        <div class="text">{text}</div>
        <div class="date">{date}</div>
    </div>
'''
                    else:
                        html += '<div class="empty">История пуста</div>'
                    
                    html += '</body></html>'
                    
                    window = webview.create_window(
                        'Voice Dictation - История',
                        html,
                        width=500,
                        height=600,
                        background_color='#1a1a2e'
                    )
                else:
                    window = webview.create_window(
                        'Voice Dictation - История',
                        '<h2 style="color:#eaeaea;padding:40px;">История пуста</h2>',
                        width=400,
                        height=200
                    )
                    
            except Exception as e:
                log.error(f"Ошибка показа истории: {e}")
        
        def on_exit(icon, item):
            """Выход из приложения"""
            icon.stop()
            app.stop()
            os._exit(0)
        
        # Создать меню
        menu = Menu(
            MenuItem('⚙️ Настройки', on_settings),
            MenuItem('📜 История', on_history),
            Menu.SEPARATOR,
            MenuItem('❌ Выход', on_exit)
        )
        
        # Создать иконку
        icon = Icon(
            'Voice Dictation',
            create_icon_image(),
            'Voice Dictation',
            menu
        )
        
        log.info("Запуск иконки в трее...")
        icon.run()
        
    except ImportError as e:
        log.warning(f"pystray не установлен ({e}), запуск без трея")
        log.info("Нажмите Ctrl+C для выхода")
        
        # Без трея просто ждем
        import time
        while True:
            time.sleep(1)


if __name__ == '__main__':
    main()
