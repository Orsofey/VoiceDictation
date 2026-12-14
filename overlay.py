"""Non-activating, per-pixel alpha overlay for Windows."""
import ctypes as ct
from ctypes import wintypes as wt
import math
import os
from pathlib import Path
import time

from PIL import Image, ImageDraw, ImageFilter, ImageFont

user = ct.windll.user32
gdi = ct.windll.gdi32
ptr = ct.c_void_p
for fn in (user.CreateWindowExW, user.MonitorFromWindow, user.GetForegroundWindow,
           user.SetWindowLongPtrW, user.LoadCursorW, gdi.CreateCompatibleDC,
           gdi.CreateDIBSection, gdi.SelectObject):
    fn.restype = ptr
proc = ct.WINFUNCTYPE(ct.c_ssize_t, ptr, wt.UINT, wt.WPARAM, wt.LPARAM)
user.CallWindowProcW.argtypes = (ptr, ptr, wt.UINT, wt.WPARAM, wt.LPARAM)
user.CallWindowProcW.restype = ct.c_ssize_t


class Monitor(ct.Structure):
    _fields_ = [('size',wt.DWORD), ('screen',wt.RECT), ('work',wt.RECT), ('flags',wt.DWORD)]


def ease(x):
    x = max(0, min(1, x))
    return x*x*(3-2*x)


def mix(a, b, weight):
    return tuple(round(x+(y-x)*weight) for x,y in zip(a,b))


