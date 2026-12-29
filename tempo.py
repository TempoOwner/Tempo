"""Tempo: cooldown caller, timer overlay and auto clicker (Windows)."""
import ctypes, difflib, json, os, queue, re, sys, threading, time
import tkinter as tk
import customtkinter as ctk

WIN = sys.platform == "win32"
if WIN:
    try: ctypes.windll.shcore.SetProcessDpiAwareness(2)   # screen coords match pixels
    except Exception: pass

HERE = os.path.dirname(os.path.abspath(__file__))
SAVE = os.path.join(HERE, "tempo-settings.json")
GAME_TITLE = "Roblox"
BG, SIDE, CARD, LINE = "#0d1117", "#111826", "#161f30", "#22304a"
ACCENT, TEXT, MUTED, GOOD, WARN = "#2dd4bf", "#e6edf7", "#8b9bb4", "#4ade80", "#fbbf24"

def new_profile():
    return {"moves": [], "area": None}

DEFAULTS = {"profile": "Main", "profiles": {"Main": new_profile()}, "warn": 3,
            "voice_on": True, "rate": 1, "volume": 100, "auto_add": False,
            "cps": 10, "click_mode": "Toggle", "click_key": "f6",
            "watch_key": "f8", "overlay_on": True, "keys_on": True,
            "ox": 30, "oy": 220, "size": 14, "alpha": 0.9, "stats": {}}

def load():
    data = json.loads(json.dumps(DEFAULTS))
    try:
        with open(SAVE, encoding="utf-8") as f: data.update(json.load(f))
    except (OSError, ValueError): pass
    return data

def parse_line(line):
    """'Water Dragon 12s' -> ('Water Dragon', 12.0). Seconds may be None."""
    nums = re.findall(r"\d+(?:\.\d+)?", line)
    name = re.sub(r"\d+(?:\.\d+)?\s*s?\b", " ", line)
    name = " ".join(re.sub(r"[^A-Za-z' ]", " ", name).split())
    return name, (float(nums[-1]) if nums else None)

def match_name(name, known):
    low = {k.lower(): k for k in known}
    hit = difflib.get_close_matches(name.lower(), list(low), n=1, cutoff=0.75)
    return low[hit[0]] if hit else None

