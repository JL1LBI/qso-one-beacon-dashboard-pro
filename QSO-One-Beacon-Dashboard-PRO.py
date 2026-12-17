import asyncio
import ctypes
import json
import logging
import math
import os
import queue
import re
import shutil
import socket
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.parse
import webbrowser
from html.parser import HTMLParser
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from tkinter import simpledialog
from typing import Dict, List, Optional, Set

import numpy as np
import pystray
import requests
import sounddevice as sd
from livekit import rtc
from PIL import Image, ImageDraw

try:
    import uiautomation as auto
except Exception:
    auto = None

try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

if sys.platform.startswith("win"):
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

APP_NAME = "QSO One Beacon Dashboard PRO"
APP_VERSION = "1.0.0"  # 配布のたびに上げる
GITHUB_REPO = "JL1LBI/qso-one-beacon-dashboard-pro"  # "ユーザー名/リポジトリ名" を設定。空なら更新確認をしない
UPDATE_INTERVAL = 24 * 3600
API_BASE = "https://qso1.net/api/beacon/w"
SAMPLERATE = 48000
CHANNELS = 1
BLOCKSIZE = 480
MAX_PANES = 12

HEADERS = {
    "Origin": "https://qso1.net",
    "Referer": "https://qso1.net/beacon",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}

OFF_SLUG = "__OFF__"
QRZ_URL = "https://www.qrz.com/db/JL1LBI"
FONT_SIZE_OPTIONS = [10, 12, 14, 16, 18, 20, 22, 24, 28, 32, 36]
NODE_IDS = [2, 3, 4, 5]

DEFAULT_JP_ROOMS = [
    ("place-c-jp", "Japan"),
    ("r-7bad2a17", "Japan-X"),
    ("r-d8ec56c3", "JP-Izumo_Room"),
    ("r-c37428b9", "JP-Kochi"),
]

DEFAULT_SLOTS = [
    "place-c-jp",
    "r-7bad2a17",
    "r-d8ec56c3",
    "r-c37428b9",
    OFF_SLUG,
    OFF_SLUG,
    OFF_SLUG,
    OFF_SLUG,
    OFF_SLUG,
    OFF_SLUG,
    OFF_SLUG,
    OFF_SLUG,
]

# --- 20種類のUIカラーテーマ ---
THEME_ORDER = [
    "default",
    "apple_night",
    "pc98",
    "msdos",
    "solaris",
    "matte_black",
    "dark",
    "light",
    "solarized_light",
    "cyberpunk",
    "green_crt",
    "amber_crt",
    "nord",
    "navy_bridge",
    "dracula",
    "monokai",
    "gruvbox",
    "tokyo_night",
    "military_olive",
    "synthwave",
]

THEMES = {
    "default": {
        "name": {"ja": "標準", "en": "Default", "fr": "Défaut"},
        "bg": "#06090C", "panel_bg": "#0A0F14", "hdr_bg": "#0F171F", "subhdr_bg": "#0D141B",
        "hdr_tx_a": "#2A1604", "border_off": "#1E2934", "border_rx": "#1B6439",
        "border_wait": "#8A6D1B", "border_err": "#8E2626", "border_tx_a": "#FF8C00", "border_tx_b": "#FF3B00",
        "txt": "#D0DCE5", "muted": "#5A6B7A", "dim": "#3B4957", "led_off": "#18222B",
        "green": "#39D353", "yellow": "#E3B341", "cyan": "#39C5CF", "orange": "#FF8C00", "red": "#F85149", "blue": "#58A6FF",
        "link_qrz": "#79C0FF", "link_ggl": "#8B949E", "btn_bg": "#16202A", "btn_fg": "#D0DCE5", "btn_active_fg": "#000000",
        "credit": "#3E4A56", "credit_hover": "#6E8092", "row_tx_a": "#3A1E04", "row_tx_b": "#261202",
        "row_watch": "#0D262B", "row_muted": "#241114", "vu_off": "#162029",
        "emblem_bg": "#0E1721", "emblem_fg": "#F5CF76", "emblem_sub": "#7D95AD", "emblem_border": "#9E7B2B",
        "fkey_bg": "#2B6A82", "fkey_fg": "#04080B",
    },
    "apple_night": {
        "name": {"ja": "ナイト赤", "en": "NightRed", "fr": "NuitRouge"},
        "bg": "#000000", "panel_bg": "#070000", "hdr_bg": "#110101", "subhdr_bg": "#0B0101",
        "hdr_tx_a": "#2B0303", "border_off": "#2E0707", "border_rx": "#6E1010",
        "border_wait": "#8C2A0D", "border_err": "#FF1E1E", "border_tx_a": "#FF2A1F", "border_tx_b": "#780808",
        "txt": "#E82C22", "muted": "#8F1B15", "dim": "#54100C", "led_off": "#1F0505",
        "green": "#E83828", "yellow": "#FF592B", "cyan": "#FF3B30", "orange": "#FF4D1A", "red": "#FF1A1A", "blue": "#C7241D",
        "link_qrz": "#FF453A", "link_ggl": "#A8241D", "btn_bg": "#1A0303", "btn_fg": "#E82C22", "btn_active_fg": "#000000",
        "credit": "#5C110D", "credit_hover": "#FF3B30", "row_tx_a": "#380505", "row_tx_b": "#1F0202",
        "row_watch": "#260705", "row_muted": "#170404", "vu_off": "#1D0404",
        "emblem_bg": "#120101", "emblem_fg": "#FF3329", "emblem_sub": "#9E1E17", "emblem_border": "#8F1414",
        "fkey_bg": "#B81D16", "fkey_fg": "#000000",
    },
    "pc98": {
        "name": {"ja": "PC-98", "en": "PC-98", "fr": "PC-98"},
        "bg": "#000000", "panel_bg": "#000000", "hdr_bg": "#00141A", "subhdr_bg": "#000A10",
        "hdr_tx_a": "#301800", "border_off": "#007788", "border_rx": "#00CC66",
        "border_wait": "#CCCC00", "border_err": "#FF0044", "border_tx_a": "#FFFF00", "border_tx_b": "#FF0000",
        "txt": "#FFFFFF", "muted": "#00AAAA", "dim": "#006677", "led_off": "#1A1A1A",
        "green": "#00FF00", "yellow": "#FFFF00", "cyan": "#00FFFF", "orange": "#FFAA00", "red": "#FF0055", "blue": "#55AAFF",
        "link_qrz": "#00FFFF", "link_ggl": "#00FF88", "btn_bg": "#00222A", "btn_fg": "#FFFFFF", "btn_active_fg": "#000000",
        "credit": "#007777", "credit_hover": "#00FFFF", "row_tx_a": "#332200", "row_tx_b": "#220000",
        "row_watch": "#002A33", "row_muted": "#290011", "vu_off": "#112222",
        "emblem_bg": "#001C26", "emblem_fg": "#FFFF00", "emblem_sub": "#00FFFF", "emblem_border": "#00FFFF",
        "fkey_bg": "#00E0E0", "fkey_fg": "#000000",
    },
    "msdos": {
        "name": {"ja": "MS-DOS", "en": "MS-DOS", "fr": "MS-DOS"},
        "bg": "#000066", "panel_bg": "#000084", "hdr_bg": "#0000AA", "subhdr_bg": "#000072",
        "hdr_tx_a": "#662200", "border_off": "#5588CC", "border_rx": "#00DDAA",
        "border_wait": "#FFFF55", "border_err": "#FF5555", "border_tx_a": "#FFFF55", "border_tx_b": "#FF5555",
        "txt": "#FFFFFF", "muted": "#99CCFF", "dim": "#5588BB", "led_off": "#000044",
        "green": "#55FF55", "yellow": "#FFFF55", "cyan": "#55FFFF", "orange": "#FFAA55", "red": "#FF5555", "blue": "#AAAAFF",
        "link_qrz": "#55FFFF", "link_ggl": "#FFFF55", "btn_bg": "#003399", "btn_fg": "#FFFFFF", "btn_active_fg": "#000000",
        "credit": "#6699CC", "credit_hover": "#FFFFFF", "row_tx_a": "#662200", "row_tx_b": "#441100",
        "row_watch": "#004488", "row_muted": "#440022", "vu_off": "#001155",
        "emblem_bg": "#0000AA", "emblem_fg": "#FFFF55", "emblem_sub": "#55FFFF", "emblem_border": "#FFFFFF",
        "fkey_bg": "#00AAAA", "fkey_fg": "#000000",
    },
    "solaris": {
        "name": {"ja": "Solaris", "en": "Solaris", "fr": "Solaris"},
        "bg": "#9BA0B0", "panel_bg": "#C2C5D0", "hdr_bg": "#AEB2C0", "subhdr_bg": "#B6BAC7",
        "hdr_tx_a": "#D8B090", "border_off": "#6E7384", "border_rx": "#266248",
        "border_wait": "#8A6512", "border_err": "#A22828", "border_tx_a": "#C84B00", "border_tx_b": "#8F2D00",
        "txt": "#111622", "muted": "#494E5C", "dim": "#6B7080", "led_off": "#888D9B",
        "green": "#156E2C", "yellow": "#8A5D00", "cyan": "#16547C", "orange": "#C24B00", "red": "#B21E24", "blue": "#204A87",
        "link_qrz": "#164A84", "link_ggl": "#4A4F5D", "btn_bg": "#B0B5C4", "btn_fg": "#111622", "btn_active_fg": "#FFFFFF",
        "credit": "#5C6170", "credit_hover": "#222630", "row_tx_a": "#E5C29B", "row_tx_b": "#D5AE84",
        "row_watch": "#A9C4D6", "row_muted": "#D1B2B6", "vu_off": "#9FA4B2",
        "emblem_bg": "#4B6983", "emblem_fg": "#FFFFFF", "emblem_sub": "#D6E2EE", "emblem_border": "#2A3E52",
        "fkey_bg": "#4B6983", "fkey_fg": "#FFFFFF",
    },
    "matte_black": {
        "name": {"ja": "マット黒", "en": "MatteBlk", "fr": "NoirMat"},
        "bg": "#050505", "panel_bg": "#0B0B0B", "hdr_bg": "#121212", "subhdr_bg": "#0F0F0F",
        "hdr_tx_a": "#291806", "border_off": "#242424", "border_rx": "#256D3B",
        "border_wait": "#8D6E1C", "border_err": "#8F2424", "border_tx_a": "#FF8C00", "border_tx_b": "#CC3700",
        "txt": "#DEDEDE", "muted": "#6E6E6E", "dim": "#474747", "led_off": "#1D1D1D",
        "green": "#45D460", "yellow": "#E0B445", "cyan": "#62C8D3", "orange": "#FF9119", "red": "#F25550", "blue": "#6CA8FF",
        "link_qrz": "#8AC0FF", "link_ggl": "#888888", "btn_bg": "#181818", "btn_fg": "#DEDEDE", "btn_active_fg": "#000000",
        "credit": "#454545", "credit_hover": "#888888", "row_tx_a": "#361D05", "row_tx_b": "#221203",
        "row_watch": "#14262A", "row_muted": "#211214", "vu_off": "#1A1A1A",
        "emblem_bg": "#141414", "emblem_fg": "#E6C672", "emblem_sub": "#7E7E7E", "emblem_border": "#5C4D24",
        "fkey_bg": "#5E5E5E", "fkey_fg": "#050505",
    },
    "dark": {
        "name": {"ja": "ダーク", "en": "Dark", "fr": "Sombre"},
        "bg": "#0D1117", "panel_bg": "#161B22", "hdr_bg": "#1C2128", "subhdr_bg": "#13181F",
        "hdr_tx_a": "#341C08", "border_off": "#30363D", "border_rx": "#238636",
        "border_wait": "#9E6A03", "border_err": "#DA3633", "border_tx_a": "#F0883E", "border_tx_b": "#DB6D28",
        "txt": "#E6EDF3", "muted": "#7D8590", "dim": "#4D5560", "led_off": "#21262D",
        "green": "#3FB950", "yellow": "#D29922", "cyan": "#39C5CF", "orange": "#F0883E", "red": "#F85149", "blue": "#58A6FF",
        "link_qrz": "#79C0FF", "link_ggl": "#8B949E", "btn_bg": "#21262D", "btn_fg": "#E6EDF3", "btn_active_fg": "#000000",
        "credit": "#484F58", "credit_hover": "#8B949E", "row_tx_a": "#3D2209", "row_tx_b": "#2B1706",
        "row_watch": "#122B39", "row_muted": "#291418", "vu_off": "#21262D",
        "emblem_bg": "#1F2630", "emblem_fg": "#F2CC60", "emblem_sub": "#8B949E", "emblem_border": "#7A5D1E",
        "fkey_bg": "#388BFD", "fkey_fg": "#0D1117",
    },
    "light": {
        "name": {"ja": "ライト", "en": "Light", "fr": "Clair"},
        "bg": "#E9EEF4", "panel_bg": "#FFFFFF", "hdr_bg": "#F4F7FA", "subhdr_bg": "#EEF2F6",
        "hdr_tx_a": "#FFE8CC", "border_off": "#C7D1DC", "border_rx": "#1A7F37",
        "border_wait": "#9A6700", "border_err": "#CF222E", "border_tx_a": "#E16F24", "border_tx_b": "#B34B00",
        "txt": "#1F2328", "muted": "#59636E", "dim": "#8C959F", "led_off": "#D0D7DE",
        "green": "#1A7F37", "yellow": "#9A6700", "cyan": "#0969DA", "orange": "#BC4C00", "red": "#CF222E", "blue": "#0969DA",
        "link_qrz": "#0969DA", "link_ggl": "#59636E", "btn_bg": "#E2E8F0", "btn_fg": "#1F2328", "btn_active_fg": "#FFFFFF",
        "credit": "#8C959F", "credit_hover": "#24292F", "row_tx_a": "#FFE5C4", "row_tx_b": "#FFD29E",
        "row_watch": "#DDF4FF", "row_muted": "#FFEBE9", "vu_off": "#DDE4EC",
        "emblem_bg": "#1F2937", "emblem_fg": "#FDE68A", "emblem_sub": "#9CA3AF", "emblem_border": "#374151",
        "fkey_bg": "#24292F", "fkey_fg": "#FFFFFF",
    },
    "solarized_light": {
        "name": {"ja": "Sol白", "en": "SolLight", "fr": "SolClair"},
        "bg": "#EEE8D5", "panel_bg": "#FDF6E3", "hdr_bg": "#E6DFCB", "subhdr_bg": "#F3ECD8",
        "hdr_tx_a": "#F8D7B0", "border_off": "#CBC3B0", "border_rx": "#2AA198",
        "border_wait": "#B58900", "border_err": "#DC322F", "border_tx_a": "#CB4B16", "border_tx_b": "#DC322F",
        "txt": "#073642", "muted": "#586E75", "dim": "#93A1A1", "led_off": "#D5CEBC",
        "green": "#859900", "yellow": "#B58900", "cyan": "#2AA198", "orange": "#CB4B16", "red": "#DC322F", "blue": "#268BD2",
        "link_qrz": "#268BD2", "link_ggl": "#657B83", "btn_bg": "#DFD8C5", "btn_fg": "#073642", "btn_active_fg": "#FDF6E3",
        "credit": "#93A1A1", "credit_hover": "#073642", "row_tx_a": "#F5D0A9", "row_tx_b": "#F2BD8A",
        "row_watch": "#D8EDE9", "row_muted": "#F5D6D4", "vu_off": "#E0DAC8",
        "emblem_bg": "#073642", "emblem_fg": "#FDF6E3", "emblem_sub": "#93A1A1", "emblem_border": "#2AA198",
        "fkey_bg": "#586E75", "fkey_fg": "#FDF6E3",
    },
    "cyberpunk": {
        "name": {"ja": "サイバー", "en": "Cyber", "fr": "Cyber"},
        "bg": "#080312", "panel_bg": "#100622", "hdr_bg": "#180A32", "subhdr_bg": "#140829",
        "hdr_tx_a": "#3B0628", "border_off": "#3A1766", "border_rx": "#00D4AA",
        "border_wait": "#FCEE0A", "border_err": "#FF2A85", "border_tx_a": "#FF2A85", "border_tx_b": "#FCEE0A",
        "txt": "#E2F7FF", "muted": "#8F6CB8", "dim": "#583D7E", "led_off": "#23103D",
        "green": "#00FFA3", "yellow": "#FCEE0A", "cyan": "#00F0FF", "orange": "#FF6B00", "red": "#FF2A85", "blue": "#00B8FF",
        "link_qrz": "#00F0FF", "link_ggl": "#B98EFF", "btn_bg": "#210E44", "btn_fg": "#00F0FF", "btn_active_fg": "#080312",
        "credit": "#4F2E7A", "credit_hover": "#00F0FF", "row_tx_a": "#470830", "row_tx_b": "#2D041E",
        "row_watch": "#0A2A42", "row_muted": "#2B0920", "vu_off": "#22103C",
        "emblem_bg": "#23093E", "emblem_fg": "#FCEE0A", "emblem_sub": "#00F0FF", "emblem_border": "#FF2A85",
        "fkey_bg": "#00F0FF", "fkey_fg": "#080312",
    },
    "green_crt": {
        "name": {"ja": "緑CRT", "en": "GreenCRT", "fr": "CRT Vert"},
        "bg": "#020A04", "panel_bg": "#041007", "hdr_bg": "#071A0C", "subhdr_bg": "#051409",
        "hdr_tx_a": "#0E3616", "border_off": "#113D1C", "border_rx": "#22A846",
        "border_wait": "#76B828", "border_err": "#D9483B", "border_tx_a": "#55FF77", "border_tx_b": "#1B8C33",
        "txt": "#44F575", "muted": "#1F8A3D", "dim": "#145727", "led_off": "#0B2913",
        "green": "#55FF77", "yellow": "#B7FF4A", "cyan": "#33FFB2", "orange": "#9DFF3B", "red": "#FF5C4D", "blue": "#4DFF99",
        "link_qrz": "#80FFAA", "link_ggl": "#26994B", "btn_bg": "#0A2411", "btn_fg": "#44F575", "btn_active_fg": "#020A04",
        "credit": "#165226", "credit_hover": "#55FF77", "row_tx_a": "#103D1B", "row_tx_b": "#08240F",
        "row_watch": "#0D3322", "row_muted": "#1F1410", "vu_off": "#0B2412",
        "emblem_bg": "#08210E", "emblem_fg": "#66FF88", "emblem_sub": "#24A848", "emblem_border": "#2BD954",
        "fkey_bg": "#38CC5E", "fkey_fg": "#020A04",
    },
    "amber_crt": {
        "name": {"ja": "琥珀CRT", "en": "AmberCRT", "fr": "CRT Ambre"},
        "bg": "#0B0602", "panel_bg": "#120B03", "hdr_bg": "#1A1005", "subhdr_bg": "#150D04",
        "hdr_tx_a": "#3B2204", "border_off": "#3D260C", "border_rx": "#C47D1A",
        "border_wait": "#9E6A10", "border_err": "#D94436", "border_tx_a": "#FFD04D", "border_tx_b": "#B36A00",
        "txt": "#FFB833", "muted": "#996414", "dim": "#613E0B", "led_off": "#291A06",
        "green": "#FFCC33", "yellow": "#FFE066", "cyan": "#FFA31A", "orange": "#FF8000", "red": "#FF4D36", "blue": "#FFD27D",
        "link_qrz": "#FFD580", "link_ggl": "#A86E1B", "btn_bg": "#211507", "btn_fg": "#FFB833", "btn_active_fg": "#0B0602",
        "credit": "#59390D", "credit_hover": "#FFD04D", "row_tx_a": "#3B2406", "row_tx_b": "#261603",
        "row_watch": "#332208", "row_muted": "#29100C", "vu_off": "#241706",
        "emblem_bg": "#1E1205", "emblem_fg": "#FFD266", "emblem_sub": "#B37419", "emblem_border": "#C4821B",
        "fkey_bg": "#D9921E", "fkey_fg": "#0B0602",
    },
    "nord": {
        "name": {"ja": "Nord", "en": "Nord", "fr": "Nord"},
        "bg": "#242933", "panel_bg": "#2E3440", "hdr_bg": "#3B4252", "subhdr_bg": "#343B49",
        "hdr_tx_a": "#4E3A2C", "border_off": "#4C566A", "border_rx": "#5E81AC",
        "border_wait": "#EBCB8B", "border_err": "#BF616A", "border_tx_a": "#D08770", "border_tx_b": "#BF616A",
        "txt": "#ECEFF4", "muted": "#8F9BB0", "dim": "#616E88", "led_off": "#3B4252",
        "green": "#A3BE8C", "yellow": "#EBCB8B", "cyan": "#88C0D0", "orange": "#D08770", "red": "#BF616A", "blue": "#81A1C1",
        "link_qrz": "#88C0D0", "link_ggl": "#9AA5B8", "btn_bg": "#434C5E", "btn_fg": "#ECEFF4", "btn_active_fg": "#242933",
        "credit": "#616E88", "credit_hover": "#88C0D0", "row_tx_a": "#523B32", "row_tx_b": "#42302B",
        "row_watch": "#2F4554", "row_muted": "#3F2E35", "vu_off": "#3B4252",
        "emblem_bg": "#3B4252", "emblem_fg": "#EBCB8B", "emblem_sub": "#88C0D0", "emblem_border": "#81A1C1",
        "fkey_bg": "#88C0D0", "fkey_fg": "#242933",
    },
    "navy_bridge": {
        "name": {"ja": "艦橋夜", "en": "NightOp", "fr": "NuitOps"},
        "bg": "#030508", "panel_bg": "#06090F", "hdr_bg": "#0A101A", "subhdr_bg": "#080D15",
        "hdr_tx_a": "#290A0A", "border_off": "#182233", "border_rx": "#204A70",
        "border_wait": "#6B4E14", "border_err": "#7D1E1E", "border_tx_a": "#CC3333", "border_tx_b": "#731717",
        "txt": "#A9B8CC", "muted": "#4C5E75", "dim": "#2E3B4D", "led_off": "#111824",
        "green": "#3E9E68", "yellow": "#B88E35", "cyan": "#4B9EC4", "orange": "#C95B2B", "red": "#CC3B3B", "blue": "#4D80B8",
        "link_qrz": "#5E96CC", "link_ggl": "#62738A", "btn_bg": "#0E1624", "btn_fg": "#A9B8CC", "btn_active_fg": "#030508",
        "credit": "#2F3D4F", "credit_hover": "#6A829E", "row_tx_a": "#2E1010", "row_tx_b": "#1C0A0A",
        "row_watch": "#0D2033", "row_muted": "#1A0D10", "vu_off": "#101824",
        "emblem_bg": "#0B121E", "emblem_fg": "#CC4B4B", "emblem_sub": "#5C7694", "emblem_border": "#6E2323",
        "fkey_bg": "#3A5F8A", "fkey_fg": "#030508",
    },
    "dracula": {
        "name": {"ja": "Dracula", "en": "Dracula", "fr": "Dracula"},
        "bg": "#1E1F29", "panel_bg": "#282A36", "hdr_bg": "#313442", "subhdr_bg": "#232530",
        "hdr_tx_a": "#4A2738", "border_off": "#44475A", "border_rx": "#50FA7B",
        "border_wait": "#F1FA8C", "border_err": "#FF5555", "border_tx_a": "#FF79C6", "border_tx_b": "#FFB86C",
        "txt": "#F8F8F2", "muted": "#6272A4", "dim": "#4B567A", "led_off": "#343746",
        "green": "#50FA7B", "yellow": "#F1FA8C", "cyan": "#8BE9FD", "orange": "#FFB86C", "red": "#FF5555", "blue": "#BD93F9",
        "link_qrz": "#8BE9FD", "link_ggl": "#BD93F9", "btn_bg": "#383A4A", "btn_fg": "#F8F8F2", "btn_active_fg": "#1E1F29",
        "credit": "#565B78", "credit_hover": "#FF79C6", "row_tx_a": "#4E2B42", "row_tx_b": "#361E2E",
        "row_watch": "#263B4D", "row_muted": "#3D222B", "vu_off": "#343746",
        "emblem_bg": "#313442", "emblem_fg": "#FF79C6", "emblem_sub": "#8BE9FD", "emblem_border": "#BD93F9",
        "fkey_bg": "#BD93F9", "fkey_fg": "#1E1F29",
    },
    "monokai": {
        "name": {"ja": "Monokai", "en": "Monokai", "fr": "Monokai"},
        "bg": "#1E1F1C", "panel_bg": "#272822", "hdr_bg": "#32332C", "subhdr_bg": "#22231E",
        "hdr_tx_a": "#452A12", "border_off": "#49483E", "border_rx": "#A6E22E",
        "border_wait": "#E6DB74", "border_err": "#F92672", "border_tx_a": "#FD971F", "border_tx_b": "#F92672",
        "txt": "#F8F8F2", "muted": "#75715E", "dim": "#524F42", "led_off": "#36372E",
        "green": "#A6E22E", "yellow": "#E6DB74", "cyan": "#66D9EF", "orange": "#FD971F", "red": "#F92672", "blue": "#AE81FF",
        "link_qrz": "#66D9EF", "link_ggl": "#A6E22E", "btn_bg": "#383930", "btn_fg": "#F8F8F2", "btn_active_fg": "#1E1F1C",
        "credit": "#5B584A", "credit_hover": "#E6DB74", "row_tx_a": "#4A2E14", "row_tx_b": "#33200D",
        "row_watch": "#233942", "row_muted": "#3B1826", "vu_off": "#33342C",
        "emblem_bg": "#2F3029", "emblem_fg": "#A6E22E", "emblem_sub": "#66D9EF", "emblem_border": "#FD971F",
        "fkey_bg": "#A6E22E", "fkey_fg": "#1E1F1C",
    },
    "gruvbox": {
        "name": {"ja": "Gruvbox", "en": "Gruvbox", "fr": "Gruvbox"},
        "bg": "#1D2021", "panel_bg": "#282828", "hdr_bg": "#32302F", "subhdr_bg": "#222222",
        "hdr_tx_a": "#4D2912", "border_off": "#504945", "border_rx": "#98971A",
        "border_wait": "#D79921", "border_err": "#CC241D", "border_tx_a": "#FE8019", "border_tx_b": "#FB4934",
        "txt": "#EBDBB2", "muted": "#928374", "dim": "#665C54", "led_off": "#3C3836",
        "green": "#B8BB26", "yellow": "#FABD2F", "cyan": "#8EC07C", "orange": "#FE8019", "red": "#FB4934", "blue": "#83A598",
        "link_qrz": "#83A598", "link_ggl": "#D3869B", "btn_bg": "#3C3836", "btn_fg": "#EBDBB2", "btn_active_fg": "#1D2021",
        "credit": "#665C54", "credit_hover": "#FABD2F", "row_tx_a": "#522C12", "row_tx_b": "#3B1E0C",
        "row_watch": "#2C3B34", "row_muted": "#3D1D1A", "vu_off": "#3C3836",
        "emblem_bg": "#32302F", "emblem_fg": "#FABD2F", "emblem_sub": "#8EC07C", "emblem_border": "#D79921",
        "fkey_bg": "#D79921", "fkey_fg": "#1D2021",
    },
    "tokyo_night": {
        "name": {"ja": "Tokyo夜", "en": "TokyoNgt", "fr": "TokyoNuit"},
        "bg": "#16161E", "panel_bg": "#1A1B26", "hdr_bg": "#24283B", "subhdr_bg": "#1E202E",
        "hdr_tx_a": "#3D2414", "border_off": "#3B4261", "border_rx": "#73DACA",
        "border_wait": "#E0AF68", "border_err": "#F7768E", "border_tx_a": "#FF9E64", "border_tx_b": "#F7768E",
        "txt": "#C0CAF5", "muted": "#565F89", "dim": "#3B4261", "led_off": "#292E42",
        "green": "#9ECE6A", "yellow": "#E0AF68", "cyan": "#7DCFFF", "orange": "#FF9E64", "red": "#F7768E", "blue": "#7AA2F7",
        "link_qrz": "#7DCFFF", "link_ggl": "#BB9AF7", "btn_bg": "#292E42", "btn_fg": "#C0CAF5", "btn_active_fg": "#16161E",
        "credit": "#414868", "credit_hover": "#7AA2F7", "row_tx_a": "#472B19", "row_tx_b": "#301D12",
        "row_watch": "#1F3447", "row_muted": "#361D29", "vu_off": "#292E42",
        "emblem_bg": "#24283B", "emblem_fg": "#7AA2F7", "emblem_sub": "#73DACA", "emblem_border": "#7AA2F7",
        "fkey_bg": "#7AA2F7", "fkey_fg": "#16161E",
    },
    "military_olive": {
        "name": {"ja": "戦術OD", "en": "TacOD", "fr": "TacOD"},
        "bg": "#111610", "panel_bg": "#182016", "hdr_bg": "#202A1E", "subhdr_bg": "#1B2419",
        "hdr_tx_a": "#3B2E12", "border_off": "#3A4735", "border_rx": "#6C9C4A",
        "border_wait": "#C2A338", "border_err": "#B84035", "border_tx_a": "#E0B838", "border_tx_b": "#B84035",
        "txt": "#D2DBBE", "muted": "#728067", "dim": "#475240", "led_off": "#263023",
        "green": "#8AC458", "yellow": "#E0C04A", "cyan": "#7FB59C", "orange": "#D98A36", "red": "#D95043", "blue": "#87B0A4",
        "link_qrz": "#A4C982", "link_ggl": "#919E82", "btn_bg": "#283425", "btn_fg": "#D2DBBE", "btn_active_fg": "#111610",
        "credit": "#4B5744", "credit_hover": "#D2DBBE", "row_tx_a": "#453614", "row_tx_b": "#2E240D",
        "row_watch": "#233629", "row_muted": "#331D1A", "vu_off": "#252E22",
        "emblem_bg": "#202A1E", "emblem_fg": "#E0C04A", "emblem_sub": "#8AC458", "emblem_border": "#6C9C4A",
        "fkey_bg": "#789958", "fkey_fg": "#111610",
    },
    "synthwave": {
        "name": {"ja": "80s波", "en": "Synth84", "fr": "Synth84"},
        "bg": "#170E29", "panel_bg": "#211438", "hdr_bg": "#2B1B47", "subhdr_bg": "#1C1130",
        "hdr_tx_a": "#4F193B", "border_off": "#563487", "border_rx": "#36F9F6",
        "border_wait": "#FEDE5D", "border_err": "#FE4450", "border_tx_a": "#FF7EDB", "border_tx_b": "#FE4450",
        "txt": "#FFFFFF", "muted": "#9E78C9", "dim": "#64448C", "led_off": "#321F54",
        "green": "#72F1B8", "yellow": "#FEDE5D", "cyan": "#36F9F6", "orange": "#FF8B39", "red": "#FE4450", "blue": "#FF7EDB",
        "link_qrz": "#36F9F6", "link_ggl": "#FF7EDB", "btn_bg": "#342057", "btn_fg": "#FFFFFF", "btn_active_fg": "#170E29",
        "credit": "#6A4796", "credit_hover": "#36F9F6", "row_tx_a": "#521A44", "row_tx_b": "#38112E",
        "row_watch": "#17364F", "row_muted": "#42152A", "vu_off": "#321E52",
        "emblem_bg": "#2B1B47", "emblem_fg": "#FEDE5D", "emblem_sub": "#36F9F6", "emblem_border": "#FF7EDB",
        "fkey_bg": "#FF7EDB", "fkey_fg": "#170E29",
    },
}