class Wave:
    width, height = 332, 100
    active = ('recording_started', 'processing')

    def __init__(self, root, finish):
        self.root, self.finish = root, finish
        self.mode = self.timer = self.hover = self.pressed = None
        self.frame = self.outgoing = None
        self.level = 0
        self.heights = [1.5]*27
        self.phase = 0
        self.scale = min(2, user.GetDpiForSystem()/96)
        self.size = wt.SIZE(round(self.width*self.scale),round(self.height*self.scale))
        fonts = Path(os.environ['WINDIR'])/'Fonts'
        self.font = ImageFont.truetype(str(fonts/'seguisb.ttf'),30)
        self.digits = ImageFont.truetype(str(fonts/'consola.ttf'),31)
        self.backdrop = self.background()
        # WS_EX_LAYERED | NOACTIVATE | TOOLWINDOW | TOPMOST, WS_POPUP
        self.hwnd = ptr(user.CreateWindowExW(0x08080088,'STATIC','VoiceDictation Wave',
                                             0x80000000,0,0,0,0,None,None,None,None))
        self.callback = proc(self.message)
        self.previous = user.SetWindowLongPtrW(self.hwnd,-4,self.callback)
        self.dc = ptr(gdi.CreateCompatibleDC(None))
        info = (ct.c_int*11)(40,self.size.cx,-self.size.cy,0x200001)
        self.bits = ptr()
        self.bitmap = ptr(gdi.CreateDIBSection(self.dc,info,0,ct.byref(self.bits),None,0))
        if not (self.bits and self.hwnd and self.previous):
            raise ct.WinError()
        self.old = ptr(gdi.SelectObject(self.dc,self.bitmap))

    def message(self, hwnd, msg, wp, lp):
        if msg == 0x21:  # WM_MOUSEACTIVATE
            return 3
        if msg == 0x84:  # Keep shadow and processing state click-through.
            if self.mode != 'recording_started':
                return -1
            x = (ct.c_short(lp).value-self.pos.x)/self.scale
            y = (ct.c_short(lp>>16).value-self.pos.y)/self.scale
            return 1 if 18<x<314 and 19<y<81 else -1
        if msg == 0x20:
            user.SetCursor(ptr(user.LoadCursorW(None,32649)))
            return 1
        if msg in (0x201,0x202):
            x = ct.c_short(lp).value/self.scale
            y = ct.c_short(lp>>16).value/self.scale
            action = 'cancel' if x<68 else 'finish'
            if msg == 0x201:
                self.pressed = action
                user.SetCapture(self.hwnd)
            else:
                user.ReleaseCapture()
                if (self.mode == 'recording_started' and self.pressed == action
                        and 18<x<314 and 19<y<81):
                    self.finish(action == 'cancel')
                self.pressed = None
            return 0
        return user.CallWindowProcW(self.previous,hwnd,msg,wp,lp)

    def background(self):
        image = Image.new('RGBA',(self.width*2,self.height*2))
        d = ImageDraw.Draw(image)
        d.rounded_rectangle((40,50,624,172),61,fill=(8,6,22,140))
        image = image.filter(ImageFilter.GaussianBlur(12))
        d = ImageDraw.Draw(image)
        d.rounded_rectangle((36,38,628,162),62,fill='#151622',outline='#514c6c',width=2)
        d.rounded_rectangle((43,41,621,156),58,fill='#1b1c2b')
        glow = Image.new('RGBA',image.size)
        gd = ImageDraw.Draw(glow)
        gd.ellipse((136,80,298,120),fill=(54,162,255,38))
        gd.ellipse((220,80,400,120),fill=(154,83,255,48))
        return Image.alpha_composite(image,glow.filter(ImageFilter.GaussianBlur(24)))

    def position(self):
        monitor = ptr(user.MonitorFromWindow(ptr(user.GetForegroundWindow()),2))
        info = Monitor(ct.sizeof(Monitor))
        user.GetMonitorInfoW(monitor,ct.byref(info))
        r = info.work
        self.anchor = ((r.left+r.right-self.size.cx)//2,r.bottom-self.size.cy-round(9*self.scale))

    def show(self, mode, source=None):
        now = time.perf_counter()
        if self.timer is not None:
            self.root.after_cancel(self.timer)
        if not self.mode or mode == 'recording_started':
            self.position()
            self.opened = self.last = now
            self.level = 0
        self.outgoing = self.frame if self.mode and mode != 'recording_started' else None
        self.mode, self.source, self.started = mode, source, now
        self.pressed = None
        self.draw()
        user.ShowWindow(self.hwnd, 4)

    def render(self, t, dt):
        image = self.backdrop.copy()
        d = ImageDraw.Draw(image)
        def text(x, value, font=self.font, color='#f1efff'):
            d.text((x*2,98),value,font=font,anchor='mm',fill=color)
        if self.mode not in self.active:
            ok = self.mode in ('Готово','Скопировано в буфер')
            x = 332 - self.font.getlength(self.mode)/2 - 28
            color = '#71ecc6' if ok else '#ffc1cc'
            d.ellipse((x-19,81,x+19,119),fill=color)
            if ok:
                d.line((x-9,100,x-2,107,x+10,93),fill='#162533',width=4)
            else:
                d.line((x-8,100,x+8,100),fill='#30202a',width=4)
            text(181,self.mode)
            return image
        processing = self.mode == 'processing'
        transition = ease(t/.32) if processing else 0
        volume = min(1, (self.source() * 2.4)**.58) if self.source and not processing else 0
        self.level += (volume-self.level)*(1-math.exp(-dt*(28 if volume>self.level else 7)))
        self.phase += dt*(4+9*self.level)
        for i,h in enumerate(self.heights):
            f = i/26
            a = .60+.24*math.sin(i*.65-self.phase)+.16*math.sin(i*1.46+self.phase*1.4)
            target = 1.3+(2+18*self.level)*a*math.sin(math.pi*f)**.5
            pulse = (.5+.5*math.cos(f*6-t*4.8))**3
            target += (1.4+10*pulse-target)*transition
            h += (target-h)*(1-math.exp(-dt*26))
            self.heights[i] = h
            x = round(153-27*transition+i*(9.6-2.3*transition))
            color = mix((82,224,255),(156,139,255),f*2) if f<.5 else mix((156,139,255),(234,139,255),2*f-1)
            d.rounded_rectangle((x-3,round(97-2*h),x+3,round(103+2*h)),3,
                                fill=mix(color,(255,255,255),pulse*transition*.72))
        if processing:
            reveal = ease((transition-.55)/.45)
            if reveal > 0:
                text(225+round((1-reveal)*6),'Расшифровка',color=mix((27,28,43),(241,239,255),reveal))
            for i in range(3):
                x = 568+12*i
                y = 105-6*max(0,math.sin(t*6-i*.85))
                if transition > .9:
                    d.ellipse((x-3,y-3,x+3,y+3),fill=mix((27,28,43),(203,181,255),10*transition-9))
        else:
            text(238,f'{int(t)//60:02}:{int(t)%60:02}',self.digits)
            for x,action in [(95,'cancel'),(566,'finish')]:
                radius = 31 if self.pressed==action else 39 if self.hover==action else 35
                fill = '#ff90aa' if action=='finish' else '#42455b'
                if self.hover!=action:
                    fill = '#ff668a' if action=='finish' else '#2b2e42'
                d.ellipse((x-radius,100-radius,x+radius,100+radius),fill=fill)
            d.line((85,90,105,110),fill='#e1e4fa',width=4)
            d.line((85,110,105,90),fill='#e1e4fa',width=4)
            d.rounded_rectangle((554,88,578,112),5,fill='#301429')
        return image

    def draw(self):
        now = time.perf_counter()
        t,dt = now-self.started,now-self.last
        self.last = now
        end = .65 if self.mode=='Готово' else 1.55
        exit = ease((t-end)/.21) if self.mode not in self.active else 0
        if exit >= 1:
            user.ShowWindow(self.hwnd,0)
            self.mode = self.timer = None
            return
        opacity = ease((now-self.opened)/.19)*(1-exit)
        self.pos = wt.POINT(self.anchor[0],self.anchor[1]+round(13*(1-opacity)*self.scale))
        point = wt.POINT()
        user.GetCursorPos(ct.byref(point))
        x,y = (point.x-self.pos.x)/self.scale,(point.y-self.pos.y)/self.scale
        self.hover = ('cancel' if x<68 else 'finish') if 18<x<314 and 19<y<81 else None
        image = self.render(t,dt).resize((self.size.cx,self.size.cy),Image.Resampling.BILINEAR)
        if self.outgoing is not None:
            image = Image.blend(self.outgoing,image,ease(t/.16))
            if t >= .16:
                self.outgoing = None
        self.frame = image
        pixels = image.convert('RGBa').tobytes('raw','BGRa')
        ct.memmove(self.bits,pixels,len(pixels))
        blend = (ct.c_ubyte*4)(0,0,round(255*opacity),1)
        if not user.UpdateLayeredWindow(self.hwnd,None,ct.byref(self.pos),ct.byref(self.size),
                                        self.dc,ct.byref(wt.POINT()),0,blend,2):
            raise ct.WinError()
        delay = max(1,round(16.67-(time.perf_counter()-now)*1000))
        self.timer = self.root.after(delay,self.draw)

    def close(self):
        if self.timer:
            self.root.after_cancel(self.timer)
        user.DestroyWindow(self.hwnd)
        gdi.SelectObject(self.dc,self.old)
        gdi.DeleteObject(self.bitmap)
        gdi.DeleteDC(self.dc)
