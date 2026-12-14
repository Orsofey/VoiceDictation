import json
import queue
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import customtkinter as ui
from PIL import Image

from voice_dictation import format_trigger_key, is_valid_trigger

ui.set_appearance_mode('dark')
BG, SURFACE, FIELD = '#101116', '#1b1d26', '#292c39'
FG, SUB, LILAC = '#f6f6ff', '#a6aabc', '#b7a6ff'
FONT = ('Segoe UI', 14)
BOLD = ('Segoe UI Semibold', 14)


def label(parent, text, color=FG, font=FONT):
    return ui.CTkLabel(parent, text=text, text_color=color, font=font, height=22, anchor='w')


def button(parent, text, command, width=116, primary=False):
    return ui.CTkButton(parent, text=text, command=command, width=width, height=38,
                        font=BOLD, corner_radius=11, text_color=BG if primary else FG,
                        fg_color=LILAC if primary else FIELD,
                        hover_color='#cbbfff' if primary else '#393d50')


class Panel:
    def __init__(self, root, core, history=False):
        self.core = core
        self.showing_history = history
        self.key = core.settings.trigger_key
        self.capture_timer = None
        w = self.window = ui.CTkToplevel(root, fg_color=BG)
        w.title('VoiceDictation')
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<FocusOut>', self.focus_out, add='+')
        self.icon = tk.PhotoImage(file=str(Path(__file__).with_name('icon.png')))
        w.after(250, lambda: w.iconphoto(False, self.icon))
        header = ui.CTkFrame(w, fg_color='transparent', width=520, height=48)
        header.pack(fill='x', padx=26, pady=(22, 17))
        header.pack_propagate(False)
        logo = ui.CTkImage(Image.open(Path(__file__).with_name('icon.png')),size=(40,40))
        ui.CTkButton(header, image=logo, text='', width=48,height=48,corner_radius=14,
                     fg_color='transparent',hover_color=FIELD,command=lambda: self.switch(history)).pack(side='left',padx=(0,10))
        label(header, 'История' if history else 'Диктовка', font=('Segoe UI Semibold', 25)).pack(side='left')
        button(header, 'Настройки' if history else 'История', lambda: self.switch(history), 106).pack(side='right')
        if history:
            self.history()
        else:
            self.settings()
        w.update_idletasks()
        w.geometry(f'+{max(0,(w.winfo_screenwidth()-w.winfo_reqwidth())//2)}+{max(0,(w.winfo_screenheight()-w.winfo_reqheight()-48)//2)}')
        w.lift()

    def switch(self, history):
        root = self.window.master
        self.close()
        self.__init__(root, self.core, not history)

    def card(self):
        frame = ui.CTkFrame(self.window, fg_color=SURFACE, corner_radius=18)
        frame.pack(fill='x', padx=24, pady=(0, 12))
        return frame

    def row(self, card, title):
        frame = ui.CTkFrame(card, fg_color='transparent')
        frame.pack(fill='x', padx=18, pady=7)
        label(frame, title, font=BOLD).pack(side='left')
        return frame

    def select(self, card, title, choices, value):
        row = self.row(card, title)
        menu = ui.CTkOptionMenu(row, values=list(choices.values()), width=300, height=36,
                                fg_color=FIELD, button_color=FIELD, button_hover_color='#434667',
                                dropdown_fg_color=FIELD, dropdown_hover_color='#444766',
                                font=FONT, dropdown_font=FONT, corner_radius=10, dynamic_resizing=False)
        menu.set(choices.get(value, next(iter(choices.values()))))
        menu.pack(side='right')
        return lambda: next(key for key, text in choices.items() if menu.get()==text)

    def toggle(self, card, title, value):
        row = self.row(card, title)
        switch = ui.CTkSwitch(row, text='', width=46, switch_width=42, switch_height=23,
                              progress_color='#8972e6', fg_color='#414557', button_color=FG)
        switch.pack(side='right')
        if value:
            switch.select()
        return lambda: bool(switch.get())

    def settings(self):
        s = self.core.settings
        hotkey = self.card()
        label(hotkey, 'ГОРЯЧАЯ КЛАВИША', LILAC, ('Segoe UI Semibold', 12)).pack(anchor='w', padx=18, pady=(12, 3))
        row = ui.CTkFrame(hotkey, fg_color='transparent')
        row.pack(fill='x', padx=18)
        self.change = button(row, 'Изменить', self.capture, 116)
        self.change.pack(side='right')
        self.key_label = label(row, format_trigger_key(self.key), font=('Segoe UI Semibold', 21))
        self.key_label.configure(wraplength=350, justify='left')
        self.key_label.pack(side='left')
        self.hint = label(hotkey, '', SUB, ('Segoe UI', 13))
        self.hint.pack(anchor='w', padx=18, pady=(5, 13))
        self.reset_hint()
        audio = self.card()
        self.language = self.select(audio,'Язык',{'ru':'Русский', 'en':'English','auto':'Определять автоматически'},s.language)
        devices = {'':'Как в Windows', **{m:m for m in self.core.microphones}}
        if s.microphone:
            devices.setdefault(s.microphone,s.microphone)
        self.mic = self.select(audio,'Микрофон',devices,s.microphone)
        self.model = self.select(audio,'Распознавание',{'turbo':'Точнее   ·   Large v3 Turbo','base':'Быстрее   ·   Base'},s.model_size)
        label(audio, 'Словарь', font=BOLD).pack(anchor='w',padx=18,pady=(5, 6))
        self.words = ui.CTkEntry(audio, placeholder_text='Имена и термины через запятую', height=37,
                                 fg_color=FIELD, font=FONT, border_width=0, corner_radius=10)
        self.words.pack(fill='x',padx=18,pady=(0,16))
        if s.vocabulary:
            self.words.insert(0,s.vocabulary)
        options = self.card()
        self.sound = self.toggle(options,'Звуки начала и конца записи',s.play_sounds)
        self.keep = self.toggle(options,'Хранить последние 100 диктовок',s.history_enabled)
        footer = ui.CTkFrame(self.window, fg_color='transparent')
        footer.pack(fill='x', padx=24, pady=(4,22))
        label(footer, 'Обработка на этом компьютере', SUB, ('Segoe UI',13)).pack(side='left')
        button(footer,'Сохранить',self.save,138,True).pack(side='right')

    def reset_hint(self):
        self.hint.configure(text='Удерживайте для записи или нажимайте для старта и остановки.')

    def capture(self):
        if self.core.capture:
            self.cancel()
            return
        if self.core.is_recording or self.core.is_pressed:
            self.hint.configure(text='Сначала завершите диктовку.')
            return
        self.events = queue.SimpleQueue()
        self.parts = []
        self.change.configure(text='Отмена')
        self.key_label.configure(text='Нажмите клавиши…',text_color=LILAC)
        self.hint.configure(text='Отпустите сочетание для выбора. Esc отменяет назначение.')
        self.window.focus_force()
        self.core.capture = lambda key, down: self.events.put((key,down))
        self.tick()

    def tick(self):
        while not self.events.empty():
            key, down = self.events.get()
            if key == 'esc':
                self.cancel()
                return
            if down and key not in self.parts:
                self.parts.append(key)
                self.key_label.configure(text=format_trigger_key('+'.join(self.parts)))
            elif not down and key in self.parts:
                combo = '+'.join(self.parts)
                if is_valid_trigger(combo):
                    self.key = combo
                self.cancel()
                if len(self.key)==1 or self.key in ('space','tab','vk_13','vk_8'):
                    self.hint.configure(text='Во время работы программы эта клавиша будет запускать запись.')
                return
        self.capture_timer = self.window.after(20,self.tick)

    def focus_out(self, event):
        if self.core.capture and event.widget == self.window:
            self.cancel()

    def cancel(self):
        self.core.capture = None
        if self.capture_timer:
            self.window.after_cancel(self.capture_timer)
            self.capture_timer = None
        self.key_label.configure(text=format_trigger_key(self.key),text_color=FG)
        self.change.configure(text='Изменить')
        self.reset_hint()

    def save(self):
        if self.core.capture or self.core.is_pressed or self.core.is_recording or self.core.busy:
            self.hint.configure(text='Сначала завершите назначение клавиши или диктовку.')
            return
        if len(self.words.get())>300:
            messagebox.showinfo('Словарь','Максимум 300 символов.',parent=self.window)
            return
        self.core.update_settings(trigger_key=self.key,language=self.language(),microphone=self.mic(),
                                  model_size=self.model(),vocabulary=self.words.get().strip(),
                                  play_sounds=self.sound(),history_enabled=self.keep())
        self.close()

    def history(self):
        path = Path.home()/'.voice_dictation'/'history.json'
        with self.core._history_lock:
            records = json.loads(path.read_text(encoding='utf8')) if path.exists() else []
        box = ui.CTkTextbox(self.window, width=520, height=410, corner_radius=15, border_spacing=16,
                            fg_color=SURFACE, text_color=FG, wrap='word', font=FONT)
        box.pack(fill='x',padx=24)
        box.tag_config('date',foreground=LILAC)
        for row in records:
            box.insert('end',row['date']+'\n','date')
            box.insert('end',row['text']+'\n\n')
        if not records:
            box.insert('end','Здесь появятся ваши диктовки.')
        box.configure(state='disabled')
        def clear():
            if messagebox.askyesno('История','Удалить все записи?',parent=self.window):
                with self.core._history_lock:
                    path.unlink(missing_ok=True)
                self.switch(False)
        button(self.window,'Очистить историю',clear,165).pack(anchor='e',padx=24,pady=20)

    def close(self):
        if self.core.capture:
            self.cancel()
        self.window.destroy()