LANG_ORDER = ["ja", "en", "fr"]
I18N = {
    "ja": {
        "live": "運用中",
        "idle": "待機中",
        "conn_all": "一括接続",
        "disc_all": "全切断",
        "mute_all": "全消音",
        "auto_mute": "連動消音",
        "watch": "モニター局",
        "block": "ミュート局",
        "top": "最前面",
        "tray": "トレイ",
        "theme": "配色",
        "layout_6x1": "標準6枠",
        "layout_3x2": "3x2枠",
        "layout_6x2": "拡張12枠",
        "fk_1": "一括接続",
        "fk_2": "全切断",
        "fk_3": "全消音",
        "fk_4": "モニター局",
        "fk_5": "ミュート局",
        "fk_6": "枠数切替",
        "fk_7": "文字拡大",
        "fk_8": "配色変更",
        "fk_9": "最前面",
        "fk_10": "トレイ",
        "fk_11": "全画面",
        "fk_12": "設定",
        "led_rx": "音",
        "led_ws": "同",
        "led_api": "取",
        "pkt": "総受信",
        "bw": "帯域",
        "silence": "無音",
        "tx_active": "交信中!",
        "next_net": "次回ネット",
        "next_live": "ネット開催中",
        "world": "世界",
        "unit_rm": "室",
        "unit_usr": "人",
        "nodes_ok": "全鯖正常",
        "nodes_down": "障害",
        "brg": "無線接続",
        "solar": "太陽",
        "master_af": "全体AF:",
        "pane_af": "AF:",
        "pane_muted": "消音",
        "cs": "局数",
        "lis": "聴",
        "st_rx": "受信",
        "st_wait": "接続",
        "st_err": "異常",
        "st_off": "停止",
        "btn_on": "稼働",
        "btn_off": "停止",
        "btn_snd": "音声",
        "btn_mute": "消音",
        "btn_disabled": "無効",
        "tx_lbl": "送信",
        "own_lbl": "主",
        "me_lbl": "自",
        "rtt_lbl": "応",
        "jit_lbl": "揺",
        "loss_lbl": "損",
        "jb_lbl": "緩",
        "plc_lbl": "補",
        "mark_tx": "送",
        "mark_mic_open": "開",
        "mark_mic_close": "閉",
        "mark_blk": "禁",
        "tag_lis": "聴専",
        "tag_brg": "橋",
        "tag_hs": "HS",
        "tag_blk": "消",
        "unit_times": "回",
        "go_room": "この部屋へ入室",
        "last_heard": "直近の発話履歴 (送信時間)",
        "event_log": "リアルタイム通信・操作ログ",
        "alert_prefix": "モニター在籍",
        "watch_prompt": "モニターするコールサインをカンマ区切りで入力してください\n(-WEB 等が付いた局も自動で一致します / 例: JL1LBI, JA1ABC)",
        "block_prompt": "個別ミュートするコールサインをカンマ区切りで入力してください\n(リスト上で右クリックでも切り替え可能 / 例: JA1XYZ)",
        "settings_btn": "設定",
        "wizard_welcome": "ようこそ QSO One Beacon Dashboard PRO へ。言語を選択してください",
        "wizard_title": "初期設定",
        "wizard_callsign_prompt": "管制官、はじめまして。あなたのコールサインを入力ください",
        "mycall_title": "自局コールサイン設定",
        "mycall_prompt": "あなたのコールサインを入力してください\n(左上に管制局エンブレムとして誇らしく表示されます / クリックで変更可)",
        "mycall_empty": "CALLSIGN",
        "emblem_sub": "CONTROL STATION",
        "tray_show": "ウィンドウを表示",
        "tray_mute": "一括消音",
        "tray_top": "常に前面",
        "tray_quit": "終了",
        "clk_loc": "日本",
        "clk_use": "米東",
        "clk_eu": "欧州",
        "ch_fmt": "{}枠",
        "tx_now": "送信中",
        "mute_tag": "[消]",
        "ev_join": "入室",
        "ev_left": "退室",
        "ev_mic_on": "マイク準備",
        "ev_mic_off": "マイク終了",
        "ev_alert": "モニター通知",
        "ev_rx": "受信開始",
    },
    "en": {
        "live": "ONLINE",
        "idle": "IDLE",
        "conn_all": "CONN ALL",
        "disc_all": "DISC ALL",
        "mute_all": "MUTE ALL",
        "auto_mute": "QSO MUTE",
        "watch": "MONITOR",
        "block": "BLOCK",
        "top": "TOP",
        "tray": "TRAY",
        "theme": "THEME",
        "layout_6x1": "6-PANE",
        "layout_3x2": "3x2",
        "layout_6x2": "12-PANE",
        "fk_1": "CONN ALL",
        "fk_2": "DISC ALL",
        "fk_3": "MUTE ALL",
        "fk_4": "MONITOR",
        "fk_5": "BLOCK",
        "fk_6": "LAYOUT",
        "fk_7": "SIZE+",
        "fk_8": "THEME",
        "fk_9": "ON TOP",
        "fk_10": "TRAY",
        "fk_11": "FULLSCRN",
        "fk_12": "SETUP",
        "led_rx": "RX",
        "led_ws": "WS",
        "led_api": "API",
        "pkt": "PKT",
        "bw": "BW",
        "silence": "SILENCE",
        "tx_active": "TX ACTIVE!",
        "next_net": "NEXT",
        "next_live": "NEXT:LIVE",
        "world": "WORLD",
        "unit_rm": "RM",
        "unit_usr": "USR",
        "nodes_ok": "NODES:OK",
        "nodes_down": "DOWN",
        "brg": "BRG",
        "solar": "SFI",
        "master_af": "AF:",
        "pane_af": "AF:",
        "pane_muted": "MUTE",
        "cs": "CS",
        "lis": "L",
        "st_rx": "RX",
        "st_wait": "..",
        "st_err": "ERR",
        "st_off": "--",
        "btn_on": "ON ",
        "btn_off": "OFF",
        "btn_snd": "SND ",
        "btn_mute": "MUTE",
        "btn_disabled": "N/A",
        "tx_lbl": "TX",
        "own_lbl": "OWN",
        "me_lbl": "ID",
        "rtt_lbl": "RTT",
        "jit_lbl": "J",
        "loss_lbl": "L",
        "jb_lbl": "JB",
        "plc_lbl": "PLC",
        "mark_tx": "TX",
        "mark_mic_open": "M+",
        "mark_mic_close": "M.",
        "mark_blk": "XX",
        "tag_lis": "LIS",
        "tag_brg": "BRG",
        "tag_hs": "HS",
        "tag_blk": "MUT",
        "unit_times": "#",
        "go_room": "Go This Room",
        "last_heard": "LAST HEARD TIMELINE (DURATION)",
        "event_log": "LIVE TELEMETRY & EVENT LOG",
        "alert_prefix": "MONITOR",
        "watch_prompt": "Callsigns to monitor (comma-separated, auto-matches -WEB)",
        "block_prompt": "Callsigns to mute individually (or right-click a callsign in list)",
        "settings_btn": "Settings",
        "wizard_welcome": "Welcome to QSO One Beacon Dashboard PRO. Please select your language.",
        "wizard_title": "Initial Setup",
        "wizard_callsign_prompt": "Hello, controller. Please enter your callsign.",
        "mycall_title": "Station Callsign",
        "mycall_prompt": "Enter your callsign\n(Displayed at top-left / clickable to edit anytime)",
        "mycall_empty": "CALLSIGN",
        "emblem_sub": "CONTROL STATION",
        "tray_show": "Show Window",
        "tray_mute": "Mute All",
        "tray_top": "Always on Top",
        "tray_quit": "Quit",
        "clk_loc": "LOC",
        "clk_use": "US-E",
        "clk_eu": "EU",
        "ch_fmt": "CH{}",
        "tx_now": "TX...",
        "mute_tag": "[M]",
        "ev_join": "JOIN",
        "ev_left": "LEFT",
        "ev_mic_on": "MIC READY",
        "ev_mic_off": "MIC CLOSED",
        "ev_alert": "MONITOR",
        "ev_rx": "RX",
    },
    "fr": {
        "live": "EN LIGNE",
        "idle": "VEILLE",
        "conn_all": "CONN TOUT",
        "disc_all": "DÉCONN",
        "mute_all": "MUET TOUT",
        "auto_mute": "MUET QSO",
        "watch": "MONITEUR",
        "block": "BLOQUER",
        "top": "DESSUS",
        "tray": "BARRE",
        "theme": "THÈME",
        "layout_6x1": "6-PAN",
        "layout_3x2": "3x2",
        "layout_6x2": "12-PAN",
        "fk_1": "CONN",
        "fk_2": "DÉCONN",
        "fk_3": "MUET",
        "fk_4": "MONITEUR",
        "fk_5": "BLOQUER",
        "fk_6": "GRILLE",
        "fk_7": "TAILLE+",
        "fk_8": "THÈME",
        "fk_9": "DESSUS",
        "fk_10": "BARRE",
        "fk_11": "PLEIN ÉCR",
        "fk_12": "SETUP",
        "led_rx": "RX",
        "led_ws": "WS",
        "led_api": "API",
        "pkt": "PAQ",
        "bw": "DÉB",
        "silence": "SILENCE",
        "tx_active": "TX ACTIF!",
        "next_net": "PROCH",
        "next_live": "EN DIRECT",
        "world": "MONDE",
        "unit_rm": "S",
        "unit_usr": "U",
        "nodes_ok": "NŒUDS:OK",
        "nodes_down": "PANNE",
        "brg": "PONT",
        "solar": "SFI",
        "master_af": "AF:",
        "pane_af": "AF:",
        "pane_muted": "MUET",
        "cs": "IND",
        "lis": "É",
        "st_rx": "RX",
        "st_wait": "..",
        "st_err": "ERR",
        "st_off": "--",
        "btn_on": "ON ",
        "btn_off": "OFF",
        "btn_snd": "SON ",
        "btn_mute": "MUET",
        "btn_disabled": "INACT",
        "tx_lbl": "TX",
        "own_lbl": "HÔTE",
        "me_lbl": "MOI",
        "rtt_lbl": "RTT",
        "jit_lbl": "J",
        "loss_lbl": "P",
        "jb_lbl": "TP",
        "plc_lbl": "PLC",
        "mark_tx": "TX",
        "mark_mic_open": "M+",
        "mark_mic_close": "M.",
        "mark_blk": "XX",
        "tag_lis": "ÉCO",
        "tag_brg": "PONT",
        "tag_hs": "HS",
        "tag_blk": "MUET",
        "unit_times": "x",
        "go_room": "Rejoindre",
        "last_heard": "DERNIERS ENTENDUS (DURÉE)",
        "event_log": "TÉLÉMÉTRIE & JOURNAL",
        "alert_prefix": "MONITEUR",
        "watch_prompt": "Indicatifs à surveiller (séparés par virgule)",
        "block_prompt": "Indicatifs à couper individuellement (ou clic droit dans la liste)",
        "settings_btn": "Paramètres",
        "wizard_welcome": "Bienvenue dans QSO One Beacon Dashboard PRO. Veuillez choisir votre langue.",
        "wizard_title": "Configuration initiale",
        "wizard_callsign_prompt": "Bonjour, contrôleur. Veuillez saisir votre indicatif.",
        "mycall_title": "Indicatif de la station",
        "mycall_prompt": "Entrez votre indicatif\n(Affiché en haut à gauche / modifiable)",
        "mycall_empty": "INDICATIF",
        "emblem_sub": "STATION CONTRÔLE",
        "tray_show": "Afficher",
        "tray_mute": "Tout couper",
        "tray_top": "Toujours au premier plan",
        "tray_quit": "Quitter",
        "clk_loc": "LOC",
        "clk_use": "US-E",
        "clk_eu": "EU",
        "ch_fmt": "C{}",
        "tx_now": "TX...",
        "mute_tag": "[M]",
        "ev_join": "ENTRÉE",
        "ev_left": "SORTIE",
        "ev_mic_on": "MICRO PRÊT",
        "ev_mic_off": "MICRO COUPÉ",
        "ev_alert": "MONITEUR",
        "ev_rx": "RX",
    },
}

COUNTRY_TZ_MAP = {
    "JP": ("Asia/Tokyo", 9),
    "KR": ("Asia/Seoul", 9),
    "TH": ("Asia/Bangkok", 7),
    "PH": ("Asia/Manila", 8),
    "TW": ("Asia/Taipei", 8),
    "ID": ("Asia/Jakarta", 7),
    "MY": ("Asia/Kuala_Lumpur", 8),
    "AU": ("Australia/Sydney", 10),
    "NZ": ("Pacific/Auckland", 12),
    "GB": ("Europe/London", 0),
    "IE": ("Europe/Dublin", 0),
    "PT": ("Europe/Lisbon", 0),
    "IT": ("Europe/Rome", 1),
    "DE": ("Europe/Berlin", 1),
    "FR": ("Europe/Paris", 1),
    "DK": ("Europe/Copenhagen", 1),
    "SE": ("Europe/Stockholm", 1),
    "NO": ("Europe/Oslo", 1),
    "NL": ("Europe/Amsterdam", 1),
    "ES": ("Europe/Madrid", 1),
    "CH": ("Europe/Zurich", 1),
    "PL": ("Europe/Warsaw", 1),
    "CA": ("America/Toronto", -5),
    "US": ("America/New_York", -5),
    "BR": ("America/Sao_Paulo", -3),
    "MX": ("America/Mexico_City", -6),
    "ZA": ("Africa/Johannesburg", 2),
}

US_STATE_TZ_OVERRIDES = {
    "s-us-wi": ("America/Chicago", -6),
    "s-us-tx": ("America/Chicago", -6),
    "s-us-mn": ("America/Chicago", -6),
    "s-us-il": ("America/Chicago", -6),
    "s-us-co": ("America/Denver", -7),
    "s-us-az": ("America/Phoenix", -7),
    "s-us-ca": ("America/Los_Angeles", -8),
    "s-us-wa": ("America/Los_Angeles", -8),
    "s-us-or": ("America/Los_Angeles", -8),
    "s-us-ak": ("America/Anchorage", -9),
    "s-us-hi": ("Pacific/Honolulu", -10),
}


def get_local_hhmm(country_code: str, place_slug: str = "") -> str:
    now_utc = datetime.now(timezone.utc)
    cc = (country_code or "").upper()
    if place_slug in US_STATE_TZ_OVERRIDES:
        tz_name, offset_h = US_STATE_TZ_OVERRIDES[place_slug]
    elif cc in COUNTRY_TZ_MAP:
        tz_name, offset_h = COUNTRY_TZ_MAP[cc]
    else:
        return now_utc.strftime("%H:%M")

    if ZoneInfo is not None:
        try:
            return now_utc.astimezone(ZoneInfo(tz_name)).strftime("%H:%M")
        except Exception:
            pass
    return (now_utc + timedelta(hours=offset_h)).strftime("%H:%M")


def sanitize_tui_text(text: str) -> str:
    cleaned = re.sub(r"[\U00010000-\U0010ffff]", "", text)
    return " ".join(cleaned.split()) or text


def base_callsign(call: str) -> str:
    return re.split(r"[-/]", call.strip().upper(), maxsplit=1)[0]


def detect_node_kind(p: rtc.Participant) -> str:
    ident_u = (p.identity or "").upper()
    if ident_u.startswith("LISTENER-"):
        return "listener"

    meta_raw = getattr(p, "metadata", "") or ""
    attrs_raw = getattr(p, "attributes", {}) or {}
    meta_str = f"{meta_raw} {dict(attrs_raw)}".lower()

    if any(k in meta_str for k in ("hotspot", "mmdvm", "pi-star", "wpsd", "ホットスポット")):
        return "hotspot"
    if any(k in meta_str for k in ("bridge", "allstar", "echolink", "dmr", "ysf", "dstar", "ブリッジ")):
        return "bridge"

    if any(k in ident_u for k in ("HOTSPOT", "MMDVM", "PISTAR", "WPSD")) or ident_u.startswith("HS-"):
        return "hotspot"
    if ident_u.startswith(("ASL-", "DMR-", "YSF-", "DSTAR-", "P25-", "NXDN-", "M17-", "ECHO", "BRIDGE")):
        return "bridge"
    return "normal"


def lookup_callsign_query(identity: str, node_kind: str = "normal") -> str:
    if node_kind in ("bridge", "hotspot"):
        return identity.strip().upper()
    return base_callsign(identity)


def is_call_matched(identity: str, target_calls: Set[str]) -> bool:
    ident_u = identity.strip().upper()
    if not ident_u or not target_calls:
        return False
    if ident_u in target_calls:
        return True
    ident_base = base_callsign(ident_u)
    return any(ident_base == base_callsign(w) for w in target_calls)


def get_room_web_url(slug: str) -> str:
    if slug and slug.startswith("xlx:"):
        return slug[4:]
    if not slug or slug == OFF_SLUG:
        return "https://qso1.net/beacon"
    if slug.startswith("r-"):
        return f"https://qso1.net/beacon/r/{slug}"
    return f"https://qso1.net/beacon?room={slug}"


def open_qrz(identity: str, node_kind: str = "normal") -> None:
    q = urllib.parse.quote(lookup_callsign_query(identity, node_kind))
    webbrowser.open(f"https://www.qrz.com/db/{q}")


def open_google_search(identity: str, node_kind: str = "normal") -> None:
    q = urllib.parse.quote(lookup_callsign_query(identity, node_kind))
    webbrowser.open(f"https://www.google.com/search?q={q}")


def _find_qso_window():
    root = auto.GetRootControl()
    for child in root.GetChildren():
        try:
            if child.ClassName == "FLUTTER_RUNNER_WIN32_WINDOW":
                return child
        except Exception:
            continue
    return None


def join_room_via_uia(
    room_name: str,
    slug: str,
    log_cb,
    on_entered_cb,
    stop_watch_ev: threading.Event,
    on_left_cb,
) -> None:
    if auto is None:
        log_cb("UIA: uiautomation未導入 -> Webで開きます")
        webbrowser.open(get_room_web_url(slug))
        return

    try:
        with auto.UIAutomationInitializerInThread():
            qso_win = _find_qso_window()

            if qso_win is None:
                log_cb("UIA: QSO One未起動 -> 起動中...")
                try:
                    os.startfile("qsoone://beacon")
                except Exception:
                    webbrowser.open("qsoone://beacon")

                for _ in range(36):
                    if stop_watch_ev.is_set():
                        return
                    time.sleep(0.5)
                    qso_win = _find_qso_window()
                    if qso_win is not None:
                        time.sleep(2.0)
                        break

            if qso_win is None:
                log_cb(f"UIA: 起動タイムアウト -> Web ({room_name})")
                webbrowser.open(get_room_web_url(slug))
                return

            pid = qso_win.ProcessId
            log_cb(f"UIA: 対象 '{room_name}' (pid={pid})")

            try:
                wp = qso_win.GetWindowPattern()
                if wp and wp.WindowVisualState == auto.WindowVisualState.Minimized:
                    wp.SetWindowVisualState(auto.WindowVisualState.Normal)
            except Exception:
                pass
            try:
                qso_win.SetActive()
            except Exception:
                pass
            time.sleep(0.15)

            def scan_controls():
                buttons = []
                edits = []
                for ctrl, _depth in auto.WalkControl(
                    qso_win, includeTop=False, maxDepth=16
                ):
                    try:
                        ct = ctrl.ControlType
                        if ct == auto.ControlType.ButtonControl:
                            buttons.append(ctrl)
                        elif ct == auto.ControlType.EditControl:
                            edits.append(ctrl)
                    except Exception:
                        continue
                return buttons, edits

            def find_search_edit(edits):
                for ed in edits:
                    try:
                        nm = ed.Name or ""
                        if "検索" in nm or "Search" in nm or "ルーム" in nm:
                            return ed
                    except Exception:
                        continue
                for ed in edits:
                    try:
                        rect = ed.BoundingRectangle
                        if rect and rect.left < 500:
                            return ed
                    except Exception:
                        continue
                return None

            def find_room_button(buttons, target_name: str, prefer_left: bool = False):
                target_clean = sanitize_tui_text(target_name).lower()
                candidates = []
                for btn in buttons:
                    try:
                        raw_nm = btn.Name or ""
                        clean_nm = sanitize_tui_text(raw_nm).lower()
                        if clean_nm.startswith(f"{target_clean},") or clean_nm == target_clean:
                            rect = btn.BoundingRectangle
                            if rect and rect.right > 0 and rect.bottom > 0:
                                candidates.append((btn, rect, raw_nm))
                    except Exception:
                        continue
                if not candidates:
                    return None, None
                if prefer_left:
                    candidates.sort(key=lambda x: (x[1].left, x[1].top))
                else:
                    candidates.sort(key=lambda x: x[1].top)
                return candidates[0][0], candidates[0][2]

            def invoke_or_click(ctrl) -> bool:
                try:
                    inv = ctrl.GetInvokePattern()
                    if inv:
                        inv.Invoke()
                        return True
                except Exception:
                    pass
                try:
                    ctrl.Click(simulateMove=False)
                    return True
                except Exception:
                    return False

            buttons, edits = scan_controls()
            search_edit = find_search_edit(edits)

            if search_edit is None:
                for btn in buttons:
                    try:
                        nm = btn.Name or ""
                        if "Beacon" in nm:
                            log_cb("UIA: Beaconタブへ切替")
                            invoke_or_click(btn)
                            time.sleep(0.45)
                            break
                    except Exception:
                        continue
                buttons, edits = scan_controls()
                search_edit = find_search_edit(edits)

            entered = False
            room_btn, matched_label = find_room_button(buttons, room_name)
            if room_btn is not None:
                log_cb(f"UIA: 直接入室 -> {matched_label.splitlines()[0][:22]}")
                entered = invoke_or_click(room_btn)

            if not entered and search_edit is not None:
                log_cb(f"UIA: 検索入室 '{room_name}'")
                try:
                    search_edit.Click(simulateMove=False)
                except Exception:
                    search_edit.SetFocus()
                time.sleep(0.08)
                search_edit.SendKeys("{Ctrl}a{Back}", waitTime=0.05)
                auto.SetClipboardText(room_name)
                search_edit.SendKeys("{Ctrl}v", waitTime=0.08)

                for _ in range(12):
                    time.sleep(0.2)
                    buttons2, _ = scan_controls()
                    room_btn2, matched_label2 = find_room_button(
                        buttons2, room_name, prefer_left=True
                    )
                    if room_btn2 is not None:
                        log_cb(f"UIA: 検索入室 -> {matched_label2.splitlines()[0][:22]}")
                        entered = invoke_or_click(room_btn2)
                        break

            if not entered:
                log_cb(f"UIA: '{room_name}' 見つからず -> Webへ")
                webbrowser.open(get_room_web_url(slug))
                return

            on_entered_cb()

            def has_disconnect_button(win_ctrl) -> bool:
                for b_name in ("切断", "Disconnect"):
                    try:
                        btn = win_ctrl.ButtonControl(searchDepth=14, Name=b_name)
                        if btn.Exists(0.05, 0):
                            return True
                    except Exception:
                        pass
                return False

            saw_connected = False
            for _ in range(12):
                if stop_watch_ev.is_set():
                    return
                if not qso_win.Exists(0.1, 0):
                    on_left_cb()
                    return
                if has_disconnect_button(qso_win):
                    saw_connected = True
                    break
                time.sleep(0.5)

            if not saw_connected:
                on_left_cb()
                return

            while not stop_watch_ev.is_set():
                time.sleep(1.5)
                if stop_watch_ev.is_set():
                    return
                if not qso_win.Exists(0.1, 0) or not has_disconnect_button(qso_win):
                    on_left_cb()
                    return

    except Exception as ex:
        log_cb(f"UIA エラー: {str(ex)[:28]}")
        webbrowser.open(get_room_web_url(slug))


