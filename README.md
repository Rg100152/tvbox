<div align="center">

<img src="assets/tvbox_banner.svg" alt="tvbox banner" width="900">

<img src="assets/tvbox_logo.svg" alt="tvbox logo" width="120">

# tvbox

**1000+ Free-to-Air Live TV Channels — a tiny Smart-TV Box for your desktop**

[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B-3776ab?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-00a8e8)](LICENSE)
[![Platform](https://img.shields.io/badge/OS-Linux%20%7C%20Windows%20%7C%20macOS-1e1e1e)](https://github.com/Rg100152/tvbox)
[![Channels](https://img.shields.io/badge/Channels-1000%2B%20Free-16a34a)](https://github.com/iptv-org/iptv)
[![RAM](https://img.shields.io/badge/RAM-%3C%2045MB-00a8e8)](https://github.com/Rg100152/tvbox)

</div>

---

## 📺 UI Preview

![tvbox UI Screenshot](assets/ui_preview.svg)

---

## ✨ Features

- **1000+ free-to-air channels** merged from public iptv-org playlists (`in.m3u`, `hin.m3u`, `eng.m3u`), de-duplicated by URL.
- **Instant startup** — channels are cached in `channels_cache.json`, so launches take under half a second after the first run.
- **Built-in DD fallback** — DD National, DD News, DD Sports, DD India, DD Bharati and DD Kisan work even offline.
- **One-click channel switching** — click any channel in the sidebar once and it plays immediately.
- **Big set-top-box buttons** — `⏮ CH -`, `Play/Pause`, `⏭ CH +`, `Stop`, `★ Favorite`, `Aspect`, `Timer`, `Mute`, volume slider and `⛶ Full Screen`.
- **Channel numbers** — every channel is numbered (`001. DD National`, `002. DD News`, …) and the **Go to CH #** box jumps straight to one.
- **Mouse-wheel volume** — scroll over the video frame to change volume.
- **Fullscreen floating bar** — shows big CH -, CH +, Volume and a red **Exit Fullscreen** button when you move the mouse.
- **Favorites & Recent history** — saved in plain `user_data.json` (no database).
- **Custom playlists** — load your own local `.m3u` file or an online M3U URL with `+ Add M3U`.
- **Sleep timer** — Off / 15 / 30 / 60 minutes.
- **Keyboard remote** — full arrow-key and shortcut support for power users.
- **Tiny footprint** — pure `tkinter` + `python-vlc`, no animations, no browser, no Electron.

---

## 🚀 Installation

### Linux (Pop!_OS / Ubuntu)

```bash
sudo apt update
sudo apt install -y vlc python3-tk
python3 -m pip install python-vlc requests
git clone https://github.com/Rg100152/tvbox.git
cd tvbox
python3 main.py
```

### Windows

```powershell
winget install VideoLAN.VLC
py -m pip install python-vlc requests
git clone https://github.com/Rg100152/tvbox.git
cd tvbox
py main.py
```

### macOS

```bash
brew install --cask vlc
python3 -m pip install python-vlc requests
git clone https://github.com/Rg100152/tvbox.git
cd tvbox
python3 main.py
```

> If VLC / `python3-tk` is missing, tvbox opens with a clear popup explaining what to install. Browsing still works; playback is disabled until VLC is available.
>
> On Python 3.12 systems where `pip` blocks system installs (PEP 668), use:
> `python3 -m pip install --user --break-system-packages python-vlc requests`
>
> tvbox automatically detects user-space VLC plugins in `~/.local/share/vlc/plugins` and helper libraries in `~/.local/lib` when the system VLC install is incomplete. A full system install can always be done with `sudo apt install vlc vlc-plugin-base vlc-plugin-video-output python3-vlc`.

---

## 🎮 Remote Guide

| Key | Action |
|-----|--------|
| `↑` / `↓` | Move up / down the channel list |
| `Enter` | Play the selected channel |
| `N` / `P` | Next / Previous channel |
| `S` | Add / remove favourite |
| `F` or double-click video | Toggle Fullscreen TV mode |
| `Esc` | Exit Fullscreen |
| `M` | Mute / unmute |
| `+` / `-` | Volume up / down |
| Mouse wheel on video | Volume up / down |
| Single click on channel | Play it instantly |

---

## 🗂 Project Structure

```text
tvbox/
├── main.py                 # Tkinter GUI, remote controls and VLC player
├── channels.py             # M3U loader, cache, fallbacks, favourites
├── requirements.txt        # python-vlc, requests
├── LICENSE                 # MIT License, © 2026 Raj Gautam
├── README.md
└── assets/
    ├── tvbox_logo.svg
    ├── tvbox_banner.svg
    └── ui_preview.svg
```

Runtime files created next to the code: `channels_cache.json`, `custom_playlists.json`, `user_data.json`.

---

## ⚖️ Legal Disclaimer

tvbox is a thin, open-source player for **publicly available, free-to-air streams** published by the `iptv-org` community and official broadcasters. It hosts no streams, bypasses no DRM and provides no copyrighted paid content. Availability and legality of each stream depend on your country and the broadcaster. Use it only with content you are legally allowed to watch. The authors take no responsibility for third-party stream availability or content.

---

## 👤 Author

**Raj Gautam** — Open Source Lover  
GitHub: [Rg100152/tvbox](https://github.com/Rg100152/tvbox)

Licensed under the [MIT License](LICENSE) — Copyright © 2026 Raj Gautam.