class Tempo(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=BG)
        self.cfg = load()
        self.events = queue.Queue()
        self.speech = queue.Queue()
        self.live = {}          # name -> {"end", "warned", "seen", "screen"}
        self.candidates = {}    # unknown names read from screen -> times seen
        self.held_keys = set()
        self.clicks, self.total = [], 0
        self.watching = self.clicking = self.mouse_held = False
        self.last_read = "Nothing read yet."
        self.page = None
        self.title("Tempo"); self.geometry("920x600"); self.minsize(820, 520)
        self.grid_columnconfigure(1, weight=1); self.grid_rowconfigure(0, weight=1)

        side = ctk.CTkFrame(self, width=200, fg_color=SIDE, corner_radius=0)
        side.grid(row=0, column=0, sticky="nsw")
        ctk.CTkLabel(side, text="◷ Tempo", text_color=ACCENT,
                     font=("Segoe UI", 24, "bold")).pack(padx=20, pady=(20, 16))
        self.nav = {}
        for name in ("Overview", "Cooldown area", "Voice", "Moves", "Stats",
                     "Auto clicker", "Overlay", "Profiles"):
            b = ctk.CTkButton(side, text=name, anchor="w", width=170, height=34,
                              fg_color="transparent", hover_color=LINE, text_color=TEXT,
                              command=lambda n=name: self.show(n))
            b.pack(padx=14, pady=2); self.nav[name] = b
        self.status = ctk.CTkLabel(side, text="", text_color=WARN)
        self.status.pack(side="bottom", pady=16)
        self.body = ctk.CTkScrollableFrame(self, fg_color=BG)
        self.body.grid(row=0, column=1, sticky="nsew", padx=16, pady=12)

        self.build_overlay()
        self.show("Overview")
        if WIN: self.start_workers()
        self.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.after(100, self.tick)

    # ---------- data ----------
    @property
    def prof(self): return self.cfg["profiles"][self.cfg["profile"]]

    def save(self):
        with open(SAVE, "w", encoding="utf-8") as f: json.dump(self.cfg, f, indent=2)

    def set(self, key, value):
        self.cfg[key] = value; self.save()

    def say(self, text):
        if self.cfg["voice_on"]: self.speech.put(text)

    # ---------- pages ----------
    def card(self, title, note=""):
        c = ctk.CTkFrame(self.body, fg_color=CARD, corner_radius=12)
        c.pack(fill="x", pady=6)
        ctk.CTkLabel(c, text=title, text_color=TEXT, font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=16, pady=(12, 0))
        if note:
            ctk.CTkLabel(c, text=note, text_color=MUTED, justify="left", wraplength=600).pack(anchor="w", padx=16)
        inner = ctk.CTkFrame(c, fg_color="transparent"); inner.pack(fill="x", padx=16, pady=(6, 14))
        return inner

    def button(self, parent, text, cmd, **kw):
        b = ctk.CTkButton(parent, text=text, command=cmd, fg_color=ACCENT, text_color="#04211d",
                          hover_color="#5eead4", **kw)
        b.pack(side="left", padx=(0, 8)); return b

    def switch(self, parent, text, key):
        v = tk.BooleanVar(value=self.cfg[key])
        ctk.CTkSwitch(parent, text=text, variable=v, progress_color=ACCENT,
                      command=lambda: self.set(key, v.get())).pack(anchor="w", pady=3)

    def slider(self, parent, text, key, lo, hi, step=1):
        lab = ctk.CTkLabel(parent, text=f"{text}: {self.cfg[key]}", text_color=TEXT); lab.pack(anchor="w")
        def change(v):
            v = round(v, 2) if step < 1 else int(round(v))
            lab.configure(text=f"{text}: {v}"); self.set(key, v)
        s = ctk.CTkSlider(parent, from_=lo, to=hi, number_of_steps=int(round((hi - lo) / step)),
                          progress_color=ACCENT, command=change)
        s.set(self.cfg[key]); s.pack(anchor="w", pady=(0, 8))

    def show(self, name):
        self.page = name
        for n, b in self.nav.items(): b.configure(fg_color=LINE if n == name else "transparent")
        for w in self.body.winfo_children(): w.destroy()
        self.live_label = None
        ctk.CTkLabel(self.body, text=name, text_color=TEXT, font=("Segoe UI", 26, "bold")).pack(anchor="w", pady=(0, 6))
        getattr(self, "page_" + name.lower().replace(" ", "_"))()

    def page_overview(self):
        c = self.card("Watcher", f"Start or stop with the button or {self.cfg['watch_key'].upper()}.")
        self.button(c, "Stop watching" if self.watching else "Start watching", self.toggle_watch)
        c = self.card("Cooldowns right now")
        self.live_label = ctk.CTkLabel(c, text="", text_color=TEXT, justify="left"); self.live_label.pack(anchor="w")

    def page_cooldown_area(self):
        c = self.card("Where do cooldowns show on screen?",
                      "Open the game, click Select area, then drag a box around the cooldown list. "
                      "Keep the box tight and keep Tempo's windows out of it.")
        self.button(c, "Select area", self.pick_area)
        ctk.CTkLabel(c, text=str(self.prof["area"] or "Not set"), text_color=MUTED).pack(side="left")
        c = self.card("What Tempo is reading", "Updates while watching. Use this to check the box.")
        self.live_label = ctk.CTkLabel(c, text="", text_color=TEXT, justify="left"); self.live_label.pack(anchor="w")

    def page_voice(self):
        c = self.card("Voice")
        self.switch(c, "Speak alerts", "voice_on")
        self.slider(c, "Speed", "rate", -5, 8)
        self.slider(c, "Volume", "volume", 0, 100)
        self.slider(c, "Heads-up seconds before ready", "warn", 1, 10)
        self.button(c, "Test voice", lambda: self.say("Water Dragon is ready"))

    def page_moves(self):
        c = self.card("Add a move", "Key and seconds are optional. Fill both to get a timer from your "
                      "key press, even without screen reading.")
        entries = []
        for hint, width in (("Move name", 220), ("Key", 60), ("Seconds", 80)):
            e = ctk.CTkEntry(c, placeholder_text=hint, width=width); e.pack(side="left", padx=(0, 8)); entries.append(e)
        def add():
            name, key, cd = (e.get().strip() for e in entries)
            if not name: return
            try: cd = max(0.0, float(cd or 0))
            except ValueError: cd = 0
            moves = self.prof["moves"]
            moves[:] = [m for m in moves if m["name"].lower() != name.lower()]
            moves.append({"name": name, "key": key.lower(), "cd": cd}); self.save(); self.show("Moves")
        self.button(c, "Add", add, width=70)
        c = self.card("Your moves", "Misread names are matched to the closest one here.")
        self.switch(c, "Add new names automatically after 3 reads", "auto_add")
        for m in self.prof["moves"]:
            row = ctk.CTkFrame(c, fg_color="transparent"); row.pack(fill="x", pady=2)
            info = m["name"] + (f"   [{m['key'].upper()}]  {m['cd']:g}s" if m["key"] and m["cd"] else "")
            ctk.CTkLabel(row, text=info, text_color=TEXT).pack(side="left")
            def remove(m=m):
                self.prof["moves"].remove(m); self.live.pop(m["name"], None); self.save(); self.show("Moves")
            ctk.CTkButton(row, text="Remove", width=70, fg_color=LINE, command=remove).pack(side="right")

    def page_stats(self):
        c = self.card("Times each move was used")
        rows = sorted(self.cfg["stats"].items(), key=lambda kv: -kv[1])
        ctk.CTkLabel(c, text="\n".join(f"{n}: {k}" for n, k in rows) or "No uses yet.",
                     text_color=TEXT, justify="left").pack(anchor="w")
        self.button(c, "Reset", lambda: (self.set("stats", {}), self.show("Stats")))

    def page_auto_clicker(self):
        c = self.card("Auto clicker", "Toggle: press the hotkey to start and stop. Hold: clicks while you hold "
                      "the left mouse button. Only clicks inside Roblox. Some games ban auto clickers.")
        seg = ctk.CTkSegmentedButton(c, values=["Off", "Toggle", "Hold"], selected_color=ACCENT,
                                     command=lambda v: (self.set("click_mode", v), setattr(self, "clicking", False)))
        seg.set(self.cfg["click_mode"]); seg.pack(anchor="w", pady=(0, 10))
        self.slider(c, "Clicks per second", "cps", 1, 25)
        self.hotkey_row(c, "On/off hotkey", "click_key")

    def hotkey_row(self, parent, text, key):
        row = ctk.CTkFrame(parent, fg_color="transparent"); row.pack(anchor="w", pady=3)
        ctk.CTkLabel(row, text=text, text_color=TEXT, width=130, anchor="w").pack(side="left")
        m = ctk.CTkOptionMenu(row, values=[f"f{i}" for i in range(1, 13)], command=lambda v: self.set(key, v))
        m.set(self.cfg[key]); m.pack(side="left")

    def page_overlay(self):
        c = self.card("Timer overlay", "Drag it with the mouse to move it. Scroll over it to resize.")
        self.switch(c, "Show timer overlay", "overlay_on")
        self.switch(c, "Show keys, clicks and CPS", "keys_on")
        self.slider(c, "Text size", "size", 8, 32)
        self.slider(c, "Opacity", "alpha", 0.2, 1.0, 0.05)
        self.hotkey_row(c, "Watch hotkey", "watch_key")
        self.button(c, "Reset click count", lambda: setattr(self, "total", 0))

    def page_profiles(self):
        c = self.card("Profiles", "Each profile keeps its own moves and cooldown area.")
        def pick(v):
            self.live.clear(); self.set("profile", v)
        menu = ctk.CTkOptionMenu(c, values=list(self.cfg["profiles"]), command=pick)
        menu.set(self.cfg["profile"]); menu.pack(side="left", padx=(0, 8))
        e = ctk.CTkEntry(c, placeholder_text="New profile name"); e.pack(side="left", padx=(0, 8))
        def add():
            n = e.get().strip()
            if n:
                self.cfg["profiles"].setdefault(n, new_profile()); pick(n); self.show("Profiles")
        self.button(c, "Create", add, width=80)

    # ---------- overlay ----------
    def build_overlay(self):
        o = self.overlay = tk.Toplevel(self)
        o.overrideredirect(True); o.attributes("-topmost", True); o.configure(bg=SIDE)
        o.geometry(f"+{self.cfg['ox']}+{self.cfg['oy']}")
        self.olabel = tk.Label(o, bg=SIDE, fg=TEXT, justify="left", padx=12, pady=8)
        self.olabel.pack()
        def down(e): self.grab_at = (e.x_root - o.winfo_x(), e.y_root - o.winfo_y())
        def move(e): o.geometry(f"+{e.x_root - self.grab_at[0]}+{e.y_root - self.grab_at[1]}")
        def up(e): self.cfg.update(ox=o.winfo_x(), oy=o.winfo_y()); self.save()
        def wheel(e): self.set("size", max(8, min(32, self.cfg["size"] + (1 if e.delta > 0 else -1))))
        self.olabel.bind("<Button-1>", down); self.olabel.bind("<B1-Motion>", move)
        self.olabel.bind("<ButtonRelease-1>", up); self.olabel.bind("<MouseWheel>", wheel)
        if WIN:   # clicking the overlay must not take focus from the game
            o.update_idletasks()
            u = ctypes.windll.user32
            hwnd = u.GetParent(o.winfo_id()) or o.winfo_id()
            u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x80)

    def pick_area(self):
        self.withdraw(); self.overlay.withdraw()
        s = tk.Toplevel(self); s.attributes("-fullscreen", True); s.attributes("-alpha", 0.3)
        s.attributes("-topmost", True)
        cv = tk.Canvas(s, cursor="cross", bg="black", highlightthickness=0); cv.pack(fill="both", expand=True)
        start = []
        def done():
            s.destroy(); self.deiconify(); self.overlay.deiconify(); self.show("Cooldown area")
        def down(e): start[:] = [e.x_root, e.y_root, e.x, e.y]
        def drag(e):
            cv.delete("box"); cv.create_rectangle(start[2], start[3], e.x, e.y, outline=ACCENT, width=3, tags="box")
        def up(e):
            x, y = min(start[0], e.x_root), min(start[1], e.y_root)
            w, h = abs(e.x_root - start[0]), abs(e.y_root - start[1])
            if w > 20 and h > 10:
                self.prof["area"] = [x, y, w, h]; self.save()
            done()
        cv.bind("<Button-1>", down); cv.bind("<B1-Motion>", drag); cv.bind("<ButtonRelease-1>", up)
        s.bind("<Escape>", lambda e: done()); s.focus_force()

    # ---------- cooldown logic ----------
    def toggle_watch(self):
        self.watching = not self.watching
        if not self.watching:
            for n in [n for n, s in self.live.items() if s["screen"]]: del self.live[n]
        self.say("Watching" if self.watching else "Paused")
        if self.page == "Overview": self.show("Overview")

    def used(self, name, seconds, screen):
        now = time.time()
        st = self.live.get(name)
        if st is None:
            self.live[name] = {"end": now + seconds if seconds is not None else None,
                               "warned": False, "seen": now, "screen": screen}
            self.cfg["stats"][name] = self.cfg["stats"].get(name, 0) + 1; self.save()
        elif screen:
            st["seen"], st["screen"] = now, True
            if seconds is not None: st["end"] = now + seconds

    def read_screen(self, lines):
        self.last_read = "\n".join(lines) or "No text found."
        known = [m["name"] for m in self.prof["moves"]]
        for line in lines:
            name, secs = parse_line(line)
            if len(name) < 3: continue
            hit = match_name(name, known)
            if hit:
                self.used(hit, secs, True)
            elif self.cfg["auto_add"] and secs is not None:
                self.candidates[name] = self.candidates.get(name, 0) + 1
                if self.candidates[name] == 3:
                    self.prof["moves"].append({"name": name, "key": "", "cd": 0}); self.save()

    def update_cooldowns(self):
        now = time.time()
        for name, st in list(self.live.items()):
            left = None if st["end"] is None else st["end"] - now
            if st["screen"]:
                ready = now - st["seen"] > 1.5              # gone from the screen
            else:
                ready = left is not None and left <= 0
            if ready:
                del self.live[name]; self.say(f"{name} is ready")
            elif left is not None and 0 < left <= self.cfg["warn"] and not st["warned"]:
                st["warned"] = True; self.say(f"{name} almost ready")

    def game_focused(self):
        u = ctypes.windll.user32
        buf = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(u.GetForegroundWindow(), buf, 256)
        return buf.value == GAME_TITLE

    def on_key(self, key, pressed):
        if not pressed:
            self.held_keys.discard(key); return
        if key in self.held_keys: return                  # ignore key repeat
        self.held_keys.add(key)
        if key == self.cfg["watch_key"]:
            self.toggle_watch()
        elif key == self.cfg["click_key"] and self.cfg["click_mode"] == "Toggle":
            self.clicking = not self.clicking
            self.say("Clicker on" if self.clicking else "Clicker off")
        elif WIN and self.game_focused():
            for m in self.prof["moves"]:
                if m["key"] == key and m["cd"]: self.used(m["name"], m["cd"], False)

    # ---------- background workers ----------
    def start_workers(self):
        from pynput import keyboard, mouse

        def key_name(k):
            vk = getattr(k, "vk", None)
            if vk and (48 <= vk <= 57 or 65 <= vk <= 90): return chr(vk).lower()
            return (getattr(k, "char", None) or getattr(k, "name", "") or "").lower()

        keyboard.Listener(on_press=lambda k: self.events.put(("key", key_name(k), True)),
                          on_release=lambda k: self.events.put(("key", key_name(k), False))).start()

        def on_click(x, y, button, pressed, injected=False):
            if button != mouse.Button.left: return
            if not injected: self.mouse_held = pressed
            if pressed: self.events.put(("click",))
        mouse.Listener(on_click=on_click).start()

        def clicker():
            pointer = mouse.Controller()
            while True:
                mode = self.cfg["click_mode"]
                want = (mode == "Toggle" and self.clicking) or (mode == "Hold" and self.mouse_held)
                if want and self.game_focused() and not self.over_overlay():
                    pointer.click(mouse.Button.left)
                time.sleep(1 / self.cfg["cps"])

        def watcher():
            import mss, winocr
            from PIL import Image
            with mss.mss() as grab:
                while True:
                    area = self.prof["area"]
                    if self.watching and area:
                        try:
                            x, y, w, h = area
                            shot = grab.grab({"left": x, "top": y, "width": w, "height": h})
                            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                            img = img.resize((img.width * 2, img.height * 2))   # small text reads better
                            result = winocr.recognize_pil_sync(img, "en")
                            self.events.put(("screen", [l["text"] for l in result["lines"]]))
                        except Exception as e:
                            self.events.put(("screen", [f"Screen reading error: {e}"]))
                    time.sleep(0.4)

        def speaker():
            import pythoncom, win32com.client
            pythoncom.CoInitialize()
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            while True:
                text = self.speech.get()
                voice.Rate, voice.Volume = self.cfg["rate"], self.cfg["volume"]
                voice.Speak(text)

        for job in (clicker, watcher, speaker):
            threading.Thread(target=job, daemon=True).start()

    def over_overlay(self):
        class P(ctypes.Structure): _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
        p = P(); ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
        x, y, w, h = getattr(self, "obox", (0, 0, 0, 0))
        return x <= p.x < x + w and y <= p.y < y + h

    # ---------- main loop ----------
    def tick(self):
        while not self.events.empty():
            ev = self.events.get()
            if ev[0] == "key": self.on_key(ev[1], ev[2])
            elif ev[0] == "click": self.clicks.append(time.time()); self.total += 1
            elif ev[0] == "screen" and self.watching: self.read_screen(ev[1])
        self.update_cooldowns()
        now = time.time()
        self.clicks = [t for t in self.clicks if now - t < 1]

        rows = []
        for name, st in self.live.items():
            left = "cooling" if st["end"] is None else f"{max(0, st['end'] - now):.0f}s"
            rows.append(f"{name}   {left}")
        cooling = "\n".join(rows) or "All moves ready"
        lines = [("● " if self.watching else "❚❚ ") + "Tempo", cooling]
        if self.cfg["keys_on"]:
            keys = " ".join(sorted(k.upper() for k in self.held_keys)) or "-"
            lines.append(f"Keys: {keys}\nClicks: {self.total}   CPS: {len(self.clicks)}")
        self.olabel.configure(text="\n".join(lines), font=("Segoe UI", self.cfg["size"], "bold"))
        self.overlay.attributes("-alpha", self.cfg["alpha"])
        hidden = self.overlay.state() == "withdrawn"      # only act on a change, so focus stays put
        if self.cfg["overlay_on"] and hidden: self.overlay.deiconify()
        elif not self.cfg["overlay_on"] and not hidden: self.overlay.withdraw()
        o = self.overlay
        self.obox = (o.winfo_x(), o.winfo_y(), o.winfo_width(), o.winfo_height()) if self.cfg["overlay_on"] else (0, 0, 0, 0)

        self.status.configure(text="● Watching" if self.watching else "● Paused",
                              text_color=GOOD if self.watching else WARN)
        if self.live_label is not None:
            self.live_label.configure(text=self.last_read if self.page == "Cooldown area" else cooling)
        self.after(100, self.tick)

    def quit_app(self):
        self.save(); self.destroy()

def main():
    # Started from the .bat: reopen without a console so the black window can close.
    exe = sys.executable
    quiet = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if WIN and os.path.basename(exe).lower() == "python.exe" and os.path.exists(quiet):
        import subprocess
        subprocess.Popen([quiet, os.path.abspath(__file__)], cwd=HERE)
        return
    try:
        Tempo().mainloop()
    except Exception:
        if not WIN: raise
        import traceback          # no console to print to, so show a box
        ctypes.windll.user32.MessageBoxW(0, traceback.format_exc(), "Tempo error", 0x10)

if __name__ == "__main__":
    main()