def format_duration_short(sec: float, lang: str = "ja") -> str:
    s = max(0, int(sec))
    if lang == "ja":
        if s < 60:
            return f"{s}秒"
        if s < 3600:
            return f"{s // 60}分"
        return f"{s // 3600}時"
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    return f"{s // 3600}h"


def format_hms(sec: float) -> str:
    s = max(0, int(sec))
    h, rem = divmod(s, 3600)
    m, s2 = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s2:02d}"


CONFIG_DIR_NAME = "qso-one-beacon-dashboard-pro"
LEGACY_PRO_CONFIG_DIR_NAME = "qso1-beacon-pro-poc"
PREV_DASHBOARD_CONFIG_DIR_NAME = "qso1-beacon-dashboard"


def _config_base_dir() -> str:
    return os.getenv("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")


def get_config_path() -> str:
    cfg_dir = os.path.join(_config_base_dir(), CONFIG_DIR_NAME)
    os.makedirs(cfg_dir, exist_ok=True)
    return os.path.join(cfg_dir, "config.json")


def _get_legacy_pro_config_path() -> str:
    return os.path.join(
        _config_base_dir(), LEGACY_PRO_CONFIG_DIR_NAME, "config.json"
    )


def _get_prev_config_path() -> str:
    return os.path.join(
        _config_base_dir(), PREV_DASHBOARD_CONFIG_DIR_NAME, "config.json"
    )


def _resolve_config_load_path() -> Optional[str]:
    """設定の読み込み元を決める。優先順位: 新PRO > 旧PRO(poc) > 無印。

    新フォルダに設定が無く旧PROフォルダにあれば、新フォルダへ
    コピーして引き継ぐ（旧フォルダは削除しない）。
    """
    path = get_config_path()
    if os.path.exists(path):
        return path
    legacy_path = _get_legacy_pro_config_path()
    if os.path.exists(legacy_path):
        try:
            shutil.copyfile(legacy_path, path)
            return path
        except Exception:
            return legacy_path
    prev_path = _get_prev_config_path()
    if os.path.exists(prev_path):
        return prev_path
    return None


def pick_default_font_px(screen_w: int) -> int:
    if screen_w >= 3200:
        return 22
    if screen_w >= 2300:
        return 16
    if screen_w >= 1700:
        return 14
    return 12


def load_config(screen_w: int) -> dict:
    cfg = {
        "my_callsign": "",
        "callsign_prompted": False,
        "theme": "default",
        "lang": "ja",
        "font_px": pick_default_font_px(screen_w),
        "layout_mode": "6x1",
        "topmost": False,
        "global_muted": False,
        "notify_qso": False,
        "watch_calls": [],
        "muted_calls": [],
        "slots": [
            {"slug": s, "enabled": (s != OFF_SLUG), "muted": False}
            for s in DEFAULT_SLOTS
        ],
    }
    target = _resolve_config_load_path()
    if target:
        try:
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                if isinstance(data.get("my_callsign"), str):
                    cfg["my_callsign"] = data["my_callsign"].strip().upper()
                if isinstance(data.get("callsign_prompted"), bool):
                    cfg["callsign_prompted"] = data["callsign_prompted"]
                if data.get("theme") in THEMES:
                    cfg["theme"] = data["theme"]
                if data.get("lang") in I18N:
                    cfg["lang"] = data["lang"]
                if data.get("font_px") in FONT_SIZE_OPTIONS:
                    cfg["font_px"] = data["font_px"]
                if data.get("layout_mode") in ("6x1", "3x2", "6x2"):
                    cfg["layout_mode"] = data["layout_mode"]
                if isinstance(data.get("topmost"), bool):
                    cfg["topmost"] = data["topmost"]
                if isinstance(data.get("notify_qso"), bool):
                    cfg["notify_qso"] = data["notify_qso"]
                if isinstance(data.get("global_muted"), bool):
                    cfg["global_muted"] = data["global_muted"]
                if isinstance(data.get("watch_calls"), list):
                    cfg["watch_calls"] = [
                        str(c).strip().upper()
                        for c in data["watch_calls"]
                        if str(c).strip()
                    ]
                if isinstance(data.get("muted_calls"), list):
                    cfg["muted_calls"] = [
                        str(c).strip().upper()
                        for c in data["muted_calls"]
                        if str(c).strip()
                    ]
                if isinstance(data.get("slots"), list) and len(data["slots"]) >= 6:
                    loaded_slots = list(data["slots"][:MAX_PANES])
                    while len(loaded_slots) < MAX_PANES:
                        loaded_slots.append({"slug": OFF_SLUG, "enabled": False, "muted": False})
                    cfg["slots"] = loaded_slots
        except Exception:
            pass
    return cfg


def save_config(cfg: dict) -> None:
    try:
        with open(get_config_path(), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def create_tray_image() -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle(
        (2, 2, 61, 61), fill=(6, 9, 12, 255), outline=(57, 197, 207, 255), width=4
    )
    d.arc((14, 12, 50, 48), start=215, end=325, fill=(255, 140, 0, 255), width=4)
    d.ellipse((28, 28, 36, 36), fill=(57, 211, 83, 255))
    d.line((32, 34, 32, 50), fill=(208, 220, 229, 255), width=4)
    return img


@dataclass
class ParticipantInfo:
    identity: str
    node_kind: str = "normal"
    has_mic: bool = False
    mic_unmuted: bool = False
    is_speaking: bool = False
    quality_level: int = -1
    joined_ts: float = field(default_factory=time.time)
    tx_count: int = 0
    last_tx_ts: float = 0.0
    tag: str = ""  # XLXのモジュール表示


@dataclass
class RtcTelemetry:
    rtt_ms: Optional[float] = None
    kbps: float = 0.0
    loss_pct: Optional[float] = None
    jitter_ms: Optional[float] = None
    jb_delay_ms: Optional[float] = None
    plc_pct: Optional[float] = None
    ice_proto: str = "--"
    ice_type: str = "--"
    remote_ip: str = ""
    srtp_cipher: str = ""
    codec_name: str = ""
    pkts_rx: int = 0
    pkts_lost: int = 0


@dataclass
class PaneState:
    index: int
    slug: str = OFF_SLUG
    room_name: str = "-- OFF --"
    enabled: bool = False
    muted: bool = False
    status: str = "OFF"
    node_num: Optional[int] = None
    kind: str = ""
    owner: str = ""
    country: str = ""
    place_slug: str = ""
    schedule_next: str = ""
    my_identity: str = ""
    connected_ts: float = 0.0
    callsigns: Dict[str, ParticipantInfo] = field(default_factory=dict)
    listener_count: int = 0
    active_speakers: List[str] = field(default_factory=list)
    telemetry: RtcTelemetry = field(default_factory=RtcTelemetry)
    scroll_offset: int = 0
    turns: List[tuple] = field(default_factory=list)
    turn_sig: tuple = (None, None, None)


TURN_MIN_SEC = 2.0
TURN_RESET_SEC = 180.0


def add_turn(turns: list, call: str, start: float, end: float) -> None:
    if end - start < TURN_MIN_SEC:
        return
    if turns and start - turns[-1][1] > TURN_RESET_SEC:
        turns.clear()
    if turns and turns[-1][0] == call:
        turns[-1] = (call, end)
    else:
        turns.append((call, end))
        del turns[:-4]


def turn_view(turns: list, speaking: dict, now: float) -> tuple:
    hist = list(turns)
    if not speaking and hist and now - hist[-1][1] > TURN_RESET_SEC:
        hist = []
    if speaking and hist and min(speaking.values()) - hist[-1][1] > TURN_RESET_SEC:
        hist = []
    prev = next(((c, t) for c, t in reversed(hist) if c not in speaking), None)

    seq = [c for c, _ in hist]
    for call, start in sorted(speaking.items(), key=lambda kv: kv[1]):
        if now - start >= TURN_MIN_SEC and (not seq or seq[-1] != call):
            seq.append(call)
    pair = None
    if len(seq) >= 3 and seq[-1] == seq[-3] != seq[-2]:
        pair = tuple(sorted(seq[-2:]))

    if prev is None:
        return None, None, pair
    return prev[0], max(0, int(now - prev[1])), pair


def quality_to_level(q) -> int:
    try:
        if q == rtc.ConnectionQuality.QUALITY_EXCELLENT:
            return 3
        if q == rtc.ConnectionQuality.QUALITY_GOOD:
            return 2
        if q == rtc.ConnectionQuality.QUALITY_POOR:
            return 1
        if q == rtc.ConnectionQuality.QUALITY_LOST:
            return 0
    except Exception:
        pass
    val = int(q) if isinstance(q, int) else -1
    if val >= 2:
        return 3
    if val == 1:
        return 2
    if val == 0:
        return 1
    return -1


def _fmt_cand_type(val) -> str:
    s = str(val or "--").upper()
    if s in ("0", "HOST", "ICE_CANDIDATE_TYPE_HOST"):
        return "HOST"
    if s in ("1", "SRFLX", "ICE_CANDIDATE_TYPE_SRFLX"):
        return "SRFLX"
    if s in ("2", "PRFLX", "ICE_CANDIDATE_TYPE_PRFLX"):
        return "PRFLX"
    if s in ("3", "RELAY", "ICE_CANDIDATE_TYPE_RELAY"):
        return "RELAY"
    return s.replace("ICE_CANDIDATE_TYPE_", "")[:6]


def _fmt_proto(val) -> str:
    s = str(val or "--").upper()
    if s in ("0", "UDP", "ICE_SERVER_TRANSPORT_PROTOCOL_UDP"):
        return "UDP"
    if s in ("1", "TCP", "ICE_SERVER_TRANSPORT_PROTOCOL_TCP"):
        return "TCP"
    if s in ("2", "TLS", "ICE_SERVER_TRANSPORT_PROTOCOL_TLS"):
        return "TLS"
    return s[:4]


def parse_rtc_stats_proto(stat_items: list, prev_state: dict) -> tuple[RtcTelemetry, dict, int]:
    tel = RtcTelemetry()
    now = time.time()
    new_state = dict(prev_state)
    inbound_count = 0

    local_cands: Dict[str, object] = {}
    remote_cands: Dict[str, object] = {}
    pairs: List[tuple[str, object]] = []
    inbounds: List[object] = []
    transports: List[object] = []
    codecs: List[object] = []

    for item in stat_items:
        try:
            kind_oneof = item.WhichOneof("stats")
        except Exception:
            continue

        if kind_oneof == "inbound_rtp":
            inbounds.append(item.inbound_rtp)
        elif kind_oneof == "candidate_pair":
            cp_wrap = item.candidate_pair
            cid = str(getattr(getattr(cp_wrap, "rtc", None), "id", "") or "")
            cp = getattr(cp_wrap, "candidate_pair", cp_wrap)
            pairs.append((cid, cp))
        elif kind_oneof == "local_candidate":
            wrap = item.local_candidate
            cid = str(getattr(getattr(wrap, "rtc", None), "id", "") or "")
            cand = getattr(wrap, "candidate", wrap)
            if cid:
                local_cands[cid] = cand
        elif kind_oneof == "remote_candidate":
            wrap = item.remote_candidate
            cid = str(getattr(getattr(wrap, "rtc", None), "id", "") or "")
            cand = getattr(wrap, "candidate", wrap)
            if cid:
                remote_cands[cid] = cand
        elif kind_oneof == "transport":
            wrap = item.transport
            tr = getattr(wrap, "transport", wrap)
            transports.append(tr)
        elif kind_oneof == "codec":
            wrap = item.codec
            cd = getattr(wrap, "codec", wrap)
            codecs.append(cd)

    selected_pair_id = ""
    for tr in transports:
        sc = str(getattr(tr, "srtp_cipher", "") or "")
        if sc:
            tel.srtp_cipher = sc.replace("AEAD_", "")
        spid = str(getattr(tr, "selected_candidate_pair_id", "") or "")
        if spid:
            selected_pair_id = spid

    for cd in codecs:
        mime = str(getattr(cd, "mime_type", "") or "")
        if mime.startswith("audio/"):
            tel.codec_name = mime.split("/", 1)[1].upper()
            break

    chosen_pair = None
    if selected_pair_id:
        for cid, cp in pairs:
            if cid == selected_pair_id:
                chosen_pair = cp
                break
    if chosen_pair is None:
        for _, cp in pairs:
            st_val = str(getattr(cp, "state", "")).upper()
            if getattr(cp, "nominated", False) or st_val in (
                "4",
                "SUCCEEDED",
                "ICE_CANDIDATE_PAIR_STATE_SUCCEEDED",
            ):
                chosen_pair = cp
                break
    if chosen_pair is None and pairs:
        chosen_pair = pairs[0][1]

    if chosen_pair is not None:
        rtt_sec = getattr(chosen_pair, "current_round_trip_time", 0.0)
        if rtt_sec and rtt_sec > 0:
            tel.rtt_ms = float(rtt_sec) * 1000.0
        lcid = str(getattr(chosen_pair, "local_candidate_id", "") or "")
        rcid = str(getattr(chosen_pair, "remote_candidate_id", "") or "")
        lc = local_cands.get(lcid)
        rc = remote_cands.get(rcid)
        if lc is not None:
            tel.ice_proto = _fmt_proto(getattr(lc, "protocol", "--"))
            tel.ice_type = _fmt_cand_type(getattr(lc, "candidate_type", "--"))
        if rc is not None:
            addr = str(getattr(rc, "address", "") or "")
            port = getattr(rc, "port", 0)
            if addr:
                tel.remote_ip = f"{addr}:{port}"

    total_bytes = 0
    total_pkts = 0
    total_lost = 0
    total_concealed = 0
    total_samples = 0
    total_jb_delay = 0.0
    total_jb_emitted = 0
    jitters: List[float] = []

    for sub in inbounds:
        stm = getattr(sub, "stream", sub)
        rec = getattr(sub, "received", sub)
        ib = getattr(sub, "inbound", sub)

        kind = str(getattr(stm, "kind", "") or "audio")
        if kind and kind != "audio":
            continue

        inbound_count += 1
        pkts_r = int(getattr(rec, "packets_received", 0) or 0)
        pkts_l = int(getattr(rec, "packets_lost", 0) or 0)
        bytes_r = int(getattr(ib, "bytes_received", 0) or 0)
        conc_s = int(getattr(ib, "concealed_samples", 0) or 0)
        tot_s = int(getattr(ib, "total_samples_received", 0) or 0)
        jb_d = float(getattr(ib, "jitter_buffer_delay", 0.0) or 0.0)
        jb_c = int(getattr(ib, "jitter_buffer_emitted_count", 0) or 0)
        jit_v = float(getattr(rec, "jitter", 0.0) or 0.0)

        total_pkts += pkts_r
        total_lost += pkts_l
        total_bytes += bytes_r
        total_concealed += conc_s
        total_samples += tot_s
        total_jb_delay += jb_d
        total_jb_emitted += jb_c
        if pkts_r > 0 and jit_v >= 0.0:
            jitters.append(jit_v * 1000.0)

    tel.pkts_rx = total_pkts
    tel.pkts_lost = total_lost
    if total_pkts + total_lost > 0:
        tel.loss_pct = (total_lost / (total_pkts + total_lost)) * 100.0
    if jitters:
        tel.jitter_ms = sum(jitters) / len(jitters)
    if total_samples > 0:
        tel.plc_pct = (total_concealed / total_samples) * 100.0

    prev_jb_d = float(prev_state.get("jb_d", 0.0))
    prev_jb_c = int(prev_state.get("jb_c", 0))
    if total_jb_emitted > prev_jb_c and total_jb_delay >= prev_jb_d:
        tel.jb_delay_ms = ((total_jb_delay - prev_jb_d) / (total_jb_emitted - prev_jb_c)) * 1000.0
    elif total_jb_emitted > 0:
        tel.jb_delay_ms = (total_jb_delay / total_jb_emitted) * 1000.0

    prev_bytes = int(prev_state.get("bytes", 0))
    prev_ts = float(prev_state.get("ts", 0.0))
    if prev_ts > 0 and now > prev_ts and total_bytes >= prev_bytes:
        dt = now - prev_ts
        tel.kbps = ((total_bytes - prev_bytes) * 8.0) / (dt * 1000.0)

    new_state["bytes"] = total_bytes
    new_state["ts"] = now
    new_state["jb_d"] = total_jb_delay
    new_state["jb_c"] = total_jb_emitted
    return tel, new_state, inbound_count


class TrackRingBuffer:
    def __init__(self, pane_idx: int, max_chunks: int = 15):
        self.pane_idx = pane_idx
        self.chunks: deque[np.ndarray] = deque(maxlen=max_chunks)
        self.primed: bool = False


class DirectAudioMixer:
    def __init__(self):
        self._lock = threading.Lock()
        self._buffers: Dict[str, TrackRingBuffer] = {}
        self._stream: Optional[sd.OutputStream] = None
        self.global_muted: bool = False
        self.current_db: float = -60.0
        self.peak_db: float = -60.0
        self._peak_hold_ts: float = 0.0
        self.slot_db: List[float] = [-60.0] * MAX_PANES
        self.slot_peak_db: List[float] = [-60.0] * MAX_PANES
        self._slot_peak_ts: List[float] = [0.0] * MAX_PANES
        self.last_rx_ts: float = 0.0

    def start(self) -> None:
        if self._stream is not None:
            return
        zero_out = np.zeros((BLOCKSIZE, 1), dtype=np.int16)
        acc = np.zeros(BLOCKSIZE, dtype=np.int32)
        slot_acc = np.zeros(BLOCKSIZE, dtype=np.int32)

        def calc_db(pcm: np.ndarray) -> float:
            norm = pcm.astype(np.float32) * (1.0 / 32768.0)
            rms = float(np.sqrt(np.mean(norm * norm)))
            return max(-60.0, min(0.0, 20.0 * math.log10(max(rms, 1e-4))))

        def sd_callback(outdata, frames, time_info, status):
            if self.global_muted:
                with self._lock:
                    for rb in self._buffers.values():
                        if rb.chunks:
                            rb.chunks.popleft()
                outdata[:] = zero_out
                self.current_db = -60.0
                for i in range(MAX_PANES):
                    self.slot_db[i] = -60.0
                return

            active_items: List[tuple[int, np.ndarray]] = []
            with self._lock:
                for rb in self._buffers.values():
                    n = len(rb.chunks)
                    if not rb.primed:
                        if n >= 2:
                            rb.primed = True
                            active_items.append((rb.pane_idx, rb.chunks.popleft()))
                    else:
                        if n > 0:
                            active_items.append((rb.pane_idx, rb.chunks.popleft()))
                        else:
                            rb.primed = False

            now = time.monotonic()

            if not active_items:
                outdata[:] = zero_out
                self.current_db = -60.0
                if (now - self._peak_hold_ts) > 1.2:
                    self.peak_db = -60.0
                for i in range(MAX_PANES):
                    self.slot_db[i] = -60.0
                    if (now - self._slot_peak_ts[i]) > 1.2:
                        self.slot_peak_db[i] = -60.0
                return

            per_pane: Dict[int, List[np.ndarray]] = {}
            for p_idx, ch in active_items:
                per_pane.setdefault(p_idx, []).append(ch)

            for i in range(MAX_PANES):
                if i not in per_pane:
                    self.slot_db[i] = -60.0
                    if (now - self._slot_peak_ts[i]) > 1.2:
                        self.slot_peak_db[i] = -60.0
                else:
                    chs = per_pane[i]
                    if len(chs) == 1:
                        pcm_i = chs[0]
                    else:
                        slot_acc.fill(0)
                        for c_arr in chs:
                            np.add(slot_acc, c_arr, out=slot_acc)
                        np.clip(slot_acc, -32768, 32767, out=slot_acc)
                        pcm_i = slot_acc.astype(np.int16)
                    db_i = calc_db(pcm_i)
                    self.slot_db[i] = db_i
                    if db_i >= self.slot_peak_db[i] or (now - self._slot_peak_ts[i]) > 1.2:
                        self.slot_peak_db[i] = db_i
                        self._slot_peak_ts[i] = now

            if len(active_items) == 1:
                mixed = active_items[0][1]
            else:
                acc.fill(0)
                for _, ch in active_items:
                    np.add(acc, ch, out=acc)
                np.clip(acc, -32768, 32767, out=acc)
                mixed = acc.astype(np.int16)

            outdata[:] = mixed.reshape(-1, 1)

            db = calc_db(mixed)
            self.current_db = db
            if db >= self.peak_db or (now - self._peak_hold_ts) > 1.2:
                self.peak_db = db
                self._peak_hold_ts = now

        self._stream = sd.OutputStream(
            samplerate=SAMPLERATE,
            channels=CHANNELS,
            blocksize=BLOCKSIZE,
            dtype="int16",
            callback=sd_callback,
            latency="low",
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        with self._lock:
            self._buffers.clear()
        self.current_db = -60.0
        self.peak_db = -60.0
        for i in range(MAX_PANES):
            self.slot_db[i] = -60.0
            self.slot_peak_db[i] = -60.0

    def register_track(self, key: str, pane_idx: int) -> TrackRingBuffer:
        with self._lock:
            rb = TrackRingBuffer(pane_idx=pane_idx, max_chunks=15)
            self._buffers[key] = rb
            return rb

    def unregister_track(self, key: str) -> None:
        with self._lock:
            self._buffers.pop(key, None)

    def push_chunk(self, rb: TrackRingBuffer, chunk: np.ndarray) -> None:
        self.last_rx_ts = time.time()
        with self._lock:
            rb.chunks.append(chunk)


def build_local_catalog(extra_slugs: List[str]) -> List[dict]:
    room_map: Dict[str, dict] = {
        slug: {
            "slug": slug,
            "name": name,
            "listeners": None,
            "is_jp": True,
            "node": None,
            "kind": "place" if slug.startswith("r-") else "house",
            "owner": "",
            "country": "JP",
            "place_slug": "c-jp",
            "schedule_next": "",
        }
        for slug, name in DEFAULT_JP_ROOMS
    }
    for s in extra_slugs:
        if s and s != OFF_SLUG and s not in room_map:
            room_map[s] = {
                "slug": s,
                "name": s,
                "listeners": None,
                "is_jp": False,
                "node": None,
                "kind": "",
                "owner": "",
                "country": "",
                "place_slug": "",
                "schedule_next": "",
            }
    return list(room_map.values())


def fetch_network_snapshot(extra_slugs: List[str]) -> dict:
    room_map: Dict[str, dict] = {
        r["slug"]: r for r in build_local_catalog(extra_slugs)
    }
    servers_down: List = []
    total_active_rooms = 0
    total_world_users = 0
    node_users: Counter = Counter()
    next_net: Optional[tuple] = None
    now_utc_ts = time.time()

    try:
        resp = requests.get(f"{API_BASE}/rooms/active?limit=50", headers=HEADERS, timeout=8)
        resp.raise_for_status()
        data = resp.json()
        servers_down = data.get("servers_down", []) or []
        rooms = data.get("rooms", []) or []
        total_active_rooms = len(rooms)
        for r in rooms:
            slug = r["slug"]
            name = sanitize_tui_text(r.get("name", slug))
            place = r.get("place") or {}
            listeners = int(r.get("listeners", 0) or 0)
            node = r.get("node")
            sched_str = str(r.get("schedule_next") or "")
            total_world_users += listeners
            if node is not None:
                node_users[int(node)] += listeners

            if sched_str:
                try:
                    dt = datetime.fromisoformat(sched_str.replace("Z", "+00:00"))
                    ts = dt.timestamp()
                    if ts > now_utc_ts:
                        if next_net is None or ts < next_net[0]:
                            next_net = (ts, name)
                except Exception:
                    pass

            is_jp = (
                slug in {x[0] for x in DEFAULT_JP_ROOMS}
                or place.get("country_code") == "JP"
                or "japan" in name.lower()
                or name.upper().startswith("JP")
            )
            room_map[slug] = {
                "slug": slug,
                "name": name,
                "listeners": listeners,
                "is_jp": is_jp,
                "node": node,
                "kind": str(r.get("kind") or "").upper(),
                "owner": str(r.get("owner") or ""),
                "country": str(place.get("country_code") or ""),
                "place_slug": str(place.get("slug") or ""),
                "schedule_next": sched_str,
            }
    except Exception:
        pass

    catalog = sorted(
        room_map.values(),
        key=lambda x: (
            0 if x["is_jp"] else 1,
            -(x["listeners"] if x["listeners"] is not None else -1),
            x["name"],
        ),
    )
    return {
        "catalog": catalog,
        "servers_down": servers_down,
        "total_rooms": total_active_rooms,
        "total_users": total_world_users,
        "node_users": dict(sorted(node_users.items())),
        "next_net": next_net,
    }


def probe_nodes_latency() -> Dict[int, Optional[float]]:
    results: Dict[int, Optional[float]] = {}
    for n in NODE_IDS:
        host = f"beacon{n}.qso1.net"
        t0 = time.perf_counter()
        try:
            with socket.create_connection((host, 443), timeout=2.0):
                pass
            results[n] = (time.perf_counter() - t0) * 1000.0
        except Exception:
            results[n] = None
    return results


def fetch_space_weather() -> dict:
    sw = {"sfi": None, "kp": None, "a": None}
    try:
        r_kp = requests.get(
            "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json",
            timeout=6,
        )
        r_kp.raise_for_status()
        rows = r_kp.json()
        if isinstance(rows, list) and len(rows) >= 2:
            last = rows[-1]
            if isinstance(last, dict):
                kp_val = last.get("Kp") or last.get("kp_index")
                a_val = last.get("a_running")
            elif isinstance(last, list) and isinstance(rows[0], list):
                hdr = rows[0]
                kp_idx = hdr.index("Kp") if "Kp" in hdr else 1
                a_idx = hdr.index("a_running") if "a_running" in hdr else 3
                kp_val = last[kp_idx] if kp_idx < len(last) else None
                a_val = last[a_idx] if a_idx < len(last) else None
            else:
                kp_val, a_val = None, None
            if kp_val is not None:
                sw["kp"] = float(kp_val)
            if a_val is not None:
                sw["a"] = int(float(a_val))
    except Exception:
        pass

    try:
        r_flux = requests.get(
            "https://services.swpc.noaa.gov/products/10cm-flux-30-day.json",
            timeout=6,
        )
        r_flux.raise_for_status()
        frows = r_flux.json()
        if isinstance(frows, list) and len(frows) >= 2:
            last = frows[-1]
            if isinstance(last, dict):
                fv = last.get("flux_sfu") or last.get("flux")
            elif isinstance(last, list) and len(last) >= 2:
                fv = last[1]
            else:
                fv = None
            if fv is not None:
                sw["sfi"] = int(round(float(fv)))
    except Exception:
        pass

    return sw


def fetch_listen_token(room_slug: str) -> dict:
    resp = requests.post(
        f"{API_BASE}/token",
        json={"room": room_slug, "listen_only": True},
        headers=HEADERS,
        timeout=10,
    )
    resp.raise_for_status()
    return resp.json()


ACTION_URL = "https://qso1.net/api/action"
ACTION_INTERVAL = 60
ACTION_NET_NAMES = {
    "dmr": "DMR", "beacon": "Beacon", "allstarlink": "ASL", "ysf": "YSF",
    "dstar": "D-STAR", "echolink": "EchoLink", "p25": "P25",
    "nxdn": "NXDN", "m17": "M17",
}


def fetch_action() -> dict:
    resp = requests.get(ACTION_URL, headers=HEADERS, timeout=8)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data.get("places"), list):
        raise ValueError("unexpected /api/action format")
    return data


OTN_URL = "wss://relay.qso1.net/otn/active"
OTN_KEEP_SEC = 900  # この秒数より古いチャンネルは一覧から外す
try:
    import websockets
except ImportError:  # 未導入でも本体は動かす
    websockets = None


def otn_key(room: dict) -> tuple:
    return (room.get("protocol"), room.get("network"), str(room.get("identifier")))


def apply_otn_message(rooms: dict, msg: dict, now: float) -> bool:
    kind = msg.get("t")
    if kind == "active":
        rooms.clear()
        items = msg.get("rooms") or []
    elif kind == "active_room":
        items = [msg.get("room") or {}]
    else:
        return False
    for r in items:
        if r.get("identifier") is not None:
            rooms[otn_key(r)] = dict(r, recv=now)
    return True


def parse_version(text: str) -> tuple:
    """"v1.2.0" -> (1, 2, 0)。数字で読めない場合は空タプル。"""
    parts = str(text).strip().lstrip("vV").split("-")[0].split(".")
    if not all(x.isdecimal() for x in parts):
        return ()
    nums = [int(x) for x in parts]
    return tuple(nums + [0] * (3 - len(nums)))


def fetch_update() -> Optional[tuple]:
    """新しいリリースがあれば (タグ名, ページURL)、なければ None。"""
    resp = requests.get(
        f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "qso1-dashboard"},
        timeout=8,
    )
    resp.raise_for_status()
    tag = str(resp.json().get("tag_name", ""))
    if parse_version(tag) > parse_version(APP_VERSION):
        return tag, f"https://github.com/{GITHUB_REPO}/releases/latest"
    return None


