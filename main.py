import ctypes
import logging
from pathlib import Path
import sys
import threading
import tkinter as tk

import pystray
from PIL import Image, ImageDraw
from overlay import Wave

HOME = Path.home() / '.voice_dictation'
ICON = Path(__file__).with_name('icon.png')
user = ctypes.windll.user32


class App:
    def __init__(self, root):
        self.root = root
        self.core = None
        self.wave = Wave(root, lambda cancel: self.core.popup_action(cancel))
        self.panel = None
        item = pystray.MenuItem
        menu = pystray.Menu(item('Настройки', lambda: root.after(0,self.settings), default=True),
                            item('История', lambda: root.after(0,self.history)),
                            pystray.Menu.SEPARATOR, item('Выйти', lambda: root.after(0,self.close)))
        self.icon = Image.open(ICON).convert('RGBA')
        self.recording_icon = self.icon.copy()
        ImageDraw.Draw(self.recording_icon).ellipse((155,155,252,252),fill='#ff5079',outline='#171829',width=13)
        self.tray = pystray.Icon('VoiceDictation', self.icon, 'VoiceDictation · Запуск', menu)
        threading.Thread(target=self.tray.run, daemon=True).start()
        threading.Thread(target=self.start, daemon=True).start()

    def start(self):
        try:
            from voice_dictation import VoiceDictationCore
            core = self.core = VoiceDictationCore()
            core.settings.activation_mode = 'hybrid'
            core.on_status_change = lambda event: self.root.after(0,self.status,event['type'])
            core.start()
        except Exception:
            logging.exception('Startup failed')
            self.root.after(0,self.status,'model_error')

    def status(self, state):
        if state.startswith('model_'):
            self.tray.title = 'VoiceDictation · ' + {'model_ready':'Готово','model_loading':'Загрузка модели',
                                                     'model_error':'Ошибка запуска'}[state]
            logging.info(state)
            if state == 'model_error':
                self.tray.notify('Проверьте журнал в .voice_dictation')
            elif state == 'model_ready' and not (HOME/'settings.json').exists():
                self.core.save_settings()
                self.tray.notify('Удерживайте F9 или нажмите дважды с паузой для диктовки. Esc отменяет запись.')
            return
        labels = {'text_ready':'Готово','copied':'Скопировано в буфер','error':'Ошибка диктовки',
                  'not_recognized':'Речь не распознана','too_short':'Слишком коротко','recording_cancelled':'Отменено'}
        recording = state == 'recording_started'
        self.wave.show(labels.get(state,state), self.core.recorder.get_level)
        self.tray.title = 'VoiceDictation · ' + {'recording_started':'Идёт запись','processing':'Расшифровка'}.get(state,'Готово')
        icon = self.recording_icon if recording else self.icon
        if self.tray.icon is not icon:
            self.tray.icon = icon

    def settings(self):
        self.open_panel(False)

    def history(self):
        self.open_panel(True)

    def open_panel(self, history):
        if not self.core:
            self.root.after(200,self.open_panel,history)
            return
        from panel import Panel
        if self.panel and self.panel.window.winfo_exists():
            if self.panel.showing_history == history:
                self.panel.window.deiconify()
                self.panel.window.lift()
                self.panel.window.focus_force()
                return
            self.panel.close()
        self.panel = Panel(self.root,self.core,history)

    def close(self):
        if self.core:
            self.core.stop()
        self.tray.stop()
        self.wave.close()
        self.root.destroy()


def check(path):
    import wave
    import numpy as np
    from voice_dictation import WhisperTranscriber
    with wave.open(path,'rb') as wav:
        samples = np.frombuffer(wav.readframes(wav.getnframes()),dtype='<i2').astype('float32')/32768
    text = WhisperTranscriber('turbo').transcribe(samples)
    logging.info('Self-test recognized %d characters',len(text))
    return 0 if text else 1


if __name__ == '__main__':
    HOME.mkdir(exist_ok=True)
    logging.basicConfig(filename=HOME/'app.log',encoding='utf8',level=logging.INFO,format='%(asctime)s %(message)s')
    if len(sys.argv)==3 and sys.argv[1]=='--check-wav':
        try:
            sys.exit(check(sys.argv[2]))
        except Exception:
            logging.exception('Self-test failed')
            sys.exit(1)
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None,False,'Local\\VoiceDictationDesktop')
    if kernel.GetLastError()==183:
        sys.exit()
    user.SetProcessDPIAware()
    root = tk.Tk()
    root.withdraw()
    root.option_add('*Font','{Segoe UI} 10')
    app = App(root)
    root.mainloop()
