#!/usr/bin/env python3
"""main.py - tvbox: an ultra-lightweight desktop Smart-TV Box.

Built with tkinter + python-vlc. No heavy frameworks, no animations.
"""

from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import channels


def _ensure_user_vlc_libs() -> None:
    """Restart once with ~/.local/lib on LD_LIBRARY_PATH if VLC codecs need it."""
    if os.environ.get("TVBOX_LIBS_READY"):
        return
    lib_dir = os.path.expanduser("~/.local/lib")
    if not os.path.isdir(lib_dir):
        return
    system_dirs = ("/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu")
    needed = ("libdvbpsi.so.10", "libaribb24.so.0")
    if not any(
        os.path.isfile(os.path.join(lib_dir, name))
        and not any(os.path.isfile(os.path.join(system, name)) for system in system_dirs)
        for name in needed
    ):
        return
    current = os.environ.get("LD_LIBRARY_PATH", "")
    if lib_dir in current.split(os.pathsep):
        return
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = lib_dir + (os.pathsep + current if current else "")
    env["TVBOX_LIBS_READY"] = "1"
    try:
        argv = list(getattr(sys, "orig_argv", None) or [sys.executable] + list(sys.argv))
        argv[0] = sys.executable
        os.execve(sys.executable, argv, env)
    except OSError:
        pass


_ensure_user_vlc_libs()


def _configure_vlc_plugins() -> None:
    """Use user-space VLC plugins when the system plugin folder is empty."""
    if os.environ.get("VLC_PLUGIN_PATH"):
        return
    user_dir = os.path.expanduser("~/.local/share/vlc/plugins")
    if not os.path.isdir(user_dir):
        return
    system_dirs = (
        "/usr/lib/x86_64-linux-gnu/vlc/plugins",
        "/usr/lib/vlc/plugins",
        "/usr/local/lib/vlc/plugins",
    )
    try:
        if any(os.path.isdir(path) and any(os.scandir(path)) for path in system_dirs):
            return
        if any(os.scandir(user_dir)):
            os.environ["VLC_PLUGIN_PATH"] = user_dir
    except OSError:
        pass


_configure_vlc_plugins()

try:
    import vlc
    VLC_ERROR = None
except Exception as exc:  # libvlc or python-vlc missing
    vlc = None
    VLC_ERROR = str(exc)

BG = "#121212"
SIDEBAR = "#1e1e1e"
ACCENT = "#00a8e8"
TEXT = "#f1f5f9"
MUTED = "#94a3b8"
PANEL = "#181818"
BUTTON_BG = "#243447"
RED = "#ef4444"
FONT = "DejaVu Sans"

ASPECTS = ("16:9", "4:3", "Fit")
TIMERS = (("Off", 0), ("15 min", 15), ("30 min", 30), ("60 min", 60))
CACHE_AGE_LIMIT = 12 * 3600


class TVBoxApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("tvbox — Free-to-Air Live TV")
        self.root.configure(bg=BG)
        self.root.geometry("1280x760")
        self.root.minsize(900, 560)

        self.user_data = channels.load_user_data()
        self.favorites = set(self.user_data.get("favorites", []))
        self.recent = list(self.user_data.get("recent", []))
        self.all_channels = channels.load_channels()
        self.visible_channels = []

        self.current = None
        self.selected_index = None
        self.paused = False
        self.volume = 80
        self.muted = False
        self.aspect_index = 0
        self.timer_index = 0
        self.timer_after = None
        self.overlay_after = None
        self.fullscreen = False
        self.closing = False

        self.player = None
        self.vlc_instance = None

        self.status_var = tk.StringVar(value="Ready — click a channel or press Enter")
        self.now_var = tk.StringVar(value="Now Playing: —")
        self.count_var = tk.StringVar(value="%d Live" % len(self.all_channels))
        self.search_var = tk.StringVar()
        self.category_var = tk.StringVar(value="All")
        self.go_var = tk.StringVar()
        self.volume_var = tk.IntVar(value=self.volume)

        self._build_style()
        self._build_ui()
        self._init_player()
        self._bind_events()
        self.apply_filter()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # Instant start from cache; silently refresh an old cache afterwards.
        age = channels.cache_age()
        if age is None or age > CACHE_AGE_LIMIT:
            self.root.after(500, self.refresh_channels)

    # ------------------------------------------------------------------ #
    # UI construction
    # ------------------------------------------------------------------ #
    def _build_style(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Dark.TFrame", background=BG)
        style.configure("Dark.TLabel", background=BG, foreground=TEXT)
        style.configure("Dark.TEntry", fieldbackground=SIDEBAR, foreground=TEXT,
                        insertcolor=TEXT, borderwidth=1)
        style.configure("Dark.TCombobox", fieldbackground=SIDEBAR, background=SIDEBAR,
                        foreground=TEXT, selectbackground=ACCENT, arrowcolor=TEXT)
        self.root.option_add("*TCombobox*Listbox.background", SIDEBAR)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#000000")

    def _button(self, parent, text, command, width=None, color=BUTTON_BG, font_size=10):
        kwargs = dict(text=text, command=command, bg=color, fg=TEXT,
                      activebackground=ACCENT, activeforeground="#000000",
                      relief="flat", bd=0, padx=10, pady=6,
                      font=(FONT, font_size, "bold"), cursor="hand2")
        if width is not None:
            kwargs["width"] = width
        return tk.Button(parent, **kwargs)

    def _build_ui(self) -> None:
        # ---- Header ---------------------------------------------------- #
        self.header = tk.Frame(self.root, bg=BG)
        self.header.pack(side=tk.TOP, fill=tk.X, padx=10, pady=(8, 6))

        tk.Label(self.header, text="tvbox", fg=ACCENT, bg=BG,
                 font=(FONT, 18, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(self.header, text="— Free-to-Air Live TV", fg=MUTED, bg=BG,
                 font=(FONT, 10)).grid(row=0, column=1, sticky="w", padx=(6, 0))
        tk.Label(self.header, text=" By Raj Gautam ", fg=ACCENT, bg=SIDEBAR,
                 font=(FONT, 9, "bold")).grid(row=0, column=2, sticky="e")
        self.header.columnconfigure(2, weight=1)

        tools = tk.Frame(self.header, bg=BG)
        tools.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 0))

        tk.Label(tools, text="Search:", fg=MUTED, bg=BG,
                 font=(FONT, 9)).pack(side=tk.LEFT)
        search = ttk.Entry(tools, textvariable=self.search_var, width=24, style="Dark.TEntry")
        search.pack(side=tk.LEFT, padx=(4, 12), ipady=3)
        self.search_var.trace_add("write", lambda *_: self.apply_filter())

        tk.Label(tools, text="Category:", fg=MUTED, bg=BG,
                 font=(FONT, 9)).pack(side=tk.LEFT)
        self.category_box = ttk.Combobox(tools, textvariable=self.category_var,
                                         values=channels.CATEGORIES, width=15,
                                         state="readonly", style="Dark.TCombobox")
        self.category_box.pack(side=tk.LEFT, padx=(4, 12), ipady=2)
        self.category_box.bind("<<ComboboxSelected>>", lambda *_: self.apply_filter())

        tk.Label(tools, textvariable=self.count_var, fg=ACCENT, bg=SIDEBAR,
                 font=(FONT, 9, "bold"), padx=8, pady=3).pack(side=tk.LEFT, padx=(0, 12))

        tk.Label(tools, text="Go to CH #", fg=MUTED, bg=BG,
                 font=(FONT, 9)).pack(side=tk.LEFT)
        go_entry = tk.Entry(tools, textvariable=self.go_var, width=6, bg=SIDEBAR,
                            fg=TEXT, insertbackground=TEXT, relief="flat",
                            font=(FONT, 10))
        go_entry.pack(side=tk.LEFT, padx=(4, 2), ipady=3)
        go_entry.bind("<Return>", lambda *_: self.go_to_number())
        self._button(tools, "Go", self.go_to_number, width=4).pack(side=tk.LEFT, padx=(0, 12))

        self._button(tools, "+ Add M3U", self.add_playlist).pack(side=tk.LEFT, padx=(0, 8))
        self.refresh_btn = self._button(tools, "↻ Refresh", self.refresh_channels)
        self.refresh_btn.pack(side=tk.LEFT)

        # ---- Split view ------------------------------------------------ #
        self.main = tk.Frame(self.root, bg=BG)
        self.main.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self.sidebar = tk.Frame(self.main, bg=SIDEBAR, width=340)
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y)
        self.sidebar.pack_propagate(False)

        tk.Label(self.sidebar, text="CHANNELS", fg=ACCENT, bg=SIDEBAR,
                 font=(FONT, 10, "bold")).pack(anchor="w", padx=10, pady=(8, 2))
        tk.Label(self.sidebar, text="Click once to play", fg=MUTED, bg=SIDEBAR,
                 font=(FONT, 9)).pack(anchor="w", padx=10, pady=(0, 6))

        list_frame = tk.Frame(self.sidebar, bg=SIDEBAR)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 8))
        scrollbar = tk.Scrollbar(list_frame, orient=tk.VERTICAL,
                                 bg=SIDEBAR, troughcolor=BG, width=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set,
                                  bg=SIDEBAR, fg=TEXT, selectbackground=ACCENT,
                                  selectforeground="#000000", font=(FONT, 11),
                                  bd=0, highlightthickness=0, activestyle="none",
                                  exportselection=False)
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.listbox.yview)
        self.listbox.bind("<<ListboxSelect>>", self._on_list_select)
        self.listbox.bind("<ButtonRelease-1>", self._on_list_click)

        self.theater = tk.Frame(self.main, bg=BG)
        self.theater.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self.video_frame = tk.Frame(self.theater, bg="#000000")
        self.video_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.video_frame.bind("<Double-Button-1>", lambda *_: self.toggle_fullscreen())
        for wheel in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            self.video_frame.bind(wheel, self._on_wheel)

        now_bar = tk.Frame(self.theater, bg=PANEL)
        now_bar.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Label(now_bar, textvariable=self.now_var, bg=PANEL, fg=ACCENT,
                 font=(FONT, 10, "bold"), anchor="w").pack(side=tk.LEFT, padx=10, pady=5)
        tk.Label(now_bar, text="● LIVE", bg=PANEL, fg=RED,
                 font=(FONT, 9, "bold")).pack(side=tk.RIGHT, padx=10)

        # ---- Big remote-style control bar ------------------------------ #
        self.control_bar = tk.Frame(self.root, bg=PANEL)
        self.control_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(0, 4))

        self._button(self.control_bar, "⏮ CH -", lambda: self.step_channel(-1),
                     color="#2b3a4a", font_size=11).pack(side=tk.LEFT, padx=4, pady=6)
        self.play_btn = self._button(self.control_bar, "▶ Play / ⏸ Pause",
                                     self.toggle_play_pause, color="#1f6f8b", font_size=11)
        self.play_btn.pack(side=tk.LEFT, padx=4, pady=6)
        self._button(self.control_bar, "⏭ CH +", lambda: self.step_channel(1),
                     color="#2b3a4a", font_size=11).pack(side=tk.LEFT, padx=4, pady=6)
        self._button(self.control_bar, "■ Stop", self.stop_playback,
                     color="#2b3a4a", font_size=11).pack(side=tk.LEFT, padx=4, pady=6)
        self.fav_btn = self._button(self.control_bar, "☆ Favorite", self.toggle_favorite,
                                    color="#2b3a4a", font_size=11)
        self.fav_btn.pack(side=tk.LEFT, padx=4, pady=6)

        self.aspect_btn = self._button(self.control_bar, "Aspect: 16:9",
                                       self.cycle_aspect, color="#2b3a4a")
        self.aspect_btn.pack(side=tk.LEFT, padx=4, pady=6)
        self.timer_btn = self._button(self.control_bar, "Timer: Off",
                                      self.cycle_timer, color="#2b3a4a")
        self.timer_btn.pack(side=tk.LEFT, padx=4, pady=6)

        self.mute_btn = self._button(self.control_bar, "🔊 Mute", self.toggle_mute,
                                     color="#2b3a4a")
        self.mute_btn.pack(side=tk.LEFT, padx=4, pady=6)
        tk.Scale(self.control_bar, from_=0, to=100, orient=tk.HORIZONTAL,
                 variable=self.volume_var, command=self._on_volume_slider,
                 length=130, bg=PANEL, fg=TEXT, troughcolor="#333333",
                 highlightthickness=0, showvalue=False,
                 font=(FONT, 9)).pack(side=tk.LEFT, padx=6, pady=6)

        self._button(self.control_bar, "⛶ Full Screen", self.toggle_fullscreen,
                     color=ACCENT, font_size=11).pack(side=tk.RIGHT, padx=4, pady=6)

        # ---- Status bar ------------------------------------------------ #
        self.status_bar = tk.Frame(self.root, bg="#0d0d0d")
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Label(self.status_bar, textvariable=self.status_var, bg="#0d0d0d",
                 fg=MUTED, font=(FONT, 9), anchor="w").pack(side=tk.LEFT, padx=10, pady=4)
        tk.Label(self.status_bar, text="↑↓ Browse   Enter Play   N/P CH ±   F Full   M Mute",
                 bg="#0d0d0d", fg="#64748b", font=(FONT, 8)).pack(side=tk.RIGHT, padx=10)

        # ---- Fullscreen floating overlay ------------------------------- #
        self.overlay = tk.Frame(self.theater, bg="#0b0b0b", bd=1,
                                highlightthickness=1, highlightbackground=ACCENT)
        big = dict(width=13, font_size=12)
        self._button(self.overlay, "⏮ CH -", lambda: self.step_channel(-1),
                     color="#2b3a4a", **big).pack(side=tk.LEFT, padx=8, pady=10)
        self._button(self.overlay, "⏭ CH +", lambda: self.step_channel(1),
                     color="#2b3a4a", **big).pack(side=tk.LEFT, padx=8, pady=10)
        self._button(self.overlay, "🔊 -", lambda: self._set_volume(-5),
                     color="#2b3a4a", width=6, font_size=12).pack(side=tk.LEFT, padx=4)
        tk.Label(self.overlay, text="VOL", bg="#0b0b0b", fg=MUTED,
                 font=(FONT, 10, "bold")).pack(side=tk.LEFT)
        self._button(self.overlay, "+", lambda: self._set_volume(5),
                     color="#2b3a4a", width=4, font_size=12).pack(side=tk.LEFT, padx=4)
        self._button(self.overlay, "✕ Exit Fullscreen", self.toggle_fullscreen,
                     color=RED, font_size=12).pack(side=tk.RIGHT, padx=12)

    # ------------------------------------------------------------------ #
    # VLC player
    # ------------------------------------------------------------------ #
    def _init_player(self) -> None:
        if vlc is None:
            self.status_var.set("VLC unavailable — install: sudo apt install vlc python3-tk")
            messagebox.showwarning(
                "tvbox — VLC missing",
                "python-vlc / libvlc is not available.\n\n"
                "Linux:  sudo apt install vlc python3-tk\n"
                "         pip install python-vlc requests\n\n"
                "Channel browsing still works; playback is disabled.",
            )
            return

        try:
            options = [
                "--no-video-title-show",
                "--network-caching=300",
                "--http-user-agent=Mozilla/5.0 (compatible; tvbox/1.0)",
            ]
            self.vlc_instance = vlc.Instance(*options)
            if self.vlc_instance is None:
                raise RuntimeError(
                    "libvlc could not start — VLC plugins may be missing. "
                    "Run: sudo apt install vlc vlc-plugin-base"
                )
            self.player = self.vlc_instance.media_player_new()
            self.player.audio_set_volume(self.volume)
            self._embed_video()

            events = self.player.event_manager()
            events.event_attach(vlc.EventType.MediaPlayerEncounteredError, self._vlc_event)
            events.event_attach(vlc.EventType.MediaPlayerEndReached, self._vlc_event)
            self.root.after(200, self._embed_video)
        except Exception as exc:
            self.player = None
            self.status_var.set("VLC init failed: %s" % exc)
            messagebox.showwarning("tvbox — player error",
                                   "Could not start the VLC engine:\n%s" % exc)

    def _embed_video(self) -> None:
        if self.player is None:
            return
        try:
            self.root.update_idletasks()
            window_id = self.video_frame.winfo_id()
            if sys.platform.startswith("linux"):
                self.player.set_xwindow(window_id)
            else:
                self.player.set_hwnd(window_id)
        except Exception:
            pass

    def _vlc_event(self, event=None) -> None:
        def update():
            if self.current is not None:
                self.status_var.set("Stream offline — press N for next channel")
        try:
            self.root.after(0, update)
        except Exception:
            pass

    def play_channel(self, channel) -> None:
        if not channel:
            return
        if self.player is None:
            messagebox.showwarning("tvbox", "VLC is not installed — playback unavailable.")
            return
        try:
            old_media = self.player.get_media()
            self.player.stop()
            if old_media is not None:
                old_media.release()

            self.player.set_media(self.vlc_instance.media_new(channel["url"]))
            self._embed_video()
            self.player.audio_set_volume(self.volume)
            self.player.audio_set_mute(self.muted)
            self.player.play()

            self.current = channel
            self.paused = False
            self.now_var.set("Now Playing: %03d. %s" % (channel["number"], channel["name"]))
            self.status_var.set("Playing %s — %s" % (channel["number"], channel["name"]))
            self._update_fav_button()
            self._add_recent(channel["url"])
        except Exception as exc:
            self.status_var.set("Playback error: %s" % exc)

    def stop_playback(self) -> None:
        if self.player is not None:
            try:
                old_media = self.player.get_media()
                self.player.stop()
                if old_media is not None:
                    old_media.release()
            except Exception:
                pass
        self.current = None
        self.paused = False
        self.now_var.set("Now Playing: —")
        self.status_var.set("Stopped")

    def toggle_play_pause(self) -> None:
        if self.player is None:
            messagebox.showwarning("tvbox", "VLC is not installed — playback unavailable.")
            return
        if self.current is None:
            self._play_selected()
            return
        try:
            if self.paused:
                self.player.set_pause(False)
                self.paused = False
                self.status_var.set("Resumed")
            else:
                self.player.set_pause(True)
                self.paused = True
                self.status_var.set("Paused")
        except Exception as exc:
            self.status_var.set("Pause error: %s" % exc)

    def step_channel(self, direction: int) -> None:
        if not self.visible_channels:
            return
        current_url = self.current["url"] if self.current else None
        index = next((i for i, ch in enumerate(self.visible_channels)
                      if ch["url"] == current_url), -1)
        if index < 0:
            index = self.selected_index if self.selected_index is not None else 0
        index = (index + direction) % len(self.visible_channels)
        self._select(index)
        self.play_channel(self.visible_channels[index])

    # ------------------------------------------------------------------ #
    # Audio / display / timer
    # ------------------------------------------------------------------ #
    def _on_volume_slider(self, value=None) -> None:
        try:
            self.volume = int(float(value if value is not None else self.volume_var.get()))
        except (TypeError, ValueError):
            return
        if self.player is not None:
            try:
                self.player.audio_set_volume(self.volume)
            except Exception:
                pass
        if self.muted:
            self.toggle_mute()

    def _set_volume(self, delta: int) -> None:
        self.volume = max(0, min(100, self.volume + delta))
        self.volume_var.set(self.volume)
        self._on_volume_slider(self.volume)
        self.status_var.set("Volume: %d%%" % self.volume)

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        if self.player is not None:
            try:
                self.player.audio_set_mute(self.muted)
            except Exception:
                pass
        self.mute_btn.config(text="🔇 Unmute" if self.muted else "🔊 Mute")
        self.status_var.set("Muted" if self.muted else "Unmuted")

    def _on_wheel(self, event=None) -> str:
        number = getattr(event, "num", None)
        delta = getattr(event, "delta", 0)
        if number == 4 or delta > 0:
            self._set_volume(5)
        elif number == 5 or delta < 0:
            self._set_volume(-5)
        return "break"

    def cycle_aspect(self) -> None:
        self.aspect_index = (self.aspect_index + 1) % len(ASPECTS)
        aspect = ASPECTS[self.aspect_index]
        if self.player is not None:
            try:
                self.player.video_set_aspect_ratio(None if aspect == "Fit" else aspect)
            except Exception:
                pass
        self.aspect_btn.config(text="Aspect: " + aspect)
        self.status_var.set("Aspect ratio: " + aspect)

    def cycle_timer(self) -> None:
        if self.timer_after is not None:
            try:
                self.root.after_cancel(self.timer_after)
            except Exception:
                pass
            self.timer_after = None
        self.timer_index = (self.timer_index + 1) % len(TIMERS)
        label, minutes = TIMERS[self.timer_index]
        self.timer_btn.config(text="Timer: " + label)
        if minutes:
            self.timer_after = self.root.after(minutes * 60 * 1000, self._sleep_timeout)
            self.status_var.set("Sleep timer: %s" % label)
        else:
            self.status_var.set("Sleep timer off")

    def _sleep_timeout(self) -> None:
        self.timer_after = None
        self.timer_index = 0
        self.timer_btn.config(text="Timer: Off")
        self.status_var.set("Sleep timer finished — closing tvbox")
        self.root.after(300, self.on_close)

    # ------------------------------------------------------------------ #
    # Channel list / filtering
    # ------------------------------------------------------------------ #
    def apply_filter(self) -> None:
        query = self.search_var.get().strip().lower()
        category = self.category_var.get()
        favourites_only = category.startswith("★")
        recent_only = category.startswith("🕒")

        wanted = None
        if favourites_only:
            wanted = self.favorites
        elif recent_only:
            wanted = set(self.recent)

        result = []
        for channel in self.all_channels:
            if wanted is not None and channel["url"] not in wanted:
                continue
            if category not in ("All", "★ Favorites", "🕒 Recent") and channel["group"] != category:
                continue
            if query:
                haystack = (channel["name"] + " " + channel["group"]).lower()
                if query not in haystack and not str(channel["number"]).startswith(query):
                    continue
            result.append(channel)

        if recent_only:
            order = {url: i for i, url in enumerate(self.recent)}
            result.sort(key=lambda ch: order.get(ch["url"], 9999))

        self.visible_channels = result
        labels = [channels.channel_label(ch, ch["url"] in self.favorites) for ch in result]
        self.listbox.delete(0, tk.END)
        if labels:
            self.listbox.insert(tk.END, *labels)
        self.count_var.set("%d Live" % len(result))
        self.selected_index = None

    def _on_list_select(self, event=None) -> None:
        selection = self.listbox.curselection()
        if selection:
            self.selected_index = int(selection[0])

    def _on_list_click(self, event=None) -> None:
        index = self.listbox.nearest(event.y)
        if 0 <= index < len(self.visible_channels):
            self._select(index)
            self.play_channel(self.visible_channels[index])

    def _select(self, index: int) -> None:
        if not (0 <= index < len(self.visible_channels)):
            return
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(index)
        self.listbox.see(index)
        self.selected_index = index

    def _play_selected(self) -> None:
        if not self.visible_channels:
            self.status_var.set("No channels match this filter")
            return
        if self.selected_index is None or not (0 <= self.selected_index < len(self.visible_channels)):
            self.selected_index = 0
        self._select(self.selected_index)
        self.play_channel(self.visible_channels[self.selected_index])

    def go_to_number(self) -> None:
        value = self.go_var.get().strip()
        try:
            number = int(value)
        except ValueError:
            messagebox.showinfo("tvbox", "Type a channel number, e.g. 1 or 25.")
            return
        for index, channel in enumerate(self.visible_channels):
            if channel["number"] == number:
                self._select(index)
                self.play_channel(channel)
                return
        messagebox.showinfo("tvbox", "Channel %03d is not in the current filter." % number)

    def _add_recent(self, url: str) -> None:
        self.recent = [item for item in self.recent if item != url]
        self.recent.insert(0, url)
        self.recent = self.recent[:50]

    def _update_fav_button(self) -> None:
        if self.current and self.current["url"] in self.favorites:
            self.fav_btn.config(text="★ Favorited", bg="#8b6914")
        else:
            self.fav_btn.config(text="☆ Favorite", bg=BUTTON_BG)
        if self.current:
            index = next((i for i, ch in enumerate(self.visible_channels)
                          if ch["url"] == self.current["url"]), None)
            if index is not None:
                self.listbox.delete(index)
                self.listbox.insert(index, channels.channel_label(
                    self.current, self.current["url"] in self.favorites))
                self.listbox.selection_set(index)

    def toggle_favorite(self) -> None:
        channel = self.current
        if channel is None and self.selected_index is not None:
            if 0 <= self.selected_index < len(self.visible_channels):
                channel = self.visible_channels[self.selected_index]
        if channel is None:
            self.status_var.set("Select a channel first")
            return
        url = channel["url"]
        if url in self.favorites:
            self.favorites.discard(url)
            self.status_var.set("Removed from favorites: " + channel["name"])
        else:
            self.favorites.add(url)
            self.status_var.set("Added to favorites: " + channel["name"])
        current_url = self.current["url"] if self.current else None
        self.apply_filter()
        if current_url:
            index = next((i for i, ch in enumerate(self.visible_channels)
                          if ch["url"] == current_url), None)
            if index is not None:
                self._select(index)
        self._update_fav_button()

    # ------------------------------------------------------------------ #
    # Playlists
    # ------------------------------------------------------------------ #
    def add_playlist(self) -> None:
        answer = messagebox.askquestion(
            "Add Playlist",
            "Load an M3U from a URL or from a local file?\n\n"
            "Yes = enter an http(s) URL\nNo = choose a local .m3u file",
        )
        if answer == "yes":
            source = simpledialog.askstring("Add M3U URL", "Paste the M3U / M3U8 URL:")
        else:
            source = filedialog.askopenfilename(
                title="Choose an M3U file",
                filetypes=[("M3U playlists", "*.m3u *.m3u8"), ("All files", "*.*")],
            )
        if not source:
            return
        self.status_var.set("Loading playlist…")
        self.root.update_idletasks()
        try:
            added = channels.add_custom_playlist(source)
            self.all_channels = channels.load_channels()
            self.apply_filter()
            messagebox.showinfo("tvbox", "Added %d new channels." % added)
            self.status_var.set("Playlist loaded — %d channels added" % added)
        except Exception as exc:
            messagebox.showerror("tvbox", "Could not load playlist:\n%s" % exc)
            self.status_var.set("Playlist failed: %s" % exc)

    def refresh_channels(self) -> None:
        self.refresh_btn.config(state=tk.DISABLED)
        self.status_var.set("Refreshing channel list from iptv-org…")

        def done(data):
            def on_ui():
                try:
                    self.all_channels = channels.load_channels()
                    self.apply_filter()
                    self.count_var.set("%d Live" % len(self.all_channels))
                    self.status_var.set("Refreshed — %d channels available" % len(self.all_channels))
                except Exception as exc:
                    self.status_var.set("Refresh failed: %s" % exc)
                finally:
                    self.refresh_btn.config(state=tk.NORMAL)
            try:
                self.root.after(0, on_ui)
            except Exception:
                pass

        channels.refresh_channels_async(done)

    # ------------------------------------------------------------------ #
    # Fullscreen + keyboard
    # ------------------------------------------------------------------ #
    def toggle_fullscreen(self) -> None:
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            self.header.pack_forget()
            self.sidebar.pack_forget()
            self.control_bar.pack_forget()
            self.status_bar.pack_forget()
            self.theater.pack_forget()
            self.theater.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
            self.root.attributes("-fullscreen", True)
            self._show_overlay()
            self.status_var.set("Full screen — move the mouse for controls, Esc to exit")
        else:
            self.root.attributes("-fullscreen", False)
            self._hide_overlay()
            self.header.pack(side=tk.TOP, fill=tk.X, padx=10, pady=(8, 6))
            self.main.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
            self.sidebar.pack(side=tk.LEFT, fill=tk.Y)
            self.theater.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
            self.control_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(0, 4))
            self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)
            self.root.after(100, self._embed_video)
            self.status_var.set("Exited full screen")

    def _show_overlay(self) -> None:
        if not self.fullscreen:
            return
        self.overlay.place(relx=0.0, rely=1.0, relwidth=1.0, height=64, anchor="sw")
        self.overlay.lift()
        if self.overlay_after is not None:
            self.root.after_cancel(self.overlay_after)
        self.overlay_after = self.root.after(3500, self._hide_overlay)

    def _hide_overlay(self) -> None:
        if not self.fullscreen:
            return
        self.overlay_after = None
        self.overlay.place_forget()

    def _on_motion(self, event=None) -> None:
        if self.fullscreen:
            self._show_overlay()

    def _bind_events(self) -> None:
        self.root.bind("<Key>", self._on_key)
        self.root.bind("<Motion>", self._on_motion)

    def _on_key(self, event=None) -> None:
        keysym = event.keysym
        widget = event.widget
        typing = isinstance(widget, (tk.Entry, ttk.Entry, ttk.Combobox,
                                     tk.Text, tk.Scale, ttk.Scale))
        if keysym == "Escape":
            if self.fullscreen:
                self.toggle_fullscreen()
            return
        if typing:
            return

        key = keysym.lower()
        if key == "up":
            self._move_selection(-1)
        elif key == "down":
            self._move_selection(1)
        elif key == "return":
            self._play_selected()
        elif key == "n":
            self.step_channel(1)
        elif key == "p":
            self.step_channel(-1)
        elif key == "s":
            self.toggle_favorite()
        elif key == "f":
            self.toggle_fullscreen()
        elif key == "m":
            self.toggle_mute()
        elif key in ("plus", "equal", "kp_add"):
            self._set_volume(5)
        elif key in ("minus", "kp_subtract"):
            self._set_volume(-5)
        else:
            return
        return "break"

    def _move_selection(self, delta: int) -> None:
        count = len(self.visible_channels)
        if not count:
            return
        if self.selected_index is None:
            index = 0 if delta > 0 else count - 1
        else:
            index = max(0, min(count - 1, self.selected_index + delta))
        self._select(index)

    # ------------------------------------------------------------------ #
    # Shutdown
    # ------------------------------------------------------------------ #
    def on_close(self) -> None:
        if self.closing:
            return
        self.closing = True

        for timer in (self.timer_after, self.overlay_after):
            if timer is not None:
                try:
                    self.root.after_cancel(timer)
                except Exception:
                    pass

        self.user_data["favorites"] = list(self.favorites)
        self.user_data["recent"] = self.recent[:50]
        channels.save_user_data(self.user_data)

        if self.player is not None:
            try:
                old_media = self.player.get_media()
                self.player.stop()
                if old_media is not None:
                    old_media.release()
                self.player.release()
            except Exception:
                pass
        if self.vlc_instance is not None:
            try:
                self.vlc_instance.release()
            except Exception:
                pass
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    TVBoxApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