XLX_PREFIX = "xlx:"          # ペインの slug が "xlx:<URL>" ならリフレクター表示
XLX_INTERVAL = 30            # 取得間隔（秒）。相手サーバーのため短くしない


class XlxTableParser(HTMLParser):
    """XLXダッシュボードの表を読む。入れ子の表は、外側のセルに紐付ける。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.stack = []

    def _close_cell(self):
        t = self.stack[-1] if self.stack else None
        if t and t["cell"] is not None:
            cell = t["cell"]
            cell["text"] = " ".join("".join(cell["text"]).split())
            t["rows"][-1].append(cell)
            t["cell"] = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.stack.append({"rows": [], "cell": None})
        elif not self.stack:
            return
        elif tag == "tr":
            self._close_cell()
            self.stack[-1]["rows"].append([])
        elif tag in ("td", "th"):
            self._close_cell()
            if not self.stack[-1]["rows"]:
                self.stack[-1]["rows"].append([])
            self.stack[-1]["cell"] = {"text": [], "children": []}
        elif tag in ("br", "div", "p") and self.stack[-1]["cell"] is not None:
            self.stack[-1]["cell"]["text"].append(" ")
        elif tag == "img" and self.stack[-1]["cell"] is not None:
            name = a.get("alt") or (a.get("src") or "").rsplit("/", 1)[-1]
            self.stack[-1]["cell"]["text"].append(f"[{name}]")

    def handle_data(self, data):
        if self.stack and self.stack[-1]["cell"] is not None:
            self.stack[-1]["cell"]["text"].append(data)

    def handle_endtag(self, tag):
        if not self.stack:
            return
        if tag in ("td", "th", "tr"):
            self._close_cell()
        elif tag == "table":
            self._close_cell()
            done = self.stack.pop()
            rows = [r for r in done["rows"] if r]
            self.tables.append(rows)
            if self.stack and self.stack[-1]["cell"] is not None:
                self.stack[-1]["cell"]["children"].append(rows)


def parse_xlx(html: str) -> tuple:
    """(接続局 [(コールサイン, モジュール名)], 送信履歴 [(コール, モジュール, 時刻, 送信中)])"""
    p = XlxTableParser()
    p.feed(html)
    p.close()
    nodes, heard = [], []
    for rows in p.tables:
        if not rows:
            continue
        head = [c["text"] for c in rows[0]]
        hi = next(
            (i for i, r in enumerate(rows)
             if {"Callsign", "Last heard"} <= {c["text"] for c in r}),
            None,
        )
        if hi is not None:
            cols = [c["text"] for c in rows[hi]]
            ci, ti = cols.index("Callsign"), cols.index("Last heard")
            for r in rows[hi + 1 :]:
                if len(r) != len(cols) or not r[ci]["text"]:
                    continue
                try:
                    ts = datetime.strptime(r[ti]["text"], "%d.%m.%Y %H:%M").timestamp()
                except ValueError:
                    continue
                on_air = "tx.gif" in r[0]["text"]
                heard.append((r[ci]["text"].split()[0].upper(), r[-1]["text"], ts, on_air))
        elif any(c["children"] for r in rows[1:] for c in r):
            for r in rows[1:]:
                for name, cell in zip(head, r):
                    for child in cell["children"]:
                        for crow in child:
                            for c in crow:
                                if c["text"]:
                                    nodes.append((c["text"].upper(), name))
    if not nodes and not heard:
        raise ValueError("XLXダッシュボードの形式ではありません")
    return nodes, heard


def short_module(name: str) -> str:
    words = name.split()
    if words and re.fullmatch(r"[A-Z]", words[-1]):
        return words[-1]
    return name[:3]


def fetch_xlx(url: str) -> tuple:
    resp = requests.get(url, headers={"User-Agent": "qso1-dashboard-xlx"}, timeout=10)
    resp.raise_for_status()
    try:
        html = resp.content.decode("utf-8")
    except UnicodeDecodeError:
        html = resp.content.decode("latin-1")
    return parse_xlx(html)


class MultiPaneEngine:
    def __init__(
        self,
        ui_queue: queue.Queue,
        global_muted: bool = False,
        muted_calls: Optional[Set[str]] = None,
    ):
        self.ui_queue = ui_queue
        self.audio_mixer = DirectAudioMixer()
        self.audio_mixer.global_muted = global_muted
        self.muted_calls: Set[str] = set(muted_calls or set())

        self.loop = asyncio.new_event_loop()
        self.connect_lock: Optional[asyncio.Lock] = None
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

        self.slot_tasks: Dict[int, asyncio.Task] = {}
        self.slot_muted: Dict[int, bool] = {i: False for i in range(MAX_PANES)}
        self.slot_sync_cbs: Dict[int, callable] = {}
        self.bg_tasks: List[asyncio.Task] = []

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.connect_lock = asyncio.Lock()
        self.bg_tasks = [
            self.loop.create_task(self._network_poll_loop()),
            self.loop.create_task(self._node_ping_loop()),
            self.loop.create_task(self._space_weather_loop()),
            self.loop.create_task(self._action_loop()),
            self.loop.create_task(self._otn_loop()),
            self.loop.create_task(self._update_loop()),
        ]
        self.loop.run_forever()

    def _emit(self, kind: str, *args) -> None:
        self.ui_queue.put((kind, *args))

    async def _network_poll_loop(self) -> None:
        while True:
            try:
                snap = await asyncio.to_thread(fetch_network_snapshot, [])
                self._emit("network_snapshot", snap)
            except Exception:
                pass
            await asyncio.sleep(35)

    async def _action_loop(self) -> None:
        while True:
            try:
                data = await asyncio.to_thread(fetch_action)
                self._emit("action", data)
            except Exception:
                self._emit("action_error")
            await asyncio.sleep(ACTION_INTERVAL)

    async def _otn_loop(self) -> None:
        if websockets is None:
            self._emit("otn_state", "pip install websockets")
            return
        delay = 5
        while True:
            try:
                async with websockets.connect(OTN_URL, origin="https://qso1.net") as ws:
                    self._emit("otn_state", "")
                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                        except ValueError:
                            continue
                        if isinstance(msg, dict):
                            self._emit("otn_msg", msg)
                            delay = 5
                self._emit("otn_state", "切断（再接続中）")
            except Exception:
                self._emit("otn_state", "接続失敗（再接続中）")
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)

    async def _update_loop(self) -> None:
        while GITHUB_REPO:
            try:
                found = await asyncio.to_thread(fetch_update)
                if found:
                    self._emit("update", found)
            except Exception:
                pass
            await asyncio.sleep(UPDATE_INTERVAL)

    async def _node_ping_loop(self) -> None:
        while True:
            try:
                res = await asyncio.to_thread(probe_nodes_latency)
                self._emit("node_pings", res)
            except Exception:
                pass
            await asyncio.sleep(10)

    async def _space_weather_loop(self) -> None:
        while True:
            try:
                sw = await asyncio.to_thread(fetch_space_weather)
                self._emit("space_weather", sw)
            except Exception:
                pass
            await asyncio.sleep(1200)

    def set_global_muted(self, muted: bool) -> None:
        self.audio_mixer.global_muted = muted
        self.loop.call_soon_threadsafe(self._sync_all_slots_audio)

    def set_muted_calls(self, calls: Set[str]) -> None:
        self.muted_calls = set(calls)
        self.loop.call_soon_threadsafe(self._sync_all_slots_audio)

    def _sync_all_slots_audio(self) -> None:
        for cb in list(self.slot_sync_cbs.values()):
            cb()

    def set_slot_muted(self, idx: int, muted: bool) -> None:
        self.slot_muted[idx] = muted
        cb = self.slot_sync_cbs.get(idx)
        if cb is not None:
            self.loop.call_soon_threadsafe(cb)

    def refresh_catalog(self, extra_slugs: List[str]) -> None:
        asyncio.run_coroutine_threadsafe(self._refresh_catalog(extra_slugs), self.loop)

    async def _refresh_catalog(self, extra_slugs: List[str]) -> None:
        extra_slugs = [x for x in extra_slugs if not x.startswith(XLX_PREFIX)]
        snap = await asyncio.to_thread(fetch_network_snapshot, extra_slugs)
        self._emit("network_snapshot", snap)

    def start_slot(self, idx: int, slug: str, muted: bool) -> None:
        self.slot_muted[idx] = muted
        asyncio.run_coroutine_threadsafe(self._start_slot(idx, slug), self.loop)

    def stop_slot(self, idx: int) -> None:
        asyncio.run_coroutine_threadsafe(self._stop_slot(idx), self.loop)

    def stop_all(self) -> None:
        asyncio.run_coroutine_threadsafe(self._stop_all(), self.loop)

    def shutdown(self) -> None:
        fut = asyncio.run_coroutine_threadsafe(self._shutdown_async(), self.loop)
        try:
            fut.result(timeout=5)
        except Exception:
            pass
        self.loop.call_soon_threadsafe(self.loop.stop)

    async def _shutdown_async(self) -> None:
        for t in self.bg_tasks:
            t.cancel()
        await self._stop_all()

    async def _start_slot(self, idx: int, slug: str) -> None:
        await self._stop_slot(idx, stop_audio_if_empty=False)
        if not slug or slug == OFF_SLUG:
            return
        if slug.startswith(XLX_PREFIX):
            url = slug[len(XLX_PREFIX):]
            self.slot_tasks[idx] = asyncio.create_task(self._run_reflector(idx, url))
            return
        self.audio_mixer.start()
        self.slot_tasks[idx] = asyncio.create_task(self._run_slot(idx, slug))

    async def _stop_slot(self, idx: int, stop_audio_if_empty: bool = True) -> None:
        self.slot_sync_cbs.pop(idx, None)
        task = self.slot_tasks.pop(idx, None)
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._emit("pane_reset", idx, "OFF")
        if stop_audio_if_empty and not self.slot_tasks:
            self.audio_mixer.stop()

    async def _stop_all(self) -> None:
        for idx in list(self.slot_tasks.keys()):
            await self._stop_slot(idx, stop_audio_if_empty=False)
        self.audio_mixer.stop()

    async def _read_track(self, pane_idx: int, key: str, track: rtc.Track) -> None:
        stream = rtc.AudioStream.from_track(
            track=track,
            sample_rate=SAMPLERATE,
            num_channels=CHANNELS,
            capacity=4,
        )
        rb = self.audio_mixer.register_track(key, pane_idx)
        pending = np.array([], dtype=np.int16)
        try:
            async for ev in stream:
                samples = np.frombuffer(ev.frame.data, dtype=np.int16).copy()
                if len(pending) == 0 and len(samples) == BLOCKSIZE:
                    self.audio_mixer.push_chunk(rb, samples)
                    continue
                if len(pending) > 0:
                    samples = np.concatenate([pending, samples])
                offset = 0
                while offset + BLOCKSIZE <= len(samples):
                    self.audio_mixer.push_chunk(rb, samples[offset : offset + BLOCKSIZE])
                    offset += BLOCKSIZE
                pending = samples[offset:]
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        finally:
            self.audio_mixer.unregister_track(key)
            try:
                await stream.aclose()
            except Exception:
                pass

    async def _run_reflector(self, idx: int, url: str) -> None:
        host = urllib.parse.urlparse(url).netloc
        self._emit("pane_meta", idx, f"XLX {host}", None, "XLX", "")
        self._emit("pane_status", idx, "WAIT")
        first_seen: Dict[str, float] = {}
        online = False
        counts = None
        while True:
            try:
                nodes, heard = await asyncio.to_thread(fetch_xlx, url)
                now = time.time()
                calls: Dict[str, ParticipantInfo] = {}
                for call, module in nodes:
                    first_seen.setdefault(call, now)
                    calls[call] = ParticipantInfo(
                        identity=call, tag=short_module(module), joined_ts=first_seen[call]
                    )
                by_base = {base_callsign(c): c for c in calls}
                for call, module, _ts, on_air in heard:
                    if not on_air:
                        continue
                    key = by_base.get(base_callsign(call))
                    if key is None:
                        key = by_base[base_callsign(call)] = call
                        calls[key] = ParticipantInfo(
                            identity=key, tag=short_module(module), joined_ts=now
                        )
                    calls[key].is_speaking = True
                first_seen = {c: t for c, t in first_seen.items() if c in calls}
                if not online:
                    online = True
                    self._emit("pane_status", idx, "RX")
                self._emit("pane_roster", idx, calls, 0)
                if counts != len(nodes):
                    counts = len(nodes)
                    self._emit("log_msg", f"XLX取得: 接続{counts}局")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                online = False
                self._emit("pane_status", idx, "ERR")
                self._emit("log_msg", f"XLX取得失敗: {type(e).__name__}")
            await asyncio.sleep(XLX_INTERVAL)

    async def _run_slot(self, idx: int, slug: str) -> None:
        assert self.connect_lock is not None
        while True:
            self._emit("pane_status", idx, "WAIT")
            room: Optional[rtc.Room] = None
            subscribed_tracks: Dict[str, tuple] = {}
            reader_tasks: Dict[str, asyncio.Task] = {}
            stats_task: Optional[asyncio.Task] = None
            disconnected_event = asyncio.Event()
            prev_speakers: Set[str] = set()
            join_times: Dict[str, float] = {}
            tx_counts: Dict[str, int] = {}
            last_tx_times: Dict[str, float] = {}

            def should_decode(pub, ident: str) -> bool:
                if self.slot_muted.get(idx, False) or self.audio_mixer.global_muted:
                    return False
                if is_call_matched(ident, self.muted_calls):
                    return False
                return (not pub.muted) or (ident in prev_speakers)

            def sync_readers() -> None:
                for sid, (trk, pub, ident) in list(subscribed_tracks.items()):
                    need = should_decode(pub, ident)
                    running = sid in reader_tasks and not reader_tasks[sid].done()
                    if need and not running:
                        key = f"{idx}:{sid}"
                        reader_tasks[sid] = asyncio.create_task(
                            self._read_track(idx, key, trk)
                        )
                    elif (not need) and running:
                        t = reader_tasks.pop(sid)
                        t.cancel()

            self.slot_sync_cbs[idx] = sync_readers

            try:
                token_info = await asyncio.to_thread(fetch_listen_token, slug)
                ws_url = token_info["url"]
                token = token_info["token"]
                room_name = sanitize_tui_text(token_info.get("room_name", slug))
                self._emit(
                    "pane_meta",
                    idx,
                    room_name,
                    token_info.get("node"),
                    str(token_info.get("kind") or "").upper(),
                    str(token_info.get("identity") or ""),
                )

                async with self.connect_lock:
                    room = rtc.Room()

                    def get_mic_state(p: rtc.Participant) -> tuple[bool, bool]:
                        has_mic = False
                        unmuted = False
                        for pub in getattr(p, "track_publications", {}).values():
                            if pub.kind == rtc.TrackKind.KIND_AUDIO:
                                has_mic = True
                                if not getattr(pub, "muted", True):
                                    unmuted = True
                        return has_mic, unmuted

                    def push_roster_snapshot() -> None:
                        assert room is not None
                        now_ts = time.time()
                        calls: Dict[str, ParticipantInfo] = {}
                        listeners = 0
                        for p in room.remote_participants.values():
                            ident = p.identity
                            nkind = detect_node_kind(p)
                            if nkind == "listener":
                                listeners += 1
                            if ident not in join_times:
                                join_times[ident] = now_ts
                            has_mic, unmuted = get_mic_state(p)
                            calls[ident] = ParticipantInfo(
                                identity=ident,
                                node_kind=nkind,
                                has_mic=has_mic,
                                mic_unmuted=unmuted,
                                is_speaking=(ident in prev_speakers),
                                joined_ts=join_times[ident],
                                tx_count=tx_counts.get(ident, 0),
                                last_tx_ts=last_tx_times.get(ident, 0.0),
                            )
                        self._emit("pane_roster", idx, calls, listeners)

                    @room.on("participant_connected")
                    def on_join(p: rtc.RemoteParticipant):
                        ident = p.identity
                        if not ident.startswith("LISTENER-"):
                            join_times[ident] = time.time()
                            self._emit("participant_joined", idx, ident)
                        push_roster_snapshot()

                    @room.on("participant_disconnected")
                    def on_leave(p: rtc.RemoteParticipant):
                        ident = p.identity
                        if not ident.startswith("LISTENER-"):
                            self._emit("participant_left", idx, ident)
                        push_roster_snapshot()

                    @room.on("participant_metadata_changed")
                    def on_meta_chg(*args):
                        push_roster_snapshot()

                    @room.on("participant_attributes_changed")
                    def on_attr_chg(*args):
                        push_roster_snapshot()

                    @room.on("track_published")
                    def on_pub(pub, p):
                        if not p.identity.startswith("LISTENER-"):
                            self._emit("mic_event", idx, True, p.identity)
                        push_roster_snapshot()

                    @room.on("track_unpublished")
                    def on_unpub(pub, p):
                        if not p.identity.startswith("LISTENER-"):
                            self._emit("mic_event", idx, False, p.identity)
                        push_roster_snapshot()

                    @room.on("track_subscribed")
                    def on_sub(track, pub, p):
                        if track.kind == rtc.TrackKind.KIND_AUDIO:
                            subscribed_tracks[track.sid] = (track, pub, p.identity)
                            sync_readers()

                    @room.on("track_unsubscribed")
                    def on_unsub(track, pub, p):
                        subscribed_tracks.pop(track.sid, None)
                        t = reader_tasks.pop(track.sid, None)
                        if t is not None:
                            t.cancel()

                    @room.on("track_muted")
                    def on_muted(participant, pub):
                        sync_readers()
                        push_roster_snapshot()

                    @room.on("track_unmuted")
                    def on_unmuted(participant, pub):
                        sync_readers()
                        push_roster_snapshot()

                    @room.on("active_speakers_changed")
                    def on_speakers(speakers):
                        nonlocal prev_speakers
                        now_ts = time.time()
                        curr = {
                            s.identity
                            for s in speakers
                            if not s.identity.startswith("LISTENER-")
                        }
                        newly_talking = curr - prev_speakers
                        ended_talking = prev_speakers - curr
                        for c_id in newly_talking:
                            tx_counts[c_id] = tx_counts.get(c_id, 0) + 1
                            last_tx_times[c_id] = now_ts
                        prev_speakers = curr
                        sync_readers()
                        self._emit(
                            "pane_speakers",
                            idx,
                            sorted(curr),
                            sorted(newly_talking),
                            sorted(ended_talking),
                        )

                    @room.on("connection_quality_changed")
                    def on_quality(p: rtc.Participant, quality):
                        if not p.identity.startswith("LISTENER-"):
                            self._emit(
                                "pane_quality", idx, p.identity, quality_to_level(quality)
                            )

                    @room.on("disconnected")
                    def on_disc(reason=None):
                        disconnected_event.set()

                    connect_task = asyncio.create_task(
                        room.connect(
                            ws_url, token, options=rtc.RoomOptions(auto_subscribe=True)
                        )
                    )
                    try:
                        await asyncio.shield(connect_task)
                    except asyncio.CancelledError:
                        try:
                            await connect_task
                        except Exception:
                            pass
                        raise

                    await asyncio.sleep(0.15)

                for p in room.remote_participants.values():
                    for pub in p.track_publications.values():
                        if (
                            pub.subscribed
                            and pub.track is not None
                            and pub.track.kind == rtc.TrackKind.KIND_AUDIO
                        ):
                            subscribed_tracks[pub.track.sid] = (
                                pub.track,
                                pub,
                                p.identity,
                            )
                sync_readers()

                async def poll_rtc_stats() -> None:
                    prev_stat_state: dict = {}
                    err_logged = False
                    while not disconnected_event.is_set():
                        try:
                            if room is not None and room.isconnected():
                                items: list = []
                                if hasattr(room, "get_rtc_stats"):
                                    rs = await room.get_rtc_stats()
                                    sub_st = getattr(rs, "subscriber_stats", None) or []
                                    items.extend(sub_st)

                                tel, prev_stat_state, inb_cnt = parse_rtc_stats_proto(
                                    items, prev_stat_state
                                )

                                if inb_cnt == 0 and subscribed_tracks:
                                    trk_items: list = list(items)
                                    for trk, _pub, _ident in list(subscribed_tracks.values()):
                                        if hasattr(trk, "get_stats"):
                                            try:
                                                ts_list = await trk.get_stats()
                                                if ts_list:
                                                    trk_items.extend(ts_list)
                                            except Exception:
                                                pass
                                    if len(trk_items) > len(items):
                                        tel, prev_stat_state, _ = parse_rtc_stats_proto(
                                            trk_items, prev_stat_state
                                        )

                                self._emit("pane_telemetry", idx, tel)
                        except asyncio.CancelledError:
                            raise
                        except Exception as ex:
                            if not err_logged:
                                err_logged = True
                                self._emit("log_msg", f"CH{idx + 1} 統計ERR: {str(ex)[:28]}")
                        await asyncio.sleep(1.5)

                stats_task = asyncio.create_task(poll_rtc_stats())

                push_roster_snapshot()
                self._emit("pane_status", idx, "RX")
                await disconnected_event.wait()

            except asyncio.CancelledError:
                raise
            except Exception:
                self._emit("pane_reset", idx, "ERR")
            finally:
                if stats_task is not None:
                    stats_task.cancel()
                    try:
                        await stats_task
                    except asyncio.CancelledError:
                        pass
                for t in list(reader_tasks.values()):
                    t.cancel()
                if reader_tasks:
                    await asyncio.gather(*reader_tasks.values(), return_exceptions=True)
                reader_tasks.clear()
                subscribed_tracks.clear()
                if room is not None:
                    try:
                        await room.disconnect()
                    except Exception:
                        pass

            await asyncio.sleep(5)


class TuiProPocApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_NAME)

        screen_w = self.root.winfo_screenwidth()
        self.cfg = load_config(screen_w)
        self.my_callsign: str = self.cfg["my_callsign"]
        self.callsign_prompted: bool = self.cfg["callsign_prompted"]
        self.theme_key: str = self.cfg["theme"]
        self.lang: str = self.cfg["lang"]
        self.font_px: int = self.cfg["font_px"]
        self.layout_mode: str = self.cfg["layout_mode"]
        self.topmost: bool = self.cfg["topmost"]
        self.global_muted: bool = self.cfg["global_muted"]
        self.watch_calls: Set[str] = set(self.cfg["watch_calls"])
        self.muted_calls: Set[str] = set(self.cfg["muted_calls"])

        self.is_fullscreen: bool = False
        self.show_action: bool = True
        self.action_data: Optional[dict] = None
        self.action_error: bool = False
        self.action_scroll: int = 0
        self.otn_rooms: Dict[tuple, dict] = {}
        self.otn_state: str = "接続中…"
        self.otn_scroll: int = 0
        self.action_split: int = 0
        self._otn_sec: int = 0
        self.update_info: Optional[tuple] = None
        self.notify_qso: bool = bool(self.cfg.get("notify_qso"))
        self.qso_seen: Dict[tuple, float] = {}
        self.settings_box = None
        self.auto_muted_by_qso1: bool = False
        self.was_muted_before_auto: bool = False
        self._qso1_watch_stop: Optional[threading.Event] = None
        self._clock_fmt_mode: str = "full"

        self.root.configure(bg=self._c("bg"))

        self.panes: List[PaneState] = []
        for i in range(MAX_PANES):
            sc = self.cfg["slots"][i]
            slug = sc.get("slug", OFF_SLUG)
            self.panes.append(
                PaneState(
                    index=i,
                    slug=slug,
                    room_name=(slug if slug != OFF_SLUG else "-- OFF --"),
                    enabled=bool(sc.get("enabled", False)) and slug != OFF_SLUG,
                    muted=bool(sc.get("muted", False)),
                )
            )

        self.catalog: List[dict] = build_local_catalog([p.slug for p in self.panes])
        self._sync_pane_meta_from_catalog()

        self.net_total_rooms: int = 0
        self.net_total_users: int = 0
        self.prev_total_users: Optional[int] = None
        self.net_user_delta: int = 0
        self.net_node_users: Dict[int, int] = {}
        self.net_servers_down: List = []
        self.next_net: Optional[tuple] = None

        self.node_pings: Dict[int, Optional[float]] = {n: None for n in NODE_IDS}
        self.node_ping_hist: Dict[int, deque] = {n: deque(maxlen=12) for n in NODE_IDS}
        self.space_weather: dict = {"sfi": None, "kp": None, "a": None}

        self.ws_led_until: float = 0.0
        self.api_led_until: float = 0.0
        self._last_rx_seen_ts: float = 0.0
        self._led_states: tuple = (False, False, False)
        self.last_tx_activity_ts: float = time.time()

        self._master_vu_cache: tuple = (-1, -1)
        self._pane_vu_cache: List[tuple] = [(-1, -1, "") for _ in range(MAX_PANES)]

        self.last_heard: List[dict] = []
        self.active_speaker_starts: Dict[tuple, float] = {}
        self.lh_scroll: int = 0
        self.event_logs: List[str] = []
        self.ev_scroll: int = 0

        self.alert_text: str = ""
        self.alert_until: float = 0.0
        self.notified_sessions: Set[tuple] = set()
        self.blink_phase: bool = False
        self._closing = False
        self._last_clock_sec: int = -1

        self.ui_queue: queue.Queue = queue.Queue()
        self.engine = MultiPaneEngine(
            self.ui_queue, global_muted=self.global_muted, muted_calls=self.muted_calls
        )
        self.tray_icon: Optional[pystray.Icon] = None

        self._init_fonts()
        self._build_ui()
        self._bind_shortcuts()
        self.root.attributes("-topmost", self.topmost)
        self._start_tray()

        extra = [p.slug for p in self.panes]
        self.engine.refresh_catalog(extra)

        visible_cnt = self._visible_pane_count()
        for p in self.panes[:visible_cnt]:
            if p.enabled and p.slug != OFF_SLUG:
                self.engine.start_slot(p.index, p.slug, p.muted)

        self.root.protocol("WM_DELETE_WINDOW", self._quit_app)
        self.root.after(50, self._poll_ui_queue)
        self.root.after(220, self._tick_blink)
        if not self.callsign_prompted and not self.my_callsign:
            self.root.after(250, self._prompt_initial_callsign)

    def _bind_shortcuts(self) -> None:
        self.root.bind("<F1>", lambda e: self._connect_all())
        self.root.bind("<Control-r>", lambda e: self._toggle_action_pane())
        self.root.bind("<Control-R>", lambda e: self._toggle_action_pane())
        self.root.bind("<F2>", lambda e: self._disconnect_all())
        self.root.bind("<F3>", lambda e: self._toggle_global_mute(manual=True))
        self.root.bind("<F4>", lambda e: self._edit_watch_calls())
        self.root.bind("<F5>", lambda e: self._edit_muted_calls())
        self.root.bind("<F6>", lambda e: self._cycle_layout_mode())
        self.root.bind("<F7>", lambda e: self._step_font_px(1))
        self.root.bind("<Shift-F7>", lambda e: self._step_font_px(-1))
        self.root.bind("<F8>", lambda e: self._step_theme(1))
        self.root.bind("<Shift-F8>", lambda e: self._step_theme(-1))
        self.root.bind("<F9>", lambda e: self._toggle_topmost())
        self.root.bind("<F10>", lambda e: self.root.withdraw())
        self.root.bind("<F11>", lambda e: self._toggle_fullscreen())
        self.root.bind("<F12>", lambda e: self._toggle_settings())
        self.root.bind("<Escape>", lambda e: self._on_escape())

    def _visible_pane_count(self) -> int:
        return 12 if self.layout_mode == "6x2" else 6

    def _c(self, key: str) -> str:
        return THEMES.get(self.theme_key, THEMES["default"]).get(key, "#FFFFFF")

    def _t(self, key: str) -> str:
        return I18N.get(self.lang, I18N["ja"]).get(key, key)

    def _format_world_clocks(self, mode: Optional[str] = None) -> str:
        mode = mode or self._clock_fmt_mode
        now_utc = datetime.now(timezone.utc)
        now_loc = datetime.now()
        if mode == "pc_only":
            return now_loc.strftime("%H:%M:%S")
        if mode == "pc_utc":
            return f"{self._t('clk_loc')} {now_loc.strftime('%H:%M:%S')} | UTC {now_utc.strftime('%H:%M')}Z"
        if mode == "pc_utc_date":
            return f"{now_loc.strftime('%Y/%m/%d %H:%M:%S')} | UTC {now_utc.strftime('%H:%M:%SZ')}"
        if ZoneInfo is not None:
            try:
                use_t = now_utc.astimezone(ZoneInfo("America/New_York"))
                eu_t = now_utc.astimezone(ZoneInfo("Europe/Berlin"))
            except Exception:
                use_t = now_utc - timedelta(hours=5)
                eu_t = now_utc + timedelta(hours=1)
        else:
            use_t = now_utc - timedelta(hours=5)
            eu_t = now_utc + timedelta(hours=1)
        return (
            f"UTC {now_utc.strftime('%H:%M:%SZ')} | "
            f"{self._t('clk_loc')} {now_loc.strftime('%H:%M:%S')} | "
            f"{self._t('clk_use')} {use_t.strftime('%H:%M')} | "
            f"{self._t('clk_eu')} {eu_t.strftime('%H:%M')}"
        )

    def _save_cfg(self) -> None:
        self.cfg["my_callsign"] = self.my_callsign
        self.cfg["callsign_prompted"] = self.callsign_prompted
        self.cfg["theme"] = self.theme_key
        self.cfg["lang"] = self.lang
        self.cfg["font_px"] = self.font_px
        self.cfg["layout_mode"] = self.layout_mode
        self.cfg["topmost"] = self.topmost
        self.cfg["global_muted"] = (
            self.was_muted_before_auto if self.auto_muted_by_qso1 else self.global_muted
        )
        self.cfg["notify_qso"] = self.notify_qso
        self.cfg["watch_calls"] = sorted(self.watch_calls)
        self.cfg["muted_calls"] = sorted(self.muted_calls)
        self.cfg["slots"] = [
            {"slug": p.slug, "enabled": p.enabled, "muted": p.muted}
            for p in self.panes
        ]
        save_config(self.cfg)

    def _init_fonts(self) -> None:
        self.f_main = tkfont.Font(family="MS Gothic", size=-self.font_px)
        self.f_bold = tkfont.Font(family="MS Gothic", size=-self.font_px, weight="bold")
        sub_px = max(9, int(self.font_px * 0.88))
        self.f_sub = tkfont.Font(family="MS Gothic", size=-sub_px)
        self.f_sub_bold = tkfont.Font(
            family="MS Gothic", size=-sub_px, weight="bold"
        )
        self.f_link = tkfont.Font(family="MS Gothic", size=-sub_px, underline=True)
        emblem_px = max(20, int(self.font_px * 1.75))
        self.f_emblem = tkfont.Font(family="Cambria", size=-emblem_px, weight="bold")
        emblem_sub_px = max(8, int(self.font_px * 0.68))
        self.f_emblem_sub = tkfont.Font(family="Cambria", size=-emblem_sub_px, weight="bold")
        credit_px = max(10, (self.font_px * 2) // 3)
        self.f_small = tkfont.Font(family="Segoe UI", size=-credit_px)
        self.cw = max(5, self.f_main.measure("M"))
        self.sub_cw = max(4, self.f_sub.measure("M"))
        self.lh = max(11, self.f_main.metrics("linespace") + max(1, self.font_px // 12))
        self.sub_lh = max(10, self.f_sub.metrics("linespace") + 2)

    def _sync_pane_meta_from_catalog(self) -> None:
        cmap = {r["slug"]: r for r in self.catalog}
        for p in self.panes:
            if p.slug == OFF_SLUG:
                p.room_name = "-- OFF --"
                p.node_num = None
                p.kind = ""
                p.owner = ""
                p.country = ""
                p.place_slug = ""
                p.schedule_next = ""
            elif p.slug in cmap:
                r = cmap[p.slug]
                p.room_name = r["name"]
                if r.get("node") is not None:
                    p.node_num = r["node"]
                p.kind = r.get("kind") or p.kind
                p.owner = r.get("owner") or ""
                p.country = r.get("country") or ""
                p.place_slug = r.get("place_slug") or ""
                p.schedule_next = r.get("schedule_next") or ""

    def _build_ui(self) -> None:
        bg = self._c("bg")
        panel_bg = self._c("panel_bg")
        self.root.configure(bg=bg)

        for w in self.root.winfo_children():
            w.destroy()
        if not self.is_fullscreen:
            self.root.geometry("")

        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()

        if self.layout_mode == "6x2":
            cols, rows, visible_cnt = 6, 2, 12
        elif self.layout_mode == "3x2":
            cols, rows, visible_cnt = 3, 2, 6
        else:
            cols, rows, visible_cnt = 6, 1, 6

        self.pane_chars = 36
        pad_x = max(12, self.cw * 2)
        ideal_w = self.pane_chars * self.cw + pad_x
        action_w = max(220, self.cw * 30) if self.show_action else 0
        max_avail_w = max(140, (screen_w - 40 - action_w - (cols - 1) * 4) // cols)
        self.pane_w = min(ideal_w, max_avail_w)

        em_call_h = self.f_emblem.metrics("linespace")
        em_sub_h = self.f_emblem_sub.metrics("linespace")
        min_em_h = em_call_h + em_sub_h + 16

        self.row1_h = self.lh + max(10, self.font_px // 2)
        self.row2_h = self.sub_lh + max(8, self.font_px // 3)
        if (self.row1_h + self.row2_h) < min_em_h:
            diff = min_em_h - (self.row1_h + self.row2_h)
            self.row1_h += (diff + 1) // 2
            self.row2_h += diff // 2

        self.row3_h = self.sub_lh + max(9, self.font_px // 3)
        top_bar_h = self.row1_h + self.row2_h + self.row3_h + 10
        self.top_bar_h = top_bar_h

        fkey_bar_h = self.sub_lh + 12
        self.fkey_bar_h = fkey_bar_h

        lh_visible = 4 if rows == 2 else 6
        self.lh_visible_rows = lh_visible
        lh_panel_h = self.lh * (lh_visible + 1) + 8
        overhead_h = top_bar_h + lh_panel_h + fkey_bar_h + 85

        ideal_rows = 18 if rows == 1 else 8
        ideal_pane_h = self.lh * (ideal_rows + 4) + self.sub_lh * 4 + 24
        max_avail_h = max(self.lh * 8, (screen_h - overhead_h - (rows - 1) * 4) // rows)
        self.pane_h = min(ideal_pane_h, max_avail_h)

        self.action_canvas = None
        if self.show_action:
            self.action_canvas = tk.Canvas(
                self.root, width=action_w, height=1, bg=panel_bg, highlightthickness=0
            )
            self.action_canvas.pack(side="right", fill="y", padx=(0, 6), pady=4)
            self.action_canvas.bind("<MouseWheel>", self._on_action_wheel)
            self.action_canvas.bind("<Configure>", lambda e: self._redraw_action())

        top_bar = tk.Frame(self.root, bg=bg, padx=6, pady=4)
        self.top_bar = top_bar
        self.update_banner = None
        top_bar.pack(fill="x")

        self.top_canvas = tk.Canvas(
            top_bar,
            height=top_bar_h,
            bg=bg,
            highlightthickness=0,
        )
        self.top_canvas.pack(fill="x")
        self.top_canvas.bind("<Button-1>", self._on_top_click)
        self.top_canvas.bind("<Motion>", self._on_top_motion)
        self.top_canvas.bind("<Configure>", lambda e: self._redraw_top_bar())

        grid_frame = tk.Frame(self.root, bg=bg, padx=6)
        grid_frame.pack(fill="both", expand=True)

        self.pane_canvases: List[tk.Canvas] = []
        self.pane_hitboxes: List[List[tuple]] = [[] for _ in range(MAX_PANES)]
        self.top_hitboxes: List[tuple] = []
        self.fkey_hitboxes: List[tuple] = []

        for i in range(visible_cnt):
            r_idx = i // cols
            c_idx = i % cols
            c = tk.Canvas(
                grid_frame,
                width=self.pane_w,
                height=self.pane_h,
                bg=panel_bg,
                highlightthickness=0,
            )
            c.grid(
                row=r_idx,
                column=c_idx,
                padx=(0 if c_idx == 0 else 4, 0),
                pady=(0 if r_idx == 0 else 4, 0),
                sticky="nsew",
            )
            c.bind("<Button-1>", lambda e, idx=i: self._on_pane_click(idx, e.x, e.y))
            c.bind("<Button-3>", lambda e, idx=i: self._on_pane_right_click(idx, e.x, e.y))
            c.bind("<Motion>", lambda e, idx=i: self._on_pane_motion(idx, e.x, e.y))
            c.bind("<MouseWheel>", lambda e, idx=i: self._on_pane_wheel(idx, e.delta))
            c.bind("<Configure>", lambda e, idx=i: self._redraw_pane(idx))
            self.pane_canvases.append(c)

        for c_idx in range(cols):
            grid_frame.grid_columnconfigure(c_idx, weight=1)
        for r_idx in range(rows):
            grid_frame.grid_rowconfigure(r_idx, weight=1)

        bottom_frame = tk.Frame(self.root, bg=bg, padx=6)
        bottom_frame.pack(fill="x", pady=(4, 2))
        bottom_frame.grid_columnconfigure(0, weight=58)
        bottom_frame.grid_columnconfigure(1, weight=42)

        self.lh_canvas = tk.Canvas(
            bottom_frame,
            height=lh_panel_h,
            bg=panel_bg,
            highlightthickness=0,
        )
        self.lh_canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 3))
        self.lh_canvas.bind("<MouseWheel>", self._on_lh_wheel)
        self.lh_canvas.bind("<Configure>", lambda e: self._redraw_last_heard())

        self.ev_canvas = tk.Canvas(
            bottom_frame,
            height=lh_panel_h,
            bg=panel_bg,
            highlightthickness=0,
        )
        self.ev_canvas.grid(row=0, column=1, sticky="nsew", padx=(3, 0))
        self.ev_canvas.bind("<MouseWheel>", self._on_ev_wheel)
        self.ev_canvas.bind("<Configure>", lambda e: self._redraw_event_log())

        fkey_frame = tk.Frame(self.root, bg=bg, padx=6)
        fkey_frame.pack(fill="x", pady=(2, 1))

        self.fkey_canvas = tk.Canvas(
            fkey_frame,
            height=fkey_bar_h,
            bg=bg,
            highlightthickness=0,
        )
        self.fkey_canvas.pack(fill="x")
        self.fkey_canvas.bind("<Button-1>", self._on_fkey_click)
        self.fkey_canvas.bind("<Motion>", self._on_fkey_motion)
        self.fkey_canvas.bind("<Configure>", lambda e: self._redraw_fkey_bar())

        footer = tk.Frame(self.root, bg=bg, padx=8)
        self.footer = footer
        footer.pack(fill="x", pady=(0, 3))

        credit = tk.Label(
            footer,
            text="JL1LBi",
            bg=bg,
            fg=self._c("credit"),
            font=self.f_small,
            cursor="hand2",
        )
        credit.pack(side="right")
        credit.bind("<Button-1>", lambda e: webbrowser.open(QRZ_URL))
        credit.bind("<Enter>", lambda e: credit.config(fg=self._c("credit_hover")))
        credit.bind("<Leave>", lambda e: credit.config(fg=self._c("credit")))

        self.root.update_idletasks()
        self._redraw_all()

    def _draw_quality_bars(
        self, c: tk.Canvas, x: int, y_bottom: int, level: int, has_mic: bool
    ) -> None:
        bar_w = max(2, self.cw // 3)
        gap = max(1, self.cw // 6)
        heights = [
            max(2, self.lh // 5),
            max(4, self.lh // 3),
            max(6, (self.lh * 2) // 3),
            max(8, self.lh - 3),
        ]
        if level == 0:
            c.create_text(
                x,
                y_bottom - self.lh // 2,
                text="x",
                fill=self._c("red"),
                font=self.f_bold,
                anchor="w",
            )
            return

        for b in range(4):
            bx = x + b * (bar_w + gap)
            bh = heights[b]
            if level < 0:
                col = self._c("dim") if has_mic else self._c("vu_off")
                bh = max(2, self.lh // 6)
            elif b <= level:
                if level == 3:
                    col = self._c("green")
                elif level == 2:
                    col = self._c("yellow")
                else:
                    col = self._c("orange")
            else:
                col = self._c("vu_off")
            c.create_rectangle(
                bx, y_bottom - bh, bx + bar_w, y_bottom, fill=col, outline=""
            )

    def _draw_sparkline(
        self, c: tk.Canvas, x: int, y_bottom: int, hist: deque, max_h: int
    ) -> int:
        n_bars = 10
        bw = max(2, self.sub_cw // 3)
        gap = 1
        total_w = n_bars * (bw + gap)
        vals = list(hist)[-n_bars:]
        pad_left = n_bars - len(vals)
        for i in range(n_bars):
            bx = x + i * (bw + gap)
            if i < pad_left or vals[i - pad_left] is None:
                c.create_rectangle(
                    bx, y_bottom - 2, bx + bw, y_bottom, fill=self._c("vu_off"), outline=""
                )
            else:
                ms = vals[i - pad_left]
                ratio = max(0.15, min(1.0, (ms - 20.0) / 260.0))
                bh = max(2, int(ratio * max_h))
                col = (
                    self._c("green")
                    if ms < 130
                    else (self._c("yellow") if ms < 220 else self._c("orange"))
                )
                c.create_rectangle(
                    bx, y_bottom - bh, bx + bw, y_bottom, fill=col, outline=""
                )
        return total_w

    def _draw_load_bar(
        self, c: tk.Canvas, x: int, y1: int, y2: int, ratio: float, w_bar: int
    ) -> None:
        c.create_rectangle(
            x, y1, x + w_bar, y2, fill=self._c("vu_off"), outline=self._c("border_off")
        )
        fill_w = max(0, min(w_bar - 2, int((w_bar - 2) * ratio)))
        if fill_w > 0:
            col = (
                self._c("orange")
                if ratio > 0.7
                else (self._c("cyan") if ratio > 0.35 else self._c("green"))
            )
            c.create_rectangle(x + 1, y1 + 1, x + 1 + fill_w, y2 - 1, fill=col, outline="")

    def _build_vu_segments(
        self, c: tk.Canvas, x: int, y1: int, y2: int, w_meter: int, segs: int, tag_prefix: str
    ) -> None:
        c.create_rectangle(
            x, y1, x + w_meter, y2, fill=self._c("subhdr_bg"), outline=self._c("border_off")
        )
        gap = 1
        seg_w = max(2, (w_meter - 4 - (segs - 1) * gap) // segs)
        off_col = self._c("vu_off")
        for s in range(segs):
            sx = x + 2 + s * (seg_w + gap)
            if sx + seg_w > x + w_meter - 2:
                break
            c.create_rectangle(
                sx,
                y1 + 2,
                sx + seg_w,
                y2 - 2,
                fill=off_col,
                outline="",
                tags=(f"{tag_prefix}_{s}",),
            )

    def _apply_vu_colors(
        self, c: tk.Canvas, segs: int, tag_prefix: str, db: float, pk: float
    ) -> tuple[int, int]:
        ratio = max(0.0, min(1.0, (db + 60.0) / 60.0))
        pk_idx = (
            int(max(0.0, min(1.0, (pk + 60.0) / 60.0)) * (segs - 1))
            if pk > -59.5
            else -1
        )
        lit = int(ratio * segs)
        c_red = self._c("red")
        c_yel = self._c("yellow")
        c_grn = self._c("green")
        c_off = self._c("vu_off")
        for s in range(segs):
            if s < lit or s == pk_idx:
                col = c_red if s >= int(segs * 0.85) else (c_yel if s >= int(segs * 0.65) else c_grn)
            else:
                col = c_off
            c.itemconfig(f"{tag_prefix}_{s}", fill=col)
        return lit, pk_idx

    def _update_all_vus(self) -> None:
        db = self.engine.audio_mixer.current_db
        pk = self.engine.audio_mixer.peak_db
        segs_m = 16
        lit_m = int(max(0.0, min(1.0, (db + 60.0) / 60.0)) * segs_m)
        pk_m = int(max(0.0, min(1.0, (pk + 60.0) / 60.0)) * (segs_m - 1)) if pk > -59.5 else -1
        if (lit_m, pk_m) != self._master_vu_cache:
            self._master_vu_cache = self._apply_vu_colors(
                self.top_canvas, segs_m, "mvu", db, pk
            )

        segs_p = 12
        off_col = self._c("vu_off")
        for i in range(len(self.pane_canvases)):
            p = self.panes[i]
            is_xlx = p.slug.startswith(XLX_PREFIX)
            if is_xlx or self.global_muted or p.muted or p.status != "RX":
                if is_xlx:
                    db_s = f" {self._t('btn_disabled')}"
                    db_col = self._c("dim")
                elif p.muted or self.global_muted:
                    db_s = f" {self._t('pane_muted')}"
                    db_col = self._c("red")
                else:
                    db_s = "  --dB"
                    db_col = self._c("dim")
                state_key = (0, -1, db_s)
                if state_key != self._pane_vu_cache[i]:
                    self._pane_vu_cache[i] = state_key
                    c = self.pane_canvases[i]
                    for s in range(segs_p):
                        c.itemconfig(f"pvu_{s}", fill=off_col)
                    c.itemconfig("pvu_db", text=db_s, fill=db_col)
            else:
                pdb = self.engine.audio_mixer.slot_db[i]
                ppk = self.engine.audio_mixer.slot_peak_db[i]
                lit_p = int(max(0.0, min(1.0, (pdb + 60.0) / 60.0)) * segs_p)
                pk_p = (
                    int(max(0.0, min(1.0, (ppk + 60.0) / 60.0)) * (segs_p - 1))
                    if ppk > -59.5
                    else -1
                )
                db_s = f"{pdb:4.0f}dB" if pdb > -59.5 else "  --dB"
                state_key = (lit_p, pk_p, db_s)
                if state_key != self._pane_vu_cache[i]:
                    self._pane_vu_cache[i] = state_key
                    c = self.pane_canvases[i]
                    self._apply_vu_colors(c, segs_p, "pvu", pdb, ppk)
                    db_col = (
                        self._c("green")
                        if pdb > -35
                        else (self._c("cyan") if pdb > -59.5 else self._c("dim"))
                    )
                    c.itemconfig("pvu_db", text=db_s, fill=db_col)

    def _update_top_dynamic_only(self) -> None:
        c = self.top_canvas
        now = time.time()

        rx_on = (now - max(self.engine.audio_mixer.last_rx_ts, self._last_rx_seen_ts)) < 0.35
        ws_on = now < self.ws_led_until
        api_on = now < self.api_led_until
        new_leds = (rx_on, ws_on, api_on)
        if new_leds != self._led_states:
            self._led_states = new_leds
            c.itemconfig("led_rx", fill=(self._c("orange") if rx_on else self._c("led_off")))
            c.itemconfig("led_ws", fill=(self._c("green") if ws_on else self._c("led_off")))
            c.itemconfig("led_api", fill=(self._c("cyan") if api_on else self._c("led_off")))

        sec_now = int(now)
        if sec_now != self._last_clock_sec:
            self._last_clock_sec = sec_now
            c.itemconfig("clock_txt", text=self._format_world_clocks())

            vis = self._visible_pane_count()
            total_pkts = sum(p.telemetry.pkts_rx for p in self.panes[:vis])
            total_kbps = sum(p.telemetry.kbps for p in self.panes[:vis] if p.status == "RX")
            c.itemconfig(
                "pkt_txt",
                text=f"{self._t('pkt')}:{total_pkts:,} {self._t('bw')}:{total_kbps:4.1f}k",
            )

            any_talking = any(
                bool(p.active_speakers) and p.status == "RX" for p in self.panes[:vis]
            )
            if any_talking:
                self.last_tx_activity_ts = now
                c.itemconfig("silence_txt", text=self._t("tx_active"), fill=self._c("orange"))
            else:
                idle_s = format_hms(now - self.last_tx_activity_ts)
                c.itemconfig(
                    "silence_txt", text=f"{self._t('silence')} {idle_s}", fill=self._c("muted")
                )

            if self.next_net is not None:
                rem = self.next_net[0] - now
                if rem > 0:
                    c.itemconfig(
                        "next_net_txt",
                        text=f"{self._t('next_net')}:{self.next_net[1][:9]} {format_hms(rem)}",
                    )
                else:
                    c.itemconfig("next_net_txt", text=self._t("next_live"))

            if (sec_now % 60) == 0:
                for i in range(len(self.pane_canvases)):
                    p = self.panes[i]
                    if p.slug != OFF_SLUG:
                        tz_lbl = p.country or "UTC"
                        hhmm = get_local_hhmm(p.country, p.place_slug)
                        self.pane_canvases[i].itemconfig("pane_tz_txt", text=f"{tz_lbl} {hhmm}")

    def _redraw_top_bar(self) -> None:
        c = self.top_canvas
        c.delete("all")
        self.top_hitboxes.clear()
        self._master_vu_cache = (-1, -1)

        cols = 3 if self.layout_mode == "3x2" else 6
        vis = self._visible_pane_count()
        w = max(c.winfo_width(), self.pane_w * cols)
        h = self.top_bar_h

        row1_h = self.row1_h
        row2_h = self.row2_h
        row3_h = self.row3_h

        row1_y = 2 + row1_h // 2
        row2_top = 2 + row1_h + 2
        row2_y = row2_top + row2_h // 2
        row3_top = row2_top + row2_h + 3
        row3_y = row3_top + row3_h // 2

        # === ②④ 左上自局コールサイン表示 ===
        call_disp = self.my_callsign if self.my_callsign else self._t("mycall_empty")
        em_pad = max(18, self.cw * 2)
        em_w = max(self.f_emblem.measure(call_disp) + em_pad * 2, self.cw * 20)
        em_x1, em_y1 = 3, 2
        em_x2, em_y2 = 3 + em_w, row2_top + row2_h - 1
        c.create_rectangle(
            em_x1,
            em_y1,
            em_x2,
            em_y2,
            fill=self._c("emblem_bg"),
            outline=self._c("emblem_border"),
            width=2,
        )
        c.create_rectangle(
            em_x1 + 3,
            em_y1 + 3,
            em_x2 - 3,
            em_y2 - 3,
            outline=self._c("border_off"),
            width=1,
        )
        em_mid_x = (em_x1 + em_x2) // 2
        c.create_text(
            em_mid_x,
            em_y1 + 5,
            text=call_disp,
            fill=self._c("emblem_fg"),
            font=self.f_emblem,
            anchor="n",
        )
        c.create_text(
            em_mid_x,
            em_y2 - 5,
            text=self._t("emblem_sub"),
            fill=self._c("emblem_sub"),
            font=self.f_emblem_sub,
            anchor="s",
        )
        self.top_hitboxes.append((em_x1, em_y1, em_x2, em_y2, "edit_my_call"))

        x_base = em_x2 + max(10, self.cw)

        # === Row 1 ===
        x = x_base
        any_rx = any(p.status == "RX" for p in self.panes[:vis])
        st_color = self._c("green") if any_rx else self._c("muted")
        st_txt = f"{'●' if any_rx else '○'} {self._t('live') if any_rx else self._t('idle')}"

        c.create_text(
            x, row1_y, text=st_txt, fill=st_color, font=self.f_bold, anchor="w"
        )
        x += self.f_bold.measure(st_txt) + max(8, self.cw)

        btn_gap = max(3, self.cw // 2)
        btn_y1 = row1_y - self.lh // 2 - 2
        btn_y2 = row1_y + self.lh // 2 + 2

        def add_btn(
            label: str, action: str, active: bool = False, active_col: Optional[str] = None
        ):
            nonlocal x
            txt = f"[{label}]"
            tw = self.f_main.measure(txt) + max(6, self.cw // 2)
            bg = (active_col or self._c("orange")) if active else self._c("btn_bg")
            fg = self._c("btn_active_fg") if active else self._c("btn_fg")
            c.create_rectangle(
                x, btn_y1, x + tw, btn_y2, fill=bg, outline=self._c("border_off")
            )
            c.create_text(x + tw // 2, row1_y, text=txt, fill=fg, font=self.f_bold)
            self.top_hitboxes.append((x, btn_y1, x + tw, btn_y2, action))
            x += tw + btn_gap

        add_btn(self._t("conn_all"), "conn_all")
        add_btn(self._t("disc_all"), "disc_all")

        mute_lbl = self._t("auto_mute") if self.auto_muted_by_qso1 else self._t("mute_all")
        mute_col = self._c("orange") if self.auto_muted_by_qso1 else self._c("red")
        add_btn(mute_lbl, "mute_all", self.global_muted, mute_col)

        add_btn(
            f"{self._t('watch')}:{len(self.watch_calls)}",
            "watch",
            len(self.watch_calls) > 0,
            self._c("cyan"),
        )
        add_btn(
            f"{self._t('block')}:{len(self.muted_calls)}",
            "block",
            len(self.muted_calls) > 0,
            self._c("red"),
        )
        add_btn(self._t("top"), "top", self.topmost, self._c("orange"))
        add_btn(self._t("tray"), "tray")

        lay_key = f"layout_{self.layout_mode}"
        add_btn(self._t(lay_key), "layout", self.layout_mode == "6x2", self._c("cyan"))

        t_name = THEMES[self.theme_key]["name"].get(self.lang, self.theme_key)
        add_btn(f"{self._t('theme')}:{t_name}", "theme")
        add_btn(f"{self.font_px}px", "font")
        add_btn(self._t("settings_btn"), "lang")

        # 空きスペースの幅に応じて必ず PC時刻（＋可能な範囲でUTC/世界時刻）を表示する
        avail_clk_w = w - x - 10
        chosen_mode = None
        for cand_mode in ("full", "pc_utc_date", "pc_utc", "pc_only"):
            cand_str = self._format_world_clocks(cand_mode)
            if self.f_bold.measure(cand_str) <= avail_clk_w:
                chosen_mode = cand_mode
                break
        if chosen_mode is None:
            chosen_mode = "pc_only"
        self._clock_fmt_mode = chosen_mode
        clk_str = self._format_world_clocks(chosen_mode)
        if avail_clk_w >= self.f_bold.measure("00:00:00"):
            c.create_text(
                w - 4,
                row1_y,
                text=clk_str,
                fill=self._c("cyan"),
                font=self.f_bold,
                anchor="e",
                tags=("clock_txt",),
            )

        # === Row 2 ===
        c.create_rectangle(
            x_base - 2,
            row2_top,
            w - 2,
            row2_top + row2_h,
            fill=self._c("subhdr_bg"),
            outline=self._c("border_off"),
        )
        nx = x_base + 4
        led_r = max(3, self.sub_lh // 3)
        for lbl_key, tag in [("led_rx", "led_rx"), ("led_ws", "led_ws"), ("led_api", "led_api")]:
            lbl = self._t(lbl_key)
            c.create_text(nx, row2_y, text=lbl, fill=self._c("muted"), font=self.f_sub, anchor="w")
            nx += self.f_sub.measure(lbl) + 2
            c.create_oval(
                nx,
                row2_y - led_r,
                nx + led_r * 2,
                row2_y + led_r,
                fill=self._c("led_off"),
                outline=self._c("border_off"),
                tags=(tag,),
            )
            nx += led_r * 2 + max(5, self.sub_cw)

        total_pkts = sum(p.telemetry.pkts_rx for p in self.panes[:vis])
        total_kbps = sum(p.telemetry.kbps for p in self.panes[:vis] if p.status == "RX")
        pkt_str = f"{self._t('pkt')}:{total_pkts:,} {self._t('bw')}:{total_kbps:4.1f}k"
        c.create_text(
            nx,
            row2_y,
            text=pkt_str,
            fill=self._c("txt"),
            font=self.f_sub_bold,
            anchor="w",
            tags=("pkt_txt",),
        )
        nx += (
            max(
                self.f_sub_bold.measure(f"{self._t('pkt')}:000,000 {self._t('bw')}:000.0k"),
                self.f_sub_bold.measure(pkt_str),
            )
            + 8
        )

        c.create_text(nx, row2_y, text="|", fill=self._c("dim"), font=self.f_sub, anchor="w")
        nx += self.sub_cw + 4
        spark_h = max(7, self.sub_lh - 2)
        for nid in NODE_IDS:
            if nx + self.sub_cw * 15 > w - 180:
                break
            ms = self.node_pings.get(nid)
            ms_txt = f"N{nid}:{ms:.0f}ms" if ms is not None else f"N{nid}:--ms"
            ms_col = (
                self._c("muted")
                if ms is None
                else (
                    self._c("green")
                    if ms < 130
                    else (self._c("yellow") if ms < 220 else self._c("orange"))
                )
            )
            c.create_text(nx, row2_y, text=ms_txt, fill=ms_col, font=self.f_sub_bold, anchor="w")
            nx += max(self.f_sub_bold.measure("N2:999ms"), self.f_sub_bold.measure(ms_txt)) + 3
            sw_used = self._draw_sparkline(
                c, nx, row2_y + spark_h // 2, self.node_ping_hist[nid], spark_h
            )
            nx += sw_used + max(6, self.sub_cw)

        now_t = time.time()
        any_talking = any(bool(p.active_speakers) and p.status == "RX" for p in self.panes[:vis])
        sil_txt = (
            self._t("tx_active")
            if any_talking
            else f"{self._t('silence')} {format_hms(now_t - self.last_tx_activity_ts)}"
        )
        sil_col = self._c("orange") if any_talking else self._c("muted")
        c.create_text(
            w - 6,
            row2_y,
            text=sil_txt,
            fill=sil_col,
            font=self.f_sub_bold,
            anchor="e",
            tags=("silence_txt",),
        )
        sil_w = self.f_sub_bold.measure(f"{self._t('silence')} 00:00:00") + 10

        next_txt = ""
        if self.next_net is not None:
            rem = self.next_net[0] - now_t
            if rem > 0:
                next_txt = f"{self._t('next_net')}:{self.next_net[1][:9]} {format_hms(rem)}"
        c.create_text(
            w - 6 - sil_w,
            row2_y,
            text=next_txt,
            fill=self._c("blue"),
            font=self.f_sub,
            anchor="e",
            tags=("next_net_txt",),
        )

        # === Row 3 ===
        c.create_rectangle(
            2,
            row3_top,
            w - 2,
            row3_top + row3_h,
            fill=self._c("subhdr_bg"),
            outline=self._c("border_off"),
        )
        rx = 8
        delta_str = ""
        delta_col = self._c("txt")
        if self.net_user_delta > 0:
            delta_str = f"(▲+{self.net_user_delta})"
            delta_col = self._c("green")
        elif self.net_user_delta < 0:
            delta_str = f"(▼{self.net_user_delta})"
            delta_col = self._c("red")

        w_txt = f"{self._t('world')}:{self.net_total_rooms}{self._t('unit_rm')} {self.net_total_users}{self._t('unit_usr')}"
        c.create_text(rx, row3_y, text=w_txt, fill=self._c("txt"), font=self.f_sub_bold, anchor="w")
        rx += self.f_sub_bold.measure(w_txt) + 2
        if delta_str:
            c.create_text(
                rx, row3_y, text=delta_str, fill=delta_col, font=self.f_sub_bold, anchor="w"
            )
            rx += self.f_sub_bold.measure(delta_str) + 4
        rx += 8

        max_node_u = max(self.net_node_users.values()) if self.net_node_users else 1
        bar_w = max(20, self.sub_cw * 5)
        bar_y1 = row3_top + 4
        bar_y2 = row3_top + row3_h - 4
        for nid in NODE_IDS:
            cnt = self.net_node_users.get(nid, 0)
            lbl = f"N{nid}"
            c.create_text(rx, row3_y, text=lbl, fill=self._c("muted"), font=self.f_sub, anchor="w")
            rx += self.f_sub.measure(lbl) + 3
            self._draw_load_bar(
                c, rx, bar_y1, bar_y2, cnt / max(1, max_node_u), bar_w
            )
            rx += bar_w + 3
            cnt_s = f"{cnt}"
            c.create_text(rx, row3_y, text=cnt_s, fill=self._c("txt"), font=self.f_sub, anchor="w")
            rx += self.f_sub.measure(cnt_s) + max(6, self.sub_cw)

        if self.net_servers_down:
            down_txt = f"{self._t('nodes_down')}:{','.join(str(x) for x in self.net_servers_down)}"
            srv_col = self._c("red")
        else:
            down_txt = self._t("nodes_ok")
            srv_col = self._c("green")
        c.create_text(rx, row3_y, text=down_txt, fill=srv_col, font=self.f_sub_bold, anchor="w")
        rx += self.f_sub_bold.measure(down_txt) + 10

        brg_count = sum(
            1
            for p in self.panes[:vis]
            for info in p.callsigns.values()
            if info.node_kind in ("bridge", "hotspot")
        )
        if brg_count > 0:
            brg_txt = f"[{self._t('brg')}:{brg_count}]"
            c.create_text(rx, row3_y, text=brg_txt, fill=self._c("cyan"), font=self.f_sub_bold, anchor="w")
            rx += self.f_sub_bold.measure(brg_txt) + 10

        sfi = self.space_weather.get("sfi")
        kp = self.space_weather.get("kp")
        a_idx = self.space_weather.get("a")
        sfi_s = f"{self._t('solar')}:{sfi}" if sfi is not None else f"{self._t('solar')}:--"
        kp_s = f"Kp:{kp:.1f}" if kp is not None else "Kp:--"
        a_s = f"A:{a_idx}" if a_idx is not None else "A:--"
        kp_col = (
            self._c("muted")
            if kp is None
            else (self._c("green") if kp < 4 else (self._c("yellow") if kp < 5 else self._c("red")))
        )
        sw_txt = f"{sfi_s} {kp_s} {a_s}"
        c.create_text(rx, row3_y, text=sw_txt, fill=kp_col, font=self.f_sub, anchor="w")
        rx += self.f_sub.measure(sw_txt) + 12

        af_lbl = self._t("master_af")
        c.create_text(rx, row3_y, text=af_lbl, fill=self._c("muted"), font=self.f_sub, anchor="w")
        rx += self.f_sub.measure(af_lbl) + 4
        vu_w = max(90, self.sub_cw * 18)
        if rx + vu_w < w - 10:
            self._build_vu_segments(c, rx, bar_y1, bar_y2, vu_w, 16, "mvu")

        if self.alert_text and time.time() < self.alert_until:
            acol = self._c("yellow") if self.blink_phase else self._c("red")
            c.create_text(
                w - 8,
                row3_y,
                text=self.alert_text,
                fill=acol,
                font=self.f_sub_bold,
                anchor="e",
                tags=("blink_alert",),
            )

        self._update_all_vus()

    def _redraw_fkey_bar(self) -> None:
        c = self.fkey_canvas
        c.delete("all")
        self.fkey_hitboxes.clear()

        cols = 3 if self.layout_mode == "3x2" else 6
        w = max(c.winfo_width(), self.pane_w * cols)
        h = self.fkey_bar_h

        gap_small = 3
        gap_block = max(10, self.sub_cw * 2)
        total_gaps = gap_small * 9 + gap_block * 2
        key_w = max(42, (w - 8 - total_gaps) // 12)

        keys_spec = [
            (1, "fk_1", "f1", False, None),
            (2, "fk_2", "f2", False, None),
            (3, "fk_3", "f3", self.global_muted, self._c("red")),
            (4, "fk_4", "f4", len(self.watch_calls) > 0, self._c("cyan")),
            (5, "fk_5", "f5", len(self.muted_calls) > 0, self._c("red")),
            (6, "fk_6", "f6", self.layout_mode == "6x2", self._c("cyan")),
            (7, "fk_7", "f7", False, None),
            (8, "fk_8", "f8", False, None),
            (9, "fk_9", "f9", self.topmost, self._c("orange")),
            (10, "fk_10", "f10", False, None),
            (11, "fk_11", "f11", self.is_fullscreen, self._c("yellow")),
            (12, "fk_12", "f12", False, None),
        ]

        x = 4
        y1, y2 = 2, h - 2
        y_mid = (y1 + y2) // 2
        tag_w_base = self.f_sub_bold.measure("F12") + 4

        for num, i18n_key, act, is_active, active_col in keys_spec:
            if num in (6, 11):
                x += gap_block - gap_small

            kx1, kx2 = x, x + key_w
            f_txt = f"F{num}"
            tw = min(tag_w_base, max(18, key_w // 3))
            c.create_rectangle(
                kx1, y1, kx1 + tw, y2, fill=self._c("panel_bg"), outline=self._c("border_off")
            )
            c.create_text(
                kx1 + tw // 2, y_mid, text=f_txt, fill=self._c("cyan"), font=self.f_sub_bold
            )

            fill_col = (active_col or self._c("orange")) if is_active else self._c("fkey_bg")
            cutout_col = self._c("btn_active_fg") if is_active else self._c("fkey_fg")
            bx1 = kx1 + tw
            c.create_rectangle(
                bx1, y1, kx2, y2, fill=fill_col, outline=self._c("border_off")
            )

            lbl = self._t(i18n_key)
            avail_chars = max(2, (kx2 - bx1 - 4) // self.sub_cw)
            disp_lbl = lbl[:avail_chars]
            c.create_text(
                (bx1 + kx2) // 2, y_mid, text=disp_lbl, fill=cutout_col, font=self.f_sub_bold
            )

            self.fkey_hitboxes.append((kx1, y1, kx2, y2, act))
            x = kx2 + gap_small

    def _add_inverse_box(self, c, text_id) -> None:
        x1, y1, x2, y2 = c.bbox(text_id)
        on = self.blink_phase
        rect = c.create_rectangle(
            x1 - 2, y1, x2 + 2, y2,
            fill=self._c("orange") if on else "",
            outline="",
            tags=("blink_inv_bg",),
        )
        c.tag_lower(rect, text_id)
        c.itemconfig(text_id, fill=self._c("panel_bg") if on else self._c("orange"))
        c.addtag_withtag("blink_inv_fg", text_id)

    def _turn_view(self, idx: int) -> tuple:
        p = self.panes[idx]
        now = time.time()
        speaking = {
            c: self.active_speaker_starts.get((idx, c), now) for c in p.active_speakers
        }
        return turn_view(p.turns, speaking, now)

    def _redraw_pane(self, idx: int) -> None:
        if idx >= len(self.pane_canvases):
            return
        c = self.pane_canvases[idx]
        c.delete("all")
        self.pane_hitboxes[idx].clear()
        self._pane_vu_cache[idx] = (-1, -1, "")

        p = self.panes[idx]
        is_xlx = p.slug.startswith(XLX_PREFIX)
        w = max(c.winfo_width(), self.pane_w)
        h = max(c.winfo_height(), self.pane_h)

        is_talking = bool(p.active_speakers) and p.status == "RX"

        if is_talking:
            border_col = self._c("border_tx_a") if self.blink_phase else self._c("border_tx_b")
            border_w = 2 if self.font_px < 24 else 3
        elif p.status == "RX":
            border_col = self._c("border_rx")
            border_w = 1
        elif p.status == "WAIT":
            border_col = self._c("border_wait")
            border_w = 1
        elif p.status == "ERR":
            border_col = self._c("border_err")
            border_w = 1
        else:
            border_col = self._c("border_off")
            border_w = 1

        pad = max(5, self.cw // 2)
        hdr_h = self.lh * 3 + self.sub_lh * 4 + 16
        hdr_bg = self._c("hdr_tx_a") if (is_talking and self.blink_phase) else self._c("hdr_bg")
        c.create_rectangle(0, 0, w, hdr_h, fill=hdr_bg, outline="", tags=("blink_hdr",))

        y = 3
        node_badge = f"N{p.node_num}" if p.node_num is not None else "--"
        max_name_chars = max(8, (w - pad * 2) // self.cw - 7)
        rname = p.room_name[:max_name_chars]
        title_txt = f"[{idx + 1}] {rname}"
        c.create_text(
            pad,
            y + self.lh // 2,
            text=title_txt,
            fill=self._c("cyan") if p.slug != OFF_SLUG else self._c("muted"),
            font=self.f_bold,
            anchor="w",
        )
        c.create_text(
            w - pad,
            y + self.lh // 2,
            text=node_badge,
            fill=self._c("blue") if p.node_num is not None else self._c("dim"),
            font=self.f_bold,
            anchor="e",
        )
        self.pane_hitboxes[idx].append((2, y, w - 2, y + self.lh, "pick_room", None))

        y += self.lh
        non_lis_cnt = sum(1 for info in p.callsigns.values() if info.node_kind != "listener")
        up_str = (
            format_hms(time.time() - p.connected_ts)
            if (p.status == "RX" and p.connected_ts > 0)
            else "--:--:--"
        )
        counts_txt = f"{self._t('cs')}:{non_lis_cnt:<2d} {self._t('lis')}:{p.listener_count:<2d} {up_str}"
        c.create_text(
            pad, y + self.lh // 2, text=counts_txt, fill=self._c("txt"), font=self.f_main, anchor="w"
        )

        st_map = {
            "RX": (self._t("st_rx"), self._c("green")),
            "WAIT": (self._t("st_wait"), self._c("yellow")),
            "ERR": (self._t("st_err"), self._c("red")),
            "OFF": (self._t("st_off"), self._c("muted")),
        }
        st_str, st_col = st_map.get(p.status, ("--", self._c("muted")))
        c.create_text(
            w - pad, y + self.lh // 2, text=st_str, fill=st_col, font=self.f_bold, anchor="e"
        )

        y += self.lh
        on_txt = f"[{self._t('btn_on') if p.enabled else self._t('btn_off')}]"
        on_bg = self._c("border_rx") if p.enabled else self._c("btn_bg")
        on_fg = (
            "#FFFFFF"
            if (p.enabled and self.theme_key == "light")
            else (self._c("green") if p.enabled else self._c("muted"))
        )
        on_w = self.f_bold.measure(on_txt) + 4
        c.create_rectangle(
            pad, y + 1, pad + on_w, y + self.lh - 1, fill=on_bg, outline=self._c("border_off")
        )
        c.create_text(
            pad + on_w // 2, y + self.lh // 2, text=on_txt, fill=on_fg, font=self.f_bold
        )
        self.pane_hitboxes[idx].append(
            (pad, y, pad + on_w, y + self.lh, "toggle_enable", None)
        )

        mx = pad + on_w + max(4, self.cw // 2)
        if is_xlx:
            m_txt = f"[{self._t('btn_disabled')}]"
            m_bg = self._c("panel_bg")
            m_fg = self._c("dim")
        else:
            m_txt = f"[{self._t('btn_mute') if p.muted else self._t('btn_snd')}]"
            m_bg = self._c("red") if p.muted else self._c("btn_bg")
            m_fg = self._c("btn_active_fg") if p.muted else self._c("green")
        m_w = self.f_bold.measure(m_txt) + 4
        c.create_rectangle(
            mx, y + 1, mx + m_w, y + self.lh - 1, fill=m_bg, outline=self._c("border_off")
        )
        c.create_text(
            mx + m_w // 2, y + self.lh // 2, text=m_txt, fill=m_fg, font=self.f_bold
        )
        if not is_xlx:
            self.pane_hitboxes[idx].append(
                (mx, y, mx + m_w, y + self.lh, "toggle_mute", None)
            )

        if is_talking:
            avail_tx_chars = max(4, (w - (mx + m_w + pad * 2)) // self.cw - 4)
            tx_call = p.active_speakers[0][:avail_tx_chars]
            tx_id = c.create_text(
                w - pad,
                y + self.lh // 2,
                text=f"{self._t('tx_lbl')}:{tx_call}",
                fill=self._c("orange"),
                font=self.f_bold,
                anchor="e",
            )
            self._add_inverse_box(c, tx_id)

        y += self.lh + 2
        c.create_rectangle(
            1, y, w - 1, y + self.sub_lh * 4 + 6, fill=self._c("subhdr_bg"), outline=""
        )

        own_txt = f"{self._t('own_lbl')}:{p.owner}" if p.owner else (p.kind or "ROOM")
        short_id = p.my_identity.replace("LISTENER-", "") if p.my_identity else "--"
        id_txt = f"{self._t('me_lbl')}:{short_id}"
        tel = p.telemetry
        codec_s = tel.codec_name or "OPUS"
        left_meta = f"{own_txt} | {id_txt} | {codec_s}"
        max_sub_chars = max(20, (w - pad * 2) // self.sub_cw)

        tz_lbl = p.country or "UTC"
        hhmm = get_local_hhmm(p.country, p.place_slug) if p.slug != OFF_SLUG else "--:--"
        tz_str = f"{tz_lbl} {hhmm}"
        tz_w = self.f_sub_bold.measure(tz_str) + 4
        max_meta_l = max(10, (w - pad * 2 - tz_w) // self.sub_cw)
        c.create_text(
            pad,
            y + self.sub_lh // 2,
            text=left_meta[:max_meta_l],
            fill=self._c("muted"),
            font=self.f_sub,
            anchor="w",
        )
        c.create_text(
            w - pad,
            y + self.sub_lh // 2,
            text=tz_str,
            fill=self._c("cyan") if p.slug != OFF_SLUG else self._c("dim"),
            font=self.f_sub_bold,
            anchor="e",
            tags=("pane_tz_txt",),
        )

        y += self.sub_lh
        rtt_s = (
            f"{self._t('rtt_lbl')}:{tel.rtt_ms:.0f}ms"
            if tel.rtt_ms is not None
            else f"{self._t('rtt_lbl')}:--ms"
        )
        jit_s = (
            f"{self._t('jit_lbl')}:{tel.jitter_ms:.1f}ms"
            if tel.jitter_ms is not None
            else f"{self._t('jit_lbl')}:--ms"
        )
        los_s = (
            f"{self._t('loss_lbl')}:{tel.loss_pct:.1f}%"
            if tel.loss_pct is not None
            else f"{self._t('loss_lbl')}:--%"
        )
        tel_line1 = f"{tel.kbps:4.1f}k {rtt_s} {jit_s} {los_s}"
        tel_col1 = self._c("green") if (p.status == "RX" and tel.kbps > 0.5) else self._c("muted")
        c.create_text(
            pad,
            y + self.sub_lh // 2,
            text=tel_line1[:max_sub_chars],
            fill=tel_col1,
            font=self.f_sub,
            anchor="w",
        )

        y += self.sub_lh
        jb_s = (
            f"{self._t('jb_lbl')}:{tel.jb_delay_ms:.0f}ms"
            if tel.jb_delay_ms is not None
            else f"{self._t('jb_lbl')}:--ms"
        )
        plc_s = (
            f"{self._t('plc_lbl')}:{tel.plc_pct:.1f}%"
            if tel.plc_pct is not None
            else f"{self._t('plc_lbl')}:--%"
        )
        ice_s = f"{tel.ice_proto}/{tel.ice_type}" if tel.ice_proto != "--" else "--"
        cipher_s = tel.srtp_cipher[:11] if tel.srtp_cipher else ""
        tel_line2 = f"{jb_s} {plc_s} {ice_s} {cipher_s}".strip()
        c.create_text(
            pad,
            y + self.sub_lh // 2,
            text=tel_line2[:max_sub_chars],
            fill=self._c("muted"),
            font=self.f_sub,
            anchor="w",
        )

        y += self.sub_lh + 1
        paf_lbl = self._t("pane_af")
        c.create_text(
            pad, y + self.sub_lh // 2, text=paf_lbl, fill=self._c("muted"), font=self.f_sub, anchor="w"
        )
        lbl_w = self.f_sub.measure(paf_lbl) + 3
        db_w = self.f_sub.measure(" -60dB") + 2
        pvu_x = pad + lbl_w
        pvu_w = max(40, w - pad * 2 - lbl_w - db_w - 2)
        self._build_vu_segments(c, pvu_x, y + 1, y + self.sub_lh - 1, pvu_w, 12, "pvu")
        c.create_text(
            w - pad,
            y + self.sub_lh // 2,
            text="  --dB",
            fill=self._c("dim"),
            font=self.f_sub,
            anchor="e",
            tags=("pvu_db",),
        )

        c.create_line(0, hdr_h, w, hdr_h, fill=border_col, tags=("blink_border_line",))

        footer_h = self.lh + max(6, self.font_px // 3)
        footer_top = h - footer_h
        prev_call, prev_ago, pair = p.turn_sig = self._turn_view(idx)
        list_top = hdr_h + 3 + self.lh
        list_bottom = footer_top - 2
        if pair:
            c.create_text(
                w // 2,
                hdr_h + 3 + self.lh // 2,
                text=f"{pair[0]}  ⇄  {pair[1]}"[: max(8, w // self.cw - 2)],
                fill=self._c("cyan"),
                font=self.f_bold,
            )
        c.create_line(4, list_top - 1, w - 4, list_top - 1, fill=self._c("border_off"))

        kind_order = {"normal": 0, "hotspot": 1, "bridge": 2, "listener": 3}
        sorted_calls = sorted(
            p.callsigns.values(),
            key=lambda info: (
                0 if is_call_matched(info.identity, self.watch_calls) else 1,
                0 if info.is_speaking else 1,
                0 if info.identity == prev_call else 1,
                kind_order.get(info.node_kind, 2),
                0 if info.mic_unmuted else (1 if info.has_mic else 2),
                info.identity,
            ),
        )

        visible_rows = max(1, (list_bottom - list_top) // self.lh)
        max_scroll = max(0, len(sorted_calls) - visible_rows)
        if p.scroll_offset > max_scroll:
            p.scroll_offset = max_scroll

        bar_w = max(2, self.cw // 3)
        gap = max(1, self.cw // 6)
        bar_x = w - (bar_w + gap) * 4 - pad

        stat_w = self.f_sub.measure("999分") + 3
        stat_right = bar_x - 3

        ggl_w = self.f_sub.measure("Google") + 2
        ggl_x2 = stat_right - stat_w - 3
        ggl_x1 = ggl_x2 - ggl_w

        qrz_w = self.f_sub.measure("QRZ") + 2
        qrz_x2 = ggl_x1 - max(4, self.sub_cw // 2)
        qrz_x1 = qrz_x2 - qrz_w

        now_ts = time.time()
        for row_i, info in enumerate(
            sorted_calls[p.scroll_offset : p.scroll_offset + visible_rows]
        ):
            ry = list_top + row_i * self.lh
            is_watch = is_call_matched(info.identity, self.watch_calls)
            is_blk = is_call_matched(info.identity, self.muted_calls)
            is_thin = info.node_kind in ("listener", "bridge", "hotspot")
            is_live_tx = info.is_speaking and not is_xlx
            is_prev = info.identity == prev_call and not is_live_tx

            if is_live_tx:
                row_bg = self._c("row_tx_a") if self.blink_phase else self._c("row_tx_b")
                c.create_rectangle(
                    2, ry, w - 2, ry + self.lh, fill=row_bg, outline="", tags=("blink_row_bg",)
                )
            elif is_blk:
                c.create_rectangle(
                    2, ry, w - 2, ry + self.lh, fill=self._c("row_muted"), outline=""
                )
            elif is_watch:
                c.create_rectangle(
                    2, ry, w - 2, ry + self.lh, fill=self._c("row_watch"), outline=""
                )

            if is_blk:
                c.create_text(
                    pad,
                    ry + self.lh // 2,
                    text=self._t("mark_blk"),
                    fill=self._c("red"),
                    font=self.f_bold,
                    anchor="w",
                )
            elif is_live_tx:
                tx_fg = "#FFFFFF" if (self.blink_phase and self.theme_key != "light") else self._c("orange")
                c.create_text(
                    pad,
                    ry + self.lh // 2,
                    text=self._t("mark_tx"),
                    fill=tx_fg,
                    font=self.f_bold,
                    anchor="w",
                    tags=("blink_row_tx",),
                )
            elif is_prev:
                c.create_text(
                    pad,
                    ry + self.lh // 2,
                    text="↔" if pair and info.identity in pair else "←",
                    fill=self._c("cyan"),
                    font=self.f_bold,
                    anchor="w",
                )
            elif info.node_kind == "listener":
                c.create_text(
                    pad,
                    ry + self.lh // 2,
                    text="・",
                    fill=self._c("dim"),
                    font=self.f_main,
                    anchor="w",
                )
            elif info.mic_unmuted:
                c.create_text(
                    pad,
                    ry + self.lh // 2,
                    text=self._t("mark_mic_open"),
                    fill=self._c("dim") if is_thin else self._c("green"),
                    font=self.f_main if is_thin else self.f_bold,
                    anchor="w",
                )
            elif info.has_mic:
                c.create_text(
                    pad,
                    ry + self.lh // 2,
                    text=self._t("mark_mic_close"),
                    fill=self._c("dim") if is_thin else self._c("yellow"),
                    font=self.f_main,
                    anchor="w",
                )
            else:
                c.create_text(
                    pad,
                    ry + self.lh // 2,
                    text="..",
                    fill=self._c("dim"),
                    font=self.f_main,
                    anchor="w",
                )

            call_x = pad + self.cw * 2 + max(4, self.cw // 2)
            kind_tag = ""
            if info.node_kind == "listener":
                kind_tag = f"[{self._t('tag_lis')}]"
            elif info.node_kind == "bridge":
                kind_tag = f"[{self._t('tag_brg')}]"
            elif info.node_kind == "hotspot":
                kind_tag = f"[{self._t('tag_hs')}]"
            if is_blk:
                kind_tag = f"{kind_tag}[{self._t('tag_blk')}]"
            if info.tag:
                kind_tag = f"{kind_tag}[{info.tag}]"

            if info.node_kind == "listener":
                max_c = max(6, (stat_right - stat_w - call_x - 4) // self.cw)
                disp = f"{info.identity} {kind_tag}"[:max_c]
                c.create_text(
                    call_x,
                    ry + self.lh // 2,
                    text=disp,
                    fill=self._c("dim"),
                    font=self.f_sub,
                    anchor="w",
                )
            else:
                tag_w = (self.f_sub.measure(kind_tag) + 3) if kind_tag else 0
                avail_px = qrz_x1 - call_x - max(4, self.cw // 2)
                if info.tag:
                    max_call_chars = max(5, avail_px // self.cw)
                    call_str = info.identity[:max_call_chars]
                    if self.f_bold.measure(call_str) + 3 + tag_w > avail_px:
                        kind_tag = ""
                else:
                    max_call_chars = max(5, (avail_px - tag_w) // self.cw)
                    call_str = info.identity[:max_call_chars]
                if is_blk:
                    call_col = self._c("red")
                elif is_live_tx:
                    call_col = self._c("orange")
                elif is_watch:
                    call_col = self._c("cyan")
                elif is_xlx and info.is_speaking:
                    call_col = self._c("txt")
                elif is_thin:
                    call_col = self._c("dim")
                elif is_prev:
                    call_col = self._c("txt")
                elif prev_call or p.active_speakers:
                    call_col = self._c("muted")
                elif info.has_mic:
                    call_col = self._c("txt")
                else:
                    call_col = self._c("muted")

                call_id = c.create_text(
                    call_x,
                    ry + self.lh // 2,
                    text=call_str,
                    fill=call_col,
                    font=(self.f_bold if (is_live_tx or is_watch) else self.f_main),
                    anchor="w",
                )
                if is_live_tx and not is_blk:
                    self._add_inverse_box(c, call_id)
                if kind_tag:
                    used_w = (self.f_bold if (is_live_tx or is_watch) else self.f_main).measure(call_str) + 3
                    c.create_text(
                        call_x + used_w,
                        ry + self.lh // 2,
                        text=kind_tag,
                        fill=(self._c("red") if is_blk else self._c("dim")),
                        font=self.f_sub,
                        anchor="w",
                    )

                self.pane_hitboxes[idx].append(
                    (2, ry, qrz_x1 - 2, ry + self.lh, "toggle_watch", info.identity)
                )

                c.create_text(
                    (qrz_x1 + qrz_x2) // 2,
                    ry + self.lh // 2,
                    text="QRZ",
                    fill=self._c("link_qrz"),
                    font=self.f_link,
                )
                self.pane_hitboxes[idx].append(
                    (qrz_x1, ry, qrz_x2, ry + self.lh, "open_qrz", (info.identity, info.node_kind))
                )

                c.create_text(
                    (ggl_x1 + ggl_x2) // 2,
                    ry + self.lh // 2,
                    text="Google",
                    fill=self._c("link_ggl"),
                    font=self.f_link,
                )
                self.pane_hitboxes[idx].append(
                    (ggl_x1, ry, ggl_x2, ry + self.lh, "open_google", (info.identity, info.node_kind))
                )

            stay_str = format_duration_short(now_ts - info.joined_ts, self.lang)
            if info.tx_count > 0:
                tx_tag = (
                    f"{info.tx_count}{self._t('unit_times')}"
                    if self.lang == "ja"
                    else f"{self._t('unit_times')}{info.tx_count}"
                )
            else:
                tx_tag = stay_str
            if is_prev:
                tx_tag = f"{prev_ago}秒" if self.lang == "ja" else f"{prev_ago}s"
            c.create_text(
                stat_right,
                ry + self.lh // 2,
                text=tx_tag,
                fill=self._c("orange") if info.tx_count > 0 else self._c("dim"),
                font=self.f_sub,
                anchor="e",
            )

            self._draw_quality_bars(
                c, bar_x, ry + self.lh - 2, info.quality_level, info.has_mic
            )

        if max_scroll > 0:
            avail_h = max(10, list_bottom - list_top)
            sb_h = max(10, int(avail_h * (visible_rows / len(sorted_calls))))
            sb_y = list_top + int((avail_h - sb_h) * (p.scroll_offset / max_scroll))
            c.create_rectangle(w - 3, sb_y, w - 1, sb_y + sb_h, fill=self._c("muted"), outline="")

        c.create_rectangle(0, footer_top, w, h, fill=self._c("hdr_bg"), outline="")
        c.create_line(0, footer_top, w, footer_top, fill=self._c("border_off"))

        room_active = p.slug != OFF_SLUG
        btn_bg = self._c("btn_bg") if room_active else self._c("panel_bg")
        btn_fg = self._c("cyan") if room_active else self._c("muted")
        c.create_rectangle(
            4, footer_top + 2, w - 4, h - 3, fill=btn_bg, outline=self._c("border_off")
        )
        btn_lbl = "DASH BOARD WEB" if is_xlx else self._t("go_room")
        c.create_text(
            w // 2,
            footer_top + footer_h // 2,
            text=f"[ {btn_lbl} ]",
            fill=btn_fg,
            font=self.f_bold,
        )
        if room_active:
            self.pane_hitboxes[idx].append(
                (4, footer_top + 2, w - 4, h - 3, "go_this_room", (p.room_name, p.slug))
            )

        for bw in range(border_w):
            c.create_rectangle(
                bw, bw, w - 1 - bw, h - 1 - bw, outline=border_col, tags=("blink_border",)
            )

        self._update_all_vus()

    def _show_update_banner(self) -> None:
        if not self.update_info:
            return
        tag, _url = self.update_info
        if self.update_banner is None:
            self.update_banner = tk.Label(
                self.footer,
                bg=self._c("yellow"),
                fg=self._c("btn_active_fg"),
                font=self.f_sub_bold,
                cursor="hand2",
                pady=1,
                padx=8,
            )
            self.update_banner.bind(
                "<Button-1>", lambda e: webbrowser.open(self.update_info[1])
            )
            self.update_banner.bind(
                "<Enter>", lambda e: self.update_banner.config(bg=self._c("orange"))
            )
            self.update_banner.bind(
                "<Leave>", lambda e: self.update_banner.config(bg=self._c("yellow"))
            )
            self.update_banner.pack(side="left", fill="x", expand=True, padx=(0, 10))

        if self.lang == "ja":
            msg = f"バージョンアップがあります。クリックしてGithubへ ({tag} / 現在 {APP_VERSION})"
        elif self.lang == "fr":
            msg = f"Mise à jour disponible ({tag}) — Cliquer pour GitHub"
        else:
            msg = f"Update available ({tag}) — Click to open GitHub"
        self.update_banner.config(text=msg)

    def _toggle_action_pane(self) -> None:
        self.show_action = not self.show_action
        self._build_ui()

    def _on_action_wheel(self, e) -> None:
        step = -1 if e.delta > 0 else 1
        if e.y >= self.action_split:
            self.otn_scroll = max(0, self.otn_scroll + step)
        else:
            self.action_scroll = max(0, self.action_scroll + step)
        self._redraw_action()

    def _fit_text(self, text: str, max_px: int) -> str:
        if self.f_main.measure(text) <= max_px:
            return text
        while text and self.f_main.measure(text + "…") > max_px:
            text = text[:-1]
        return text + "…"

    def _otn_label(self, room: dict) -> str:
        proto, ident = room.get("protocol"), str(room.get("identifier"))
        for pl in (self.action_data or {}).get("places") or []:
            if pl.get("network") == proto and str(pl.get("id")) == ident:
                if proto != "dmr" or pl.get("sub") == room.get("network"):
                    return sanitize_tui_text(str(pl.get("label") or ident))
        if proto == "beacon":
            for r in self.catalog:
                if r.get("slug") == ident:
                    return sanitize_tui_text(str(r.get("name") or ident))
        if proto == "dmr":
            return f"TG {ident} ({room.get('network') or '?'})"
        return sanitize_tui_text(ident)

    def _draw_otn(self, c, top: int, w: int, h: int) -> None:
        lh = self.lh
        now = time.time()

        def text(x, y, s, color, anchor="w", font=None):
            c.create_text(
                x, y, text=s, fill=self._c(color), font=font or self.f_main, anchor=anchor
            )

        c.create_rectangle(1, top, w - 2, top + lh, fill=self._c("hdr_bg"), outline="")
        text(6, top + lh // 2, "LAST HEARD (QSO ONE)", "cyan", font=self.f_bold)
        y = top + lh + 4 + lh // 2
        if self.otn_state:
            text(6, y, self.otn_state, "yellow")
            y += lh

        items = []
        for r in self.otn_rooms.values():
            passed = now - r["recv"]
            on = bool(r.get("on"))
            sec = (r.get("on_s", 0) if on else r.get("ago_s", 0)) + passed
            if on or sec < OTN_KEEP_SEC:
                items.append((not on, sec, r))
        items.sort(key=lambda t: (t[0], t[1]))

        rows = max(1, int((h - y + lh // 2) // lh))
        self.otn_scroll = min(self.otn_scroll, max(0, len(items) - rows))
        for off, sec, r in items[self.otn_scroll : self.otn_scroll + rows]:
            sec = int(sec)
            age = f"{sec // 60}:{sec % 60:02d}"
            if not off:
                age = "TX " + age
            proto = r.get("protocol")
            net = ACTION_NET_NAMES.get(proto, str(proto))
            avail = w - 18 - self.f_main.measure(age)
            line = f"{net[:6]:<6s} {self._otn_label(r)}"
            text(6, y, self._fit_text(line, avail), "txt" if off else "green")
            text(w - 6, y, age, "muted" if off else "green", "e")
            y += lh

    def _redraw_action(self) -> None:
        c = self.action_canvas
        if c is None:
            return
        c.delete("all")
        w = max(c.winfo_width(), 200)
        h = max(c.winfo_height(), 100)
        lh = self.lh

        def text(x, y, s, color, anchor="w", font=None):
            c.create_text(
                x, y, text=s, fill=self._c(color), font=font or self.f_main, anchor=anchor
            )

        c.create_rectangle(0, 0, w - 1, h - 1, outline=self._c("border_off"))
        c.create_rectangle(1, 1, w - 2, lh + 2, fill=self._c("hdr_bg"), outline="")
        text(6, lh // 2 + 1, "WHERE THE ACTION IS", "cyan", font=self.f_bold)

        self.action_split = int(h * 0.55)
        self._draw_otn(c, self.action_split, w, h)

        data = self.action_data
        y = lh + 4 + lh // 2
        if data is None:
            msg = "取得不可（60秒後に再試行）" if self.action_error else "取得中…"
            text(6, y, msg, "muted")
            return

        try:
            stamp = datetime.fromisoformat(
                data["computed_at"].replace("Z", "+00:00")
            ).astimezone().strftime("%H:%M")
        except Exception:
            stamp = "--:--"
        old = self.action_error or data.get("stale")
        text(6, y, f"ON AIR {data.get('on_air', '?')}", "orange", font=self.f_bold)
        text(w - 6, y, f"{stamp}{' 古い' if old else ''}", "yellow" if old else "muted", "e")
        y += lh

        nets = data.get("networks") or []
        for i, n in enumerate(nets):
            x = 6 if i % 2 == 0 else w // 2 + 4
            name = ACTION_NET_NAMES.get(n.get("network"), str(n.get("network")))
            text(x, y, name, "muted")
            text(x + w // 2 - 14, y, str(n.get("count", "")), "txt", "e")
            if i % 2 == 1 or i == len(nets) - 1:
                y += lh

        c.create_line(4, y - lh // 2 + 2, w - 4, y - lh // 2 + 2, fill=self._c("border_off"))
        y += 6

        places = data.get("places") or []
        rows = max(0, int((self.action_split - y + lh // 2) // lh))
        self.action_scroll = min(self.action_scroll, max(0, len(places) - rows))
        for pl in places[self.action_scroll : self.action_scroll + rows]:
            net = ACTION_NET_NAMES.get(pl.get("network"), str(pl.get("network")))
            label = sanitize_tui_text(str(pl.get("label") or pl.get("id") or "?"))
            count = str(pl.get("count", ""))
            col = "green" if pl.get("network") == "beacon" else "txt"
            head = f"{net[:6]:<6s} "
            avail = w - 18 - self.f_main.measure(count)
            text(6, y, self._fit_text(head + label, avail), col)
            text(w - 6, y, count, "orange", "e")
            y += lh

    def _redraw_last_heard(self) -> None:
        c = self.lh_canvas
        c.delete("all")
        w = max(c.winfo_width(), 200)
        visible = self.lh_visible_rows
        h = self.lh * (visible + 1) + 8

        c.create_rectangle(0, 0, w - 1, h - 1, outline=self._c("border_off"))
        c.create_rectangle(1, 1, w - 2, self.lh + 2, fill=self._c("hdr_bg"), outline="")
        c.create_text(
            6,
            self.lh // 2 + 1,
            text=self._t("last_heard"),
            fill=self._c("cyan"),
            font=self.f_bold,
            anchor="w",
        )

        max_s = max(0, len(self.last_heard) - visible)
        if self.lh_scroll > max_s:
            self.lh_scroll = max_s

        y = self.lh + 4
        for item in self.last_heard[self.lh_scroll : self.lh_scroll + visible]:
            is_watch = is_call_matched(item["call"], self.watch_calls)
            dur_s = item.get("dur", "")
            dur_disp = self._t("tx_now") if dur_s == "LIVE" else dur_s
            mute_tag = f" {self._t('mute_tag')}" if item["muted"] else ""
            ch_str = self._t("ch_fmt").format(item["pane"] + 1)
            line = (
                f"{item['time']} | {ch_str}:{item['room']:<12s} | "
                f"{item['call']:<11s} | {dur_disp:>5s}{mute_tag}"
            )
            col = (
                self._c("orange")
                if dur_s == "LIVE"
                else (self._c("cyan") if is_watch else self._c("txt"))
            )
            c.create_text(
                6,
                y + self.lh // 2,
                text=line,
                fill=col,
                font=(self.f_bold if (is_watch or dur_s == "LIVE") else self.f_main),
                anchor="w",
            )
            y += self.lh

    def _redraw_event_log(self) -> None:
        c = self.ev_canvas
        c.delete("all")
        w = max(c.winfo_width(), 200)
        visible = self.lh_visible_rows
        h = self.lh * (visible + 1) + 8

        c.create_rectangle(0, 0, w - 1, h - 1, outline=self._c("border_off"))
        c.create_rectangle(1, 1, w - 2, self.lh + 2, fill=self._c("hdr_bg"), outline="")
        c.create_text(
            6,
            self.lh // 2 + 1,
            text=self._t("event_log"),
            fill=self._c("green"),
            font=self.f_bold,
            anchor="w",
        )

        max_s = max(0, len(self.event_logs) - visible)
        if self.ev_scroll > max_s:
            self.ev_scroll = max_s

        y = self.lh + 4
        for line in self.event_logs[self.ev_scroll : self.ev_scroll + visible]:
            if "モニター" in line or "MONITOR" in line or "MONITEUR" in line or "ALERT" in line:
                col = self._c("yellow")
            elif "UIA:" in line:
                col = self._c("cyan")
            elif "入室" in line or "JOIN" in line or "ENTRÉE" in line:
                col = self._c("green")
            else:
                col = self._c("muted")
            c.create_text(
                6, y + self.lh // 2, text=line, fill=col, font=self.f_main, anchor="w"
            )
            y += self.lh

    def _push_event_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.event_logs.insert(0, f"{ts} | {msg}")
        self.event_logs = self.event_logs[:120]

    def _redraw_all(self) -> None:
        self._redraw_top_bar()
        for i in range(len(self.pane_canvases)):
            self._redraw_pane(i)
        self._redraw_last_heard()
        self._redraw_event_log()
        self._redraw_fkey_bar()
        self._redraw_action()
        self._show_update_banner()

    def _tick_blink(self) -> None:
        if self._closing:
            return
        self.blink_phase = not self.blink_phase

        if self.alert_text:
            if time.time() < self.alert_until:
                self.top_canvas.itemconfig(
                    "blink_alert", fill=(self._c("yellow") if self.blink_phase else self._c("red"))
                )
            else:
                self.alert_text = ""
                self.top_canvas.delete("blink_alert")

        for i in range(len(self.pane_canvases)):
            p = self.panes[i]
            if p.active_speakers and p.status == "RX":
                c = self.pane_canvases[i]
                bcol = self._c("border_tx_a") if self.blink_phase else self._c("border_tx_b")
                c.itemconfig("blink_border", outline=bcol)
                c.itemconfig("blink_border_line", fill=bcol)
                c.itemconfig(
                    "blink_hdr",
                    fill=(self._c("hdr_tx_a") if self.blink_phase else self._c("hdr_bg")),
                )
                c.itemconfig(
                    "blink_inv_bg",
                    fill=(self._c("orange") if self.blink_phase else ""),
                )
                c.itemconfig(
                    "blink_inv_fg",
                    fill=(self._c("panel_bg") if self.blink_phase else self._c("orange")),
                )
                c.itemconfig(
                    "blink_row_bg",
                    fill=(self._c("row_tx_a") if self.blink_phase else self._c("row_tx_b")),
                )
                tx_fg = "#FFFFFF" if (self.blink_phase and self.theme_key != "light") else self._c("orange")
                c.itemconfig("blink_row_tx", fill=tx_fg)

        self.root.after(220, self._tick_blink)

    # --- 自局コールサイン設定 ---
    def _prompt_initial_callsign(self) -> None:
        # 初回起動ウィザード: ①言語選択（3言語同時表示）→ ②コールサイン入力
        # 既存ユーザー（callsign_prompted=True / my_callsign設定済み）では呼ばれない。
        if getattr(self, "_wizard_running", False):
            return
        self._wizard_running = True
        try:
            chosen = self._wizard_choose_language()
            # 閉じるボタンで閉じられた場合は日本語をデフォルトとする
            self.lang = chosen if chosen in I18N else "ja"
            self.callsign_prompted = True
            res = simpledialog.askstring(
                self._t("wizard_title"),
                self._t("wizard_callsign_prompt"),
                initialvalue=self.my_callsign,
                parent=self.root,
            )
            if res is not None:
                self.my_callsign = res.strip().upper()
            # 空入力・キャンセルでも既存挙動どおり prompted=True で保存し、毎回出さない
            self._save_cfg()
            self._redraw_all()
            self._update_tray_menu()
        finally:
            self._wizard_running = False

    def _wizard_choose_language(self) -> Optional[str]:
        """言語選択ダイアログ。3言語を同時表示し、選んだ言語コードを返す。
        閉じるボタンで閉じられた場合は None を返す（呼び出し側で日本語扱い）。"""
        result: dict = {"lang": None}
        dlg = tk.Toplevel(self.root)
        dlg.title("QSO One Beacon Dashboard PRO")
        dlg.resizable(False, False)
        dlg.transient(self.root)
        bg = self._c("panel_bg")
        dlg.configure(bg=bg)

        def pick(code: str) -> None:
            result["lang"] = code
            dlg.destroy()

        for code in LANG_ORDER:
            tk.Label(
                dlg,
                text=I18N[code]["wizard_welcome"],
                bg=bg,
                fg=self._c("txt"),
                font=self.f_main,
                padx=18,
                pady=4,
            ).pack(anchor="w")
        btn_row = tk.Frame(dlg, bg=bg)
        btn_row.pack(padx=18, pady=(10, 16))
        for code, label in (("ja", "日本語"), ("en", "English"), ("fr", "Français")):
            tk.Button(
                btn_row,
                text=label,
                font=self.f_bold,
                width=12,
                command=lambda c=code: pick(c),
            ).pack(side="left", padx=6)

        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.update_idletasks()
        # 親ウィンドウの中央に配置
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - dlg.winfo_width()) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - dlg.winfo_height()) // 2)
        dlg.geometry(f"+{x}+{y}")
        dlg.grab_set()
        dlg.focus_set()
        self.root.wait_window(dlg)
        return result["lang"]

    def _edit_my_callsign(self) -> None:
        res = simpledialog.askstring(
            self._t("mycall_title"),
            self._t("mycall_prompt"),
            initialvalue=self.my_callsign,
            parent=self.root,
        )
        if res is not None:
            self.my_callsign = res.strip().upper()
            self.callsign_prompted = True
            self._save_cfg()
            self._redraw_top_bar()
        else:
            self._save_cfg()

    # --- フルスクリーン操作 (F11 / Esc) ---
    def _toggle_fullscreen(self) -> None:
        self.is_fullscreen = not self.is_fullscreen
        self.root.attributes("-fullscreen", self.is_fullscreen)
        if not self.is_fullscreen:
            self.root.geometry("")
        self.root.attributes("-topmost", self.topmost)
        self._redraw_fkey_bar()

    def _exit_fullscreen(self) -> None:
        if self.is_fullscreen:
            self.is_fullscreen = False
            self.root.attributes("-fullscreen", False)
            self.root.geometry("")
            self.root.attributes("-topmost", self.topmost)
            self._redraw_fkey_bar()

    # --- マウス操作 ---
    def _on_top_motion(self, e) -> None:
        hit = any(
            x1 <= e.x <= x2 and y1 <= e.y <= y2 for x1, y1, x2, y2, _ in self.top_hitboxes
        )
        self.top_canvas.config(cursor=("hand2" if hit else ""))

    def _on_fkey_motion(self, e) -> None:
        hit = any(
            x1 <= e.x <= x2 and y1 <= e.y <= y2 for x1, y1, x2, y2, _ in self.fkey_hitboxes
        )
        self.fkey_canvas.config(cursor=("hand2" if hit else ""))

    def _on_pane_motion(self, idx: int, x: int, y: int) -> None:
        hit = any(
            x1 <= x <= x2 and y1 <= y <= y2
            for x1, y1, x2, y2, _, _ in self.pane_hitboxes[idx]
        )
        self.pane_canvases[idx].config(cursor=("hand2" if hit else ""))

    def _on_top_click(self, e) -> None:
        for x1, y1, x2, y2, action in self.top_hitboxes:
            if x1 <= e.x <= x2 and y1 <= e.y <= y2:
                if action == "edit_my_call":
                    self._edit_my_callsign()
                elif action == "conn_all":
                    self._connect_all()
                elif action == "disc_all":
                    self._disconnect_all()
                elif action == "mute_all":
                    self._toggle_global_mute(manual=True)
                elif action == "watch":
                    self._edit_watch_calls()
                elif action == "block":
                    self._edit_muted_calls()
                elif action == "top":
                    self._toggle_topmost()
                elif action == "tray":
                    self.root.withdraw()
                elif action == "layout":
                    self._show_layout_menu(x1, y2)
                elif action == "theme":
                    self._show_theme_menu(x1, y2)
                elif action == "font":
                    self._show_font_menu(x1, y2)
                elif action == "lang":
                    self._toggle_settings()
                break

    def _on_fkey_click(self, e) -> None:
        for x1, y1, x2, y2, act in self.fkey_hitboxes:
            if x1 <= e.x <= x2 and y1 <= e.y <= y2:
                if act == "f1":
                    self._connect_all()
                elif act == "f2":
                    self._disconnect_all()
                elif act == "f3":
                    self._toggle_global_mute(manual=True)
                elif act == "f4":
                    self._edit_watch_calls()
                elif act == "f5":
                    self._edit_muted_calls()
                elif act == "f6":
                    self._cycle_layout_mode()
                elif act == "f7":
                    self._step_font_px(1)
                elif act == "f8":
                    self._show_theme_menu(x1, y1 - 240, from_canvas=self.fkey_canvas)
                elif act == "f9":
                    self._toggle_topmost()
                elif act == "f10":
                    self.root.withdraw()
                elif act == "f11":
                    self._toggle_fullscreen()
                elif act == "f12":
                    self._toggle_settings()
                break

    def _on_pane_click(self, idx: int, x: int, y: int) -> None:
        for x1, y1, x2, y2, action, payload in self.pane_hitboxes[idx]:
            if x1 <= x <= x2 and y1 <= y <= y2:
                if action == "pick_room":
                    self._show_room_menu(idx)
                elif action == "toggle_enable":
                    self._toggle_pane_enable(idx)
                elif action == "toggle_mute":
                    self._toggle_pane_mute(idx)
                elif action == "toggle_watch":
                    self._toggle_watch_call(payload)
                elif action == "open_qrz":
                    ident, nkind = payload
                    open_qrz(ident, nkind)
                elif action == "open_google":
                    ident, nkind = payload
                    open_google_search(ident, nkind)
                elif action == "go_this_room":
                    rname, slug = payload
                    self._trigger_go_this_room(rname, slug)
                break

    def _on_pane_right_click(self, idx: int, x: int, y: int) -> None:
        for x1, y1, x2, y2, action, payload in self.pane_hitboxes[idx]:
            if action == "toggle_watch" and x1 <= x <= x2 and y1 <= y <= y2:
                self._toggle_muted_call(payload)
                break

    def _trigger_go_this_room(self, room_name: str, slug: str) -> None:
        if slug.startswith(XLX_PREFIX):
            webbrowser.open(get_room_web_url(slug))
            return
        if self._qso1_watch_stop is not None:
            self._qso1_watch_stop.set()
        stop_ev = threading.Event()
        self._qso1_watch_stop = stop_ev

        def log_cb(msg: str) -> None:
            self.ui_queue.put(("log_msg", msg))

        def on_entered_cb() -> None:
            self.ui_queue.put(("qso1_auto_mute", room_name))

        def on_left_cb() -> None:
            self.ui_queue.put(("qso1_auto_unmute",))

        threading.Thread(
            target=join_room_via_uia,
            args=(room_name, slug, log_cb, on_entered_cb, stop_ev, on_left_cb),
            daemon=True,
        ).start()

    def _handle_qso1_auto_mute(self, room_name: str) -> None:
        if not self.auto_muted_by_qso1:
            self.was_muted_before_auto = self.global_muted
            self.auto_muted_by_qso1 = True
        self.global_muted = True
        self.engine.set_global_muted(True)
        self._push_event_log(f"QSO One入室({room_name}) -> 自動全消音")
        self._redraw_top_bar()
        self._redraw_fkey_bar()
        self._redraw_event_log()
        self._update_tray_menu()

    def _handle_qso1_auto_unmute(self) -> None:
        if not self.auto_muted_by_qso1:
            return
        self.auto_muted_by_qso1 = False
        if not self.was_muted_before_auto:
            self.global_muted = False
            self.engine.set_global_muted(False)
            self._push_event_log("QSO One切断検知 -> 音声ストリーム復帰")
        else:
            self.global_muted = True
            self.engine.set_global_muted(True)
            self._push_event_log("QSO One切断検知 -> 元の全消音を維持")
        self._redraw_top_bar()
        self._redraw_fkey_bar()
        self._redraw_event_log()
        self._update_tray_menu()

    def _on_pane_wheel(self, idx: int, delta: int) -> None:
        p = self.panes[idx]
        step = -2 if delta > 0 else 2
        p.scroll_offset = max(0, p.scroll_offset + step)
        self._redraw_pane(idx)

    def _on_lh_wheel(self, e) -> None:
        step = -2 if e.delta > 0 else 2
        self.lh_scroll = max(0, self.lh_scroll + step)
        self._redraw_last_heard()

    def _on_ev_wheel(self, e) -> None:
        step = -2 if e.delta > 0 else 2
        self.ev_scroll = max(0, self.ev_scroll + step)
        self._redraw_event_log()

    def _show_layout_menu(self, btn_x: int, btn_bottom_y: int) -> None:
        menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=self._c("hdr_bg"),
            fg=self._c("txt"),
            activebackground=self._c("btn_bg"),
            activeforeground=self._c("cyan"),
            font=self.f_main,
        )
        for mode, key in [("6x1", "layout_6x1"), ("3x2", "layout_3x2"), ("6x2", "layout_6x2")]:
            mark = "● " if mode == self.layout_mode else "   "
            menu.add_command(
                label=f"{mark}{self._t(key)}",
                command=lambda m=mode: self._set_layout_mode(m),
            )
        px = self.top_canvas.winfo_rootx() + btn_x
        py = self.top_canvas.winfo_rooty() + btn_bottom_y + 2
        menu.tk_popup(px, py)

    def _cycle_layout_mode(self) -> None:
        modes = ["6x1", "3x2", "6x2"]
        nxt = modes[(modes.index(self.layout_mode) + 1) % len(modes)]
        self._set_layout_mode(nxt)

    def _set_layout_mode(self, mode: str) -> None:
        if mode not in ("6x1", "3x2", "6x2") or mode == self.layout_mode:
            return
        old_mode = self.layout_mode
        self.layout_mode = mode
        self._save_cfg()
        self._build_ui()

        if mode == "6x2" and old_mode != "6x2":
            for p in self.panes[6:MAX_PANES]:
                if p.enabled and p.slug != OFF_SLUG:
                    self.engine.start_slot(p.index, p.slug, p.muted)
        elif mode != "6x2" and old_mode == "6x2":
            for i in range(6, MAX_PANES):
                self.engine.stop_slot(i)

    def _show_theme_menu(
        self, btn_x: int, btn_y: int, from_canvas: Optional[tk.Canvas] = None
    ) -> None:
        menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=self._c("hdr_bg"),
            fg=self._c("txt"),
            activebackground=self._c("btn_bg"),
            activeforeground=self._c("cyan"),
            font=self.f_main,
        )
        for idx_t, tk_key in enumerate(THEME_ORDER):
            mark = "● " if tk_key == self.theme_key else "   "
            label = THEMES[tk_key]["name"].get(self.lang, tk_key)
            menu.add_command(
                label=f"{mark}{label}",
                columnbreak=(1 if idx_t == 10 else 0),
                command=lambda k=tk_key: self._set_theme(k),
            )
        base_c = from_canvas if from_canvas is not None else self.top_canvas
        px = base_c.winfo_rootx() + btn_x
        py = max(10, base_c.winfo_rooty() + btn_y + 2)
        menu.tk_popup(px, py)

    def _step_theme(self, delta: int) -> None:
        nxt = THEME_ORDER[(THEME_ORDER.index(self.theme_key) + delta) % len(THEME_ORDER)]
        self._set_theme(nxt)

    def _set_theme(self, theme_key: str) -> None:
        if theme_key not in THEMES or theme_key == self.theme_key:
            return
        self.theme_key = theme_key
        self._save_cfg()
        self._build_ui()

    def _show_font_menu(self, btn_x: int, btn_bottom_y: int) -> None:
        menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=self._c("hdr_bg"),
            fg=self._c("txt"),
            activebackground=self._c("btn_bg"),
            activeforeground=self._c("cyan"),
            font=self.f_main,
        )
        for sz in FONT_SIZE_OPTIONS:
            mark = "● " if sz == self.font_px else "   "
            menu.add_command(
                label=f"{mark}{sz}px",
                command=lambda s=sz: self._set_font_px(s),
            )
        px = self.top_canvas.winfo_rootx() + btn_x
        py = self.top_canvas.winfo_rooty() + btn_bottom_y + 2
        menu.tk_popup(px, py)

    def _step_font_px(self, delta: int) -> None:
        cur_i = FONT_SIZE_OPTIONS.index(self.font_px) if self.font_px in FONT_SIZE_OPTIONS else 1
        nxt = FONT_SIZE_OPTIONS[(cur_i + delta) % len(FONT_SIZE_OPTIONS)]
        self._set_font_px(nxt)

    def _set_font_px(self, size_px: int) -> None:
        if size_px not in FONT_SIZE_OPTIONS or size_px == self.font_px:
            return
        self.font_px = size_px
        self._save_cfg()
        self._init_fonts()
        self._build_ui()

    def _show_room_menu(self, idx: int) -> None:
        menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=self._c("hdr_bg"),
            fg=self._c("txt"),
            activebackground=self._c("btn_bg"),
            activeforeground=self._c("cyan"),
            font=self.f_main,
        )
        menu.add_command(
            label="-- OFF --",
            command=lambda: self._select_pane_room(idx, OFF_SLUG, "-- OFF --"),
        )
        menu.add_command(
            label="Reflectors (XLX URL)…", command=lambda: self._ask_reflector(idx)
        )
        menu.add_separator()
        for r in self.catalog:
            slug = r["slug"]
            name = r["name"]
            cnt = f" ({r['listeners']})" if r["listeners"] is not None else ""
            nb = f" [N{r['node']}]" if r.get("node") is not None else ""
            menu.add_command(
                label=f"{name}{cnt}{nb}",
                command=lambda s=slug, n=name: self._select_pane_room(idx, s, n),
            )
        px = self.pane_canvases[idx].winfo_rootx() + 6
        py = self.pane_canvases[idx].winfo_rooty() + self.lh + 6
        menu.tk_popup(px, py)

    def _ask_reflector(self, idx: int) -> None:
        cur = self.panes[idx].slug
        res = simpledialog.askstring(
            "Reflectors",
            "XLXダッシュボードのURL（音声なし・表示のみ）",
            initialvalue=cur[len(XLX_PREFIX):] if cur.startswith(XLX_PREFIX) else "http://",
            parent=self.root,
        )
        url = (res or "").strip()
        if url and "://" not in url:
            url = "http://" + url
        parts = urllib.parse.urlparse(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            return
        p = self.panes[idx]
        p.node_num = None
        p.kind = p.owner = p.country = p.place_slug = p.schedule_next = ""
        self._select_pane_room(idx, XLX_PREFIX + url, f"XLX {parts.netloc}")

    def _select_pane_room(self, idx: int, slug: str, name: str) -> None:
        p = self.panes[idx]
        p.slug = slug
        p.room_name = name
        p.callsigns.clear()
        p.active_speakers.clear()
        p.listener_count = 0
        p.telemetry = RtcTelemetry()
        self._sync_pane_meta_from_catalog()
        self.notified_sessions = {k for k in self.notified_sessions if k[0] != idx}
        if slug == OFF_SLUG:
            p.enabled = False
            self.engine.stop_slot(idx)
        else:
            p.enabled = True
            self.engine.start_slot(idx, slug, p.muted)
        self._save_cfg()
        self._redraw_pane(idx)

    def _toggle_pane_enable(self, idx: int) -> None:
        p = self.panes[idx]
        if p.slug == OFF_SLUG:
            self._show_room_menu(idx)
            return
        p.enabled = not p.enabled
        if p.enabled:
            self.engine.start_slot(idx, p.slug, p.muted)
        else:
            self.engine.stop_slot(idx)
        self._save_cfg()
        self._redraw_pane(idx)

    def _toggle_pane_mute(self, idx: int) -> None:
        p = self.panes[idx]
        if p.slug.startswith(XLX_PREFIX):
            return
        p.muted = not p.muted
        self.engine.set_slot_muted(idx, p.muted)
        self._save_cfg()
        self._redraw_pane(idx)

    def _connect_all(self) -> None:
        self.engine.refresh_catalog([p.slug for p in self.panes])
        vis = self._visible_pane_count()
        for p in self.panes[:vis]:
            if p.slug != OFF_SLUG:
                p.enabled = True
                self.engine.start_slot(p.index, p.slug, p.muted)
        self._save_cfg()
        self._redraw_all()

    def _disconnect_all(self) -> None:
        for p in self.panes:
            p.enabled = False
        self.engine.stop_all()
        self._save_cfg()
        self._redraw_all()

    def _toggle_global_mute(self, manual: bool = True) -> None:
        if manual and self.auto_muted_by_qso1:
            self.auto_muted_by_qso1 = False
            self.was_muted_before_auto = False
        self.global_muted = not self.global_muted
        self.engine.set_global_muted(self.global_muted)
        self._save_cfg()
        self._redraw_top_bar()
        self._redraw_fkey_bar()
        self._update_tray_menu()

    def _toggle_topmost(self) -> None:
        self.topmost = not self.topmost
        self.root.attributes("-topmost", self.topmost)
        self._save_cfg()
        self._redraw_top_bar()
        self._redraw_fkey_bar()
        self._update_tray_menu()

    def _toggle_watch_call(self, call: Optional[str]) -> None:
        if not call:
            return
        cu = call.strip().upper()
        cb = base_callsign(cu)
        removed = False
        for existing in list(self.watch_calls):
            if existing == cu or base_callsign(existing) == cb:
                self.watch_calls.remove(existing)
                removed = True
        if not removed:
            self.watch_calls.add(cb)
        self._save_cfg()
        self._redraw_all()

    def _toggle_muted_call(self, call: Optional[str]) -> None:
        if not call:
            return
        cu = call.strip().upper()
        cb = base_callsign(cu)
        removed = False
        for existing in list(self.muted_calls):
            if existing == cu or base_callsign(existing) == cb:
                self.muted_calls.remove(existing)
                removed = True
        if not removed:
            self.muted_calls.add(cb)
            self._push_event_log(f"ミュート局追加: {cb}")
        else:
            self._push_event_log(f"ミュート局解除: {cb}")
        self.engine.set_muted_calls(self.muted_calls)
        self._save_cfg()
        self._redraw_all()

    def _edit_watch_calls(self) -> None:
        cur = ", ".join(sorted(self.watch_calls))
        res = simpledialog.askstring(
            self._t("watch"),
            self._t("watch_prompt"),
            initialvalue=cur,
            parent=self.root,
        )
        if res is not None:
            self.watch_calls = {
                c.strip().upper() for c in res.split(",") if c.strip()
            }
            self._save_cfg()
            self._redraw_all()

    def _edit_muted_calls(self) -> None:
        cur = ", ".join(sorted(self.muted_calls))
        res = simpledialog.askstring(
            self._t("block"),
            self._t("block_prompt"),
            initialvalue=cur,
            parent=self.root,
        )
        if res is not None:
            self.muted_calls = {
                c.strip().upper() for c in res.split(",") if c.strip()
            }
            self.engine.set_muted_calls(self.muted_calls)
            self._save_cfg()
            self._redraw_all()

    def _cycle_lang(self) -> None:
        self.lang = LANG_ORDER[(LANG_ORDER.index(self.lang) + 1) % len(LANG_ORDER)]
        self._save_cfg()
        self._redraw_all()
        self._update_tray_menu()

    # ---------- 交信成立の通知 ----------
    def _is_background(self) -> bool:
        try:
            user32 = ctypes.windll.user32
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
            return pid.value != os.getpid()
        except Exception:
            return self.root.focus_displayof() is None

    def _all_muted(self) -> bool:
        if self.global_muted:
            return True
        active = [
            p
            for p in self.panes[: self._visible_pane_count()]
            if p.enabled and p.slug != OFF_SLUG and not p.slug.startswith(XLX_PREFIX)
        ]
        return bool(active) and all(p.muted for p in active)

    def _notify(self, msg: str) -> None:
        if self.tray_icon is not None:
            try:
                self.tray_icon.notify(msg, APP_NAME)
            except Exception:
                pass

    def _check_qso_notify(self, idx: int, pair: Optional[tuple]) -> None:
        if not pair or any(is_call_matched(c, self.muted_calls) for c in pair):
            return
        now = time.time()
        key = (self.panes[idx].slug, pair)
        is_new = now - self.qso_seen.get(key, 0.0) > TURN_RESET_SEC
        self.qso_seen[key] = now
        if is_new and self.notify_qso and self._all_muted() and self._is_background():
            self._notify(f"交信成立：{pair[0]} ⇄ {pair[1]}（{self.panes[idx].room_name}）")

    # ---------- 高度な設定 (F12) ----------
    def _settings_open(self) -> bool:
        return self.settings_box is not None and bool(self.settings_box.winfo_exists())

    def _close_settings(self) -> None:
        if self._settings_open():
            self.settings_box.destroy()
        self.settings_box = None

    def _toggle_settings(self) -> None:
        if self._settings_open():
            self._close_settings()
        else:
            self._open_settings()

    def _on_escape(self) -> None:
        if self._settings_open():
            self._close_settings()
        else:
            self._exit_fullscreen()

    def _toggle_notify_qso(self) -> None:
        self.notify_qso = not self.notify_qso
        self._save_cfg()
        self._close_settings()
        self._open_settings()

    def _open_settings(self) -> None:
        ja = self.lang == "ja"
        bg = self._c("panel_bg")
        box = tk.Frame(self.root, bg=bg, highlightthickness=2, highlightbackground=self._c("cyan"))
        self.settings_box = box
        inner = tk.Frame(box, bg=bg, highlightthickness=1, highlightbackground=self._c("cyan"))
        inner.pack(padx=3, pady=3)

        def row(label, command=None, color="txt"):
            w = tk.Label(
                inner, text=label, bg=bg, fg=self._c(color), font=self.f_bold,
                anchor="w", padx=16, pady=4, cursor="hand2" if command else "",
            )
            w.pack(fill="x")
            if command:
                w.bind("<Button-1>", lambda e: command())
                w.bind("<Enter>", lambda e: w.config(bg=self._c("hdr_bg")))
                w.bind("<Leave>", lambda e: w.config(bg=bg))

        def change_lang():
            self._close_settings()
            self._cycle_lang()
            self._open_settings()

        def test_notify():
            self._notify("テスト通知：交信成立：JA1ABC ⇄ JL1XYZ" if ja else "Test: QSO JA1ABC ⇄ JL1XYZ")

        mark = "[X]" if self.notify_qso else "[ ]"
        row("═══ 高度な設定 ═══" if ja else "═══ ADVANCED SETUP ═══", color="cyan")
        row(f"{mark} 交信成立をトースト通知" if ja else f"{mark} Toast when a QSO is detected", self._toggle_notify_qso)
        row("    ※背面かつ全ミュート時のみ" if ja else "    (only in background and all muted)", color="muted")
        row(f"表示言語 / Language: < {self.lang} >", change_lang)
        row("< 通知テスト >" if ja else "< Test notification >", test_notify, "yellow")
        row("< 閉じる: ESC >" if ja else "< Close: ESC >", self._close_settings, "orange")
        box.place(relx=0.5, rely=0.5, anchor="center")
        box.lift()

    def _trigger_watch_alert(self, idx: int, call: str) -> None:
        key = (idx, self.panes[idx].slug, call.upper())
        if key in self.notified_sessions:
            return
        self.notified_sessions.add(key)

        ch_s = self._t("ch_fmt").format(idx + 1)
        msg = f"[{self._t('alert_prefix')}] {call} -> {ch_s} ({self.panes[idx].room_name})"
        self.alert_text = msg
        self.alert_until = time.time() + 10.0
        self._push_event_log(f"{self._t('ev_alert')}: {call} @ {ch_s}")
        try:
            self.root.bell()
        except Exception:
            pass
        if self.tray_icon is not None:
            try:
                self.tray_icon.notify(msg, APP_NAME)
            except Exception:
                pass

    def _start_tray(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem(
                lambda item: self._t("tray_show"),
                lambda icon, item: self.ui_queue.put(("show_window",)),
                default=True,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda item: self._t("tray_mute"),
                lambda icon, item: self.ui_queue.put(("toggle_mute",)),
                checked=lambda item: self.global_muted,
            ),
            pystray.MenuItem(
                lambda item: self._t("tray_top"),
                lambda icon, item: self.ui_queue.put(("toggle_top",)),
                checked=lambda item: self.topmost,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda item: self._t("tray_quit"),
                lambda icon, item: self.ui_queue.put(("quit_app",)),
            ),
        )
        self.tray_icon = pystray.Icon(
            "qso1_beacon_pro_poc", create_tray_image(), APP_NAME, menu
        )
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _update_tray_menu(self) -> None:
        if self.tray_icon is not None:
            try:
                self.tray_icon.update_menu()
            except Exception:
                pass

    def _poll_ui_queue(self) -> None:
        if self._closing:
            return
        dirty_panes: Set[int] = set()
        dirty_top = False
        dirty_lh = False
        dirty_ev = False

        self._update_all_vus()
        self._update_top_dynamic_only()
        vis = len(self.pane_canvases)

        while not self.ui_queue.empty():
            try:
                ev = self.ui_queue.get_nowait()
            except queue.Empty:
                break
            kind = ev[0]
            now_t = time.time()

            if kind == "action":
                self.action_data = ev[1]
                self.action_error = False
                self.api_led_until = now_t + 0.35
                self._redraw_action()
            elif kind == "action_error":
                self.action_error = True
                self._redraw_action()
            elif kind == "update":
                self.update_info = ev[1]
                self._show_update_banner()
            elif kind == "otn_msg":
                if apply_otn_message(self.otn_rooms, ev[1], now_t):
                    self.ws_led_until = now_t + 0.35
            elif kind == "otn_state":
                self.otn_state = ev[1]
            elif kind == "log_msg":
                self._push_event_log(ev[1])
                dirty_ev = True
            elif kind == "qso1_auto_mute":
                self._handle_qso1_auto_mute(ev[1])
            elif kind == "qso1_auto_unmute":
                self._handle_qso1_auto_unmute()
            elif kind == "network_snapshot":
                self.api_led_until = now_t + 0.45
                snap = ev[1]
                self.catalog = snap["catalog"]
                self.net_total_rooms = snap["total_rooms"]
                new_u = snap["total_users"]
                if self.prev_total_users is not None:
                    self.net_user_delta = new_u - self.prev_total_users
                self.prev_total_users = new_u
                self.net_total_users = new_u
                self.net_node_users = snap["node_users"]
                self.net_servers_down = snap["servers_down"]
                self.next_net = snap.get("next_net")
                self._sync_pane_meta_from_catalog()
                dirty_top = True
                for i in range(vis):
                    dirty_panes.add(i)
            elif kind == "node_pings":
                self.api_led_until = now_t + 0.35
                res = ev[1]
                for nid, ms in res.items():
                    self.node_pings[nid] = ms
                    self.node_ping_hist[nid].append(ms)
                dirty_top = True
            elif kind == "space_weather":
                self.api_led_until = now_t + 0.35
                self.space_weather = ev[1]
                dirty_top = True
            elif kind == "pane_status":
                self.ws_led_until = now_t + 0.35
                idx, st = ev[1], ev[2]
                p = self.panes[idx]
                p.status = st
                if st == "RX":
                    p.connected_ts = time.time()
                    ch_s = self._t("ch_fmt").format(idx + 1)
                    self._push_event_log(f"{ch_s} {self._t('ev_rx')} ({p.room_name})")
                    dirty_ev = True
                if idx < vis:
                    dirty_panes.add(idx)
                dirty_top = True
            elif kind == "pane_meta":
                idx, rname, node_n, rkind, my_id = ev[1], ev[2], ev[3], ev[4], ev[5]
                p = self.panes[idx]
                p.room_name = rname
                if node_n is not None:
                    p.node_num = node_n
                if rkind:
                    p.kind = rkind
                p.my_identity = my_id
                if idx < vis:
                    dirty_panes.add(idx)
            elif kind == "pane_reset":
                self.panes[ev[1]].turns.clear()
                idx, st = ev[1], ev[2]
                p = self.panes[idx]
                p.status = st
                p.connected_ts = 0.0
                p.my_identity = ""
                p.callsigns.clear()
                p.active_speakers.clear()
                p.listener_count = 0
                p.telemetry = RtcTelemetry()
                if st == "OFF":
                    self.notified_sessions = {
                        k for k in self.notified_sessions if k[0] != idx
                    }
                if idx < vis:
                    dirty_panes.add(idx)
                dirty_top = True
            elif kind == "pane_roster":
                self.ws_led_until = now_t + 0.35
                idx, calls, listeners = ev[1], ev[2], ev[3]
                p = self.panes[idx]
                for k, info in calls.items():
                    if k in p.callsigns:
                        info.quality_level = p.callsigns[k].quality_level
                p.callsigns = calls
                p.listener_count = listeners

                present_upper = {c.upper() for c in calls}
                self.notified_sessions = {
                    k
                    for k in self.notified_sessions
                    if k[0] != idx or k[2] in present_upper
                }

                for c_id in calls:
                    if not c_id.startswith("LISTENER-") and is_call_matched(
                        c_id, self.watch_calls
                    ):
                        self._trigger_watch_alert(idx, c_id)
                        dirty_top = True
                        dirty_ev = True
                if idx < vis:
                    dirty_panes.add(idx)
                dirty_top = True
            elif kind == "participant_joined":
                self.ws_led_until = now_t + 0.35
                idx, ident = ev[1], ev[2]
                ch_s = self._t("ch_fmt").format(idx + 1)
                self._push_event_log(f"{self._t('ev_join')} {ch_s}: {ident}")
                dirty_ev = True
                if is_call_matched(ident, self.watch_calls):
                    self._trigger_watch_alert(idx, ident)
                    dirty_top = True
            elif kind == "participant_left":
                self.ws_led_until = now_t + 0.35
                idx, ident = ev[1], ev[2]
                ch_s = self._t("ch_fmt").format(idx + 1)
                self._push_event_log(f"{self._t('ev_left')} {ch_s}: {ident}")
                dirty_ev = True
            elif kind == "mic_event":
                self.ws_led_until = now_t + 0.35
                idx, is_ready, ident = ev[1], ev[2], ev[3]
                ch_s = self._t("ch_fmt").format(idx + 1)
                ev_lbl = self._t("ev_mic_on" if is_ready else "ev_mic_off")
                self._push_event_log(f"{ch_s} {ev_lbl}: {ident}")
                dirty_ev = True
            elif kind == "pane_speakers":
                self.ws_led_until = now_t + 0.35
                idx, curr, newly, ended = ev[1], ev[2], ev[3], ev[4]
                p = self.panes[idx]
                p.active_speakers = curr
                if curr:
                    self.last_tx_activity_ts = now_t
                curr_set = set(curr)
                for ident, info in p.callsigns.items():
                    info.is_speaking = ident in curr_set
                    if ident in newly:
                        info.tx_count += 1
                        info.last_tx_ts = now_t

                now_str = datetime.now().strftime("%H:%M:%S")
                for c_id in newly:
                    self.active_speaker_starts[(idx, c_id)] = now_t
                    is_blk = is_call_matched(c_id, self.muted_calls)
                    entry = {
                        "time": now_str,
                        "pane": idx,
                        "room": p.room_name[:12],
                        "call": c_id,
                        "dur": "LIVE",
                        "muted": (p.muted or self.global_muted or is_blk),
                    }
                    self.last_heard.insert(0, entry)
                    self.last_heard = self.last_heard[:100]
                    dirty_lh = True

                for c_id in ended:
                    st_ts = self.active_speaker_starts.pop((idx, c_id), None)
                    if st_ts is not None:
                        add_turn(p.turns, c_id, st_ts, now_t)
                        dur = max(0.2, now_t - st_ts)
                        for item in self.last_heard:
                            if (
                                item["pane"] == idx
                                and item["call"] == c_id
                                and item["dur"] == "LIVE"
                            ):
                                item["dur"] = f"{dur:.1f}s"
                                break
                        dirty_lh = True

                if idx < vis:
                    dirty_panes.add(idx)
            elif kind == "pane_quality":
                self.ws_led_until = now_t + 0.25
                idx, ident, lvl = ev[1], ev[2], ev[3]
                p = self.panes[idx]
                if ident in p.callsigns:
                    p.callsigns[ident].quality_level = lvl
                    if idx < vis:
                        dirty_panes.add(idx)
            elif kind == "pane_telemetry":
                idx, tel = ev[1], ev[2]
                if tel.kbps > 0.5:
                    self._last_rx_seen_ts = now_t
                self.panes[idx].telemetry = tel
                if idx < vis:
                    dirty_panes.add(idx)
            elif kind == "show_window":
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
                self.root.attributes("-topmost", self.topmost)
            elif kind == "toggle_mute":
                self._toggle_global_mute(manual=True)
            elif kind == "toggle_top":
                self._toggle_topmost()
            elif kind == "quit_app":
                self._quit_app()
                return

        if dirty_top:
            self._redraw_top_bar()
        for idx in dirty_panes:
            self._redraw_pane(idx)
        if dirty_lh:
            self._redraw_last_heard()
        if dirty_ev:
            self._redraw_event_log()
        if int(time.time()) != self._otn_sec:
            self._otn_sec = int(time.time())
            self._redraw_action()
            for i, pane in enumerate(self.panes):
                if i >= vis:
                    continue
                view = self._turn_view(i)
                self._check_qso_notify(i, view[2])
                if view != pane.turn_sig:
                    self._redraw_pane(i)

        self.root.after(50, self._poll_ui_queue)

    def _quit_app(self) -> None:
        if self._closing:
            return
        self._closing = True
        if self._qso1_watch_stop is not None:
            self._qso1_watch_stop.set()
        self._save_cfg()
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.engine.shutdown()
        self.root.destroy()


def main() -> None:
    logging.getLogger("livekit").setLevel(logging.CRITICAL)
    root = tk.Tk()
    TuiProPocApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()