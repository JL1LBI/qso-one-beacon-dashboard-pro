import asyncio
import ctypes
import json
import logging
import math
import os
import queue
import re
import socket
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.parse
import webbrowser
import shutil
import subprocess
import wave
from ctypes import wintypes
from html.parser import HTMLParser
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from tkinter import filedialog, messagebox, simpledialog
from typing import Dict, List, Optional, Set

import numpy as np
import pystray
import requests
import sounddevice as sd
from livekit import rtc
from PIL import Image, ImageDraw

try:
    from PIL import ImageTk
except Exception:
    ImageTk = None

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
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_DPI_AWARE
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

APP_NAME = "QSO One Beacon Dashboard PRO"
APP_VERSION = "1.0.3"  # 配布のたびに上げる
GITHUB_REPO = "JL1LBI/qso-one-beacon-dashboard-pro"  # "ユーザー名/リポジトリ名" を設定。空なら更新確認をしない
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"  # 一時切り分け用: v1.0.1のUAに戻した版
SUPPORT_URL = "https://qso1.net/support"
UPDATE_INTERVAL = 24 * 3600
API_BASE = "https://qso1.net/api/beacon/w"
SAMPLERATE = 48000
CHANNELS = 1
BLOCKSIZE = 480
MAX_PANES = 12
DIAL_POOL_SIZE = 16
TOTAL_MIXER_SLOTS = MAX_PANES + DIAL_POOL_SIZE

HEADERS = {
    "Origin": "https://qso1.net",
    "Referer": "https://qso1.net/beacon",
    "User-Agent": USER_AGENT,
}

OFF_SLUG = "__OFF__"
QRZ_URL = "https://www.qrz.com/db/JL1LBI"
FONT_SIZE_OPTIONS = [10, 12, 14, 16, 18, 20, 22, 24, 28, 32, 36, 40, 44, 48, 56, 64]
NODE_IDS = [2, 3, 4, 5]

# CQ通知パラメータ（カーチャンク除外 & ヒステリシス）
CQ_MIN_TALK_SEC = 3.5       # これ未満の送信はカーチャンクとして無視
CQ_QSO_QUIET_SEC = 90.0     # 直近90秒以内に他局の通常ターンがあれば進行中QSOとみなす
CQ_REARM_SILENCE_SEC = 120.0  # 通知後、ルーム全体がこの秒数以上無音になるまで再通知を抑制（ヒステリシス）
CQ_COOLDOWN_SEC = 180.0     # 同一ルームの最低再通知間隔

# QSO One 背景入室後の無送信確認タイマー
QSO1_IDLE_PROMPT_SEC = 180.0  # 3分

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

# --- レイアウト配置パターン (2〜6枠の多彩な配置 + 12枠) ---
LAYOUT_ORDER = [
    "6x1",
    "5x1",
    "4x1",
    "3x1",
    "2x1",
    "3x2",
    "2x3",
    "3+2",
    "2+3",
    "2x2",
    "1x4",
    "2+1",
    "1+2L",
    "1x3",
    "1x2",
    "6x2",
]

LAYOUT_CYCLE_ORDER = ["6x1", "5x1", "4x1", "3x1", "2x1", "3x2", "2x2", "3+2", "6x2"]
WATERFALL_ELIGIBLE_LAYOUTS = {"2x1", "3x1", "4x1", "5x1", "6x1"}

LAYOUT_SPECS = {
    "6x1":  {"cols": 6, "rows": 1, "cnt": 6,  "eff_cols": 6, "grid": [(0, c, 1, 1) for c in range(6)], "i18n": "layout_6x1"},
    "5x1":  {"cols": 5, "rows": 1, "cnt": 5,  "eff_cols": 5, "grid": [(0, c, 1, 1) for c in range(5)], "i18n": "layout_5x1"},
    "4x1":  {"cols": 4, "rows": 1, "cnt": 4,  "eff_cols": 4, "grid": [(0, c, 1, 1) for c in range(4)], "i18n": "layout_4x1"},
    "3x1":  {"cols": 3, "rows": 1, "cnt": 3,  "eff_cols": 3, "grid": [(0, c, 1, 1) for c in range(3)], "i18n": "layout_3x1"},
    "2x1":  {"cols": 2, "rows": 1, "cnt": 2,  "eff_cols": 2, "grid": [(0, c, 1, 1) for c in range(2)], "i18n": "layout_2x1"},
    "3x2":  {"cols": 3, "rows": 2, "cnt": 6,  "eff_cols": 3, "grid": [(r, c, 1, 1) for r in range(2) for c in range(3)], "i18n": "layout_3x2"},
    "2x3":  {"cols": 2, "rows": 3, "cnt": 6,  "eff_cols": 2, "grid": [(r, c, 1, 1) for r in range(3) for c in range(2)], "i18n": "layout_2x3"},
    "3+2":  {"cols": 6, "rows": 2, "cnt": 5,  "eff_cols": 3, "grid": [(0, 0, 1, 2), (0, 2, 1, 2), (0, 4, 1, 2), (1, 0, 1, 3), (1, 3, 1, 3)], "i18n": "layout_3p2"},
    "2+3":  {"cols": 6, "rows": 2, "cnt": 5,  "eff_cols": 3, "grid": [(0, 0, 1, 3), (0, 3, 1, 3), (1, 0, 1, 2), (1, 2, 1, 2), (1, 4, 1, 2)], "i18n": "layout_2p3"},
    "2x2":  {"cols": 2, "rows": 2, "cnt": 4,  "eff_cols": 2, "grid": [(r, c, 1, 1) for r in range(2) for c in range(2)], "i18n": "layout_2x2"},
    "1x4":  {"cols": 1, "rows": 4, "cnt": 4,  "eff_cols": 1, "grid": [(r, 0, 1, 1) for r in range(4)], "i18n": "layout_1x4"},
    "2+1":  {"cols": 2, "rows": 2, "cnt": 3,  "eff_cols": 2, "grid": [(0, 0, 1, 1), (0, 1, 1, 1), (1, 0, 1, 2)], "i18n": "layout_2p1"},
    "1+2L": {"cols": 2, "rows": 2, "cnt": 3,  "eff_cols": 2, "grid": [(0, 0, 2, 1), (0, 1, 1, 1), (1, 1, 1, 1)], "i18n": "layout_1p2l"},
    "1x3":  {"cols": 1, "rows": 3, "cnt": 3,  "eff_cols": 1, "grid": [(r, 0, 1, 1) for r in range(3)], "i18n": "layout_1x3"},
    "1x2":  {"cols": 1, "rows": 2, "cnt": 2,  "eff_cols": 1, "grid": [(r, 0, 1, 1) for r in range(2)], "i18n": "layout_1x2"},
    "6x2":  {"cols": 6, "rows": 2, "cnt": 12, "eff_cols": 6, "grid": [(r, c, 1, 1) for r in range(2) for c in range(6)], "i18n": "layout_6x2"},
}

# --- 24種類のUIカラーテーマ (12 x 2 列) ---
THEME_ORDER = [
    "default",
    "hc_dark",
    "hc_light",
    "hc_green",
    "paripi",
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
    "hc_dark": {'name': {'ja': '高コントラスト黒', 'en': 'HC Black', 'fr': 'Contraste noir', 'ru': 'Контраст тём.'}, 'bg': '#000000', 'panel_bg': '#000000', 'hdr_bg': '#000000', 'subhdr_bg': '#000000', 'hdr_tx_a': '#4A2F00', 'border_off': '#9A9A9A', 'border_rx': '#4DFF6A', 'border_wait': '#FFE600', 'border_err': '#FF8A8A', 'border_tx_a': '#FFB000', 'border_tx_b': '#FF8A8A', 'txt': '#FFFFFF', 'muted': '#D6D6D6', 'dim': '#D6D6D6', 'led_off': '#1F1F1F', 'green': '#4DFF6A', 'yellow': '#FFE600', 'cyan': '#5CF2FF', 'orange': '#FFB000', 'red': '#FF8A8A', 'blue': '#9CCBFF', 'link_qrz': '#9CCBFF', 'link_ggl': '#D6D6D6', 'btn_bg': '#1F1F1F', 'btn_fg': '#FFFFFF', 'btn_active_fg': '#000000', 'credit': '#D6D6D6', 'credit_hover': '#FFFFFF', 'row_tx_a': '#4A2F00', 'row_tx_b': '#2E1D00', 'row_watch': '#00333A', 'row_muted': '#3A0000', 'vu_off': '#1F1F1F', 'emblem_bg': '#000000', 'emblem_fg': '#FFE600', 'emblem_sub': '#FFFFFF', 'emblem_border': '#FFFFFF', 'fkey_bg': '#FFFFFF', 'fkey_fg': '#000000'},
    "hc_light": {'name': {'ja': '高コントラスト白', 'en': 'HC White', 'fr': 'Contraste blanc', 'ru': 'Контраст свет.'}, 'bg': '#FFFFFF', 'panel_bg': '#FFFFFF', 'hdr_bg': '#FFFFFF', 'subhdr_bg': '#FFFFFF', 'hdr_tx_a': '#FFE08A', 'border_off': '#555555', 'border_rx': '#005A1E', 'border_wait': '#664500', 'border_err': '#A30000', 'border_tx_a': '#8A3200', 'border_tx_b': '#A30000', 'txt': '#000000', 'muted': '#262626', 'dim': '#262626', 'led_off': '#EDEDED', 'green': '#005A1E', 'yellow': '#664500', 'cyan': '#00478F', 'orange': '#8A3200', 'red': '#A30000', 'blue': '#0033A0', 'link_qrz': '#0033A0', 'link_ggl': '#262626', 'btn_bg': '#EDEDED', 'btn_fg': '#000000', 'btn_active_fg': '#FFFFFF', 'credit': '#262626', 'credit_hover': '#000000', 'row_tx_a': '#FFE08A', 'row_tx_b': '#FFD24D', 'row_watch': '#CFEFFF', 'row_muted': '#FFD9D9', 'vu_off': '#EDEDED', 'emblem_bg': '#FFFFFF', 'emblem_fg': '#664500', 'emblem_sub': '#000000', 'emblem_border': '#000000', 'fkey_bg': '#000000', 'fkey_fg': '#FFFFFF'},
    "hc_green": {
        "name": {"ja": "高コントラスト緑", "en": "HC Green", "fr": "Contraste vert", "ru": "Контраст зел."},
        "bg": "#000000", "panel_bg": "#000000", "hdr_bg": "#001408", "subhdr_bg": "#000A04",
        "hdr_tx_a": "#003B14", "border_off": "#00AA44", "border_rx": "#00FF66",
        "border_wait": "#CCFF00", "border_err": "#FF4444", "border_tx_a": "#00FF66", "border_tx_b": "#FFFF00",
        "txt": "#55FF88", "muted": "#22CC55", "dim": "#148838", "led_off": "#082410",
        "green": "#00FF66", "yellow": "#EEFF00", "cyan": "#00FFCC", "orange": "#AAFF00", "red": "#FF5555", "blue": "#44FFAA",
        "link_qrz": "#88FFBB", "link_ggl": "#22CC55", "btn_bg": "#002610", "btn_fg": "#55FF88", "btn_active_fg": "#000000",
        "credit": "#22CC55", "credit_hover": "#00FF66", "row_tx_a": "#00441B", "row_tx_b": "#002B11",
        "row_watch": "#003329", "row_muted": "#2B0000", "vu_off": "#082410",
        "emblem_bg": "#000000", "emblem_fg": "#00FF66", "emblem_sub": "#AAFFCC", "emblem_border": "#00FF66",
        "fkey_bg": "#00FF66", "fkey_fg": "#000000",
    },
    "paripi": {
        "name": {"ja": "パリピ", "en": "Neon Party", "fr": "Fête Néon", "ru": "Неон Пати"},
        "bg": "#0D001A", "panel_bg": "#16002E", "hdr_bg": "#2B0057", "subhdr_bg": "#200042",
        "hdr_tx_a": "#5E004A", "border_off": "#FF00FF", "border_rx": "#00FF66",
        "border_wait": "#FFFF00", "border_err": "#FF0055", "border_tx_a": "#FF00CC", "border_tx_b": "#00FFFF",
        "txt": "#FFFFFF", "muted": "#FF77FF", "dim": "#AA44FF", "led_off": "#32005C",
        "green": "#39FF14", "yellow": "#FFFF00", "cyan": "#00FFFF", "orange": "#FF5500", "red": "#FF0066", "blue": "#33AAFF",
        "link_qrz": "#00FFAA", "link_ggl": "#FF99FF", "btn_bg": "#3A006E", "btn_fg": "#00FFFF", "btn_active_fg": "#0D001A",
        "credit": "#FF44CC", "credit_hover": "#FFFF00", "row_tx_a": "#660055", "row_tx_b": "#004466",
        "row_watch": "#004D40", "row_muted": "#4D0026", "vu_off": "#2C0052",
        "emblem_bg": "#2B0052", "emblem_fg": "#FFFF00", "emblem_sub": "#00FFFF", "emblem_border": "#39FF14",
        "fkey_bg": "#FF00AA", "fkey_fg": "#FFFF00",
    },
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

# --- ウォーターフォール配色テーマ ---
WF_THEME_ORDER = [
    "default",
    "icom",
    "yaesu",
    "flex",
    "sdrpp",
    "sdrsharp",
    "viridis",
    "phosphor",
]

WF_THEME_DEFS = {
    "default": {
        "name": {"ja": "標準(連動)", "en": "Standard", "fr": "Standard"},
        "stops": None,
    },
    "icom": {
        "name": {"ja": "ICOM風", "en": "ICOM", "fr": "ICOM"},
        "bg": "#030816", "hdr_bg": "#07122B", "grid": "#132954",
        "scope": "#38C8FF", "tune": "#FFEA38",
        "stops": [
            (0.00, (4, 12, 34)),
            (0.24, (14, 58, 156)),
            (0.48, (0, 192, 255)),
            (0.72, (255, 232, 32)),
            (0.90, (255, 48, 16)),
            (1.00, (255, 255, 255)),
        ],
    },
    "yaesu": {
        "name": {"ja": "YAESU風", "en": "YAESU", "fr": "YAESU"},
        "bg": "#040A1E", "hdr_bg": "#0B1638", "grid": "#1B2E68",
        "scope": "#28E2B0", "tune": "#FFD426",
        "stops": [
            (0.00, (6, 14, 42)),
            (0.24, (24, 82, 185)),
            (0.50, (32, 216, 168)),
            (0.74, (255, 208, 32)),
            (0.92, (255, 72, 24)),
            (1.00, (255, 248, 224)),
        ],
    },
    "flex": {
        "name": {"ja": "FlexRadio風", "en": "FlexRadio", "fr": "FlexRadio"},
        "bg": "#070B12", "hdr_bg": "#0E1624", "grid": "#1B2D47",
        "scope": "#24B8FF", "tune": "#32F0D2",
        "stops": [
            (0.00, (8, 14, 24)),
            (0.25, (20, 72, 122)),
            (0.50, (26, 148, 232)),
            (0.70, (50, 240, 210)),
            (0.88, (255, 230, 64)),
            (1.00, (255, 56, 56)),
        ],
    },
    "sdrpp": {
        "name": {"ja": "SDR++風", "en": "SDR++", "fr": "SDR++"},
        "bg": "#05070C", "hdr_bg": "#0C101C", "grid": "#1C2438",
        "scope": "#3898FF", "tune": "#FF4040",
        "stops": [
            (0.00, (6, 10, 24)),
            (0.22, (20, 38, 138)),
            (0.45, (24, 124, 255)),
            (0.68, (32, 232, 88)),
            (0.86, (255, 240, 32)),
            (1.00, (255, 32, 32)),
        ],
    },
    "sdrsharp": {
        "name": {"ja": "SDR#風", "en": "SDR#", "fr": "SDR#"},
        "bg": "#040514", "hdr_bg": "#0A0D28", "grid": "#1A2252",
        "scope": "#00DCFF", "tune": "#FF3040",
        "stops": [
            (0.00, (6, 8, 28)),
            (0.25, (22, 42, 172)),
            (0.50, (0, 216, 255)),
            (0.75, (255, 170, 0)),
            (0.92, (255, 24, 40)),
            (1.00, (255, 255, 255)),
        ],
    },
    "viridis": {
        "name": {"ja": "Viridis", "en": "Viridis", "fr": "Viridis"},
        "bg": "#12041C", "hdr_bg": "#1E0B2E", "grid": "#341C4C",
        "scope": "#5EC962", "tune": "#FDE725",
        "stops": [
            (0.00, (22, 8, 36)),
            (0.25, (64, 92, 148)),
            (0.50, (33, 145, 140)),
            (0.75, (94, 201, 98)),
            (1.00, (253, 231, 37)),
        ],
    },
    "phosphor": {
        "name": {"ja": "緑蛍光", "en": "Phosphor", "fr": "Phosphore"},
        "bg": "#020B04", "hdr_bg": "#05170A", "grid": "#103A1B",
        "scope": "#48FF78", "tune": "#CCFF66",
        "stops": [
            (0.00, (3, 14, 6)),
            (0.28, (16, 88, 36)),
            (0.58, (36, 175, 72)),
            (0.84, (110, 255, 128)),
            (1.00, (235, 255, 220)),
        ],
    },
}


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    hx = (hx or "#000000").lstrip("#")
    if len(hx) != 6:
        return (0, 0, 0)
    return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))


def _build_lut(stops: List[tuple]) -> np.ndarray:
    lut = np.zeros((256, 3), dtype=np.uint8)
    for i in range(256):
        t = i / 255.0
        for j in range(len(stops) - 1):
            t0, c0 = stops[j]
            t1, c1 = stops[j + 1]
            if t0 <= t <= t1:
                u = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
                lut[i, 0] = int(round(c0[0] + (c1[0] - c0[0]) * u))
                lut[i, 1] = int(round(c0[1] + (c1[1] - c0[1]) * u))
                lut[i, 2] = int(round(c0[2] + (c1[2] - c0[2]) * u))
                break
    return lut


def build_wf_theme_palette(wf_key: str, ui_theme: dict) -> dict:
    if wf_key == "default" or wf_key not in WF_THEME_DEFS:
        bg_rgb = _hex_to_rgb(ui_theme.get("panel_bg", "#0A0F14"))
        rx_rgb = _hex_to_rgb(ui_theme.get("border_rx", "#1B6439"))
        cy_rgb = _hex_to_rgb(ui_theme.get("cyan", "#39C5CF"))
        yl_rgb = _hex_to_rgb(ui_theme.get("yellow", "#E3B341"))
        or_rgb = _hex_to_rgb(ui_theme.get("orange", "#FF8C00"))
        rd_rgb = _hex_to_rgb(ui_theme.get("red", "#F85149"))
        mid_floor = (
            (rx_rgb[0] * 2 + cy_rgb[0]) // 3,
            (rx_rgb[1] * 2 + cy_rgb[1]) // 3,
            (rx_rgb[2] * 2 + cy_rgb[2]) // 3,
        )
        stops = [
            (0.00, bg_rgb),
            (0.24, mid_floor),
            (0.50, cy_rgb),
            (0.74, yl_rgb),
            (0.90, or_rgb),
            (1.00, rd_rgb),
        ]
        return {
            "bg": ui_theme.get("panel_bg", "#0A0F14"),
            "hdr_bg": ui_theme.get("hdr_bg", "#0F171F"),
            "grid": ui_theme.get("border_off", "#1E2934"),
            "scope": ui_theme.get("cyan", "#39C5CF"),
            "tune": ui_theme.get("orange", "#FF8C00"),
            "lut": _build_lut(stops),
        }
    td = WF_THEME_DEFS[wf_key]
    return {
        "bg": td["bg"],
        "hdr_bg": td["hdr_bg"],
        "grid": td["grid"],
        "scope": td["scope"],
        "tune": td["tune"],
        "lut": _build_lut(td["stops"]),
    }


LANG_ORDER = ["ja", "en", "fr", "ru"]
UI_LANG = "ja"


def L(ja: str, en: str, fr: str, ru: str) -> str:
    return (ja, en, fr, ru)[LANG_ORDER.index(UI_LANG)]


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
        "web_ptt_enable": "Web PTT有効化",
        "web_ptt_active": "Web PTT有効",
        "web_ptt_busy": "Web PTT...",
        "credits_btn": "謝辞",
        "layout_6x1": "6枠 (横6)",
        "layout_5x1": "5枠 (横5)",
        "layout_4x1": "4枠 (横4)",
        "layout_3x1": "3枠 (横3)",
        "layout_2x1": "2枠 (横2)",
        "layout_3x2": "6枠 (3x2)",
        "layout_2x3": "6枠 (2x3)",
        "layout_3p2": "5枠 (上3下2)",
        "layout_2p3": "5枠 (上2下3)",
        "layout_2x2": "4枠 (2x2)",
        "layout_1x4": "4枠 (縦4)",
        "layout_2p1": "3枠 (上2下1)",
        "layout_1p2l": "3枠 (左1右2)",
        "layout_1x3": "3枠 (縦3)",
        "layout_1x2": "2枠 (縦2)",
        "layout_6x2": "12枠 (6x2)",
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
        "mycall_title": "自局コールサイン設定",
        "mycall_prompt": "あなたのコールサインを入力してください\n(左上に管制局エンブレムとして表示され、ハウリング防止のため自動でミュート局に設定されます / クリックで変更可)",
        "mycall_empty": "CALLSIGN",
        "emblem_sub": "CONTROL STATION",
        "xlx_rename_title": "XLXリフレクター名称設定",
        "xlx_rename_prompt": "表示する名称を入力してください（空欄で自動名にリセット）:",
        "wf_title": "WATERFALL",
        "wf_all_mode": "ALL Listen / View",
        "wf_tune_mode": "TUNING",
        "wf_noise_on": "局間ノイズ:ON",
        "wf_noise_off": "局間ノイズ:OFF",
        "wf_sql_on": "SQL:ON",
        "wf_sql_off": "SQL:OFF",
        "wf_theme": "WF配色",
        "wf_home": "◀ 原点",
        "wf_back_logs": "履歴/ログ",
        "wf_all_rx": "全ルーム受信中",
        "wf_tuned": "同調",
        "wf_detune": "離調",
        "wf_connecting": "接続中",
        "wf_noise_lbl": "局間ノイズ",
        "wf_need_col_layout": "ウォーターフォール表示(Ctrl+W)は縦ペイン横並び2〜6枠時のみ有効です",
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
        "web_ptt_enable": "Enable Web PTT",
        "web_ptt_active": "Web PTT On",
        "web_ptt_busy": "Web PTT...",
        "credits_btn": "Credits",
        "layout_6x1": "6-PANE (6x1)",
        "layout_5x1": "5-PANE (5x1)",
        "layout_4x1": "4-PANE (4x1)",
        "layout_3x1": "3-PANE (3x1)",
        "layout_2x1": "2-PANE (2x1)",
        "layout_3x2": "6-PANE (3x2)",
        "layout_2x3": "6-PANE (2x3)",
        "layout_3p2": "5-PANE (3+2)",
        "layout_2p3": "5-PANE (2+3)",
        "layout_2x2": "4-PANE (2x2)",
        "layout_1x4": "4-PANE (1x4)",
        "layout_2p1": "3-PANE (2+1)",
        "layout_1p2l": "3-PANE (1+2L)",
        "layout_1x3": "3-PANE (1x3)",
        "layout_1x2": "2-PANE (1x2)",
        "layout_6x2": "12-PANE (6x2)",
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
        "mycall_title": "Station Callsign",
        "mycall_prompt": "Enter your callsign\n(Displayed at top-left & auto-added to blocked list to prevent feedback / clickable to edit)",
        "mycall_empty": "CALLSIGN",
        "emblem_sub": "CONTROL STATION",
        "xlx_rename_title": "Rename XLX Reflector",
        "xlx_rename_prompt": "Enter custom name (leave empty to reset):",
        "wf_title": "WATERFALL",
        "wf_all_mode": "ALL Listen / View",
        "wf_tune_mode": "TUNING",
        "wf_noise_on": "NOISE:ON",
        "wf_noise_off": "NOISE:OFF",
        "wf_sql_on": "SQL:ON",
        "wf_sql_off": "SQL:OFF",
        "wf_theme": "WF THEME",
        "wf_home": "◀ HOME",
        "wf_back_logs": "LOGS",
        "wf_all_rx": "ALL ROOMS RX",
        "wf_tuned": "TUNED",
        "wf_detune": "DETUNE",
        "wf_connecting": "SYNC",
        "wf_noise_lbl": "INTER-STN NOISE",
        "wf_need_col_layout": "Waterfall (Ctrl+W) is available in 2-6 column horizontal layouts",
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
        "web_ptt_enable": "Activer Web PTT",
        "web_ptt_active": "Web PTT Actif",
        "web_ptt_busy": "Web PTT...",
        "credits_btn": "Remerciements",
        "layout_6x1": "6-PAN (6x1)",
        "layout_5x1": "5-PAN (5x1)",
        "layout_4x1": "4-PAN (4x1)",
        "layout_3x1": "3-PAN (3x1)",
        "layout_2x1": "2-PAN (2x1)",
        "layout_3x2": "6-PAN (3x2)",
        "layout_2x3": "6-PAN (2x3)",
        "layout_3p2": "5-PAN (3+2)",
        "layout_2p3": "5-PAN (2+3)",
        "layout_2x2": "4-PAN (2x2)",
        "layout_1x4": "4-PAN (1x4)",
        "layout_2p1": "3-PAN (2+1)",
        "layout_1p2l": "3-PAN (1+2L)",
        "layout_1x3": "3-PAN (1x3)",
        "layout_1x2": "2-PAN (1x2)",
        "layout_6x2": "12-PAN (6x2)",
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
        "mycall_title": "Indicatif de la station",
        "mycall_prompt": "Entrez votre indicatif\n(Affiché en haut à gauche et bloqué automatiquement contre l'effet Larsen)",
        "mycall_empty": "INDICATIF",
        "emblem_sub": "STATION CONTRÔLE",
        "xlx_rename_title": "Renommer Réflecteur XLX",
        "xlx_rename_prompt": "Nom personnalisé (vide pour réinitialiser) :",
        "wf_title": "WATERFALL",
        "wf_all_mode": "ALL Listen / View",
        "wf_tune_mode": "TUNING",
        "wf_noise_on": "BRUIT:ON",
        "wf_noise_off": "BRUIT:OFF",
        "wf_sql_on": "SQL:ON",
        "wf_sql_off": "SQL:OFF",
        "wf_theme": "THÈME WF",
        "wf_home": "◀ ORIG",
        "wf_back_logs": "JOURNAL",
        "wf_all_rx": "RÉCEPTION TOUT",
        "wf_tuned": "ACCORDÉ",
        "wf_detune": "DÉSACCORD",
        "wf_connecting": "CONN",
        "wf_noise_lbl": "BRUIT INTER-STN",
        "wf_need_col_layout": "Waterfall (Ctrl+W) disponible en grille horizontale de 2 à 6 panneaux",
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

I18N["ru"] = {
    'live': 'В ЭФИРЕ', 'idle': 'ОЖИДАНИЕ', 'conn_all': 'Подкл.все', 'disc_all': 'Откл.все',
    'mute_all': 'Без звука', 'auto_mute': 'Автотишина', 'watch': 'Слежение', 'block': 'Блок',
    'top': 'Поверх', 'tray': 'В трей', 'theme': 'Тема',
    'web_ptt_enable': 'Вкл. Web PTT', 'web_ptt_active': 'Web PTT Вкл', 'web_ptt_busy': 'Web PTT...',
    'credits_btn': 'Благодарности',
    'layout_6x1': '6 (в ряд)', 'layout_5x1': '5 (в ряд)', 'layout_4x1': '4 (в ряд)',
    'layout_3x1': '3 (в ряд)', 'layout_2x1': '2 (в ряд)', 'layout_3x2': '6 (3x2)',
    'layout_2x3': '6 (2x3)', 'layout_3p2': '5 (3+2)', 'layout_2p3': '5 (2+3)',
    'layout_2x2': '4 (2x2)', 'layout_1x4': '4 (столбец)', 'layout_2p1': '3 (2+1)',
    'layout_1p2l': '3 (1+2)', 'layout_1x3': '3 (столбец)', 'layout_1x2': '2 (столбец)',
    'layout_6x2': '12 (6x2)', 'fk_1': 'Подкл.', 'fk_2': 'Откл.', 'fk_3': 'Тихо',
    'fk_4': 'Слежка', 'fk_5': 'Блок', 'fk_6': 'Панели', 'fk_7': 'Шрифт+', 'fk_8': 'Тема',
    'fk_9': 'Поверх', 'fk_10': 'Трей', 'fk_11': 'Экран', 'fk_12': 'Настр.',
    'led_rx': 'Зв', 'led_ws': 'Св', 'led_api': 'API', 'pkt': 'Пакеты', 'bw': 'Поток',
    'silence': 'Тишина', 'tx_active': 'Идёт связь!', 'next_net': 'След. сеть',
    'next_live': 'Сеть идёт', 'world': 'Мир', 'unit_rm': ' комн.', 'unit_usr': ' чел.',
    'nodes_ok': 'Узлы в норме', 'nodes_down': 'Сбой', 'brg': 'Радиомост', 'solar': 'Солнце',
    'master_af': 'Общ.AF:', 'pane_af': 'AF:', 'pane_muted': 'Тихо', 'cs': 'Позыв.',
    'lis': 'Слуш.', 'st_rx': 'Приём', 'st_wait': 'Связь', 'st_err': 'Сбой', 'st_off': 'Стоп',
    'btn_on': 'Вкл', 'btn_off': 'Выкл', 'btn_snd': 'Звук', 'btn_mute': 'Тихо',
    'tx_lbl': 'Передача', 'own_lbl': 'Хоз', 'me_lbl': 'Я', 'rtt_lbl': 'RTT',
    'jit_lbl': 'Джит', 'loss_lbl': 'Пот', 'jb_lbl': 'Буф', 'plc_lbl': 'PLC',
    'mark_tx': 'TX', 'mark_mic_open': 'Mo', 'mark_mic_close': 'Mc', 'mark_blk': 'X',
    'tag_lis': 'слуш', 'tag_brg': 'мост', 'tag_hs': 'HS', 'tag_blk': 'тихо',
    'unit_times': '×', 'go_room': 'Войти в комнату',
    'last_heard': 'История передач (длительность)', 'event_log': 'Журнал событий',
    'alert_prefix': 'МОНИТОР', 'mycall_title': 'Ваш позывной', 'mycall_empty': 'CALLSIGN',
    'emblem_sub': 'CONTROL STATION', 'xlx_rename_title': 'Название XLX-рефлектора',
    'xlx_rename_prompt': 'Введите название (пусто — по умолчанию):',
    'wf_title': 'WATERFALL', 'wf_all_mode': 'Слушать всё', 'wf_tune_mode': 'НАСТРОЙКА',
    'wf_noise_on': 'Шум:ВКЛ', 'wf_noise_off': 'Шум:ВЫКЛ', 'wf_sql_on': 'SQL:ON',
    'wf_sql_off': 'SQL:OFF', 'wf_theme': 'Цвета WF', 'wf_home': '◀ Начало',
    'wf_back_logs': 'Журналы', 'wf_all_rx': 'Приём всех комнат', 'wf_tuned': 'Настроено',
    'wf_detune': 'Расстройка', 'wf_connecting': 'Подключение', 'wf_noise_lbl': 'Шум эфира',
    'wf_need_col_layout': 'Водопад (Ctrl+W) доступен только при 2–6 панелях в ряд',
    'tray_show': 'Показать окно', 'tray_mute': 'Выключить звук', 'tray_top': 'Поверх окон',
    'tray_quit': 'Выход', 'clk_loc': 'Япония', 'clk_use': 'США-В', 'clk_eu': 'Европа',
    'ch_fmt': 'Канал {}', 'tx_now': 'Передаёт', 'mute_tag': '[X]', 'ev_join': 'Вход',
    'ev_left': 'Выход', 'ev_mic_on': 'Микрофон готов', 'ev_mic_off': 'Микрофон выкл',
    'ev_alert': 'Монитор', 'ev_rx': 'Приём начат',
    'watch_prompt': 'Позывные для слежения через запятую\n(суффиксы вроде -WEB учитываются; напр.: JL1LBI, JA1ABC)',
    'block_prompt': 'Позывные, которые нужно заглушить, через запятую\n(можно и правым щелчком в списке; напр.: JA1XYZ)',
    'mycall_prompt': 'Введите ваш позывной\n(он появится вверху слева и будет автоматически заглушён против эха; щелчок — изменить)',
}
for _d_ in list(THEMES.values()) + list(WF_THEME_DEFS.values()):
    _d_["name"].setdefault("ru", _d_["name"]["en"])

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


# --- ADIF パーサー & 永続ストア (詳細QSO内容保持) -----------------------
def get_adif_path() -> str:
    return os.path.join(os.path.dirname(get_config_path()), "adif_worked.json")


def decode_adif_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932", "utf-8", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _fmt_adif_date(raw_d: str) -> str:
    d = raw_d.strip()
    if len(d) == 8 and d.isdigit():
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
    return d


def _fmt_adif_time(raw_t: str) -> str:
    t = raw_t.strip()
    if len(t) >= 4 and t[:4].isdigit():
        if len(t) >= 6 and t[:6].isdigit():
            return f"{t[:2]}:{t[2:4]}:{t[4:6]}"
        return f"{t[:2]}:{t[2:4]}"
    return t


# 値の中に紛れ込んだ次のタグ（<EOR> または <NAME:長さ>）
ADIF_NEXT_TAG_RE = re.compile(r"<(?:eor|[A-Za-z0-9_]+:\d+(?::[A-Za-z])?)>", re.IGNORECASE)


def parse_adif_records(raw: bytes) -> tuple[List[dict], int]:
    """ADIFデータから各QSOレコードの詳細辞書リストと総QSO件数を抽出する。"""
    text = decode_adif_bytes(raw)
    eoh = re.search(r"<eoh>", text, re.IGNORECASE)
    pos = eoh.end() if eoh else 0
    n = len(text)

    records: List[dict] = []
    cur: Dict[str, str] = {}

    def flush_record():
        nonlocal cur
        call = cur.get("CALL", "").strip().upper()
        if call:
            records.append({
                "call": call,
                "date": _fmt_adif_date(cur.get("QSO_DATE", "")),
                "time": _fmt_adif_time(cur.get("TIME_ON", "")),
                "band": cur.get("BAND", "").strip(),
                "freq": cur.get("FREQ", "").strip(),
                "mode": (cur.get("SUBMODE") or cur.get("MODE") or "").strip(),
                "rst_s": cur.get("RST_SENT", "").strip(),
                "rst_r": cur.get("RST_RCVD", "").strip(),
                "name": cur.get("NAME", "").strip(),
                "qth": cur.get("QTH", "").strip(),
                "grid": cur.get("GRIDSQUARE", "").strip(),
                "comment": "\n".join(dict.fromkeys(
                    v for v in (cur.get(k, "").strip() for k in ("COMMENT", "NOTES", "QSLMSG")) if v
                )),
            })
        cur = {}

    while pos < n:
        lt = text.find("<", pos)
        if lt < 0:
            break
        gt = text.find(">", lt + 1)
        if gt < 0:
            break
        tag = text[lt + 1 : gt].strip()
        pos = gt + 1
        if not tag:
            continue
        parts = tag.split(":")
        tname = parts[0].strip().upper()
        if tname == "EOR":
            flush_record()
            continue
        if len(parts) >= 2 and parts[1].strip().isdigit():
            length = int(parts[1].strip())
            end = pos + length
            # 長さをバイト数で書くロガーの日本語は読み過ぎるので、次のタグの手前で止める
            nxt = ADIF_NEXT_TAG_RE.search(text, pos)
            if nxt and nxt.start() < end:
                end = nxt.start()
            val = text[pos:end]
            pos = end
            cur[tname] = val
    flush_record()
    return records, len(records)


def merge_adif_records(existing: Dict[str, List[dict]], new_recs: List[dict], max_per_call: int = 8) -> Dict[str, List[dict]]:
    merged: Dict[str, List[dict]] = {k: list(v) for k, v in existing.items()}
    for rec in new_recs:
        b = base_callsign(rec["call"])
        lst = merged.setdefault(b, [])
        sig = (rec.get("date"), rec.get("time"), rec.get("call"), rec.get("band"), rec.get("mode"))
        for i, x in enumerate(lst):
            if (x.get("date"), x.get("time"), x.get("call"), x.get("band"), x.get("mode")) == sig:
                lst[i] = rec
                break
        else:
            lst.append(rec)
    for b, lst in merged.items():
        lst.sort(key=lambda r: (r.get("date", ""), r.get("time", "")), reverse=True)
        if len(lst) > max_per_call:
            del lst[max_per_call:]
    return merged


def load_adif_store() -> dict:
    path = get_adif_path()
    out = {"calls": [], "records": {}, "qso_count": 0, "last_file": "", "imported_at": ""}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                if isinstance(data.get("calls"), list):
                    out["calls"] = [str(c).strip().upper() for c in data["calls"] if str(c).strip()]
                if isinstance(data.get("records"), dict):
                    out["records"] = data["records"]
                out["qso_count"] = int(data.get("qso_count") or 0)
                out["last_file"] = str(data.get("last_file") or "")
                out["imported_at"] = str(data.get("imported_at") or "")
        except Exception:
            pass
    return out


def save_adif_store(calls: Set[str], records: Dict[str, List[dict]], qso_count: int, last_file: str, imported_at: str) -> None:
    try:
        with open(get_adif_path(), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "calls": sorted(calls),
                    "records": records,
                    "qso_count": qso_count,
                    "last_file": last_file,
                    "imported_at": imported_at,
                },
                f,
                ensure_ascii=False,
            )
    except Exception:
        pass


# =========================================================================
#  QSO One 入室操作用のWin32ヘルパー
# =========================================================================
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001
WM_CHAR = 0x0102
SW_SHOWNOACTIVATE = 4
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010

if sys.platform.startswith("win"):
    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32

    class _POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    def _find_qso_hwnds() -> tuple[Optional[int], Optional[int], Optional[int]]:
        """自プロセスを除外して QSO One の (main_hwnd, flutter_hwnd, pid) を返す。"""
        own_pid = _kernel32.GetCurrentProcessId()
        found: List[int] = []
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, _lp):
            if _user32.IsWindowVisible(hwnd):
                pid = wintypes.DWORD(0)
                _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == own_pid:
                    return True  # Dashboard PRO自身のタイトルにも "QSO One" が入るため除外
                cls = ctypes.create_unicode_buffer(128)
                title = ctypes.create_unicode_buffer(256)
                _user32.GetClassNameW(hwnd, cls, 128)
                _user32.GetWindowTextW(hwnd, title, 256)
                if cls.value == "FLUTTER_RUNNER_WIN32_WINDOW":
                    if "qso" in title.value.lower():
                        found.insert(0, hwnd)
                        return False
                    found.append(hwnd)
            return True

        _user32.EnumWindows(WNDENUMPROC(cb), 0)
        if not found:
            return None, None, None

        main_hwnd = found[0]
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(main_hwnd, ctypes.byref(pid))

        flutter_list: List[int] = []

        def child_cb(hwnd, _lp):
            cls = ctypes.create_unicode_buffer(128)
            _user32.GetClassNameW(hwnd, cls, 128)
            if cls.value == "FLUTTERVIEW":
                flutter_list.append(hwnd)
                return False
            return True

        _user32.EnumChildWindows(main_hwnd, WNDENUMPROC(child_cb), 0)
        flutter_hwnd = flutter_list[0] if flutter_list else main_hwnd
        return int(main_hwnd), int(flutter_hwnd), int(pid.value)

    def _screen_to_lparam(target_hwnd: int, sx: int, sy: int) -> int:
        pt = _POINT(int(sx), int(sy))
        _user32.ScreenToClient(target_hwnd, ctypes.byref(pt))
        return (int(pt.y) << 16) | (int(pt.x) & 0xFFFF)

    def _post_bg_click(target_hwnd: int, main_hwnd: int, sx: int, sy: int) -> None:
        if main_hwnd and _user32.IsIconic(main_hwnd):
            _user32.ShowWindow(main_hwnd, SW_SHOWNOACTIVATE)
            time.sleep(0.06)
        lp = _screen_to_lparam(target_hwnd, sx, sy)
        _user32.PostMessageW(target_hwnd, WM_MOUSEMOVE, 0, lp)
        time.sleep(0.03)
        _user32.PostMessageW(target_hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp)
        time.sleep(0.025)
        _user32.PostMessageW(target_hwnd, WM_LBUTTONUP, 0, lp)

    def _place_qso_behind_dashboard(dash_hwnd: int) -> None:
        qso_hwnd, _, _ = _find_qso_hwnds()
        if qso_hwnd and dash_hwnd and qso_hwnd != dash_hwnd:
            _user32.SetWindowPos(
                qso_hwnd, dash_hwnd, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
else:
    def _find_qso_hwnds():
        return None, None, None

    def _screen_to_lparam(target_hwnd: int, sx: int, sy: int) -> int:
        return 0

    def _post_bg_click(target_hwnd: int, main_hwnd: int, sx: int, sy: int) -> None:
        pass

    def _place_qso_behind_dashboard(dash_hwnd: int) -> None:
        pass


def _find_qso_window():
    if auto is None:
        return None
    own_pid = os.getpid()
    main_hwnd, _, _ = _find_qso_hwnds()
    if main_hwnd:
        try:
            ctrl = auto.ControlFromHandle(main_hwnd)
            if ctrl is not None:
                return ctrl
        except Exception:
            pass
    root = auto.GetRootControl()
    for child in root.GetChildren():
        try:
            if child.ClassName == "FLUTTER_RUNNER_WIN32_WINDOW" and child.ProcessId != own_pid:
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
    background: bool = False,
    on_keep_fg_cb=None,
) -> None:
    if auto is None:
        log_cb(L("UIA: uiautomation未導入 -> Webで開きます", "UIA: uiautomation missing -> opening web", "UIA : uiautomation absent -> web", "UIA: нет uiautomation -> веб"))
        webbrowser.open(get_room_web_url(slug))
        return

    try:
        with auto.UIAutomationInitializerInThread():
            qso_win = _find_qso_window()

            if qso_win is None:
                log_cb(L("UIA: QSO One未起動 -> 起動中...", "UIA: starting QSO One...", "UIA : lancement de QSO One...", "UIA: запуск QSO One..."))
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
                        if background and on_keep_fg_cb is not None:
                            on_keep_fg_cb()
                        time.sleep(2.0)
                        break

            if qso_win is None:
                log_cb(L(f"UIA: 起動タイムアウト -> Web ({room_name})", f"UIA: start timeout -> web ({room_name})", f"UIA : délai dépassé -> web ({room_name})", f"UIA: тайм-аут -> веб ({room_name})"))
                webbrowser.open(get_room_web_url(slug))
                return

            pid = qso_win.ProcessId
            main_hwnd, flutter_hwnd, _ = _find_qso_hwnds()
            target_hwnd = flutter_hwnd or main_hwnd
            log_cb(L(f"UIA: 対象 '{room_name}' (pid={pid})", f"UIA: target '{room_name}' (pid={pid})", f"UIA : cible '{room_name}' (pid={pid})", f"UIA: цель '{room_name}' (pid={pid})"))

            if background:
                if main_hwnd and sys.platform.startswith("win") and _user32.IsIconic(main_hwnd):
                    _user32.ShowWindow(main_hwnd, SW_SHOWNOACTIVATE)
                if on_keep_fg_cb is not None:
                    on_keep_fg_cb()
            else:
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
                if background and target_hwnd and main_hwnd:
                    try:
                        rect = ctrl.BoundingRectangle
                        if rect and rect.right > rect.left and rect.bottom > rect.top:
                            cx = (rect.left + rect.right) // 2
                            cy = (rect.top + rect.bottom) // 2
                            _post_bg_click(target_hwnd, main_hwnd, cx, cy)
                            return True
                    except Exception:
                        pass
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
                            log_cb(L("UIA: Beaconタブへ切替", "UIA: switching to Beacon tab", "UIA : onglet Beacon", "UIA: вкладка Beacon"))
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
                log_cb(L(f"UIA: 直接入室 -> {matched_label.splitlines()[0][:22]}", f"UIA: joined -> {matched_label.splitlines()[0][:22]}", f"UIA : entrée -> {matched_label.splitlines()[0][:22]}", f"UIA: вход -> {matched_label.splitlines()[0][:22]}"))
                entered = invoke_or_click(room_btn)

            if not entered and search_edit is not None:
                log_cb(L(f"UIA: 検索入室 '{room_name}'", f"UIA: searching '{room_name}'", f"UIA : recherche '{room_name}'", f"UIA: поиск '{room_name}'"))
                if background:
                    val_set = False
                    try:
                        vp = search_edit.GetValuePattern()
                        if vp:
                            vp.SetValue(room_name)
                            val_set = True
                    except Exception:
                        pass
                    if not val_set and target_hwnd and main_hwnd:
                        try:
                            er = search_edit.BoundingRectangle
                            if er:
                                _post_bg_click(target_hwnd, main_hwnd, (er.left + er.right) // 2, (er.top + er.bottom) // 2)
                                time.sleep(0.06)
                                for ch in room_name:
                                    _user32.PostMessageW(target_hwnd, WM_CHAR, ord(ch), 0)
                        except Exception:
                            pass
                else:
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
                        log_cb(L(f"UIA: 検索入室 -> {matched_label2.splitlines()[0][:22]}", f"UIA: found -> {matched_label2.splitlines()[0][:22]}", f"UIA : trouvé -> {matched_label2.splitlines()[0][:22]}", f"UIA: найдено -> {matched_label2.splitlines()[0][:22]}"))
                        entered = invoke_or_click(room_btn2)
                        break

            if entered:
                time.sleep(0.35)
                buttons3, _ = scan_controls()
                for b3 in buttons3:
                    try:
                        nm3 = (b3.Name or "").strip()
                        if nm3 in ("入室", "参加", "接続", "Join", "Connect", "Enter"):
                            invoke_or_click(b3)
                            break
                    except Exception:
                        continue

            if background and on_keep_fg_cb is not None:
                on_keep_fg_cb()

            if not entered:
                log_cb(L(f"UIA: '{room_name}' 見つからず -> Webへ", f"UIA: '{room_name}' not found -> web", f"UIA : '{room_name}' introuvable -> web", f"UIA: '{room_name}' не найдено -> веб"))
                webbrowser.open(get_room_web_url(slug))
                return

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
            for _ in range(14):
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

            on_entered_cb()
            if background and on_keep_fg_cb is not None:
                on_keep_fg_cb()

            while not stop_watch_ev.is_set():
                time.sleep(1.0)
                if stop_watch_ev.is_set():
                    return
                if not qso_win.Exists(0.1, 0) or not has_disconnect_button(qso_win):
                    on_left_cb()
                    return

    except Exception as ex:
        log_cb(L(f"UIA エラー: {str(ex)[:28]}", f"UIA error: {str(ex)[:28]}", f"Erreur UIA : {str(ex)[:28]}", f"Ошибка UIA: {str(ex)[:28]}"))
        webbrowser.open(get_room_web_url(slug))


def format_duration_short(sec: float, lang: str = "ja") -> str:
    s = max(0, int(sec))
    u = {"ja": ("秒", "分", "時"), "ru": ("с", "м", "ч")}.get(lang, ("s", "m", "h"))
    if s < 60:
        return f"{s}{u[0]}"
    if s < 3600:
        return f"{s // 60}{u[1]}"
    return f"{s // 3600}{u[2]}"


def format_hms(sec: float) -> str:
    s = max(0, int(sec))
    h, rem = divmod(s, 3600)
    m, s2 = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s2:02d}"


def get_config_path() -> str:
    base = os.getenv("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    cfg_dir = os.path.join(base, "qso1-beacon-pro-poc")
    os.makedirs(cfg_dir, exist_ok=True)
    return os.path.join(cfg_dir, "config.json")


def _get_prev_config_path() -> str:
    base = os.getenv("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "qso1-beacon-dashboard", "config.json")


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
        "mic_device": "",
        "spk_device": "",
        "callsign_prompted": False,
        "my_call_auto_muted_done": False,
        "theme": "default",
        "lang": "ja",
        "font_px": pick_default_font_px(screen_w),
        "layout_mode": "6x1",
        "topmost": False,
        "global_muted": False,
        "notify_qso": False,
        "notify_cq": True,
        "qso1_join_mode": "dash_fg",  # "dash_fg" (①) or "qso1_handover" (②)
        "waterfall_mode": False,
        "wf_submode": "all",
        "wf_noise_on": True,
        "wf_squelch_on": True,
        "wf_theme": "default",
        "wf_dial_pos": 0.5,
        "watch_calls": [],
        "muted_calls": [],
        "slots": [
            {"slug": s, "enabled": (s != OFF_SLUG), "muted": False, "custom_name": ""}
            for s in DEFAULT_SLOTS
        ],
    }
    path = get_config_path()
    prev_path = _get_prev_config_path()
    target = (
        path
        if os.path.exists(path)
        else (prev_path if os.path.exists(prev_path) else None)
    )
    if target is None:
        cfg["first_run"] = True
    if target:
        try:
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                if isinstance(data.get("my_callsign"), str):
                    cfg["my_callsign"] = data["my_callsign"].strip().upper()
                for dk in ("mic_device", "spk_device"):
                    if isinstance(data.get(dk), str):
                        cfg[dk] = data[dk]
                if isinstance(data.get("callsign_prompted"), bool):
                    cfg["callsign_prompted"] = data["callsign_prompted"]
                if isinstance(data.get("my_call_auto_muted_done"), bool):
                    cfg["my_call_auto_muted_done"] = data["my_call_auto_muted_done"]
                if data.get("theme") in THEMES:
                    cfg["theme"] = data["theme"]
                if data.get("lang") in I18N:
                    cfg["lang"] = data["lang"]
                if data.get("font_px") in FONT_SIZE_OPTIONS:
                    cfg["font_px"] = data["font_px"]
                if data.get("layout_mode") in LAYOUT_SPECS:
                    cfg["layout_mode"] = data["layout_mode"]
                if isinstance(data.get("topmost"), bool):
                    cfg["topmost"] = data["topmost"]
                if isinstance(data.get("notify_qso"), bool):
                    cfg["notify_qso"] = data["notify_qso"]
                if isinstance(data.get("notify_cq"), bool):
                    cfg["notify_cq"] = data["notify_cq"]
                if data.get("qso1_join_mode") in ("dash_fg", "qso1_handover"):
                    cfg["qso1_join_mode"] = data["qso1_join_mode"]
                if isinstance(data.get("global_muted"), bool):
                    cfg["global_muted"] = data["global_muted"]
                if isinstance(data.get("waterfall_mode"), bool):
                    cfg["waterfall_mode"] = data["waterfall_mode"]
                if data.get("wf_submode") in ("all", "tuning"):
                    cfg["wf_submode"] = data["wf_submode"]
                if isinstance(data.get("wf_noise_on"), bool):
                    cfg["wf_noise_on"] = data["wf_noise_on"]
                if isinstance(data.get("wf_squelch_on"), bool):
                    cfg["wf_squelch_on"] = data["wf_squelch_on"]
                if data.get("wf_theme") in WF_THEME_DEFS:
                    cfg["wf_theme"] = data["wf_theme"]
                if isinstance(data.get("wf_dial_pos"), (int, float)):
                    cfg["wf_dial_pos"] = max(0.0, float(data["wf_dial_pos"]))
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
                if isinstance(data.get("slots"), list) and len(data["slots"]) >= 2:
                    loaded_slots = []
                    for sc in data["slots"][:MAX_PANES]:
                        if isinstance(sc, dict):
                            loaded_slots.append({
                                "slug": str(sc.get("slug") or OFF_SLUG),
                                "enabled": bool(sc.get("enabled", False)),
                                "muted": bool(sc.get("muted", False)),
                                "custom_name": str(sc.get("custom_name") or ""),
                            })
                    while len(loaded_slots) < MAX_PANES:
                        loaded_slots.append({"slug": OFF_SLUG, "enabled": False, "muted": False, "custom_name": ""})
                    cfg["slots"] = loaded_slots
        except Exception:
            pass

    if cfg["my_callsign"] and not cfg["my_call_auto_muted_done"]:
        mc_set = {c.upper() for c in cfg["muted_calls"]}
        if not is_call_matched(cfg["my_callsign"], mc_set):
            cfg["muted_calls"].append(cfg["my_callsign"])
        cfg["my_call_auto_muted_done"] = True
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
    tag: str = ""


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
    custom_name: str = ""
    xlx_id: str = ""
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
    xlx_nodes: list = field(default_factory=list)
    xlx_heard: list = field(default_factory=list)
    xlx_seen: dict = field(default_factory=dict)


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


WF_SPEC_BINS = 32


class DirectAudioMixer:
    def __init__(self):
        self._lock = threading.Lock()
        self._buffers: Dict[str, TrackRingBuffer] = {}
        self._stream: Optional[sd.OutputStream] = None
        self.global_muted: bool = False
        self.tx_active_pane: Optional[int] = None
        self.tx_allow_echo: bool = False
        self.current_db: float = -60.0
        self.peak_db: float = -60.0
        self._peak_hold_ts: float = 0.0
        self.slot_db: List[float] = [-60.0] * TOTAL_MIXER_SLOTS
        self.slot_peak_db: List[float] = [-60.0] * TOTAL_MIXER_SLOTS
        self._slot_peak_ts: List[float] = [0.0] * TOTAL_MIXER_SLOTS
        self.last_rx_ts: float = 0.0

        self._zero_out = np.zeros((BLOCKSIZE, 1), dtype=np.int16)
        self._mix_acc = np.zeros(BLOCKSIZE, dtype=np.float32)
        self._slot_acc = np.zeros(BLOCKSIZE, dtype=np.int32)

        self.waterfall_active: bool = False
        self.tuning_mode: bool = False
        self.noise_on: bool = True
        self.noise_gain_target: float = 0.0
        self._noise_gain_curr: float = 0.0
        self.crackle_level_target: float = 0.0
        self._crackle_level_curr: float = 0.0
        self._qrn_env: float = 1.0
        self.slot_tune_gain: List[float] = [1.0] * TOTAL_MIXER_SLOTS
        self.slot_detune_hz: List[float] = [0.0] * TOTAL_MIXER_SLOTS
        self.slot_spectrum: np.ndarray = np.zeros((TOTAL_MIXER_SLOTS, WF_SPEC_BINS), dtype=np.float32)
        self.slot_spec_ts: List[float] = [0.0] * TOTAL_MIXER_SLOTS

        self._fft_window = np.hanning(BLOCKSIZE).astype(np.float32)

        d_hilb = 15
        n_h = np.arange(-d_hilb, d_hilb + 1, dtype=np.float32)
        h_kern = np.zeros_like(n_h)
        odd = (n_h.astype(np.int32) % 2) != 0
        h_kern[odd] = 2.0 / (np.pi * n_h[odd])
        h_kern *= np.blackman(len(n_h)).astype(np.float32)
        self._hilbert_kernel = h_kern
        self._hilbert_tails: List[np.ndarray] = [
            np.zeros(2 * d_hilb, dtype=np.float32) for _ in range(TOTAL_MIXER_SLOTS)
        ]
        self._ssb_phases: List[float] = [0.0] * TOTAL_MIXER_SLOTS
        self._sample_idx = np.arange(1, BLOCKSIZE + 1, dtype=np.float32)

        d_bp = 14
        n_bp = np.arange(-d_bp, d_bp + 1, dtype=np.float32)
        fc_hi = 2600.0 / SAMPLERATE
        fc_lo = 300.0 / SAMPLERATE
        bp_kern = (2.0 * fc_hi * np.sinc(2.0 * fc_hi * n_bp)) - (2.0 * fc_lo * np.sinc(2.0 * fc_lo * n_bp))
        bp_kern *= np.hamming(len(n_bp)).astype(np.float32)
        norm_bp = np.sqrt(np.sum(bp_kern * bp_kern))
        if norm_bp > 1e-6:
            bp_kern /= norm_bp
        self._noise_bp_kernel = bp_kern.astype(np.float32)
        self._noise_tail = np.zeros(2 * d_bp, dtype=np.float32)
        self._rng = np.random.default_rng()

    def set_tx_mute(self, pane_idx: Optional[int], allow_echo: bool = False) -> None:
        self.tx_active_pane = pane_idx
        self.tx_allow_echo = allow_echo
        if pane_idx is not None:
            now = time.monotonic()
            with self._lock:
                for rb in self._buffers.values():
                    if not allow_echo or rb.pane_idx != pane_idx:
                        rb.chunks.clear()
                        rb.primed = False
            for i in range(TOTAL_MIXER_SLOTS):
                if not allow_echo or i != pane_idx:
                    self.slot_db[i] = -60.0
                    self.slot_peak_db[i] = -60.0
                    self._slot_peak_ts[i] = now
            if not allow_echo:
                self._noise_gain_curr = 0.0
                self._crackle_level_curr = 0.0

    def set_tuning_state(
        self,
        waterfall_active: bool,
        tuning_mode: bool,
        noise_on: bool,
        noise_gain: float,
        slot_gains: List[float],
        slot_detunes: List[float],
        crackle_level: float = 0.0,
    ) -> None:
        self.waterfall_active = waterfall_active
        self.tuning_mode = tuning_mode
        self.noise_on = noise_on
        self.noise_gain_target = max(0.0, min(1.0, float(noise_gain)))
        self.crackle_level_target = max(0.0, min(1.0, float(crackle_level)))
        for i in range(min(TOTAL_MIXER_SLOTS, len(slot_gains))):
            self.slot_tune_gain[i] = float(slot_gains[i])
            self.slot_detune_hz[i] = float(slot_detunes[i])

    def _apply_ssb_detune(self, mslot: int, pcm: np.ndarray, detune_hz: float) -> np.ndarray:
        x_f = pcm.astype(np.float32)
        tail = self._hilbert_tails[mslot]
        ext = np.concatenate((tail, x_f))
        self._hilbert_tails[mslot] = ext[-len(tail) :].copy()
        xq = np.convolve(ext, self._hilbert_kernel, mode="valid")
        xi = ext[15 : 15 + BLOCKSIZE]
        d_omega = (2.0 * math.pi * detune_hz) / SAMPLERATE
        theta = self._ssb_phases[mslot] + d_omega * self._sample_idx
        self._ssb_phases[mslot] = float(theta[-1] % (2.0 * math.pi))
        return xi * np.cos(theta) - xq * np.sin(theta)

    def start(self) -> None:
        if self._stream is not None:
            return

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
                outdata[:] = self._zero_out
                self.current_db = -60.0
                self._noise_gain_curr = 0.0
                self._crackle_level_curr = 0.0
                for i in range(TOTAL_MIXER_SLOTS):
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
            tx_pane = self.tx_active_pane
            tx_echo = self.tx_allow_echo

            per_pane: Dict[int, List[np.ndarray]] = {}
            for p_idx, ch in active_items:
                per_pane.setdefault(p_idx, []).append(ch)

            self._mix_acc.fill(0.0)
            has_output_audio = False

            for i in range(TOTAL_MIXER_SLOTS):
                if tx_pane is not None and (not tx_echo or i != tx_pane):
                    self.slot_db[i] = -60.0
                    if (now - self._slot_peak_ts[i]) > 1.2:
                        self.slot_peak_db[i] = -60.0
                    self.slot_spectrum[i] *= 0.72
                    continue

                if i not in per_pane:
                    self.slot_db[i] = -60.0
                    if (now - self._slot_peak_ts[i]) > 1.2:
                        self.slot_peak_db[i] = -60.0
                    self.slot_spectrum[i] *= 0.72
                    continue

                chs = per_pane[i]
                if len(chs) == 1:
                    pcm_i = chs[0]
                else:
                    self._slot_acc.fill(0)
                    for c_arr in chs:
                        np.add(self._slot_acc, c_arr, out=self._slot_acc)
                    np.clip(self._slot_acc, -32768, 32767, out=self._slot_acc)
                    pcm_i = self._slot_acc.astype(np.int16)

                db_i = calc_db(pcm_i)
                self.slot_db[i] = db_i
                if db_i >= self.slot_peak_db[i] or (now - self._slot_peak_ts[i]) > 1.2:
                    self.slot_peak_db[i] = db_i
                    self._slot_peak_ts[i] = now

                if self.waterfall_active:
                    win_sig = pcm_i.astype(np.float32) * (self._fft_window / 32768.0)
                    mag = np.abs(np.fft.rfft(win_sig))[1 : 1 + WF_SPEC_BINS]
                    mag_db = 20.0 * np.log10(np.maximum(mag, 1e-4))
                    spec_norm = np.clip((mag_db + 32.0) / 46.0, 0.0, 1.0)
                    self.slot_spectrum[i] = self.slot_spectrum[i] * 0.30 + spec_norm * 0.70
                    self.slot_spec_ts[i] = now

                if self.tuning_mode:
                    g = self.slot_tune_gain[i]
                    if g <= 0.005:
                        continue
                    df = self.slot_detune_hz[i]
                    if abs(df) >= 8.0:
                        proc = self._apply_ssb_detune(i, pcm_i, df)
                    else:
                        proc = pcm_i.astype(np.float32)
                    np.add(self._mix_acc, proc * g, out=self._mix_acc)
                    has_output_audio = True
                else:
                    if i < MAX_PANES:
                        np.add(self._mix_acc, pcm_i.astype(np.float32), out=self._mix_acc)
                        has_output_audio = True

            if tx_pane is not None:
                target_ng = 0.0
                self._noise_gain_curr = 0.0
                self._crackle_level_curr = 0.0
            else:
                target_ng = self.noise_gain_target if (self.tuning_mode and self.noise_on) else 0.0
            self._noise_gain_curr += 0.25 * (target_ng - self._noise_gain_curr)
            self._crackle_level_curr += 0.25 * (self.crackle_level_target - self._crackle_level_curr)

            if self._noise_gain_curr > 0.008:
                self._qrn_env = max(
                    0.74,
                    min(
                        1.30,
                        self._qrn_env * 0.96
                        + 0.04 * (1.0 + 0.45 * float(self._rng.standard_normal())),
                    ),
                )
                raw_n = self._rng.standard_normal(BLOCKSIZE, dtype=np.float32) * self._qrn_env

                if self._crackle_level_curr > 0.05:
                    cl = self._crackle_level_curr
                    if float(self._rng.random()) < (0.08 + 0.22 * cl):
                        n_clicks = int(self._rng.integers(1, 4))
                        for _ in range(n_clicks):
                            pos = int(self._rng.integers(0, BLOCKSIZE - 2))
                            amp = float(self._rng.uniform(3.2, 8.2)) * (0.45 + 0.55 * cl)
                            pol = 1.0 if float(self._rng.random()) < 0.5 else -1.0
                            raw_n[pos] += pol * amp
                            raw_n[pos + 1] -= pol * amp * 0.45
                    if float(self._rng.random()) < (0.012 + 0.045 * cl):
                        pos = int(self._rng.integers(0, BLOCKSIZE - 4))
                        amp = float(self._rng.uniform(9.5, 16.0)) * (0.40 + 0.60 * cl)
                        pol = 1.0 if float(self._rng.random()) < 0.5 else -1.0
                        raw_n[pos] += pol * amp
                        raw_n[pos + 1] += pol * amp * 0.55
                        raw_n[pos + 2] -= pol * amp * 0.35

                ext_n = np.concatenate((self._noise_tail, raw_n))
                self._noise_tail = ext_n[-len(self._noise_tail) :].copy()
                bp_n = np.convolve(ext_n, self._noise_bp_kernel, mode="valid")
                np.add(self._mix_acc, bp_n * (1450.0 * self._noise_gain_curr), out=self._mix_acc)
                has_output_audio = True

            if not has_output_audio or (tx_pane is not None and not tx_echo):
                outdata[:] = self._zero_out
                self.current_db = -60.0
                if (now - self._peak_hold_ts) > 1.2:
                    self.peak_db = -60.0
                return

            np.clip(self._mix_acc, -32768.0, 32767.0, out=self._mix_acc)
            mixed = self._mix_acc.astype(np.int16)
            outdata[:] = mixed.reshape(-1, 1)

            db = calc_db(mixed)
            self.current_db = db
            if db >= self.peak_db or (now - self._peak_hold_ts) > 1.2:
                self.peak_db = db
                self._peak_hold_ts = now

        opts = dict(samplerate=SAMPLERATE, channels=CHANNELS, blocksize=BLOCKSIZE,
                    dtype="int16", callback=sd_callback, latency="low")
        try:
            self._stream = sd.OutputStream(device=device_index("output"), **opts)
        except Exception:
            self._stream = sd.OutputStream(**opts)
        self._stream.start()

    def reopen(self) -> None:
        if self._stream is None:
            return
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass
        self._stream = None
        self.start()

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
        self.tx_active_pane = None
        self.tx_allow_echo = False
        self.current_db = -60.0
        self.peak_db = -60.0
        self._noise_gain_curr = 0.0
        self._crackle_level_curr = 0.0
        for i in range(TOTAL_MIXER_SLOTS):
            self.slot_db[i] = -60.0
            self.slot_peak_db[i] = -60.0
            self.slot_spectrum[i].fill(0.0)

    def reset_slot_dsp(self, mslot: int) -> None:
        if 0 <= mslot < TOTAL_MIXER_SLOTS:
            self.slot_db[mslot] = -60.0
            self.slot_peak_db[mslot] = -60.0
            self.slot_spectrum[mslot].fill(0.0)
            self.slot_spec_ts[mslot] = 0.0
            self._hilbert_tails[mslot].fill(0.0)
            self._ssb_phases[mslot] = 0.0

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
        tx_pane = self.tx_active_pane
        if tx_pane is not None and (not self.tx_allow_echo or rb.pane_idx != tx_pane):
            return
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
        if s and s != OFF_SLUG and s != ADMIN_SLUG and not s.startswith(XLX_PREFIX) and s not in room_map:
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
            headers={"User-Agent": USER_AGENT},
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
            headers={"User-Agent": USER_AGENT},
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
OTN_KEEP_SEC = 900
try:
    import websockets
except ImportError:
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
    parts = str(text).strip().lstrip("vV").split("-")[0].split(".")
    if not all(x.isdecimal() for x in parts):
        return ()
    nums = [int(x) for x in parts]
    return tuple(nums + [0] * (3 - len(nums)))


def fetch_update() -> Optional[tuple]:
    resp = requests.get(
        f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
        timeout=8,
    )
    resp.raise_for_status()
    tag = str(resp.json().get("tag_name", ""))
    if parse_version(tag) > parse_version(APP_VERSION):
        return tag, f"https://github.com/{GITHUB_REPO}/releases/latest"
    return None


XLX_PREFIX = "xlx:"
XLX_INTERVAL = 30


class XlxTableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.stack = []
        self._skip_depth = 0
        self._in_title = False
        self._in_heading = False
        self.title_chunks: List[str] = []
        self.heading_chunks: List[str] = []
        self.body_chunks: List[str] = []

    def _close_cell(self):
        t = self.stack[-1] if self.stack else None
        if t and t["cell"] is not None:
            cell = t["cell"]
            cell["text"] = " ".join("".join(cell["text"]).split())
            t["rows"][-1].append(cell)
            t["cell"] = None

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip_depth += 1
            return
        if tag == "title":
            self._in_title = True
        elif tag in ("h1", "h2", "h3"):
            self._in_heading = True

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
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_chunks.append(data)
        if self._in_heading:
            self.heading_chunks.append(data)
        self.body_chunks.append(data)
        if self.stack and self.stack[-1]["cell"] is not None:
            self.stack[-1]["cell"]["text"].append(data)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag == "title":
            self._in_title = False
        elif tag in ("h1", "h2", "h3"):
            self._in_heading = False
            self.heading_chunks.append(" ")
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


def extract_xlx_id(title_txt: str, heading_txt: str, body_txt: str, url: str = "") -> str:
    url_part = ""
    if url:
        up = urllib.parse.urlparse(url)
        url_part = f"{up.netloc} {up.path}"

    for src in (title_txt, heading_txt, body_txt, url_part):
        m = re.search(r"\bXLX[-_ ]?(\d{3})\b", src or "", re.IGNORECASE)
        if m:
            return f"XLX{m.group(1)}"

    for src in (title_txt, heading_txt, url_part):
        m = re.search(r"\bXLX([A-Z0-9]{3})\b", src or "", re.IGNORECASE)
        if m and any(ch.isdigit() for ch in m.group(1)):
            return f"XLX{m.group(1).upper()}"
    return ""


def parse_xlx(html: str, url: str = "") -> tuple:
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
                heard.append((r[ci]["text"].split()[0].upper(), r[-1]["text"], ts))
        elif any(c["children"] for r in rows[1:] for c in r):
            for r in rows[1:]:
                for name, cell in zip(head, r):
                    for child in cell["children"]:
                        for crow in child:
                            for c in crow:
                                if c["text"]:
                                    nodes.append((c["text"].upper(), name))
    if not nodes and not heard:
        raise ValueError(L("XLXダッシュボードの形式ではありません", "Not an XLX dashboard", "Ce n'est pas un tableau XLX", "Это не панель XLX"))

    xlx_id = extract_xlx_id(
        " ".join(p.title_chunks),
        " ".join(p.heading_chunks),
        " ".join(p.body_chunks),
        url,
    )
    return nodes, heard, xlx_id


def short_module(name: str) -> str:
    words = name.split()
    if words and re.fullmatch(r"[A-Z]", words[-1]):
        return words[-1]
    return name[:3]


def fetch_xlx(url: str) -> tuple:
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=10)
    resp.raise_for_status()
    try:
        html = resp.content.decode("utf-8")
    except UnicodeDecodeError:
        html = resp.content.decode("latin-1")
    return parse_xlx(html, url=url)


# --- PTT / サインイン設定 -------------------------------------------------
PTT_TOT_SEC = 60.0
PTT_WARN1_SEC = 50.0
PTT_WARN2_SEC = 55.0
ROGER_BEEP_ON_AIR = True
TONE_RATE = 44100
LOGIN_TIMEOUT_SEC = 600
LOGIN_URL = "https://qso1.net/beacon"

TONE_SPECS = {
    "permit": [("sine", 1800, 40, 30), ("sine", 1800, 40, 0)],
    "roger": [("triangle", 1600, 45, 10), ("triangle", 1200, 45, 10), ("triangle", 800, 90, 0)],
    "bonk": [("sine", 620, 75, 20), ("sine", 360, 180, 0)],
    "warn50": [("sine", 1000, 120, 0)],
    "warn55": [("sine", 1400, 80, 60), ("sine", 1400, 80, 60), ("sine", 1400, 80, 0)],
}


def synth_tone(spec: list, rate: int = TONE_RATE, amp: float = 0.45) -> np.ndarray:
    out = []
    phase = 0.0
    for wav_kind, freq, dur_ms, gap_ms in spec:
        n = int(round(rate * dur_ms / 1000.0))
        step = 2.0 * math.pi * freq / rate
        ph = phase + step * np.arange(n)
        phase = (phase + step * n) % (2.0 * math.pi)
        y = np.sin(ph)
        if wav_kind == "triangle":
            y = (2.0 / math.pi) * np.arcsin(y)
        fade = min(int(round(rate * 0.005)), n // 2)
        env = np.ones(n)
        env[:fade] = np.linspace(0.0, 1.0, fade)
        env[n - fade:] = np.linspace(1.0, 0.0, fade)
        out.append(y * env * amp)
        out.append(np.zeros(int(round(rate * gap_ms / 1000.0))))
    return (np.concatenate(out) * 32767.0).astype(np.int16)


def ensure_tone_files() -> Dict[str, str]:
    folder = os.path.join(os.path.dirname(get_config_path()), "sounds")
    os.makedirs(folder, exist_ok=True)
    paths = {}
    for name, spec in TONE_SPECS.items():
        path = os.path.join(folder, f"{name}.wav")
        with wave.open(path, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(TONE_RATE)
            f.writeframes(synth_tone(spec).tobytes())
        paths[name] = path
    return paths


TONE_PATHS: Dict[str, str] = {}


# --- 音声デバイス ---------------------------------------------------------
AUDIO_DEVICE_NAMES = {"input": "", "output": ""}


def list_audio_devices(kind: str) -> List[tuple]:
    try:
        api = sd.query_hostapis()[0]
        for h in sd.query_hostapis():
            if h["name"] == "MME":
                api = h
        devs = sd.query_devices()
        return [(i, devs[i]["name"]) for i in api["devices"] if devs[i][f"max_{kind}_channels"] > 0]
    except Exception:
        return []


def device_index(kind: str) -> Optional[int]:
    want = AUDIO_DEVICE_NAMES.get(kind) or ""
    return next((i for i, n in list_audio_devices(kind) if n == want), None) if want else None


LOGIN_NOTICE = {
    "ru": ("Экспериментально: вход через Google",
           "Это экспериментальная функция; изменения QSO One или Google могут её нарушить. "
           "Сообщите об этом JL1LBI.\n\nШАГИ\n"
           "1. Войдите в открывшемся браузере и ЗАКРОЙТЕ его.\n"
           "2. Он откроется снова свёрнутым. НЕ закрывайте его, иначе останется только приём.\n"
           "(Шаг 1 пропускается, если вход сохранён.)\n\nБЕЗОПАСНОСТЬ\n"
           "- Во время входа DashBoard PRO не подключён к браузеру и не обрабатывает пароль.\n"
           "- После входа для передачи используется ваша сессия.\n"
           "- Другие программы на этом ПК могут управлять этим браузером. "
           "Не используйте общий ПК и делайте Logout.\n\nПродолжить?"),
    "ja": ("試験機能: Googleサインイン (Web PTT有効化)",
           "これは試験機能です。QSO OneやGoogle側の仕様変更で、使えなくなる可能性があります。"
           "その際はJL1LBIまでフィードバックをお願いします。\n\n"
           "【手順】\n"
           "1. 開いたブラウザでサインインし、終わったらそのブラウザを閉じてください。\n"
           "2. ブラウザが自動で開き直し、最小化されます。こちらは閉じないでください。"
           "閉じるとログイン状態を使えなくなり、受信専用に戻ります。\n"
           "（保存済みのサインインがある場合、1は省略されます）\n\n"
           "【セキュリティ】\n"
           "・サインインの入力中、DashBoard PROはそのブラウザに接続しません。パスワードは扱いません。\n"
           "・サインイン後は、送信のためにログイン状態を利用します。\n"
           "・開き直したブラウザは、このPC内の他のプログラムからも操作される恐れがあります。"
           "共用PCでは使わず、使わないときは[Web PTT有効]をクリックして解除してください。\n\n続けますか？"),
    "en": ("Experimental: Google sign-in (Web PTT)",
           "This is an experimental feature. Changes by QSO One or Google may break it. "
           "If so, please send feedback to JL1LBI.\n\n"
           "STEPS\n"
           "1. Sign in using the browser that opens, then CLOSE that browser.\n"
           "2. It reopens automatically and is minimized. Do NOT close this one, "
           "or you will return to listen-only.\n"
           "(Step 1 is skipped if a saved sign-in exists.)\n\n"
           "SECURITY\n"
           "- DashBoard PRO is not connected to the browser while you sign in and never handles your password.\n"
           "- After sign-in it uses your session to transmit.\n"
           "- Other programs on this PC could control the reopened browser. "
           "Do not use a shared PC, and disable Web PTT when not in use.\n\nContinue?"),
    "fr": ("Fonction expérimentale : connexion Google (Web PTT)",
           "Cette fonction est expérimentale. Un changement chez QSO One ou Google peut la rendre inutilisable. "
           "Dans ce cas, merci de le signaler à JL1LBI.\n\n"
           "ÉTAPES\n"
           "1. Connectez-vous dans le navigateur qui s'ouvre, puis FERMEZ-LE.\n"
           "2. Il se rouvre automatiquement, réduit. Ne fermez PAS celui-ci, "
           "sinon vous repassez en écoute seule.\n"
           "(L'étape 1 est ignorée si une connexion est déjà enregistrée.)\n\n"
           "SÉCURITÉ\n"
           "- DashBoard PRO n'est pas relié au navigateur pendant la saisie et ne traite jamais votre mot de passe.\n"
           "- Après connexion, il utilise votre session pour émettre.\n"
           "- D'autres programmes de ce PC pourraient contrôler le navigateur rouvert. "
           "Évitez un PC partagé et désactivez Web PTT après usage.\n\nContinuer ?"),
}


def play_tone(name: str) -> None:
    try:
        if not TONE_PATHS:
            TONE_PATHS.update(ensure_tone_files())
        tone = synth_tone(TONE_SPECS[name])
        n_out = int(len(tone) * SAMPLERATE / TONE_RATE)
        data = np.interp(np.arange(n_out) * TONE_RATE / SAMPLERATE,
                         np.arange(len(tone)), tone).astype(np.int16)
        sd.play(np.pad(data, (0, SAMPLERATE // 10)), SAMPLERATE, device=device_index("output"))
    except Exception:
        pass


# --- ブラウザによるサインイン --------------------------------------------
def find_chromium_browser() -> Optional[tuple]:
    known = {"chrome": "chrome.exe", "edge": "msedge.exe", "brave": "brave.exe"}
    if not sys.platform.startswith("win"):
        for name, exe in (("chrome", "google-chrome"), ("chromium", "chromium"), ("edge", "microsoft-edge")):
            path = shutil.which(exe)
            if path:
                return path, name
        return None

    import winreg

    order = ["edge", "chrome", "brave"]
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
        ) as key:
            prog_id = str(winreg.QueryValueEx(key, "ProgId")[0]).lower()
        for prefix, name in (("chromehtml", "chrome"), ("msedge", "edge"), ("bravehtml", "brave")):
            if prog_id.startswith(prefix):
                order.remove(name)
                order.insert(0, name)
    except OSError:
        pass

    for name in order:
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(
                    hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{known[name]}"
                ) as key:
                    path = winreg.QueryValueEx(key, None)[0].strip('"')
                if os.path.exists(path):
                    return path, name
            except OSError:
                continue
    return None


class BrowserSession:
    def __init__(self):
        self._lock = threading.Lock()
        self.signed_in = False
        self.browser_name = ""
        self.profile = ""
        self.port: Optional[int] = None
        self.http = requests.Session()
        self.http.trust_env = False

    def _get(self, path: str):
        return self.http.get(f"http://127.0.0.1:{self.port}{path}", timeout=2).json()

    def _read_port(self) -> Optional[int]:
        try:
            with open(os.path.join(self.profile, "DevToolsActivePort"), encoding="utf-8") as f:
                return int(f.readline().strip())
        except (OSError, ValueError):
            return None

    def alive(self) -> bool:
        if self.port is None:
            return False
        try:
            self._get("/json/version")
            return True
        except Exception:
            return False

    def _prepare(self) -> str:
        found = find_chromium_browser()
        if found is None:
            raise RuntimeError(L("Edge / Chrome / Brave が見つかりません", "Edge / Chrome / Brave not found", "Edge / Chrome / Brave introuvable", "Edge / Chrome / Brave не найдены"))
        exe, self.browser_name = found
        self.profile = os.path.join(os.path.dirname(get_config_path()), f"login-profile-{self.browser_name}")
        os.makedirs(self.profile, exist_ok=True)
        return exe

    def _profile_locked(self) -> bool:
        if not sys.platform.startswith("win"):
            return os.path.lexists(os.path.join(self.profile, "SingletonLock"))
        path = os.path.join(self.profile, "lockfile")
        if not os.path.exists(path):
            return False
        try:
            os.remove(path)
            return False
        except OSError:
            return True

    def launch(self) -> None:
        exe = self._prepare()
        self.port = self._read_port()
        if self.alive():
            return
        try:
            os.remove(os.path.join(self.profile, "DevToolsActivePort"))
        except OSError:
            pass
        subprocess.Popen([
            exe,
            f"--user-data-dir={self.profile}",
            "--remote-debugging-port=0",
            "--no-first-run",
            "--no-default-browser-check",
            "--new-window",
            LOGIN_URL,
        ])
        for _ in range(60):
            time.sleep(0.25)
            self.port = self._read_port()
            if self.alive():
                return
        raise RuntimeError(L("ブラウザに接続できません", "Cannot connect to the browser", "Connexion au navigateur impossible", "Нет связи с браузером"))

    def _cdp(self, ws_url: str, method: str, params: Optional[dict] = None) -> dict:
        from websockets.sync.client import connect

        with connect(ws_url, open_timeout=5, max_size=8_000_000) as ws:
            ws.send(json.dumps({"id": 1, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(ws.recv(timeout=15))
                if msg.get("id") == 1:
                    if "error" in msg:
                        raise RuntimeError(str(msg["error"].get("message")))
                    return msg.get("result", {})

    def _page(self) -> dict:
        pages = [t for t in self._get("/json/list") if t.get("type") == "page"]
        if not pages:
            raise RuntimeError(L("ブラウザのタブがありません", "No browser tab", "Aucun onglet", "Нет вкладки браузера"))
        for t in pages:
            if str(t.get("url", "")).startswith("https://qso1.net/"):
                return t
        return pages[0]

    def _has_auth_cookie(self) -> bool:
        res = self._cdp(
            self._page()["webSocketDebuggerUrl"], "Network.getCookies", {"urls": ["https://qso1.net/"]}
        )
        return any(
            re.match(r"^sb-.+-auth-token(\.\d+)?$", c.get("name", ""))
            for c in res.get("cookies", [])
        )

    def request_token(self, slug: str) -> dict:
        body = json.dumps({"room": slug, "web": True})
        js = (
            "fetch('/api/beacon/w/token',{method:'POST',headers:{'Content-Type':'application/json'},"
            f"body:JSON.stringify({body})}})"
            ".then(async r=>JSON.stringify({status:r.status,data:await r.json()}))"
        )
        with self._lock:
            page = self._page()
            if not str(page.get("url", "")).startswith("https://qso1.net/"):
                self._cdp(page["webSocketDebuggerUrl"], "Page.navigate", {"url": LOGIN_URL})
                time.sleep(3.0)
                page = self._page()
            res = self._cdp(
                page["webSocketDebuggerUrl"],
                "Runtime.evaluate",
                {"expression": js, "awaitPromise": True, "returnByValue": True},
            )
        out = json.loads(res["result"]["value"])
        if out["status"] != 200:
            raise RuntimeError(f"token API {out['status']}")
        return out["data"]

    def _minimize(self) -> None:
        try:
            browser_ws = self._get("/json/version")["webSocketDebuggerUrl"]
            win = self._cdp(browser_ws, "Browser.getWindowForTarget", {"targetId": self._page()["id"]})
            self._cdp(browser_ws, "Browser.setWindowBounds",
                      {"windowId": win["windowId"], "bounds": {"windowState": "minimized"}})
        except Exception:
            pass

    def _try_session(self, verify_slug: str, stop_ev: threading.Event) -> Optional[str]:
        self.launch()
        self._minimize()
        start = time.time()
        while time.time() - start < 25 and not stop_ev.is_set():
            time.sleep(1.0)
            try:
                if not self._has_auth_cookie():
                    if time.time() - start > 8:
                        break
                    continue
                ident = str(self.request_token(verify_slug).get("identity") or "")
                if ident and not ident.startswith("LISTENER-"):
                    return ident
                time.sleep(3.0)
            except Exception:
                continue
        return None

    def _close_and_wait(self) -> None:
        self.close()
        for _ in range(40):
            if not self._profile_locked():
                return
            time.sleep(0.25)
        raise RuntimeError(L("専用ブラウザを閉じてから、もう一度Web PTT有効化を押してください", "Close the dedicated browser, then press Enable Web PTT again", "Fermez le navigateur dédié puis réessayez", "Закройте этот браузер и повторите"))

    def _manual_login(self, stop_ev: threading.Event) -> None:
        exe = self._prepare()
        proc = subprocess.Popen([
            exe,
            f"--user-data-dir={self.profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-mode",
            "--new-window",
            LOGIN_URL,
        ])
        time.sleep(3.0)
        deadline = time.time() + LOGIN_TIMEOUT_SEC
        while time.time() < deadline:
            if stop_ev.is_set():
                raise RuntimeError(L("サインインを中止しました", "Sign-in cancelled", "Connexion annulée", "Вход отменён"))
            if proc.poll() is not None and not self._profile_locked():
                return
            time.sleep(1.0)
        raise RuntimeError(L("サインインがタイムアウトしました", "Sign-in timed out", "Connexion expirée", "Время входа истекло"))

    def sign_in(self, verify_slug: str, stop_ev: threading.Event, notify) -> str:
        self._prepare()
        self.port = self._read_port()
        if self.alive():
            self._close_and_wait()
        ident = None
        if not self._profile_locked():
            ident = self._try_session(verify_slug, stop_ev)
        if ident is None:
            self._close_and_wait()
            notify(L("サインイン後、そのブラウザを閉じてください", "After signing in, close that browser", "Après connexion, fermez ce navigateur", "После входа закройте этот браузер"))
            self._manual_login(stop_ev)
            notify(L("サインインを確認しています", "Checking sign-in", "Vérification de la connexion", "Проверка входа"))
            ident = self._try_session(verify_slug, stop_ev)
        if stop_ev.is_set():
            raise RuntimeError(L("サインインを中止しました", "Sign-in cancelled", "Connexion annulée", "Вход отменён"))
        if ident is None:
            raise RuntimeError(L("サインインを確認できませんでした", "Could not verify sign-in", "Connexion non vérifiée", "Не удалось подтвердить вход"))
        self.signed_in = True
        return ident

    def close(self) -> None:
        self.signed_in = False
        try:
            self._cdp(self._get("/json/version")["webSocketDebuggerUrl"], "Browser.close")
        except Exception:
            pass
        self.port = None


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
        self.slot_slugs: Dict[int, str] = {}
        self.slot_muted: Dict[int, bool] = {i: False for i in range(MAX_PANES)}
        self.slot_sync_cbs: Dict[int, callable] = {}

        self.dial_tasks: Dict[str, tuple[int, asyncio.Task]] = {}
        self.dial_sync_cbs: Dict[str, callable] = {}
        self._free_dial_mslots: List[int] = list(range(MAX_PANES, TOTAL_MIXER_SLOTS))

        self.bg_tasks: List[asyncio.Task] = []

        self.auth = BrowserSession()
        self.rooms: Dict[int, rtc.Room] = {}
        self.authed: Set[int] = set()
        self.dup_slugs: Dict[str, str] = {}
        self.echo_panes: Set[int] = set()
        self.tx_tracks: Dict[int, tuple] = {}
        self.tx_idx: Optional[int] = None
        self.tx_stop = threading.Event()
        self.mic_db: float = -60.0
        self.mic_ts: float = 0.0
        self._mic_monitor = None

    def feed_mic_level(self, indata) -> None:
        peak = int(np.abs(indata.astype(np.int32)).max()) if indata.size else 0
        self.mic_db = max(-60.0, 20.0 * math.log10(max(peak, 1) / 32768.0))
        self.mic_ts = time.monotonic()

    @property
    def monitoring(self) -> bool:
        return self._mic_monitor is not None

    def start_monitor(self) -> None:
        self.stop_monitor()
        stream = sd.InputStream(
            device=device_index("input"), samplerate=SAMPLERATE, channels=CHANNELS,
            dtype="int16", blocksize=BLOCKSIZE,
            callback=lambda indata, f, t, st: self.feed_mic_level(indata),
        )
        stream.start()
        self._mic_monitor = stream

    def stop_monitor(self) -> None:
        stream, self._mic_monitor = self._mic_monitor, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def ptt_ready(self, idx: int) -> bool:
        return self.auth.signed_in and idx in self.authed and idx in self.rooms

    def start_tx(self, idx: int) -> bool:
        if self.tx_idx is not None or not self.ptt_ready(idx):
            return False
        self.tx_idx = idx
        self.tx_stop = threading.Event()
        self.audio_mixer.set_tx_mute(idx, allow_echo=(idx in self.echo_panes))
        self.loop.call_soon_threadsafe(self._sync_all_slots_audio)
        asyncio.run_coroutine_threadsafe(self._tx(idx, self.tx_stop), self.loop)
        return True

    def stop_tx(self) -> None:
        self.tx_stop.set()

    async def _tx(self, idx: int, stop_ev: threading.Event) -> None:
        room = self.rooms.get(idx)
        track = None
        try:
            cached = self.tx_tracks.get(idx)
            if cached and cached[0] is room:
                _, source, track = cached
                track.unmute()
            else:
                source = rtc.AudioSource(SAMPLERATE, CHANNELS)
                track = rtc.LocalAudioTrack.create_audio_track("mic", source)
                await asyncio.wait_for(
                    room.local_participant.publish_track(
                        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
                    ),
                    timeout=8,
                )
                self.tx_tracks[idx] = (room, source, track)
            if stop_ev.is_set():
                return
            play_tone("permit")
            await asyncio.sleep(0.18)

            loop = asyncio.get_running_loop()
            frames_q: asyncio.Queue = asyncio.Queue(maxsize=50)

            def offer(data: bytes) -> None:
                if not frames_q.full():
                    frames_q.put_nowait(data)

            def mic_cb(indata, frames, time_info, status):
                self.feed_mic_level(indata)
                loop.call_soon_threadsafe(offer, indata.tobytes())

            with sd.InputStream(device=device_index("input"), samplerate=SAMPLERATE, channels=CHANNELS, dtype="int16",
                                blocksize=BLOCKSIZE, callback=mic_cb):
                self._emit("ptt_live", idx)
                started = time.monotonic()
                while not stop_ev.is_set() and time.monotonic() - started < PTT_TOT_SEC:
                    try:
                        data = await asyncio.wait_for(frames_q.get(), 0.1)
                    except asyncio.TimeoutError:
                        continue
                    await source.capture_frame(rtc.AudioFrame(data, SAMPLERATE, CHANNELS, len(data) // 2))

            play_tone("roger")
            if ROGER_BEEP_ON_AIR and self.rooms.get(idx) is room:
                beep = synth_tone(TONE_SPECS["roger"])
                n_out = int(len(beep) * SAMPLERATE / TONE_RATE)
                res = np.interp(np.arange(n_out) * TONE_RATE / SAMPLERATE,
                                np.arange(len(beep)), beep).astype(np.int16)
                res = np.pad(res, (0, -len(res) % BLOCKSIZE))
                for off in range(0, len(res), BLOCKSIZE):
                    chunk = res[off : off + BLOCKSIZE]
                    await source.capture_frame(rtc.AudioFrame(chunk.tobytes(), SAMPLERATE, CHANNELS, BLOCKSIZE))
                await asyncio.wait_for(source.wait_for_playout(), timeout=2)
                await asyncio.sleep(0.15)
        except Exception as ex:
            self._emit("ptt_error", idx, f"{type(ex).__name__}: {str(ex)[:40]}")
        finally:
            if track is not None:
                try:
                    track.mute()
                except Exception:
                    pass
            self.tx_idx = None
            self.audio_mixer.set_tx_mute(None, False)
            self._sync_all_slots_audio()
            self._emit("ptt_end", idx)

    async def _slot_token(self, idx: int, slug: str) -> dict:
        self.authed.discard(idx)
        if self.auth.signed_in and slug not in self.dup_slugs:
            try:
                info = await asyncio.to_thread(self.auth.request_token, slug)
                if not str(info.get("identity") or "").startswith("LISTENER-"):
                    self.authed.add(idx)
                    return info
                self._emit("log_msg", L(f"CH{idx + 1}: 受信専用トークン", f"CH{idx + 1}: listen-only token", f"CH{idx + 1} : écoute seule", f"CH{idx + 1}: только приём"))
                return info
            except Exception as ex:
                self._emit("log_msg", L(f"CH{idx + 1} 認証ERR: {str(ex)[:28]}", f"CH{idx + 1} auth error: {str(ex)[:28]}", f"CH{idx + 1} erreur d'auth : {str(ex)[:28]}", f"CH{idx + 1} ошибка входа: {str(ex)[:28]}"))
        return await asyncio.to_thread(fetch_listen_token, slug)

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
            self.loop.create_task(self._auth_watch_loop()),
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
                async with websockets.connect(
                    OTN_URL, origin="https://qso1.net", user_agent_header=USER_AGENT
                ) as ws:
                    self._emit("otn_state", "")
                    async for raw in ws:
                        try:
                            msg = json.loads(raw)
                        except ValueError:
                            continue
                        if isinstance(msg, dict):
                            self._emit("otn_msg", msg)
                            delay = 5
                self._emit("otn_state", L("切断（再接続中）", "Disconnected (retrying)", "Déconnecté (reconnexion)", "Отключено (повтор)"))
            except Exception:
                self._emit("otn_state", L("接続失敗（再接続中）", "Failed (retrying)", "Échec (reconnexion)", "Сбой (повтор)"))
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

    async def _auth_watch_loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            if self.auth.signed_in and not await asyncio.to_thread(self.auth.alive):
                self.auth.signed_in = False
                self._emit("auth_lost")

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
        for cb in list(self.dial_sync_cbs.values()):
            cb()

    def set_slot_muted(self, idx: int, muted: bool) -> None:
        self.slot_muted[idx] = muted
        cb = self.slot_sync_cbs.get(idx)
        if cb is not None:
            self.loop.call_soon_threadsafe(cb)

    def refresh_catalog(self, extra_slugs: List[str]) -> None:
        asyncio.run_coroutine_threadsafe(self._refresh_catalog(extra_slugs), self.loop)

    async def _refresh_catalog(self, extra_slugs: List[str]) -> None:
        extra_slugs = [x for x in extra_slugs if x != ADMIN_SLUG and not x.startswith(XLX_PREFIX)]
        snap = await asyncio.to_thread(fetch_network_snapshot, extra_slugs)
        self._emit("network_snapshot", snap)

    def start_slot(self, idx: int, slug: str, muted: bool) -> None:
        self.slot_muted[idx] = muted
        self.dup_slugs.pop(slug, None)
        asyncio.run_coroutine_threadsafe(self._start_slot(idx, slug), self.loop)

    def ensure_slot_running(self, idx: int, slug: str, muted: bool) -> None:
        self.slot_muted[idx] = muted
        asyncio.run_coroutine_threadsafe(self._ensure_slot_running(idx, slug), self.loop)

    def stop_slot(self, idx: int) -> None:
        asyncio.run_coroutine_threadsafe(self._stop_slot(idx), self.loop)

    def stop_all(self) -> None:
        asyncio.run_coroutine_threadsafe(self._stop_all(), self.loop)

    def sync_dial_slots(self, desired_slugs: List[str]) -> None:
        asyncio.run_coroutine_threadsafe(self._sync_dial_slots(list(desired_slugs)), self.loop)

    def ensure_audio_stream(self) -> None:
        self.loop.call_soon_threadsafe(self.audio_mixer.start)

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

    async def _ensure_slot_running(self, idx: int, slug: str) -> None:
        t = self.slot_tasks.get(idx)
        if t is not None and not t.done() and self.slot_slugs.get(idx) == slug:
            cb = self.slot_sync_cbs.get(idx)
            if cb is not None:
                cb()
            return
        await self._start_slot(idx, slug)

    async def _start_slot(self, idx: int, slug: str) -> None:
        await self._stop_slot(idx, stop_audio_if_empty=False)
        if not slug or slug == OFF_SLUG or slug == ADMIN_SLUG:
            return
        self.slot_slugs[idx] = slug
        if slug.startswith(XLX_PREFIX):
            url = slug[len(XLX_PREFIX):]
            self.slot_tasks[idx] = asyncio.create_task(self._run_reflector(idx, url))
            return
        self.audio_mixer.start()
        self.slot_tasks[idx] = asyncio.create_task(self._run_slot(idx, slug))

    async def _stop_slot(self, idx: int, stop_audio_if_empty: bool = True) -> None:
        if self.tx_idx == idx:
            self.tx_stop.set()
        self.slot_sync_cbs.pop(idx, None)
        self.slot_slugs.pop(idx, None)
        task = self.slot_tasks.pop(idx, None)
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.audio_mixer.reset_slot_dsp(idx)
        self._emit("pane_reset", idx, "OFF")
        if stop_audio_if_empty and not self.slot_tasks and not self.dial_tasks and not (
            self.audio_mixer.tuning_mode and self.audio_mixer.noise_on
        ):
            self.audio_mixer.stop()

    async def _stop_all(self) -> None:
        for idx in list(self.slot_tasks.keys()):
            await self._stop_slot(idx, stop_audio_if_empty=False)
        await self._stop_all_dial()
        if not (self.audio_mixer.tuning_mode and self.audio_mixer.noise_on):
            self.audio_mixer.stop()

    async def _sync_dial_slots(self, desired_slugs: List[str]) -> None:
        desired_set = set(desired_slugs)
        for slug in list(self.dial_tasks.keys()):
            if slug not in desired_set:
                await self._stop_dial_slot(slug)

        for slug in desired_slugs:
            if slug in self.dial_tasks:
                continue
            if not self._free_dial_mslots:
                break
            mslot = self._free_dial_mslots.pop(0)
            self.audio_mixer.start()
            self.audio_mixer.reset_slot_dsp(mslot)
            task = asyncio.create_task(self._run_dial_slot(slug, mslot))
            self.dial_tasks[slug] = (mslot, task)

    async def _stop_dial_slot(self, slug: str) -> None:
        self.dial_sync_cbs.pop(slug, None)
        item = self.dial_tasks.pop(slug, None)
        if item is not None:
            mslot, task = item
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            self.audio_mixer.reset_slot_dsp(mslot)
            if mslot not in self._free_dial_mslots:
                self._free_dial_mslots.append(mslot)
        self._emit("dial_removed", slug)

    async def _stop_all_dial(self) -> None:
        for slug in list(self.dial_tasks.keys()):
            await self._stop_dial_slot(slug)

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

    async def _run_dial_slot(self, slug: str, mslot: int) -> None:
        assert self.connect_lock is not None
        while True:
            self._emit("dial_state", slug, "WAIT", mslot, slug, [])
            room: Optional[rtc.Room] = None
            subscribed_tracks: Dict[str, tuple] = {}
            reader_tasks: Dict[str, asyncio.Task] = {}
            disconnected_event = asyncio.Event()
            prev_speakers: Set[str] = set()

            def should_decode(pub, ident: str) -> bool:
                if self.audio_mixer.global_muted or self.tx_idx is not None:
                    return False
                if is_call_matched(ident, self.muted_calls):
                    return False
                return (not pub.muted) or (ident in prev_speakers)

            def sync_readers() -> None:
                for sid, (trk, pub, ident) in list(subscribed_tracks.items()):
                    need = should_decode(pub, ident)
                    running = sid in reader_tasks and not reader_tasks[sid].done()
                    if need and not running:
                        key = f"dial:{slug}:{sid}"
                        reader_tasks[sid] = asyncio.create_task(
                            self._read_track(mslot, key, trk)
                        )
                    elif (not need) and running:
                        t = reader_tasks.pop(sid)
                        t.cancel()

            self.dial_sync_cbs[slug] = sync_readers
            room_name = slug

            try:
                token_info = await asyncio.to_thread(fetch_listen_token, slug)
                ws_url = token_info["url"]
                token = token_info["token"]
                room_name = sanitize_tui_text(token_info.get("room_name", slug))
                self._emit("dial_state", slug, "WAIT", mslot, room_name, [])

                async with self.connect_lock:
                    room = rtc.Room()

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

                    @room.on("track_unmuted")
                    def on_unmuted(participant, pub):
                        sync_readers()

                    @room.on("active_speakers_changed")
                    def on_speakers(speakers):
                        nonlocal prev_speakers
                        curr = {
                            s.identity
                            for s in speakers
                            if not s.identity.startswith("LISTENER-")
                        }
                        prev_speakers = curr
                        sync_readers()
                        self._emit("dial_state", slug, "RX", mslot, room_name, sorted(curr))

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

                    await asyncio.sleep(0.1)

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
                self._emit("dial_state", slug, "RX", mslot, room_name, sorted(prev_speakers))
                await disconnected_event.wait()

            except asyncio.CancelledError:
                raise
            except Exception:
                self._emit("dial_state", slug, "ERR", mslot, room_name, [])
            finally:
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

    async def _run_reflector(self, idx: int, url: str) -> None:
        url_xlx_id = extract_xlx_id("", "", "", url)
        init_name = url_xlx_id or "XLX"
        self._emit("pane_meta", idx, init_name, None, "XLX", "", url_xlx_id)
        self._emit("pane_status", idx, "WAIT")
        first_seen: Dict[str, float] = {}
        online = False
        counts = None
        last_xlx_id = url_xlx_id
        while True:
            try:
                nodes, heard, xlx_id = await asyncio.to_thread(fetch_xlx, url)
                if xlx_id and xlx_id != last_xlx_id:
                    last_xlx_id = xlx_id
                    self._emit(
                        "pane_meta", idx, xlx_id, None, "XLX", "", xlx_id
                    )
                now = time.time()
                calls: Dict[str, ParticipantInfo] = {}
                for call, module in nodes:
                    first_seen.setdefault(call, now)
                    calls[call] = ParticipantInfo(
                        identity=call, tag=short_module(module), joined_ts=first_seen[call]
                    )
                first_seen = {c: t for c, t in first_seen.items() if c in calls}
                if not online:
                    online = True
                    self._emit("pane_status", idx, "RX")
                self._emit("xlx_heard", idx, nodes, heard)
                self._emit("pane_roster", idx, calls, 0)
                if counts != len(nodes):
                    counts = len(nodes)
                    tag_s = f"({last_xlx_id}) " if last_xlx_id else ""
                    self._emit("log_msg", L(f"XLX取得{tag_s}: 接続{counts}局", f"XLX {tag_s}: {counts} connected", f"XLX {tag_s} : {counts} connectés", f"XLX {tag_s}: подключено {counts}"))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                online = False
                self._emit("pane_status", idx, "ERR")
                self._emit("log_msg", L(f"XLX取得失敗: {type(e).__name__}", f"XLX fetch failed: {type(e).__name__}", f"Échec XLX : {type(e).__name__}", f"Ошибка XLX: {type(e).__name__}"))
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
                if self.tx_idx is not None:
                    if idx != self.tx_idx or idx not in self.echo_panes:
                        return False
                if idx in self.echo_panes:
                    return True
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
                token_info = await self._slot_token(idx, slug)
                ws_url = token_info["url"]
                token = token_info["token"]
                room_name = sanitize_tui_text(token_info.get("room_name", slug))
                my_ident = str(token_info.get("identity") or "")
                rm_low = f"{slug} {room_name}".lower().replace("echolink", "")
                if "echo" in rm_low or "エコー" in room_name:
                    self.echo_panes.add(idx)
                else:
                    self.echo_panes.discard(idx)
                self._emit(
                    "pane_meta",
                    idx,
                    room_name,
                    token_info.get("node"),
                    str(token_info.get("kind") or "").upper(),
                    str(token_info.get("identity") or ""),
                    "",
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

                    rejoin_pending = False

                    def check_rejoin() -> None:
                        nonlocal rejoin_pending
                        ident = self.dup_slugs.get(slug)
                        if not ident or rejoin_pending or ident in room.remote_participants:
                            return

                        def confirm() -> None:
                            nonlocal rejoin_pending
                            rejoin_pending = False
                            if (not disconnected_event.is_set() and slug in self.dup_slugs
                                    and ident not in room.remote_participants):
                                self.dup_slugs.pop(slug, None)
                                self._emit("log_msg", L(f"CH{idx + 1}: {ident} が空いたので再入室", f"CH{idx + 1}: {ident} free, rejoining", f"CH{idx + 1} : {ident} libre, retour", f"CH{idx + 1}: {ident} свободен, перезаход"))
                                disconnected_event.set()

                        rejoin_pending = True
                        asyncio.get_running_loop().call_later(5.0, confirm)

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
                        check_rejoin()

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
                            if idx in self.echo_panes:
                                self._emit("log_msg", L(f"CH{idx + 1} Echo受信トラック: {p.identity}", f"CH{idx + 1} Echo track: {p.identity}", f"CH{idx + 1} piste Echo : {p.identity}", f"CH{idx + 1} дорожка Echo: {p.identity}"))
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
                        own = room.local_participant.identity
                        curr = {
                            s.identity
                            for s in speakers
                            if not s.identity.startswith("LISTENER-") and s.identity != own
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
                        if reason == rtc.DisconnectReason.DUPLICATE_IDENTITY:
                            self.dup_slugs[slug] = my_ident
                            self._emit("log_msg", L(f"CH{idx + 1}: 重複ログイン -> 受信専用で待機", f"CH{idx + 1}: duplicate login -> listen-only", f"CH{idx + 1} : doublon -> écoute seule", f"CH{idx + 1}: двойной вход -> только приём"))
                        if self.tx_idx == idx:
                            self.tx_stop.set()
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
                                self._emit("log_msg", L(f"CH{idx + 1} 統計ERR: {str(ex)[:28]}", f"CH{idx + 1} stats error: {str(ex)[:28]}", f"CH{idx + 1} erreur stats : {str(ex)[:28]}", f"CH{idx + 1} ошибка статистики: {str(ex)[:28]}"))
                        await asyncio.sleep(1.5)

                stats_task = asyncio.create_task(poll_rtc_stats())

                self.rooms[idx] = room
                push_roster_snapshot()
                self._emit("pane_status", idx, "RX")
                check_rejoin()
                await disconnected_event.wait()

            except asyncio.CancelledError:
                raise
            except Exception:
                self._emit("pane_reset", idx, "ERR")
            finally:
                if self.tx_idx == idx:
                    self.tx_stop.set()
                if room is not None and self.rooms.get(idx) is room:
                    self.rooms.pop(idx, None)
                    self.authed.discard(idx)
                cached = self.tx_tracks.get(idx)
                if cached and cached[0] is room:
                    self.tx_tracks.pop(idx, None)
                    try:
                        await cached[1].aclose()
                    except Exception:
                        pass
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


# ========== Beacon status API（Adminモード） ==========
ADMIN_SLUG = "beaconapi:"
BAPI_BASE = "https://beacon-api.qso1.net/api/v1"
BAPI_PREFERRED_ROOM = "r-7bad2a17"
BAPI_DETAIL_SEC = 5
BAPI_HISTORY_SEC = 60
BAPI_MAX_BACKOFF = 60
BAPI_LIMIT = 55
BAPI_LANGS = ["ja", "en", "fr", "ru"]

BAPI_TEXT = {
    "menu": ("Beacon API（管理者モード）…", "Beacon API (Admin mode)…", "Beacon API (mode admin)…", "Beacon API (режим администратора)…"),
    "key_title": ("APIキー（任意・上級者向け）", "API key (optional, advanced)", "Clé API (option avancée)", "Ключ API (необязательно)"),
    "key_help": ("自分が owner/admin のルームを詳しく見るための機能です。通常の利用には不要です。\n\n発行: qso1.net → Account > API keys\nキー（qb1_…）の表示は一度だけです。\n\n注意: 共有PCや公開ページにキーを置かないでください。",
                 "Detailed view of rooms you own or administer. Not needed for normal use.\n\nCreate one: qso1.net → Account > API keys\nThe key (qb1_…) is shown only once.\n\nNever store it on a shared PC or a public page.",
                 "Vue détaillée des salons dont vous êtes propriétaire ou admin. Inutile en usage normal.\n\nCréation : qso1.net → Account > API keys\nLa clé (qb1_…) n'est affichée qu'une fois.\n\nNe la mettez pas sur un PC partagé ou une page publique.",
                 "Подробный просмотр комнат, где вы владелец или админ. Для обычной работы не нужен.\n\nСоздание: qso1.net → Account > API keys\nКлюч (qb1_…) показывается только один раз.\n\nНе храните его на общем ПК или открытой странице."),
    "save": ("保存して接続", "Save & connect", "Enregistrer", "Сохранить"),
    "open_keys": ("発行ページを開く", "Open key page", "Page des clés", "Страница ключей"),
    "bad_key": ("キーは qb1_ で始まる、空白のない英数字です。", "A key starts with qb1_ and has no spaces.", "La clé commence par qb1_, sans espace.", "Ключ начинается с qb1_ и не содержит пробелов."),
    "enc_on": ("保存: Windowsで暗号化", "Stored: encrypted by Windows", "Stockée : chiffrée par Windows", "Хранится: зашифрован Windows"),
    "enc_off": ("保存: 平文のローカルファイル", "Stored: plain local file", "Stockée : fichier local en clair", "Хранится: открытый локальный файл"),
    "delete": ("キー削除", "Delete key", "Supprimer", "Удалить ключ"),
    "delete_q": ("保存したAPIキーを削除しますか？\n（無効化は qso1.net 側で行ってください）", "Delete the saved API key?\n(Revoke it on qso1.net if needed.)", "Supprimer la clé enregistrée ?\n(Révoquez-la sur qso1.net.)", "Удалить сохранённый ключ?\n(Отозвать — на qso1.net.)"),
    "refresh": ("更新", "Refresh", "Actualiser", "Обновить"),
    "auto": ("自動", "Auto", "Auto", "Авто"),
    "history": ("履歴", "History", "Historique", "История"),
    "raw": ("生JSON", "Raw JSON", "JSON brut", "JSON"),
    "expand": ("拡大", "Expand", "Agrandir", "Окно"),
    "change": ("ペイン変更", "Change pane", "Changer", "Панель"),
    "test": ("接続テスト", "Test", "Tester", "Проверка"),
    "no_room": ("ルーム未取得", "No room", "Aucun salon", "Нет комнаты"),
    "loading": ("取得中…", "Loading…", "Chargement…", "Загрузка…"),
    "next": ("次回更新まで {} 秒", "next in {} s", "prochaine dans {} s", "обновление через {} с"),
    "retry": ("再試行まで {} 秒", "retry in {} s", "nouvel essai dans {} s", "повтор через {} с"),
    "stopped": ("自動更新は停止中", "auto refresh off", "actualisation arrêtée", "автообновление выкл."),
    "paused": ("切断中（一括接続で再開）", "Disconnected (Connect all to resume)", "Déconnecté (tout connecter)", "Отключено (подключить все)"),
    "fetched": ("最終取得", "Updated", "Mis à jour", "Обновлено"),
    "me": ("認証", "Signed in", "Connecté", "Вход"),
    "on_air": ("送信中", "ON AIR", "EN ÉMISSION", "В ЭФИРЕ"),
    "quiet": ("静か", "Quiet", "Silence", "Тишина"),
    "parts": ("参加者", "Participants", "Participants", "Участники"),
    "nobody": ("誰もいません。", "Nobody here.", "Personne.", "Никого нет."),
    "unreadable": ("音声サーバーから一覧を読めませんでした（0人という意味ではありません）。", "The list could not be read just now (this does not mean the room is empty).", "Liste illisible pour le moment (cela ne veut pas dire que le salon est vide).", "Список сейчас недоступен (это не значит, что комната пуста)."),
    "missing": ("参加者欄が見つかりません。生JSONを確認してください。", "Participant list not found. Check the raw JSON.", "Liste introuvable. Voir le JSON brut.", "Список не найден. Проверьте JSON."),
    "rx_only": ("受信のみ", "listen only", "écoute seule", "только приём"),
    "joined": ("参加", "joined", "arrivé", "вошёл"),
    "bridge": ("連携システム", "linked system", "système lié", "связанная система"),
    "v_hotspot": ("RF経由", "RF hotspot", "RF hotspot", "RF хотспот"),
    "v_linked_system": ("ノード・レピーター", "node/repeater", "nœud/relais", "узел/репитер"),
    "v_web": ("Web", "Web", "Web", "Веб"),
    "v_network": ("アプリ", "App", "Appli", "Приложение"),
    "last_heard": ("Last Heard（このアプリで観測した分）", "Last heard (seen by this app)", "Dernières écoutes (vues par l'appli)", "Последние (замеченные приложением)"),
    "none": ("まだありません。", "None yet.", "Rien pour l'instant.", "Пока пусто."),
    "links": ("リンク済みシステム", "Linked systems", "Systèmes liés", "Связанные системы"),
    "l_on": ("接続中", "connected", "connecté", "подключена"),
    "l_off": ("切断", "offline", "hors ligne", "отключена"),
    "l_paused": ("一時停止（音声なし）", "paused (no audio)", "en pause", "пауза"),
    "day": ("直近24時間", "Last 24 h", "24 dernières h", "За 24 часа"),
    "week": ("直近7日", "Last 7 days", "7 derniers jours", "За 7 дней"),
    "keyups": ("回", "overs", "passages", "передач"),
    "overs": ("over履歴（最新50件）", "Overs (latest 50)", "Passages (50 derniers)", "Передачи (последние 50)"),
    "link_events": ("リンクの出入り", "Link events", "Événements des liens", "События связей"),
    "speech": ("音声", "speech", "parole", "речь"),
    "e401": ("401: キーが無効です。貼り間違い・無効化を確認し、必要なら再発行してください。", "401: invalid or revoked key. Check it or make a new one.", "401 : clé invalide ou révoquée.", "401: ключ неверен или отозван."),
    "e403": ("403: このキーには権限がありません。", "403: this key has no permission.", "403 : accès refusé.", "403: нет прав."),
    "e404": ("404: 自分が owner/admin のルームではないか、ルームがありません。接続テストで一覧を取り直してください。", "404: not your room, or it is gone. Press Test to reload the list.", "404 : salon absent ou non administré par vous.", "404: комната не ваша или удалена."),
    "e429": ("429: レート制限です。自動で待って再試行します。同じキーを使う他のツールも確認してください。", "429: rate limited. Waiting. Check other tools using the same key.", "429 : trop de requêtes. Attente.", "429: слишком много запросов. Ждём."),
    "e503": ("503: サーバーが一時的に利用できません。", "503: service temporarily unavailable.", "503 : service indisponible.", "503: сервис временно недоступен."),
    "enet": ("ネットワークエラー: 接続を確認してください。", "Network error: check your connection.", "Erreur réseau.", "Ошибка сети."),
    "eother": ("予期しない応答です。", "Unexpected response.", "Réponse inattendue.", "Неожиданный ответ."),
    "enorooms": ("owner/admin のルームがありません。キーのアカウントを確認してください。", "No room you own or administer. Check which account made the key.", "Aucun salon administré par ce compte.", "Нет комнат для этого аккаунта."),
}


def _bapi_key_path() -> str:
    return os.path.join(os.path.dirname(get_config_path()), "beacon_api_key.bin")


def _dpapi(data: bytes, protect: bool) -> Optional[bytes]:
    if not sys.platform.startswith("win"):
        return None
    try:
        class Blob(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("pb", ctypes.POINTER(ctypes.c_char))]

        buf = ctypes.create_string_buffer(data, len(data))
        src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out = Blob()
        crypt32 = ctypes.WinDLL("crypt32")
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out)):
            return None
        try:
            return ctypes.string_at(out.pb, out.cb)
        finally:
            kernel32.LocalFree(ctypes.cast(out.pb, ctypes.c_void_p))
    except Exception:
        return None


def bapi_valid_key(key: str) -> bool:
    return bool(re.fullmatch(r"qb1_[\x21-\x7e]{4,300}", key))


def bapi_load_key() -> tuple:
    try:
        with open(_bapi_key_path(), "rb") as f:
            raw = f.read()
        enc = raw.startswith(b"DPAPI\n")
        if enc:
            raw = _dpapi(raw[6:], False) or b""
        key = raw.decode("ascii").strip()
        return (key, enc) if bapi_valid_key(key) else ("", False)
    except Exception:
        return "", False


def bapi_save_key(key: str) -> bool:
    blob = _dpapi(key.encode("ascii"), True)
    try:
        with open(_bapi_key_path(), "wb") as f:
            f.write(b"DPAPI\n" + blob if blob else key.encode("ascii"))
    except Exception:
        return False
    return blob is not None


class BeaconApiError(Exception):
    def __init__(self, status: int, message: str = "", retry_after: int = 0):
        super().__init__(f"HTTP {status}")
        self.status = status
        self.message = message
        self.retry_after = retry_after


def bapi_get(path: str, key: str) -> dict:
    try:
        r = requests.get(
            BAPI_BASE + path, timeout=10, allow_redirects=False,
            headers={"X-API-Key": key, "Accept": "application/json", "User-Agent": USER_AGENT},
        )
    except Exception as ex:
        raise BeaconApiError(0, type(ex).__name__) from None
    try:
        data = r.json()
    except Exception:
        data = None
    if r.status_code != 200 or not isinstance(data, dict):
        msg = ""
        if isinstance(data, dict):
            msg = f"{data.get('error') or ''} {data.get('message') or ''}".strip()
        ra = r.headers.get("Retry-After", "")
        raise BeaconApiError(r.status_code, msg.replace(key, "***")[:200], int(ra) if ra.isdigit() else 0)
    return data


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def _dicts(v) -> List[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _s(v) -> str:
    return sanitize_tui_text(str(v)) if isinstance(v, (str, int, float)) else ""


def bapi_time(v) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone()
    except Exception:
        return None


def bapi_clock(v) -> str:
    t = bapi_time(v)
    if t is None:
        return "—"
    return t.strftime("%H:%M:%S" if t.date() == datetime.now().date() else "%m/%d %H:%M:%S")


def bapi_dur(v) -> str:
    if not isinstance(v, (int, float)):
        return "—"
    s = int(round(v))
    if s >= 3600:
        return f"{s // 3600}h{s % 3600 // 60:02d}m"
    return f"{s // 60}:{s % 60:02d}"


class BeaconAdmin:
    def __init__(self, app):
        self.app = app
        self.key, self.encrypted = bapi_load_key()
        self.lang = app.lang if app.lang in BAPI_LANGS else "en"
        self.views: list = []
        self.results: queue.Queue = queue.Queue()
        self.auto_on = True
        self.history_on = False
        self.req_times: deque = deque()
        self.gen = 0
        self.window: Optional[tk.Toplevel] = None
        self._reset()
        self.app.root.after(300, self._tick)

    def _reset(self) -> None:
        self.gen += 1
        self.me: dict = {}
        self.rooms: List[dict] = []
        self.room_id = ""
        self._clear_room()
        self.raw: dict = {}
        self.busy = False

    def _clear_room(self) -> None:
        self.detail: dict = {}
        self.history: dict = {}
        self.heard: List[tuple] = []
        self.history_ts = 0.0
        self.next_at = 0.0
        self.fail = 0
        self.error: Optional[BeaconApiError] = None
        self.fetched = ""

    def t(self, k: str) -> str:
        return BAPI_TEXT[k][BAPI_LANGS.index(self.lang)]

    def cycle_lang(self) -> None:
        self.lang = BAPI_LANGS[(BAPI_LANGS.index(self.lang) + 1) % len(BAPI_LANGS)]
        self.rebuild()

    def rebuild(self) -> None:
        for v in list(self.views):
            v.build()

    def render(self) -> None:
        for v in list(self.views):
            v.render()

    def set_key(self, key: str) -> bool:
        key = key.strip()
        if not bapi_valid_key(key):
            return False
        self.encrypted = bapi_save_key(key)
        self.key = key
        self._reset()
        self.rebuild()
        return True

    def delete_key(self) -> None:
        try:
            os.remove(_bapi_key_path())
        except OSError:
            pass
        self.key = ""
        self._reset()
        self.rebuild()

    def select_room(self, room_id: str) -> None:
        self.gen += 1
        self.busy = False
        self.room_id = room_id
        self._clear_room()
        self.rebuild()

    def refresh(self, reconnect: bool = False) -> None:
        if reconnect:
            self._reset()
            self.rebuild()
        self.fail = 0
        self._fetch()

    def toggle_history(self) -> None:
        self.history_on = not self.history_on
        self.next_at = 0.0
        self.rebuild()

    def toggle_auto(self) -> None:
        self.auto_on = not self.auto_on
        self.next_at = 0.0
        self.rebuild()

    def _fetch(self) -> None:
        if self.busy or not self.key:
            return
        now = time.time()
        while self.req_times and now - self.req_times[0] > 60:
            self.req_times.popleft()
        cost = 1 if self.room_id else 3
        if len(self.req_times) + cost > BAPI_LIMIT:
            self.next_at = self.req_times[0] + 61
            return
        key, gen, room = self.key, self.gen, self.room_id
        want_hist = bool(room) and self.history_on and now - self.history_ts >= BAPI_HISTORY_SEC
        self.busy = True
        self.req_times.extend([now] * cost)

        def worker():
            out: dict = {}
            try:
                rid = room
                if not rid:
                    out["me"] = bapi_get("/me", key)
                    out["rooms"] = bapi_get("/my/rooms", key)
                    rooms = _dicts(out["rooms"].get("rooms"))
                    pick = (
                        next((r for r in rooms if r.get("id") == BAPI_PREFERRED_ROOM), None)
                        or next((r for r in rooms if re.search(r"japan[\s_-]?x", str(r.get("name")), re.I)), None)
                        or (rooms[0] if rooms else None)
                    )
                    rid = str(pick.get("id") or "") if pick else ""
                if rid:
                    path = "/my/rooms/" + urllib.parse.quote(rid, safe="")
                    out["room_id"] = rid
                    out["detail"] = bapi_get(path + ("?history=1" if want_hist else ""), key)
                self.results.put((gen, out, None))
            except BeaconApiError as ex:
                self.results.put((gen, out, ex))
            except Exception as ex:
                self.results.put((gen, out, BeaconApiError(-1, type(ex).__name__)))

        threading.Thread(target=worker, daemon=True).start()
        self.render()

    def _apply(self, out: dict, err: Optional[BeaconApiError]) -> None:
        self.busy = False
        if "me" in out:
            self.me = out["me"]
            self.raw["me"] = out["me"]
        if "rooms" in out:
            self.rooms = _dicts(out["rooms"].get("rooms"))
            self.raw["rooms"] = out["rooms"]
        if "room_id" in out:
            self.room_id = out["room_id"]
        data = out.get("detail")
        if data is not None:
            self.detail = data
            self.raw["detail"] = data
            if isinstance(data.get("history"), dict):
                self.history = data["history"]
                self.history_ts = time.time()
                self.raw["history"] = data["history"]
            last = _d(_d(data.get("transmission")).get("last"))
            item = (str(last.get("at") or ""), _s(last.get("talker")))
            if item[1] and item not in self.heard:
                self.heard = sorted([item] + self.heard, reverse=True)[:50]
        if err is None and not self.room_id:
            err = BeaconApiError(-2)
        self.error = err
        if err is None:
            self.fail = 0
            self.fetched = time.strftime("%H:%M:%S")
            wait = BAPI_DETAIL_SEC
        else:
            self.fail += 1
            wait = min(BAPI_MAX_BACKOFF, max(BAPI_DETAIL_SEC * 2 ** min(self.fail - 1, 5), err.retry_after))
        self.next_at = time.time() + wait
        self.rebuild() if "rooms" in out else self.render()

    def active(self) -> bool:
        return any(v.visible() for v in self.views)

    def status_line(self) -> str:
        if not self.key:
            return ""
        parts = []
        if self.fetched:
            parts.append(f"{self.t('fetched')} {self.fetched}")
        remain = max(0, int(self.next_at - time.time() + 0.99))
        if self.busy:
            parts.append(self.t("loading"))
        elif not self.active():
            parts.append(self.t("paused"))
        elif not self.auto_on:
            parts.append(self.t("stopped"))
        else:
            parts.append(self.t("retry" if self.error else "next").format(remain))
        return " / ".join(parts)

    def _tick(self) -> None:
        if self.app._closing:
            return
        try:
            while not self.results.empty():
                gen, out, err = self.results.get_nowait()
                if gen == self.gen:
                    self._apply(out, err)
            self.views = [v for v in self.views if v.winfo_exists()]
            if self.auto_on and time.time() >= self.next_at and self.active():
                self._fetch()
            for v in self.views:
                v.status.config(text=self.status_line())
        except Exception:
            logging.exception("Beacon API tick")
        self.app.root.after(400, self._tick)

    def open_window(self) -> None:
        if self.window is not None and self.window.winfo_exists():
            self.window.deiconify()
            self.window.lift()
            return
        self.window = tk.Toplevel(self.app.root)
        self.window.title(f"{APP_NAME} — Beacon API")
        self.window.geometry(f"{self.app.cw * 90}x{self.app.lh * 36}")
        BeaconAdminView(self.window, self, None).pack(fill="both", expand=True)


class BeaconAdminView(tk.Frame):
    def __init__(self, parent, admin: BeaconAdmin, pane_idx: Optional[int]):
        super().__init__(parent, bg=admin.app._c("panel_bg"))
        self.admin = admin
        self.pane_idx = pane_idx
        self.show_raw = False
        self.status: tk.Label = None
        self.text: Optional[tk.Text] = None
        admin.views.append(self)
        self.build()

    def visible(self) -> bool:
        try:
            if self.winfo_toplevel().state() in ("withdrawn", "iconic") or not self.winfo_ismapped():
                return False
        except tk.TclError:
            return False
        return self.pane_idx is None or self.admin.app.panes[self.pane_idx].enabled

    def _button(self, parent, label: str, cmd, on: bool = False) -> None:
        app = self.admin.app
        b = tk.Label(
            parent, text=label, font=app.f_sub_bold, cursor="hand2", padx=4,
            bg=app._c("cyan") if on else app._c("btn_bg"),
            fg=app._c("btn_active_fg") if on else app._c("txt"),
        )
        b.pack(side="left", padx=(0, 3), pady=1)
        b.bind("<Button-1>", lambda e: app.root.after(1, cmd))

    def _label(self, text: str, color: str = "txt", parent=None) -> tk.Label:
        app = self.admin.app
        w = tk.Label(
            parent or self, text=text, font=app.f_sub, bg=app._c("panel_bg"),
            fg=app._c(color), anchor="w", justify="left",
        )
        w.pack(fill="x", padx=6)
        w.bind("<Configure>", lambda e: w.config(wraplength=max(100, e.width - 8)))
        return w

    def _row(self) -> tk.Frame:
        f = tk.Frame(self, bg=self.admin.app._c("panel_bg"))
        f.pack(fill="x", padx=6)
        return f

    def build(self) -> None:
        a, app = self.admin, self.admin.app
        for w in self.winfo_children():
            w.destroy()
        self.text = None
        title = f"[{self.pane_idx + 1}] Beacon API" if self.pane_idx is not None else "Beacon API"
        head = self._row()
        tk.Label(head, text=title, font=app.f_bold, bg=app._c("panel_bg"), fg=app._c("cyan")).pack(side="left", padx=(0, 6))
        self._button(head, a.lang.upper(), a.cycle_lang)
        if self.pane_idx is not None:
            idx = self.pane_idx
            self._button(head, a.t("change"), lambda: app._show_room_menu(idx))
            self._button(head, a.t("expand"), a.open_window)
        self.status = self._label(a.status_line(), "muted")
        if not a.key:
            self._build_key_form()
            return
        r1 = self._row()
        self._button(r1, a.t("test"), lambda: a.refresh(reconnect=True))
        self._button(r1, a.t("refresh"), a.refresh)
        self._button(r1, a.t("auto"), a.toggle_auto, a.auto_on)
        self._button(r1, a.t("history"), a.toggle_history, a.history_on)
        self._button(r1, a.t("raw"), self._toggle_raw, self.show_raw)

        def room_label(r: dict) -> str:
            return f"{_s(r.get('name'))} ({_s(r.get('role'))})"

        cur = next((r for r in a.rooms if r.get("id") == a.room_id), None)
        mb = tk.Menubutton(
            self, text=(room_label(cur) if cur else a.t("no_room")) + " ▼", font=app.f_bold,
            bg=app._c("hdr_bg"), fg=app._c("yellow"), relief="flat", anchor="w", cursor="hand2",
        )
        menu = tk.Menu(mb, tearoff=0, bg=app._c("hdr_bg"), fg=app._c("txt"), font=app.f_main)
        for r in a.rooms:
            menu.add_command(label=room_label(r), command=lambda i=str(r.get("id")): app.root.after(1, a.select_room, i))
        mb["menu"] = menu
        mb.pack(fill="x", padx=6, pady=(1, 2))

        foot = self._row()
        foot.pack_configure(side="bottom")
        self._button(foot, a.t("delete"), self._delete)
        tk.Label(
            foot, text=f"{a.key[:4]}…{a.key[-3:]}  {a.t('enc_on' if a.encrypted else 'enc_off')}",
            font=app.f_small, bg=app._c("panel_bg"), fg=app._c("muted"),
        ).pack(side="left")

        body = tk.Frame(self, bg=app._c("panel_bg"))
        body.pack(fill="both", expand=True)
        sb = tk.Scrollbar(body, width=10)
        sb.pack(side="right", fill="y")
        self.text = tk.Text(
            body, font=app.f_sub, wrap="word", bg=app._c("panel_bg"), fg=app._c("txt"),
            relief="flat", highlightthickness=0, padx=6, width=1, height=1,
            yscrollcommand=sb.set, cursor="arrow",
        )
        self.text.pack(side="left", fill="both", expand=True)
        sb.config(command=self.text.yview)
        tags = {"h": "cyan", "dim": "muted", "warn": "yellow", "err": "red", "v_hotspot": "green",
                "v_linked_system": "orange", "v_web": "blue", "v_network": "cyan", "call": "txt"}
        for tag, col in tags.items():
            self.text.tag_configure(tag, foreground=app._c(col))
        self.text.tag_configure("h", font=app.f_sub_bold, spacing1=6)
        self.text.tag_configure("call", font=app.f_bold)
        self.text.tag_configure("talk", background=app._c("row_tx_a"))
        self.text.tag_raise("talk")
        self.render()

    def _build_key_form(self) -> None:
        a, app = self.admin, self.admin.app
        self._label(a.t("key_title"), "cyan")
        entry = tk.Entry(
            self, show="•", font=app.f_main, bg=app._c("hdr_bg"), fg=app._c("txt"),
            insertbackground=app._c("txt"), relief="flat", width=10,
        )
        entry.pack(fill="x", padx=6, pady=3)
        row = self._row()
        warn = self._label("", "red")

        def submit():
            if not a.set_key(entry.get()):
                warn.config(text=a.t("bad_key"))

        self._button(row, a.t("save"), submit)
        self._button(row, a.t("open_keys"), lambda: webbrowser.open("https://qso1.net/account/api-keys"))
        entry.bind("<Return>", lambda e: app.root.after(1, submit))
        self._label(a.t("key_help"), "muted")

    def _delete(self) -> None:
        if messagebox.askokcancel("Beacon API", self.admin.t("delete_q"), parent=self.winfo_toplevel()):
            self.admin.delete_key()

    def _toggle_raw(self) -> None:
        self.show_raw = not self.show_raw
        self.build()

    def render(self) -> None:
        tx = self.text
        if tx is None:
            return
        pos = tx.yview()[0]
        tx.config(state="normal")
        tx.delete("1.0", "end")
        try:
            self._render_body(tx)
        except Exception as ex:
            tx.insert("end", f"\n{self.admin.t('eother')} ({type(ex).__name__})\n", "err")
        tx.config(state="disabled")
        tx.yview_moveto(pos)

    def _render_body(self, tx: tk.Text) -> None:
        a = self.admin

        def put(s: str, *tags) -> None:
            tx.insert("end", s, tags)

        e = a.error
        if e is not None:
            if e.status == -2:
                k = "enorooms"
            elif e.status == 0:
                k = "enet"
            else:
                k = f"e{e.status}" if f"e{e.status}" in BAPI_TEXT else "eother"
            put(a.t(k) + "\n", "err")
            if e.status:
                put(f"HTTP {e.status} {e.message}\n" if e.status > 0 else f"{e.message}\n", "dim")
        if a.me:
            put(f"{a.t('me')}: {_s(a.me.get('callsign'))}\n", "dim")
        if self.show_raw:
            raw = json.dumps(a.raw, ensure_ascii=False, indent=2)
            put(raw.replace(a.key, "***"))
            return
        d = a.detail
        if not d:
            return
        trans = _d(d.get("transmission"))
        talker = _s(trans.get("talker")) if trans.get("active") else ""
        if trans.get("active"):
            now, start = bapi_time(d.get("at")), bapi_time(trans.get("started_at"))
            sec = f"  {bapi_dur(max(0, (now - start).total_seconds()))}" if now and start else ""
            put(f"● {a.t('on_air')}  {talker or '?'}{sec}\n", "call", "talk")
        else:
            put(f"○ {a.t('quiet')}\n", "dim")

        parts = _d(d.get("participants"))
        plist = parts.get("list")
        total = parts.get("total")
        put(f"{a.t('parts')}" + (f" ({total})" if total is not None else "") + "\n", "h")
        if parts.get("authoritative") is False:
            put(a.t("unreadable") + "\n", "warn")
        elif not isinstance(plist, list):
            put(a.t("missing") + "\n", "warn")
        elif not plist:
            put(a.t("nobody") + "\n", "dim")
        for p in sorted(_dicts(plist), key=lambda x: (not x.get("talking"), str(x.get("joined_at") or ""))):
            hot = ("talk",) if p.get("talking") else ()
            call = _s(p.get("callsign")) or _s(p.get("id")) or "?"
            put(("● " if hot else "") + call, "call", *hot)
            if p.get("name"):
                put(f" {_s(p.get('name'))}", *hot)
            via = str(p.get("via") or "")
            tag = "v_" + via
            put(f"  [{a.t(tag) if tag in BAPI_TEXT else (_s(via) or '?')}]", tag, *hot)
            if p.get("type") == "bridge":
                put(f" {a.t('bridge')}", "dim", *hot)
            if p.get("can_transmit") is False:
                put(f" [{a.t('rx_only')}]", "warn", *hot)
            put(f"\n   {a.t('joined')} {bapi_clock(p.get('joined_at'))}\n", "dim", *hot)

        put(a.t("last_heard") + "\n", "h")
        if not a.heard:
            put(a.t("none") + "\n", "dim")
        for at, call in a.heard[:15]:
            put(f"{bapi_clock(at)}  ")
            put(call + "\n", "call")

        links = _dicts(d.get("links"))
        if links:
            put(a.t("links") + "\n", "h")
        for ln in links:
            state, tag = ("l_off", "err")
            if ln.get("connected"):
                state, tag = ("l_paused", "warn") if ln.get("paused") else ("l_on", "v_hotspot")
            put(_s(ln.get("name")) or _s(ln.get("target")) or "?", "call")
            put(f"  {a.t(state)}\n", tag)
            info = f"   {_s(ln.get('network'))} {_s(ln.get('kind'))} {_s(ln.get('target'))}  Last heard {bapi_clock(ln.get('last_heard_at'))}"
            if ln.get("last_reason"):
                info += f"  ({_s(ln.get('last_reason'))})"
            put(info + "\n", "dim")

        if not a.history_on:
            return
        h = a.history
        if not h:
            put(a.t("loading") + "\n", "dim")
            return
        for period in ("day", "week"):
            s = _d(h.get(period))
            put(f"{a.t(period)}: {_s(s.get('keyups')) or '—'} {a.t('keyups')} / {bapi_dur(s.get('talk_seconds'))}\n", "h")
            for n, t in enumerate(_dicts(s.get("talkers")), 1):
                put(f"{n:>2}. ")
                put(_s(t.get("talker")) or "?", "call")
                put(f"  {bapi_dur(t.get('talk_seconds'))} / {_s(t.get('keyups'))} {a.t('keyups')}")
                put(f"  {_s(t.get('level_dbfs'))} dBFS\n" if t.get("level_dbfs") is not None else "\n", "dim")
        put(a.t("overs") + "\n", "h")
        for o in _dicts(h.get("recent"))[:50]:
            put(f"{bapi_clock(o.get('started_at'))}  ")
            put(_s(o.get("talker")) or "?", "call")
            via = str(o.get("via") or "")
            tag = "v_" + via
            put(f"  {bapi_dur(o.get('duration_seconds'))}")
            put(f"  [{a.t(tag) if tag in BAPI_TEXT else _s(via)}]\n", tag)
            put(f"   {a.t('speech')} {bapi_dur(o.get('speech_seconds'))}  peak {_s(o.get('peak_dbfs')) or '—'} dBFS  {_s(o.get('end_reason'))}\n", "dim")
        events = _dicts(h.get("link_events"))
        if events:
            put(a.t("link_events") + "\n", "h")
        for ev in events[:50]:
            put(f"{bapi_clock(ev.get('at'))}  {_s(ev.get('name'))}  {a.t('l_on' if ev.get('connected') else 'l_off')}  {_s(ev.get('reason'))}\n")


class TuiProPocApp:
    WF_BINS_PER_CH = 48
    WF_MAX_BAND_CHS = 64
    WF_HIST_H = 260

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_NAME)
        # ウィンドウ左上/タスクバーのアイコン (Tkデフォルトの羽を置き換える)
        try:
            _base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            _ico = os.path.join(_base, "qso-one-beacon-dashboard-pro.ico")
            if os.path.exists(_ico):
                self.root.iconbitmap(_ico)
        except Exception:
            pass

        screen_w = self.root.winfo_screenwidth()
        self.cfg = load_config(screen_w)
        self.my_callsign: str = self.cfg["my_callsign"]
        self.callsign_prompted: bool = self.cfg["callsign_prompted"]
        self.my_call_auto_muted_done: bool = self.cfg["my_call_auto_muted_done"]
        self.theme_key: str = self.cfg["theme"]
        if self.cfg.pop("first_run", False):
            self.cfg["lang"] = self._ask_first_language()
            save_config(self.cfg)
        self.lang: str = self.cfg["lang"]
        global UI_LANG
        UI_LANG = self.lang
        self.font_px: int = self.cfg["font_px"]
        self.layout_mode: str = self.cfg["layout_mode"]
        self.topmost: bool = self.cfg["topmost"]
        self.global_muted: bool = self.cfg["global_muted"]
        self.watch_calls: Set[str] = set(self.cfg["watch_calls"])
        self.muted_calls: Set[str] = set(self.cfg["muted_calls"])

        # ADIF交信済みコールサインデータ（O(1)照合 + ホバーツールチップ用詳細レコード）
        adif_store = load_adif_store()
        self.worked_calls: Set[str] = set(adif_store["calls"])
        self.worked_bases: Set[str] = {base_callsign(c) for c in self.worked_calls}
        self.worked_records: Dict[str, List[dict]] = dict(adif_store.get("records") or {})
        self.adif_qso_count: int = adif_store["qso_count"]
        self.adif_last_file: str = adif_store["last_file"]
        self.adif_imported_at: str = adif_store["imported_at"]
        self._adif_tip_win: Optional[tk.Toplevel] = None
        self._adif_tip_call: str = ""
        self._adif_tip_label: Optional[tk.Label] = None
        self._adif_tip_lines: List[str] = []
        self._adif_tip_rows: int = 0
        self._adif_tip_top: int = 0
        self._adif_tip_hide_id = None

        self.qso1_join_mode: str = self.cfg.get("qso1_join_mode", "dash_fg")

        # ウォーターフォール & ダイヤル先読み状態
        self.waterfall_mode: bool = bool(
            self.cfg.get("waterfall_mode", False) and self._waterfall_eligible(self.layout_mode)
        )
        self.wf_submode: str = self.cfg.get("wf_submode", "all")
        self.wf_noise_on: bool = bool(self.cfg.get("wf_noise_on", True))
        self.wf_squelch_on: bool = bool(self.cfg.get("wf_squelch_on", True))
        self.wf_theme: str = self.cfg.get("wf_theme", "default")
        self.wf_dial_pos: float = float(self.cfg.get("wf_dial_pos", 0.5))
        self.wf_view_offset: float = 0.0
        self._wf_rng = np.random.default_rng()
        self._wf_hist: np.ndarray = np.zeros(
            (self.WF_HIST_H, self.WF_MAX_BAND_CHS * self.WF_BINS_PER_CH), dtype=np.float32
        )
        self._wf_noise_x = np.linspace(0.0, 28.0, self.WF_MAX_BAND_CHS * self.WF_BINS_PER_CH, dtype=np.float32)
        self._wf_photo = None
        self._wf_img_id = None
        self._wf_dragging: bool = False
        self._wf_edge_pan_dir: int = 0
        self._wf_last_ruler_offset: float = -999.0
        self._wf_hitboxes: List[tuple] = []
        self._wf_tune_status_text: str = ""
        self._wf_tune_status_col: str = "green"
        self._wf_tune_offset_u: Optional[float] = None
        self._wf_tick_phase: float = 0.0
        self.dial_states: Dict[str, dict] = {}
        self._last_dial_sync_slugs: Optional[List[str]] = None

        self.is_fullscreen: bool = False
        self.show_action: bool = True
        self.action_data: Optional[dict] = None
        self.action_error: bool = False
        self.action_scroll: int = 0
        self.otn_rooms: Dict[tuple, dict] = {}
        self.otn_state: str = L("接続中…", "Connecting…", "Connexion…", "Подключение…")
        self.otn_scroll: int = 0
        self.action_split: int = 0
        self._otn_sec: int = 0
        self.update_info: Optional[tuple] = None
        self.notify_qso: bool = bool(self.cfg.get("notify_qso"))
        self.notify_cq: bool = bool(self.cfg.get("notify_cq", True))
        self.qso_seen: Dict[tuple, float] = {}
        self.settings_box = None
        self.auto_muted_by_qso1: bool = False
        self.was_muted_before_auto: bool = False
        self._qso1_watch_stop: Optional[threading.Event] = None

        self.cq_states: List[dict] = [
            {
                "armed": True,
                "silence_since": None,
                "last_cq_ts": 0.0,
                "last_cq_call": "",
            }
            for _ in range(MAX_PANES)
        ]


        self.qso1_bg_session_active: bool = False
        self.qso1_joined_slug: str = ""
        self.qso1_joined_room: str = ""
        self.qso1_seen_connected: bool = False
        self.qso1_returned_ts: Optional[float] = None
        self.qso1_3min_prompt_open: bool = False
        self.qso1_3min_snoozed_until: float = 0.0
        self._last_dash_fg: bool = True

        self.root.configure(bg=self._c("bg"))

        self.panes: List[PaneState] = []
        for i in range(MAX_PANES):
            sc = self.cfg["slots"][i]
            slug = sc.get("slug", OFF_SLUG)
            cname = str(sc.get("custom_name") or "").strip()
            init_name = cname if cname else (slug if slug != OFF_SLUG else "-- OFF --")
            if not cname and slug.startswith(XLX_PREFIX):
                init_name = extract_xlx_id("", "", "", slug[len(XLX_PREFIX):]) or "XLX"
            xlx_id = extract_xlx_id("", "", "", slug[len(XLX_PREFIX):]) if slug.startswith(XLX_PREFIX) else ""
            self.panes.append(
                PaneState(
                    index=i,
                    slug=slug,
                    room_name=init_name,
                    custom_name=cname,
                    xlx_id=xlx_id,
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

        self.login_busy = False
        self._login_stop = threading.Event()
        self.ptt_idx: Optional[int] = None
        self.ptt_live_ts: Optional[float] = None
        self.ptt_frac: float = 0.0
        self.ptt_warned: Set[str] = set()
        self._ptt_geom: Dict[int, tuple] = {}
        TONE_PATHS.update(ensure_tone_files())
        AUDIO_DEVICE_NAMES["input"] = self.cfg["mic_device"]
        AUDIO_DEVICE_NAMES["output"] = self.cfg["spk_device"]
        self._tx_vu_cache: tuple = (-1, -1)
        self._tx_peak_db = -60.0
        self._tx_peak_ts = 0.0

        self.ui_queue: queue.Queue = queue.Queue()
        self.engine = MultiPaneEngine(
            self.ui_queue, global_muted=self.global_muted, muted_calls=self.muted_calls
        )
        self.tray_icon: Optional[pystray.Icon] = None
        self.admin: Optional[BeaconAdmin] = None
        self._admin_views: Dict[int, BeaconAdminView] = {}

        self._init_wf_noise_bg()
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

        self._follow_wf_viewport()
        self._sync_waterfall_audio()

        self.root.protocol("WM_DELETE_WINDOW", self._quit_app)
        self.root.after(50, self._poll_ui_queue)
        self.root.after(220, self._tick_blink)
        if not self.callsign_prompted and not self.my_callsign:
            self.root.after(250, self._prompt_initial_callsign)

    def _is_worked_call(self, identity: str) -> bool:
        cu = (identity or "").strip().upper()
        if not cu or cu.startswith("LISTENER-") or not self.worked_calls:
            return False
        return (cu in self.worked_calls) or (base_callsign(cu) in self.worked_bases)

    def _format_adif_tooltip_text(self, identity: str, max_comment: Optional[int] = 500) -> str:
        cu = (identity or "").strip().upper()
        base = base_callsign(cu)
        recs = self.worked_records.get(base) or []
        if not recs:
            return L(
                f"✅ {cu}\n交信済み (ADIF詳細データなし・再インポートで表示)",
                f"✅ {cu}\nWorked (re-import ADIF to view QSO details)",
                f"✅ {cu}\nContacté (réimportez l'ADIF pour détails)",
                f"✅ {cu}\nСработано (переимпортируйте ADIF для деталей)",
            )
        lines = [f"✅ {base}  ({L(f'直近履歴 {len(recs)}件', f'Recent {len(recs)} QSO(s)', f'{len(recs)} QSO récent(s)', f'Недавние QSO: {len(recs)}')})"]
        lines.append("─" * 34)
        for idx_r, r in enumerate(recs[:5], 1):
            dt_part = f"{r.get('date', '')} {r.get('time', '')}".strip() or "--"
            band_f = "/".join(x for x in (r.get("band", ""), r.get("freq", "")) if x)
            mode_s = r.get("mode", "")
            head_parts = [p for p in (dt_part, band_f, mode_s) if p]
            lines.append(f"{idx_r}) {'  '.join(head_parts)}")

            sub_parts = []
            if r.get("rst_s") or r.get("rst_r"):
                sub_parts.append(f"RST: {r.get('rst_s', '-')}/{r.get('rst_r', '-')}")
            if r.get("grid"):
                sub_parts.append(f"Grid: {r['grid']}")
            if r.get("name"):
                sub_parts.append(f"Name: {r['name']}")
            if r.get("qth"):
                sub_parts.append(f"QTH: {r['qth']}")
            if sub_parts:
                lines.append("   " + "  ".join(sub_parts))
            if r.get("comment"):
                comment = r["comment"]
                if max_comment is not None and len(comment) > max_comment:
                    comment = comment[:max_comment] + "… (" + L("✅クリックで全文", "Click ✅ for full text", "Cliquez ✅ pour tout", "Нажмите ✅ полностью") + ")"
                lines.append("   Note: " + "\n         ".join(comment.splitlines()))
        return "\n".join(lines)

    def _wrap_tooltip_lines(self, text: str, max_px: int) -> List[str]:
        """ピクセル幅で折り返す。英単語は空白で、日本語は文字単位で改行し、続きは字下げする。"""
        font = self.f_sub
        out: List[str] = []
        for src in text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ").split("\n"):
            body = src.lstrip(" ")
            lead = src[: len(src) - len(body)]
            hang = lead + "   " if lead else "         "
            line = lead
            # 半角の単語はひとまとまり、それ以外は1文字ずつ
            for tok in re.findall(r"[!-~]+| +|.", body):
                if font.measure(line + tok) <= max_px:
                    line += tok
                    continue
                if line.strip():
                    out.append(line.rstrip())
                    line = hang
                    if tok.isspace():
                        continue
                for ch in tok:  # URLなど1行より長い語
                    if font.measure(line + ch) > max_px and line.strip():
                        out.append(line)
                        line = hang
                    line += ch
            out.append(line.rstrip())
        return out

    def _adif_tooltip_view(self) -> str:
        lines, rows, top = self._adif_tip_lines, self._adif_tip_rows, self._adif_tip_top
        if len(lines) <= rows:
            return "\n".join(lines)
        end = min(len(lines), top + rows)
        more = L("ホイールで続きを表示", "Scroll wheel for more", "Molette pour la suite", "Прокрутите колесом")
        return "\n".join(lines[top:end] + [f"▲▼ {more} ({top + 1}-{end}/{len(lines)})"])

    def _scroll_adif_tooltip(self, delta: int) -> bool:
        """ツールチップが画面に収まらない時はホイールで送る。処理した場合 True。"""
        if self._adif_tip_win is None or len(self._adif_tip_lines) <= self._adif_tip_rows:
            return False
        max_top = len(self._adif_tip_lines) - self._adif_tip_rows
        step = -3 if delta > 0 else 3
        self._adif_tip_top = max(0, min(max_top, self._adif_tip_top + step))
        self._adif_tip_label.config(text=self._adif_tooltip_view())
        return True

    def _show_adif_tooltip(self, identity: str, screen_x: int, screen_y: int) -> None:
        cu = (identity or "").strip().upper()
        if getattr(self, "_adif_tip_hide_id", None) is not None:
            try:
                self.root.after_cancel(self._adif_tip_hide_id)
            except Exception:
                pass
            self._adif_tip_hide_id = None
        if self._adif_tip_win is not None and self._adif_tip_win.winfo_exists() and self._adif_tip_call == cu:
            return
        self._hide_adif_tooltip()
        self._adif_tip_call = cu

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        max_px = min(max(360, self.f_sub.measure("0") * 56), int(sw * 0.45))
        self._adif_tip_lines = self._wrap_tooltip_lines(self._format_adif_tooltip_text(cu), max_px)
        linespace = max(1, self.f_sub.metrics("linespace"))
        rows = max(5, int(sh * 0.8) // linespace - 1)
        # カーソルの上下どちらかに収まる行数に制限する。
        # ツールチップがカーソルを覆うと <Leave> で即消えてしまうため。
        space_below = sh - (screen_y + 16) - 10
        space_above = screen_y - 12 - 10
        fit_rows = max(space_below, space_above) // linespace - 1
        self._adif_tip_rows = max(5, min(rows, fit_rows))
        self._adif_tip_top = 0

        tip = tk.Toplevel(self.root)
        tip.overrideredirect(True)
        tip.attributes("-topmost", True)
        tip.configure(bg=self._c("cyan"), padx=1, pady=1)
        lbl = tk.Label(
            tip,
            text=self._adif_tooltip_view(),
            bg=self._c("panel_bg"),
            fg=self._c("txt"),
            font=self.f_sub,
            justify="left",
            padx=10,
            pady=8,
        )
        lbl.pack()
        self._adif_tip_label = lbl
        tip.update_idletasks()

        tw = tip.winfo_reqwidth()
        th = tip.winfo_reqheight()
        px = screen_x + 14
        py = screen_y + 16
        if px + tw > sw - 10:
            px = max(10, screen_x - tw - 12)
        if py + th > sh - 10:
            # 上に置く。カーソルを覆わない位置を優先し、上端張り付きで
            # カーソルを覆う配置にはしない (覆うと <Leave> で即消える)。
            py = screen_y - th - 12
            if py < 10:
                py = screen_y + 16 if screen_y + 16 + th <= sh - 10 else max(10, sh - th - 10)
        tip.geometry(f"+{px}+{py}")
        self._adif_tip_win = tip

    def _show_adif_detail_window(self, identity: str) -> None:
        """✅クリックで開く詳細子ウィンドウ。非モーダルでPTT操作を妨げない。"""
        cu = (identity or "").strip().upper()
        self._hide_adif_tooltip()
        win = tk.Toplevel(self.root)
        win.title(f"✅ {cu}")
        win.configure(bg=self._c("panel_bg"))
        win.attributes("-topmost", True)
        txt = tk.Text(
            win, wrap="word", font=self.f_sub,
            bg=self._c("panel_bg"), fg=self._c("txt"),
            padx=12, pady=10, width=72, height=28,
        )
        txt.insert("1.0", self._format_adif_tooltip_text(cu, max_comment=None))
        txt.config(state="disabled")
        txt.pack(fill="both", expand=True)
        btn = tk.Button(win, text=L("閉じる", "Close", "Fermer", "Закрыть"), command=win.destroy)
        btn.pack(pady=8)
        win.bind("<Escape>", lambda e: win.destroy())
        # grab_set はしない: Web PTT等を押せるままにする

    def _schedule_hide_adif_tooltip(self, delay_ms: int = 250) -> None:
        """即消しによる点滅防止: 少し遅らせて消し、再ホバーで取り消す。"""
        if self._adif_tip_hide_id is not None:
            try:
                self.root.after_cancel(self._adif_tip_hide_id)
            except Exception:
                pass
        self._adif_tip_hide_id = self.root.after(delay_ms, self._hide_adif_tooltip)

    def _hide_adif_tooltip(self) -> None:
        if getattr(self, "_adif_tip_hide_id", None) is not None:
            try:
                self.root.after_cancel(self._adif_tip_hide_id)
            except Exception:
                pass
            self._adif_tip_hide_id = None
        self._adif_tip_call = ""
        if self._adif_tip_win is not None:
            try:
                if self._adif_tip_win.winfo_exists():
                    self._adif_tip_win.destroy()
            except Exception:
                pass
            self._adif_tip_win = None

    def _ask_first_language(self) -> str:
        self.root.withdraw()
        dlg = tk.Toplevel(self.root)
        dlg.title(APP_NAME)
        dlg.configure(bg="#000000", padx=24, pady=18)
        dlg.resizable(False, False)
        for text in ("ようこそ管制官。はじめまして。DashBoard PROの表示言語を選択してください。",
                     "Welcome, Controller. Nice to meet you. Please choose the display language for DashBoard PRO.",
                     "Bienvenue, contrôleur. Enchanté. Veuillez choisir la langue d'affichage de DashBoard PRO.",
                     "Добро пожаловать, диспетчер. Приятно познакомиться. Выберите язык интерфейса DashBoard PRO."):
            tk.Label(dlg, text=text, bg="#000000", fg="#FFFFFF", font=("Segoe UI", 12),
                     wraplength=520, justify="left", anchor="w").pack(fill="x", pady=4)
        choice = tk.StringVar(value="ja")
        done = tk.BooleanVar(value=False)

        def pick(code: str) -> None:
            choice.set(code)
            done.set(True)

        row = tk.Frame(dlg, bg="#000000")
        row.pack(pady=(14, 0))
        for code, name in (("ja", "日本語"), ("en", "English"), ("fr", "Français"), ("ru", "Русский")):
            tk.Button(row, text=name, width=10, font=("Segoe UI", 13, "bold"),
                      bg="#FFD800", fg="#000000", command=lambda c=code: pick(c)).pack(side="left", padx=5)
        dlg.protocol("WM_DELETE_WINDOW", lambda: done.set(True))
        dlg.update_idletasks()
        x = (dlg.winfo_screenwidth() - dlg.winfo_reqwidth()) // 2
        y = (dlg.winfo_screenheight() - dlg.winfo_reqheight()) // 3
        dlg.geometry(f"+{x}+{y}")
        dlg.attributes("-topmost", True)
        dlg.lift()
        dlg.focus_force()
        self.root.wait_variable(done)
        dlg.destroy()
        self.root.deiconify()
        return choice.get()

    def _bind_shortcuts(self) -> None:
        self.root.bind("<F1>", lambda e: self._connect_all())
        self.root.bind("<Control-w>", lambda e: self._toggle_waterfall())
        self.root.bind("<Control-W>", lambda e: self._toggle_waterfall())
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
        self.root.bind("<FocusOut>", self._on_root_focus_out)

    def _on_root_focus_out(self, e) -> None:
        if e.widget is self.root:
            self._ptt_release()
            self._hide_adif_tooltip()

    def _layout_spec(self, mode: Optional[str] = None) -> dict:
        return LAYOUT_SPECS.get(mode or self.layout_mode, LAYOUT_SPECS["6x1"])

    def _visible_pane_count(self) -> int:
        return self._layout_spec()["cnt"]

    def _waterfall_eligible(self, mode: Optional[str] = None) -> bool:
        return (mode or self.layout_mode) in WATERFALL_ELIGIBLE_LAYOUTS

    def _c(self, key: str) -> str:
        return THEMES.get(self.theme_key, THEMES["default"]).get(key, "#FFFFFF")

    def _t(self, key: str) -> str:
        return I18N.get(self.lang, I18N["ja"]).get(key, key)

    def _format_world_clocks(self) -> str:
        now_utc = datetime.now(timezone.utc)
        now_loc = datetime.now()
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
        self.cfg["my_call_auto_muted_done"] = self.my_call_auto_muted_done
        self.cfg["theme"] = self.theme_key
        self.cfg["lang"] = self.lang
        self.cfg["font_px"] = self.font_px
        self.cfg["layout_mode"] = self.layout_mode
        self.cfg["topmost"] = self.topmost
        self.cfg["global_muted"] = (
            self.was_muted_before_auto if self.auto_muted_by_qso1 else self.global_muted
        )
        self.cfg["notify_qso"] = self.notify_qso
        self.cfg["notify_cq"] = self.notify_cq
        self.cfg["qso1_join_mode"] = self.qso1_join_mode
        self.cfg["waterfall_mode"] = self.waterfall_mode
        self.cfg["wf_submode"] = self.wf_submode
        self.cfg["wf_noise_on"] = self.wf_noise_on
        self.cfg["wf_squelch_on"] = self.wf_squelch_on
        self.cfg["wf_theme"] = self.wf_theme
        self.cfg["wf_dial_pos"] = self.wf_dial_pos
        self.cfg["watch_calls"] = sorted(self.watch_calls)
        self.cfg["muted_calls"] = sorted(self.muted_calls)
        self.cfg["slots"] = [
            {
                "slug": p.slug,
                "enabled": p.enabled,
                "muted": p.muted,
                "custom_name": p.custom_name,
            }
            for p in self.panes
        ]
        save_config(self.cfg)

    def _init_fonts(self) -> None:
        fam = "Consolas" if self.lang == "ru" else "MS Gothic"
        self.f_main = tkfont.Font(family=fam, size=-self.font_px)
        self.f_bold = tkfont.Font(family=fam, size=-self.font_px, weight="bold")
        sub_px = max(9, int(self.font_px * 0.88))
        self.f_sub = tkfont.Font(family=fam, size=-sub_px)
        self.f_sub_bold = tkfont.Font(
            family=fam, size=-sub_px, weight="bold"
        )
        self.f_link = tkfont.Font(family=fam, size=-sub_px, underline=True)
        emblem_px = max(20, min(68, int(self.font_px * 1.55)))
        self.f_emblem = tkfont.Font(family="Cambria", size=-emblem_px, weight="bold")
        emblem_sub_px = max(8, min(26, int(self.font_px * 0.65)))
        self.f_emblem_sub = tkfont.Font(family="Cambria", size=-emblem_sub_px, weight="bold")
        credit_px = max(10, min(20, (self.font_px * 2) // 3))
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
                p.xlx_id = ""
            elif p.slug == ADMIN_SLUG:
                p.kind = "ADMIN"
                p.room_name = "Beacon API"
                p.node_num = None
            elif p.slug.startswith(XLX_PREFIX):
                p.kind = "XLX"
                p.node_num = None
                if p.custom_name:
                    p.room_name = p.custom_name
            elif p.slug in cmap:
                r = cmap[p.slug]
                p.room_name = p.custom_name if p.custom_name else r["name"]
                if r.get("node") is not None:
                    p.node_num = r["node"]
                p.kind = r.get("kind") or p.kind
                p.owner = r.get("owner") or ""
                p.country = r.get("country") or ""
                p.place_slug = r.get("place_slug") or ""
                p.schedule_next = r.get("schedule_next") or ""

    def _on_pane_or_tooltip_wheel(self, idx: int, delta: int) -> None:
        if self._scroll_adif_tooltip(delta):
            return
        self._hide_adif_tooltip()
        self._on_pane_wheel(idx, delta)

    def _build_ui(self) -> None:
        bg = self._c("bg")
        panel_bg = self._c("panel_bg")
        self.root.configure(bg=bg)

        self._hide_adif_tooltip()
        self._ptt_release()
        self._ptt_geom.clear()
        keep = {w for w in (
            getattr(self, "admin", None) and self.admin.window,
        ) if w}
        for w in self.root.winfo_children():
            if w not in keep:
                w.destroy()
        if not self.is_fullscreen:
            self.root.geometry("")

        self._wf_photo = None
        self._wf_img_id = None

        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()

        spec = self._layout_spec()
        cols = spec["cols"]
        rows = spec["rows"]
        visible_cnt = spec["cnt"]
        eff_cols = spec["eff_cols"]
        grid_places = spec["grid"]

        right_panel_active = self.show_action
        self.pane_chars = 36
        pad_x = max(12, self.cw * 2)
        ideal_w = self.pane_chars * self.cw + pad_x
        action_w = min(max(220, self.cw * 30), max(220, screen_w // 4)) if right_panel_active else 0
        max_avail_w = max(140, (screen_w - 40 - action_w - (eff_cols - 1) * 4) // eff_cols)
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

        target_lh_rows = 4 if rows >= 2 else 6
        max_bottom_h = max(self.lh * 3 + 12, int(screen_h * 0.28))
        lh_visible = max(2, min(target_lh_rows, (max_bottom_h - 8) // self.lh - 1))
        self.lh_visible_rows = lh_visible
        lh_panel_h = self.lh * (lh_visible + 1) + 8

        if self.waterfall_mode and self._waterfall_eligible():
            wf_panel_h = max(lh_panel_h, min(230, max(160, screen_h // 5)))
            bottom_h_used = wf_panel_h
        else:
            self.waterfall_mode = False
            wf_panel_h = lh_panel_h
            bottom_h_used = lh_panel_h

        overhead_h = top_bar_h + bottom_h_used + fkey_bar_h + 85

        ideal_rows = 18 if rows == 1 else (8 if rows == 2 else 5)
        ideal_pane_h = self.lh * (ideal_rows + 4) + self.sub_lh * 4 + 24
        max_avail_h = max(self.lh * 6, (screen_h - overhead_h - (rows - 1) * 4) // rows)
        self.pane_h = min(ideal_pane_h, max_avail_h)

        self.action_canvas = None
        if right_panel_active:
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
            r_idx, c_idx, r_span, c_span = grid_places[i]
            c = tk.Canvas(
                grid_frame,
                width=self.pane_w if c_span == 1 else self.pane_w * c_span,
                height=self.pane_h if r_span == 1 else self.pane_h * r_span,
                bg=panel_bg,
                highlightthickness=0,
            )
            c.grid(
                row=r_idx,
                column=c_idx,
                rowspan=r_span,
                columnspan=c_span,
                padx=(0 if c_idx == 0 else 4, 0),
                pady=(0 if r_idx == 0 else 4, 0),
                sticky="nsew",
            )
            c.bind("<Button-1>", lambda e, idx=i: self._on_pane_click(idx, e.x, e.y))
            c.bind("<ButtonRelease-1>", lambda e: self._ptt_release())
            c.bind("<Button-3>", lambda e, idx=i: self._on_pane_right_click(idx, e.x, e.y))
            c.bind("<Motion>", lambda e, idx=i: self._on_pane_motion(idx, e.x, e.y, e.x_root, e.y_root))
            c.bind("<Leave>", lambda e, cv=c: (cv.delete("xlxtip"), self._schedule_hide_adif_tooltip()))
            c.bind("<MouseWheel>", lambda e, idx=i: self._on_pane_or_tooltip_wheel(idx, e.delta))
            c.bind("<Configure>", lambda e, idx=i: self._redraw_pane(idx))
            self.pane_canvases.append(c)

        for c_idx in range(cols):
            grid_frame.grid_columnconfigure(c_idx, weight=1)
        for r_idx in range(rows):
            grid_frame.grid_rowconfigure(r_idx, weight=1)

        bottom_frame = tk.Frame(self.root, bg=bg, padx=6)
        bottom_frame.pack(fill="x", pady=(4, 2))

        self.lh_canvas = None
        self.ev_canvas = None
        self.wf_canvas = None

        if self.waterfall_mode:
            self.wf_canvas = tk.Canvas(
                bottom_frame,
                height=wf_panel_h,
                bg=panel_bg,
                highlightthickness=0,
            )
            self.wf_canvas.pack(fill="both", expand=True)
            self.wf_canvas.bind("<Button-1>", self._on_wf_press)
            self.wf_canvas.bind("<B1-Motion>", self._on_wf_drag)
            self.wf_canvas.bind("<ButtonRelease-1>", self._on_wf_release)
            self.wf_canvas.bind("<Motion>", self._on_wf_motion)
            self.wf_canvas.bind("<MouseWheel>", self._on_wf_wheel)
            self.wf_canvas.bind("<Configure>", lambda e: self._redraw_waterfall(full=True))
        else:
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

        now_m = time.monotonic()
        tx_db = self.engine.mic_db if now_m - self.engine.mic_ts < 0.2 else -60.0
        if tx_db >= self._tx_peak_db or now_m - self._tx_peak_ts > 1.2:
            self._tx_peak_db, self._tx_peak_ts = tx_db, now_m
        key_t = (int((tx_db + 60.0) / 60.0 * segs_m), int((self._tx_peak_db + 60.0) / 60.0 * segs_m))
        if key_t != self._tx_vu_cache:
            self._tx_vu_cache = key_t
            self._apply_vu_colors(self.top_canvas, segs_m, "tvu", tx_db, self._tx_peak_db)

        segs_p = 12
        off_col = self._c("vu_off")
        for i in range(len(self.pane_canvases)):
            p = self.panes[i]
            tx_temp_muted = (
                self.ptt_idx is not None
                and (self.ptt_idx != i or i not in self.engine.echo_panes)
            )
            if self.global_muted or p.muted or tx_temp_muted or p.status != "RX":
                db_s = (
                    f" {self._t('pane_muted')}"
                    if (p.muted or self.global_muted or tx_temp_muted)
                    else "  --dB"
                )
                state_key = (0, -1, db_s)
                if state_key != self._pane_vu_cache[i]:
                    self._pane_vu_cache[i] = state_key
                    c = self.pane_canvases[i]
                    for s in range(segs_p):
                        c.itemconfig(f"pvu_{s}", fill=off_col)
                    c.itemconfig(
                        "pvu_db",
                        text=db_s,
                        fill=(
                            self._c("red")
                            if (p.muted or self.global_muted or tx_temp_muted)
                            else self._c("dim")
                        ),
                    )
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

        eff_cols = self._layout_spec()["eff_cols"]
        vis = self._visible_pane_count()
        w = max(c.winfo_width(), self.pane_w * eff_cols)

        row1_h = self.row1_h
        row2_h = self.row2_h
        row3_h = self.row3_h

        row1_y = 2 + row1_h // 2
        row2_top = 2 + row1_h + 2
        row2_y = row2_top + row2_h // 2
        row3_top = row2_top + row2_h + 3
        row3_y = row3_top + row3_h // 2

        call_disp = self.my_callsign if self.my_callsign else self._t("mycall_empty")
        em_pad = max(18, self.cw * 2)
        em_w = max(self.f_emblem.measure(call_disp) + em_pad * 2, self.cw * 18)
        em_w = min(em_w, max(160, w // 4))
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

        x = x_base
        any_rx = any(p.status == "RX" for p in self.panes[:vis])
        st_color = self._c("green") if any_rx else self._c("muted")
        st_txt = f"{'●' if any_rx else '○'} {self._t('live') if any_rx else self._t('idle')}"

        c.create_text(
            x, row1_y, text=st_txt, fill=st_color, font=self.f_bold, anchor="w"
        )
        x += self.f_bold.measure(st_txt) + max(6, self.cw)

        btn_gap = max(2, self.cw // 3)
        btn_y1 = row1_y - self.lh // 2 - 2
        btn_y2 = row1_y + self.lh // 2 + 2

        def add_btn(
            label: str, action: str, active: bool = False, active_col: Optional[str] = None
        ):
            nonlocal x
            txt = f"[{label}]"
            tw = self.f_main.measure(txt) + max(4, self.cw // 2)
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

        lay_key = self._layout_spec()["i18n"]
        add_btn(self._t(lay_key), "layout", self.layout_mode != "6x1", self._c("cyan"))

        t_name = THEMES[self.theme_key]["name"].get(self.lang, self.theme_key)
        add_btn(f"{self._t('theme')}:{t_name}", "theme")
        add_btn(f"{self.font_px}px", "font")
        add_btn("WF", "wf", self.waterfall_mode, self._c("cyan"))
        if self.login_busy:
            login_lbl = self._t("web_ptt_busy")
        elif self.engine.auth.signed_in:
            login_lbl = self._t("web_ptt_active")
        else:
            login_lbl = self._t("web_ptt_enable")
        add_btn(login_lbl, "login", self.engine.auth.signed_in, self._c("green"))
        add_btn(self._t("credits_btn"), "credits")

        clk_str = self._format_world_clocks()
        if x + self.f_bold.measure(clk_str) + 10 < w:
            c.create_text(
                w - 4,
                row1_y,
                text=clk_str,
                fill=self._c("cyan"),
                font=self.f_bold,
                anchor="e",
                tags=("clock_txt",),
            )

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
        rx += vu_w + 14

        self._tx_vu_cache = (-1, -1)
        tx_lbl = "TX MIC"
        tx_x = rx
        tx_col = self._c("orange") if self.engine.monitoring else self._c("muted")
        c.create_text(rx, row3_y, text=tx_lbl, fill=tx_col, font=self.f_sub_bold, anchor="w")
        rx += self.f_sub_bold.measure(tx_lbl) + 4
        if rx + vu_w < w - 10:
            self._build_vu_segments(c, rx, bar_y1, bar_y2, vu_w, 16, "tvu")
            self.top_hitboxes.append((tx_x, row3_top, rx + vu_w, row3_top + row3_h, "mic_monitor"))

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

        eff_cols = self._layout_spec()["eff_cols"]
        w = max(c.winfo_width(), self.pane_w * eff_cols)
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
            (6, "fk_6", "f6", self.layout_mode != "6x1", self._c("cyan")),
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

    def _show_admin_pane(self, idx: int, c: tk.Canvas, view) -> None:
        w = max(c.winfo_width(), int(c.cget("width")))
        h = max(c.winfo_height(), int(c.cget("height")))
        if self.admin is None:
            self.admin = BeaconAdmin(self)
        if view is None:
            c.delete("all")
            self.pane_hitboxes[idx].clear()
            self._ptt_geom.pop(idx, None)
            view = BeaconAdminView(c, self.admin, idx)
            self._admin_views[idx] = view
            c.create_window(0, 0, window=view, anchor="nw", tags=("admin",))
        c.itemconfig("admin", width=w, height=h)

    def _draw_xlx_list(self, c, idx: int, w: int, top: int, bottom: int, pad: int) -> None:
        p = self.panes[idx]
        heard: Dict[str, dict] = {}
        conn: Dict[str, set] = {}
        for call, mod, ts in p.xlx_heard:
            g = heard.setdefault(short_module(mod) or "?", {})
            g[call] = max(ts, g.get(call, 0.0))
        for call, mod in p.xlx_nodes:
            conn.setdefault(short_module(mod) or "?", set()).add(call)
        lines: List[tuple] = []
        for mod in sorted(set(heard) | set(conn), key=lambda m: (m == "?", m)):
            h = sorted(heard.get(mod, {}).items(), key=lambda kv: -kv[1])
            bases = {base_callsign(k) for k, _ in h}
            rest = sorted(x for x in conn.get(mod, ()) if base_callsign(x) not in bases)
            lines.append(("head", mod, len(h), len(conn.get(mod, ()))))
            lines += [("row", call, ts) for call, ts in h]
            lines += [("row", call, None) for call in rest]
        rows = max(1, (bottom - top) // self.lh)
        max_scroll = max(0, len(lines) - rows)
        p.scroll_offset = min(p.scroll_offset, max_scroll)
        today = datetime.now().date()
        ggl_x = w - pad
        qrz_x = ggl_x - self.f_link.measure("Google") - self.cw
        time_x = qrz_x - self.f_link.measure("QRZ") - self.cw
        for n, item in enumerate(lines[p.scroll_offset : p.scroll_offset + rows]):
            y = top + n * self.lh
            mid = y + self.lh // 2
            if item[0] == "head":
                c.create_line(2, y + 1, w - 4, y + 1, fill=self._c("muted"))
                label = L("モジュール", "Module", "Module", "Модуль")
                counts = L("履歴{} 接続{}", "heard {} / conn {}", "écoutés {} / liés {}", "слышно {} / связь {}").format(item[2], item[3])
                c.create_text(pad, mid + 1, text=f"{label} {item[1]}  {counts}", fill=self._c("cyan"), font=self.f_sub_bold, anchor="w")
                continue
            call, ts = item[1], item[2]
            watch = is_call_matched(call, self.watch_calls)
            blocked = is_call_matched(call, self.muted_calls)
            worked = self._is_worked_call(call)
            if watch and not blocked:
                c.create_rectangle(2, y, w - 4, y + self.lh, fill=self._c("row_watch"), outline="")
            if ts is None:
                when = L("接続", "linked", "lié", "связь")
            else:
                t = datetime.fromtimestamp(ts)
                when = t.strftime("%H:%M" if t.date() == today else "%d/%m %H:%M")
            color = "red" if blocked else "cyan" if watch else "muted" if ts is None else "txt"
            chk_str = "✅" if worked else ""
            chk_w = (self.f_sub.measure(chk_str) + 2) if chk_str else 0
            name_px = time_x - self.f_sub.measure(when) - pad - self.cw - chk_w
            name = call[: max(5, name_px // self.cw)]
            f_row = self.f_bold if watch else self.f_main
            c.create_text(pad, mid, text=name, fill=self._c(color), font=f_row, anchor="w")
            chk_x1 = pad + f_row.measure(name) + 2
            if chk_str:
                c.create_text(chk_x1, mid, text=chk_str, fill=self._c("green"), font=self.f_sub, anchor="w")
            c.create_text(time_x, mid, text=when, fill=self._c("muted"), font=self.f_sub, anchor="e")
            c.create_text(qrz_x, mid, text="QRZ", fill=self._c("link_qrz"), font=self.f_link, anchor="e")
            c.create_text(ggl_x, mid, text="Google", fill=self._c("link_ggl"), font=self.f_link, anchor="e")
            if chk_str:
                self.pane_hitboxes[idx].append(
                    (chk_x1 - 3, y, chk_x1 + chk_w + 4, y + self.lh, "worked_badge", call)
                )
            self.pane_hitboxes[idx] += [
                (2, y, time_x, y + self.lh, "toggle_watch", call),
                (qrz_x - self.f_link.measure("QRZ"), y, qrz_x, y + self.lh, "open_qrz", (call, "normal")),
                (ggl_x - self.f_link.measure("Google"), y, ggl_x, y + self.lh, "open_google", (call, "normal")),
            ]
        if max_scroll:
            sb_h = max(10, int((bottom - top) * rows / len(lines)))
            sb_y = top + int((bottom - top - sb_h) * p.scroll_offset / max_scroll)
            c.create_rectangle(w - 3, sb_y, w - 1, sb_y + sb_h, fill=self._c("muted"), outline="")

    def _redraw_pane(self, idx: int) -> None:
        if idx >= len(self.pane_canvases):
            return
        c = self.pane_canvases[idx]
        view = self._admin_views.get(idx)
        if view is not None and not view.winfo_exists():
            view = None
        if self.panes[idx].slug == ADMIN_SLUG:
            self._show_admin_pane(idx, c, view)
            return
        if view is not None:
            view.destroy()
            self._admin_views.pop(idx, None)
        c.delete("all")
        self.pane_hitboxes[idx].clear()
        self._pane_vu_cache[idx] = (-1, -1, "")

        p = self.panes[idx]
        w = max(c.winfo_width(), self.pane_w)
        h = max(c.winfo_height(), self.pane_h)

        is_talking = bool(p.active_speakers) and p.status == "RX"
        is_xlx = p.kind == "XLX" or p.slug.startswith(XLX_PREFIX)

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
        if is_xlx:
            node_badge = "XLX"
            badge_col = self._c("cyan") if p.xlx_id else self._c("muted")
        elif p.node_num is not None:
            node_badge = f"N{p.node_num}"
            badge_col = self._c("blue")
        else:
            node_badge = "--"
            badge_col = self._c("dim")

        badge_w = self.f_bold.measure(node_badge) + 8
        disp_room = p.custom_name if (is_xlx and p.custom_name) else p.room_name
        max_name_px = max(self.cw * 6, w - pad * 2 - badge_w - self.f_bold.measure(f"[{idx + 1}] "))
        max_name_chars = max(5, max_name_px // self.cw)
        rname = disp_room[:max_name_chars]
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
            fill=badge_col,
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
            else self._c("bg") if (p.enabled and self.theme_key.startswith("hc_"))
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

        tx_temp_muted = (
            self.ptt_idx is not None
            and (self.ptt_idx != idx or idx not in self.engine.echo_panes)
        )
        disp_muted = p.muted or tx_temp_muted
        mx = pad + on_w + max(4, self.cw // 2)
        m_txt = f"[{self._t('btn_mute') if disp_muted else self._t('btn_snd')}]"
        m_bg = self._c("red") if disp_muted else self._c("btn_bg")
        m_fg = self._c("btn_active_fg") if disp_muted else self._c("green")
        m_w = self.f_bold.measure(m_txt) + 4
        c.create_rectangle(
            mx, y + 1, mx + m_w, y + self.lh - 1, fill=m_bg, outline=self._c("border_off")
        )
        c.create_text(
            mx + m_w // 2, y + self.lh // 2, text=m_txt, fill=m_fg, font=self.f_bold
        )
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

        if is_xlx:
            own_txt = "XLX"
            codec_s = "D-STAR"
        else:
            own_txt = f"{self._t('own_lbl')}:{p.owner}" if p.owner else (p.kind or "ROOM")
            codec_s = p.telemetry.codec_name or "OPUS"

        short_id = p.my_identity.replace("LISTENER-", "") if p.my_identity else "--"
        id_txt = f"{self._t('me_lbl')}:{short_id}"
        tel = p.telemetry
        left_meta = f"{own_txt} | {id_txt} | {codec_s}"
        max_sub_chars = max(20, (w - pad * 2) // self.sub_cw)

        tz_lbl = "XLX" if is_xlx else (p.country or "UTC")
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
        show_ptt = p.slug != OFF_SLUG and not is_xlx
        ptt_h = int(self.lh * 2.2) if show_ptt else 0
        ptt_top = footer_top - ptt_h
        list_bottom = ptt_top - 2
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

        if is_xlx:
            sorted_calls = []
        visible_rows = max(1, (list_bottom - list_top) // self.lh)
        max_scroll = max(0, len(sorted_calls) - visible_rows)
        if not is_xlx and p.scroll_offset > max_scroll:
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
            is_prev = info.identity == prev_call and not info.is_speaking
            is_worked = (info.node_kind != "listener") and self._is_worked_call(info.identity)

            if info.is_speaking:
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
            elif info.is_speaking:
                tx_fg = "#FFFFFF" if (self.blink_phase and self.theme_key not in ("light", "hc_light")) else self._c("orange")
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
                chk_str = "✅" if is_worked else ""
                chk_w = (self.f_sub.measure(chk_str) + 2) if chk_str else 0
                tag_w = (self.f_sub.measure(kind_tag) + 3) if kind_tag else 0
                avail_px = qrz_x1 - call_x - max(4, self.cw // 2) - chk_w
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
                elif info.is_speaking:
                    call_col = self._c("orange")
                elif is_watch:
                    call_col = self._c("cyan")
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

                call_font = self.f_bold if (info.is_speaking or is_watch) else self.f_main
                call_id = c.create_text(
                    call_x,
                    ry + self.lh // 2,
                    text=call_str,
                    fill=call_col,
                    font=call_font,
                    anchor="w",
                )
                if info.is_speaking and not is_blk:
                    self._add_inverse_box(c, call_id)

                next_x = call_x + call_font.measure(call_str) + 2
                if chk_str:
                    c.create_text(
                        next_x,
                        ry + self.lh // 2,
                        text=chk_str,
                        fill=self._c("green"),
                        font=self.f_sub,
                        anchor="w",
                    )
                    # ✅ 上にホバー判定登録
                    self.pane_hitboxes[idx].append(
                        (next_x - 3, ry, next_x + chk_w + 4, ry + self.lh, "worked_badge", info.identity)
                    )
                    next_x += chk_w
                if kind_tag:
                    c.create_text(
                        next_x + 1,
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
                tx_tag = f"{prev_ago}{L('秒', 's', 's', 'с')}"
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

        if is_xlx:
            self._draw_xlx_list(c, idx, w, list_top, list_bottom, pad)

        self._ptt_geom.pop(idx, None)
        if show_ptt:
            c.create_rectangle(0, ptt_top, w, footer_top, fill=self._c("panel_bg"), outline="")
            box = (4, ptt_top + 2, w - 4, footer_top - 2)
            self._ptt_geom[idx] = box
            self._draw_ptt(idx)
            self.pane_hitboxes[idx].append((*box, "ptt", None))

        c.create_rectangle(0, footer_top, w, h, fill=self._c("hdr_bg"), outline="")
        c.create_line(0, footer_top, w, footer_top, fill=self._c("border_off"))

        room_active = p.slug != OFF_SLUG
        btn_bg = self._c("btn_bg") if room_active else self._c("panel_bg")
        btn_fg = self._c("cyan") if room_active else self._c("muted")
        c.create_rectangle(
            4, footer_top + 2, w - 4, h - 3, fill=btn_bg, outline=self._c("border_off")
        )
        c.create_text(
            w // 2,
            footer_top + footer_h // 2,
            text=f"[ {self._t('go_room')} ]",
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

    # =========================================================================
    #  ウォーターフォール表示・仮想ダイヤルスクロール・先読み聴取・SSB同調DSP
    # =========================================================================
    def _gen_rf_noise_row(self, phase: float) -> np.ndarray:
        total_w = self._wf_hist.shape[1]
        base = 42.0
        undul = (
            9.0 * np.sin(self._wf_noise_x + phase * 0.25)
            + 6.0 * np.cos(self._wf_noise_x * 2.3 - phase * 0.17)
        )
        speckle = self._wf_rng.normal(0.0, 12.5, size=total_w).astype(np.float32)
        raw = base + undul + speckle
        smoothed = raw.copy()
        smoothed[1:-1] = 0.20 * raw[:-2] + 0.60 * raw[1:-1] + 0.20 * raw[2:]
        return np.clip(smoothed, 12.0, 92.0).astype(np.float32)

    def _init_wf_noise_bg(self) -> None:
        for r in range(self.WF_HIST_H):
            row = self._gen_rf_noise_row(r * 0.35)
            if r > 0:
                row = 0.30 * self._wf_hist[r - 1] + 0.70 * row
            self._wf_hist[r] = row

    def _wf_palette(self) -> dict:
        return build_wf_theme_palette(
            self.wf_theme, THEMES.get(self.theme_key, THEMES["default"])
        )

    def _get_band_rooms(self) -> List[dict]:
        vis = self._visible_pane_count()
        band: List[dict] = []
        assigned_slugs: Set[str] = set()
        for i in range(vis):
            p = self.panes[i]
            if p.slug and p.slug != OFF_SLUG:
                assigned_slugs.add(p.slug)
            band.append({
                "kind": "pane",
                "pane_idx": i,
                "slug": p.slug,
                "name": p.custom_name or p.room_name,
                "listeners": None,
                "node": p.node_num,
            })

        for r in self.catalog:
            slug = r.get("slug", "")
            if not slug or slug in (OFF_SLUG, ADMIN_SLUG) or slug.startswith(XLX_PREFIX):
                continue
            if slug in assigned_slugs:
                continue
            band.append({
                "kind": "dial",
                "pane_idx": None,
                "slug": slug,
                "name": r.get("name", slug),
                "listeners": r.get("listeners"),
                "node": r.get("node"),
            })
            if len(band) >= self.WF_MAX_BAND_CHS:
                break
        return band

    def _get_pane_norm_spans(self) -> List[tuple[int, float, float]]:
        vis = len(self.pane_canvases)
        if vis <= 0:
            return []
        if self.wf_canvas is not None:
            wf_w = self.wf_canvas.winfo_width()
            wf_rx = self.wf_canvas.winfo_rootx()
            if wf_w > 20 and all(pc.winfo_width() > 5 for pc in self.pane_canvases):
                spans = []
                for i, pc in enumerate(self.pane_canvases):
                    x0 = max(0.0, min(1.0, (pc.winfo_rootx() - wf_rx) / wf_w))
                    x1 = max(x0, min(1.0, (pc.winfo_rootx() - wf_rx + pc.winfo_width()) / wf_w))
                    spans.append((i, x0, x1))
                return spans
        return [(i, i / vis, (i + 1) / vis) for i in range(vis)]

    def _channel_norm_span_in_view(self, k: int, vis: int, pane_spans: List[tuple]) -> tuple[float, float]:
        if self.wf_view_offset <= 0.001 and 0 <= k < len(pane_spans):
            _, x0, x1 = pane_spans[k]
            return x0, x1
        x0 = (k - self.wf_view_offset) / vis
        x1 = (k + 1.0 - self.wf_view_offset) / vis
        return x0, x1

    def _follow_wf_viewport(self) -> None:
        vis = self._visible_pane_count()
        band = self._get_band_rooms()
        n_band = max(vis, len(band))
        max_dial = max(0.05, float(n_band) - 0.05)
        self.wf_dial_pos = max(0.0, min(max_dial, self.wf_dial_pos))

        if not self.waterfall_mode or self.wf_submode != "tuning":
            self.wf_view_offset = 0.0
            return

        max_off = max(0.0, float(n_band - vis))
        right_edge = self.wf_view_offset + vis - 0.35
        left_edge = self.wf_view_offset + 0.35
        if self.wf_dial_pos > right_edge:
            self.wf_view_offset = min(max_off, self.wf_dial_pos - (vis - 0.35))
        elif self.wf_dial_pos < left_edge:
            self.wf_view_offset = max(0.0, self.wf_dial_pos - 0.35)
        self.wf_view_offset = max(0.0, min(max_off, self.wf_view_offset))

    def _sync_dial_prefetch(self) -> None:
        if not self.waterfall_mode or self.wf_submode != "tuning":
            if self._last_dial_sync_slugs != []:
                self._last_dial_sync_slugs = []
                self.engine.sync_dial_slots([])
            return

        vis = self._visible_pane_count()
        band = self._get_band_rooms()
        n_band = len(band)
        if n_band <= vis:
            if self._last_dial_sync_slugs != []:
                self._last_dial_sync_slugs = []
                self.engine.sync_dial_slots([])
            return

        k_cur = max(0, min(n_band - 1, int(self.wf_dial_pos)))
        if k_cur < vis:
            idx_range = range(vis, min(n_band, vis + 3))
        else:
            idx_range = range(max(vis, k_cur - 3), min(n_band, k_cur + 4))

        desired = [band[k]["slug"] for k in idx_range]
        if desired != self._last_dial_sync_slugs:
            self._last_dial_sync_slugs = desired
            self.engine.sync_dial_slots(desired)

    def _compute_tuning_params(self) -> tuple[List[float], List[float], float, str, str, Optional[float], float]:
        gains = [0.0] * TOTAL_MIXER_SLOTS
        detunes = [0.0] * TOTAL_MIXER_SLOTS
        if not self.waterfall_mode or self.wf_submode != "tuning":
            gains_all = [1.0 if i < MAX_PANES else 0.0 for i in range(TOTAL_MIXER_SLOTS)]
            return (gains_all, [0.0] * TOTAL_MIXER_SLOTS, 0.0, self._t("wf_all_rx"), "green", None, 0.0)

        band = self._get_band_rooms()
        t = self.wf_dial_pos
        best_closeness = 0.0
        best_label = ""
        best_k = None
        best_u = 0.0
        best_detune = 0.0
        best_waiting = False
        best_talking = False

        for k, item in enumerate(band):
            center = k + 0.5
            u = (t - center) / 0.5
            au = abs(u)
            if au >= 1.15:
                continue

            if item["kind"] == "pane":
                idx = item["pane_idx"]
                p = self.panes[idx]
                mslot = idx
                is_valid = (
                    p.slug not in (OFF_SLUG, ADMIN_SLUG)
                    and not p.slug.startswith(XLX_PREFIX)
                    and not p.muted
                )
                is_live = is_valid and (p.status == "RX")
                is_wait = is_valid and (p.status == "WAIT")
                is_talking = is_live and bool(p.active_speakers)
                disp = f"[{idx + 1}] {p.custom_name or p.room_name}"
            else:
                slug = item["slug"]
                ds = self.dial_states.get(slug)
                mslot = ds["mslot"] if ds else None
                st = ds["status"] if ds else "WAIT"
                is_live = (st == "RX") and (mslot is not None)
                is_wait = (st == "WAIT")
                spk = ds.get("speakers", []) if ds else []
                is_talking = is_live and bool(spk)
                rname = (ds.get("room_name") if ds else None) or item["name"]
                disp = f"{rname}" + (f" ({spk[0]})" if spk else "")

            if au <= 0.24:
                closeness = 1.0
                g = 1.0 if is_live else 0.0
                df = 0.0
            elif au <= 0.85:
                frac = (au - 0.24) / (0.85 - 0.24)
                closeness = 1.0 - frac
                g = (1.0 - 0.82 * frac) if is_live else 0.0
                df = (1.0 if u > 0 else -1.0) * frac * 750.0
            else:
                closeness = 0.0
                g = 0.0
                df = 0.0

            if is_live and mslot is not None:
                gains[mslot] = g
                detunes[mslot] = df

            if (is_live or is_wait) and closeness > best_closeness:
                best_closeness = closeness
                best_label = disp
                best_k = k
                best_u = u
                best_detune = df
                best_waiting = is_wait and not is_live
                best_talking = is_talking

        if best_k is not None and best_waiting:
            noise_gain = 0.55
            crackle_level = 0.65
            st_txt = f"◌ {self._t('wf_connecting')}: {best_label[:16]}"
            st_col = "yellow"
            u_out = best_u
        elif best_k is not None and best_closeness >= 0.99:
            if self.wf_squelch_on or best_talking:
                noise_gain = 0.0
                crackle_level = 0.0
            else:
                noise_gain = 0.68
                crackle_level = 0.25
            st_txt = f"● {self._t('wf_tuned')}: {best_label[:18]}"
            st_col = "green"
            u_out = best_u
        elif best_k is not None and best_closeness > 0.0:
            base_detune_noise = 0.85 * (1.0 - best_closeness)
            if not self.wf_squelch_on and not best_talking:
                noise_gain = max(0.68, base_detune_noise)
                crackle_level = max(0.35, 1.0 - best_closeness)
            else:
                noise_gain = base_detune_noise
                crackle_level = 1.0 - best_closeness
            sign = "+" if best_detune >= 0 else ""
            st_txt = f"◐ {self._t('wf_detune')}: {best_label[:14]} {sign}{best_detune:.0f}Hz"
            st_col = "yellow"
            u_out = best_u
        else:
            noise_gain = 1.0
            crackle_level = 1.0
            st_txt = f"○ {self._t('wf_noise_lbl')}"
            st_col = "orange" if self.wf_noise_on else "muted"
            u_out = None

        if not self.wf_noise_on:
            noise_gain = 0.0
            crackle_level = 0.0

        return gains, detunes, noise_gain, st_txt, st_col, u_out, crackle_level

    def _sync_waterfall_audio(self) -> None:
        self._sync_dial_prefetch()
        gains, detunes, noise_gain, st_txt, st_col, u_out, crackle = self._compute_tuning_params()
        self._wf_tune_status_text = st_txt
        self._wf_tune_status_col = st_col
        self._wf_tune_offset_u = u_out
        tuning_active = self.waterfall_mode and (self.wf_submode == "tuning")
        if tuning_active and self.wf_noise_on and not self.global_muted:
            self.engine.ensure_audio_stream()
        self.engine.audio_mixer.set_tuning_state(
            waterfall_active=self.waterfall_mode,
            tuning_mode=tuning_active,
            noise_on=self.wf_noise_on,
            noise_gain=noise_gain,
            slot_gains=gains,
            slot_detunes=detunes,
            crackle_level=crackle,
        )

    def _toggle_waterfall(self) -> None:
        if not self.waterfall_mode and not self._waterfall_eligible():
            self._push_event_log(self._t("wf_need_col_layout"))
            self.alert_text = self._t("wf_need_col_layout")
            self.alert_until = time.time() + 4.0
            self._redraw_top_bar()
            self._redraw_event_log()
            return
        self.waterfall_mode = not self.waterfall_mode
        if self.waterfall_mode:
            self._init_wf_noise_bg()
            self._follow_wf_viewport()
        else:
            self.wf_view_offset = 0.0
        self._save_cfg()
        self._build_ui()
        self._sync_waterfall_audio()

    def _step_waterfall(self) -> None:
        if not self.waterfall_mode or self.wf_canvas is None:
            return
        self._wf_tick_phase += 0.35
        self._wf_hist[1:] = self._wf_hist[:-1]

        row = 0.28 * self._wf_hist[1] + 0.72 * self._gen_rf_noise_row(self._wf_tick_phase)

        band = self._get_band_rooms()
        mixer_spec = self.engine.audio_mixer.slot_spectrum
        now_mono = time.monotonic()

        for k, item in enumerate(band):
            b0 = k * self.WF_BINS_PER_CH
            b1 = b0 + self.WF_BINS_PER_CH
            margin = 4
            s0 = b0 + margin
            s1 = b1 - margin
            sw = s1 - s0

            if item["kind"] == "pane":
                idx = item["pane_idx"]
                p = self.panes[idx]
                if p.status != "RX":
                    continue
                mslot = idx
                speakers = p.active_speakers
            else:
                slug = item["slug"]
                ds = self.dial_states.get(slug)
                if ds is None or ds.get("status") != "RX":
                    if (item.get("listeners") or 0) > 0:
                        row[s0 + sw // 2 - 2 : s0 + sw // 2 + 2] += 22.0
                    continue
                mslot = ds["mslot"]
                speakers = ds.get("speakers", [])

            xs_pb = np.linspace(-1.0, 1.0, sw, dtype=np.float32)
            row[s0:s1] += (18.0 + 10.0 * (1.0 - xs_pb * xs_pb))

            has_real_fft = (
                mslot is not None
                and (now_mono - self.engine.audio_mixer.slot_spec_ts[mslot]) < 0.30
            )
            if has_real_fft:
                sp = mixer_spec[mslot]
                peak_sp = float(np.max(sp))
                if peak_sp > 0.01:
                    half = sw // 2
                    src_idx = np.linspace(0, WF_SPEC_BINS - 1, half).astype(np.int32)
                    usb_vals = sp[src_idx]
                    lsb_vals = usb_vals[::-1] * 0.40
                    band_env = np.zeros(sw, dtype=np.float32)
                    band_env[:half] = lsb_vals
                    band_env[half : half + len(usb_vals)] = usb_vals
                    bloom = band_env.copy()
                    bloom[1:-1] = np.maximum(
                        band_env[1:-1],
                        0.65 * np.maximum(band_env[:-2], band_env[2:]),
                    )
                    ck = sw // 2
                    bloom[ck - 1 : ck + 2] = np.maximum(bloom[ck - 1 : ck + 2], peak_sp * 0.88)
                    row[s0:s1] += bloom * 210.0
            elif speakers:
                env = np.exp(-3.0 * xs_pb * xs_pb)
                mod = 0.65 + 0.35 * np.sin(xs_pb * 14.0 + self._wf_tick_phase * (1.0 + (k % 5) * 0.3))
                row[s0:s1] += env * mod * 185.0

        self._wf_hist[0] = np.clip(row, 0.0, 255.0)
        self._redraw_waterfall(full=False)

    def _draw_wf_ruler(self, c: tk.Canvas, w: int, h: int, hdr_h: int, wf_y0: int, wf_w: int, pal: dict) -> None:
        c.delete("wf_ruler")
        vis = self._visible_pane_count()
        band = self._get_band_rooms()
        pane_spans = self._get_pane_norm_spans()

        for k, item in enumerate(band):
            x0, x1 = self._channel_norm_span_in_view(k, vis, pane_spans)
            if x1 < -0.02 or x0 > 1.02:
                continue
            px0 = 2 + int(x0 * wf_w)
            px1 = 2 + int(x1 * wf_w)
            pmid = (px0 + px1) // 2

            if 2 < px0 < w - 2:
                c.create_line(px0, hdr_h, px0, wf_y0, fill=pal["grid"], dash=(2, 2), tags=("wf_ruler",))
                c.create_line(px0, wf_y0, px0, h - 2, fill=pal["grid"], dash=(2, 4), tags=("wf_ruler",))

            if item["kind"] == "pane":
                idx = item["pane_idx"]
                p = self.panes[idx]
                lbl = f"CH{idx + 1}"
                if p.slug != OFF_SLUG:
                    rn = p.custom_name or p.room_name
                    lbl = f"CH{idx + 1}:{rn[:10]}"
                if p.active_speakers and p.status == "RX":
                    lbl_col = self._c("orange")
                elif p.status == "RX":
                    lbl_col = self._c("cyan")
                else:
                    lbl_col = self._c("dim")
            else:
                slug = item["slug"]
                ds = self.dial_states.get(slug)
                st = ds.get("status") if ds else None
                spk = ds.get("speakers", []) if ds else []
                cnt = item.get("listeners")
                cnt_s = f"({cnt})" if cnt is not None else ""
                if spk:
                    lbl = f"{item['name'][:8]} {spk[0][:7]}"
                    lbl_col = self._c("orange")
                elif st == "RX":
                    lbl = f"●{item['name'][:10]}{cnt_s}"
                    lbl_col = self._c("green")
                elif st == "WAIT":
                    lbl = f"◌{item['name'][:10]}{cnt_s}"
                    lbl_col = self._c("yellow")
                else:
                    lbl = f"{item['name'][:10]}{cnt_s}"
                    lbl_col = self._c("muted")

            if 10 < pmid < w - 10:
                c.create_text(
                    pmid,
                    hdr_h + 6,
                    text=lbl,
                    fill=lbl_col,
                    font=self.f_sub,
                    anchor="n",
                    tags=("wf_ruler",),
                )

    def _redraw_waterfall(self, full: bool = True) -> None:
        c = self.wf_canvas
        if c is None or not self.waterfall_mode:
            return
        w = max(c.winfo_width(), 240)
        h = max(c.winfo_height(), 120)
        pal = self._wf_palette()
        vis = self._visible_pane_count()

        hdr_h = max(24, self.sub_lh + 10)
        bar_h = max(28, self.sub_lh + 16) if self.wf_submode == "tuning" else max(16, self.sub_lh + 4)
        wf_y0 = hdr_h + bar_h
        wf_h = max(20, h - wf_y0 - 2)
        wf_w = max(40, w - 4)

        if full:
            c.delete("all")
            self._wf_hitboxes.clear()
            self._wf_img_id = None
            self._wf_last_ruler_offset = -999.0

            c.configure(bg=pal["bg"])
            c.create_rectangle(0, 0, w - 1, h - 1, outline=self._c("border_off"))
            c.create_rectangle(1, 1, w - 2, hdr_h, fill=pal["hdr_bg"], outline="")

            hx = 6
            hy = hdr_h // 2
            c.create_text(
                hx, hy, text=self._t("wf_title"), fill=self._c("cyan"), font=self.f_bold, anchor="w"
            )
            hx += self.f_bold.measure(self._t("wf_title")) + 10

            def add_wf_btn(lbl: str, act: str, active: bool = False, active_col: Optional[str] = None):
                nonlocal hx
                txt = f"[{lbl}]"
                bw = self.f_sub_bold.measure(txt) + 6
                by1, by2 = 3, hdr_h - 3
                bg = (active_col or self._c("cyan")) if active else self._c("btn_bg")
                fg = self._c("btn_active_fg") if active else self._c("btn_fg")
                c.create_rectangle(hx, by1, hx + bw, by2, fill=bg, outline=self._c("border_off"))
                c.create_text(hx + bw // 2, hy, text=txt, fill=fg, font=self.f_sub_bold)
                self._wf_hitboxes.append((hx, by1, hx + bw, by2, act))
                hx += bw + 5

            add_wf_btn(
                self._t("wf_all_mode"),
                "mode_all",
                self.wf_submode == "all",
                self._c("green"),
            )
            add_wf_btn(
                self._t("wf_tune_mode"),
                "mode_tuning",
                self.wf_submode == "tuning",
                self._c("orange"),
            )

            noise_lbl = self._t("wf_noise_on") if self.wf_noise_on else self._t("wf_noise_off")
            add_wf_btn(
                noise_lbl,
                "toggle_noise",
                self.wf_noise_on and self.wf_submode == "tuning",
                self._c("yellow"),
            )

            sql_lbl = self._t("wf_sql_on") if self.wf_squelch_on else self._t("wf_sql_off")
            add_wf_btn(
                sql_lbl,
                "toggle_squelch",
                self.wf_squelch_on and self.wf_submode == "tuning",
                self._c("green"),
            )

            wt_name = WF_THEME_DEFS.get(self.wf_theme, WF_THEME_DEFS["default"])["name"].get(
                self.lang, self.wf_theme
            )
            add_wf_btn(f"{self._t('wf_theme')}:{wt_name}", "wf_theme")

            if self.wf_submode == "tuning":
                add_wf_btn(
                    self._t("wf_home"),
                    "wf_home",
                    self.wf_view_offset > 0.05,
                    self._c("cyan"),
                )

            back_txt = f"[{self._t('wf_back_logs')}]"
            back_w = self.f_sub_bold.measure(back_txt) + 6
            bx1 = w - 6 - back_w
            c.create_rectangle(
                bx1, 3, bx1 + back_w, hdr_h - 3, fill=self._c("btn_bg"), outline=self._c("border_off")
            )
            c.create_text(
                bx1 + back_w // 2, hy, text=back_txt, fill=self._c("muted"), font=self.f_sub_bold
            )
            self._wf_hitboxes.append((bx1, 3, bx1 + back_w, hdr_h - 3, "wf_close"))

            ind_right = bx1 - 10
            if ind_right > hx + 90:
                mw = min(84, max(44, (ind_right - hx) // 4))
                mx1 = ind_right - mw
                mx2 = ind_right
                my1, my2 = 5, hdr_h - 5
                c.create_rectangle(
                    mx1, my1, mx2, my2, fill=pal["bg"], outline=pal["grid"], tags=("wf_meter_box",)
                )
                mmid = (mx1 + mx2) // 2
                c.create_line(mmid, my1 + 1, mmid, my2 - 1, fill=self._c("green"), width=1)
                c.create_rectangle(
                    mmid - 3, my1 + 2, mmid + 3, my2 - 2, fill=self._c("green"), outline="", tags=("wf_meter_needle",)
                )
                c.create_text(
                    mx1 - 8,
                    hy,
                    text=self._wf_tune_status_text or self._t("wf_all_rx"),
                    fill=self._c(self._wf_tune_status_col),
                    font=self.f_sub_bold,
                    anchor="e",
                    tags=("wf_tune_lbl",),
                )

            c.create_rectangle(1, hdr_h, w - 2, wf_y0, fill=pal["bg"], outline="")
            c.create_line(1, wf_y0 - 1, w - 1, wf_y0 - 1, fill=pal["grid"])

            self._wf_img_id = c.create_image(2, wf_y0, anchor="nw", tags=("wf_img",))
            c.create_line(
                2, wf_y0 - 2, w - 2, wf_y0 - 2, fill=pal["scope"], width=1.5, tags=("wf_scope",)
            )

            self._draw_wf_ruler(c, w, h, hdr_h, wf_y0, wf_w, pal)
            self._wf_last_ruler_offset = self.wf_view_offset

            if self.wf_submode == "tuning":
                rel_x = max(0.0, min(1.0, (self.wf_dial_pos - self.wf_view_offset) / vis))
                tx = 2 + int(rel_x * wf_w)
                ty_track = wf_y0 - 8
                c.create_rectangle(
                    4, ty_track - 2, w - 4, ty_track + 2,
                    fill=pal["hdr_bg"], outline=pal["grid"], tags=("wf_seek_track",)
                )
                bw_pb = max(8, int(wf_w / max(2, vis) * 0.24))
                c.create_rectangle(
                    max(2, tx - bw_pb), wf_y0, min(w - 2, tx + bw_pb), h - 2,
                    outline=pal["tune"], dash=(3, 3), width=1, tags=("wf_passband",)
                )
                c.create_line(
                    tx, hdr_h + 2, tx, h - 2, fill=pal["tune"], width=2, tags=("wf_hairline",)
                )
                c.create_rectangle(
                    tx - 9, ty_track - 7, tx + 9, ty_track + 7,
                    fill=pal["tune"], outline=self._c("bg"), width=1, tags=("wf_grab",)
                )
                c.create_line(
                    tx - 3, ty_track - 4, tx - 3, ty_track + 4, fill=self._c("bg"), tags=("wf_grab_grip1",)
                )
                c.create_line(
                    tx, ty_track - 4, tx, ty_track + 4, fill=self._c("bg"), tags=("wf_grab_grip2",)
                )
                c.create_line(
                    tx + 3, ty_track - 4, tx + 3, ty_track + 4, fill=self._c("bg"), tags=("wf_grab_grip3",)
                )

        if abs(self.wf_view_offset - self._wf_last_ruler_offset) > 0.01:
            self._draw_wf_ruler(c, w, h, hdr_h, wf_y0, wf_w, pal)
            self._wf_last_ruler_offset = self.wf_view_offset

        src_rows = min(wf_h, self.WF_HIST_H)
        if src_rows > 0 and wf_w > 0 and self._wf_img_id is not None:
            vb0 = self.wf_view_offset * self.WF_BINS_PER_CH
            vb1 = (self.wf_view_offset + vis) * self.WF_BINS_PER_CH
            y_idx = np.linspace(0, src_rows - 1, wf_h).astype(np.int32)
            x_idx = np.clip(
                np.linspace(vb0, vb1 - 1, wf_w).astype(np.int32),
                0,
                self._wf_hist.shape[1] - 1,
            )
            grid_u8 = self._wf_hist[y_idx][:, x_idx].astype(np.uint8)
            rgb = pal["lut"][grid_u8]

            if ImageTk is not None:
                pil_img = Image.fromarray(rgb, mode="RGB")
                if self._wf_photo is None or self._wf_photo.width() != wf_w or self._wf_photo.height() != wf_h:
                    self._wf_photo = ImageTk.PhotoImage(pil_img)
                    c.itemconfig(self._wf_img_id, image=self._wf_photo)
                else:
                    self._wf_photo.paste(pil_img)
                    if full:
                        c.itemconfig(self._wf_img_id, image=self._wf_photo)
            else:
                ppm_hdr = f"P6\n{wf_w} {wf_h}\n255\n".encode("ascii")
                self._wf_photo = tk.PhotoImage(data=ppm_hdr + rgb.tobytes(), format="PPM")
                c.itemconfig(self._wf_img_id, image=self._wf_photo)

            top_row = self._wf_hist[0, x_idx]
            scope_span = max(8, bar_h - 6)
            step_x = max(2, wf_w // 180)
            pts: List[float] = []
            for sx in range(0, wf_w, step_x):
                val = float(top_row[sx]) / 255.0
                sy = (wf_y0 - 2) - val * scope_span
                pts.extend((2 + sx, sy))
            if len(pts) >= 4:
                c.coords("wf_scope", *pts)
                c.tag_raise("wf_scope")

        c.tag_raise("wf_ruler")

        if self.wf_submode == "tuning":
            rel_x = max(0.0, min(1.0, (self.wf_dial_pos - self.wf_view_offset) / vis))
            tx = 2 + int(rel_x * wf_w)
            ty_track = wf_y0 - 8
            bw_pb = max(8, int(wf_w / max(2, vis) * 0.24))
            c.coords("wf_passband", max(2, tx - bw_pb), wf_y0, min(w - 2, tx + bw_pb), h - 2)
            c.coords("wf_hairline", tx, hdr_h + 2, tx, h - 2)
            c.coords("wf_grab", tx - 9, ty_track - 7, tx + 9, ty_track + 7)
            c.coords("wf_grab_grip1", tx - 3, ty_track - 4, tx - 3, ty_track + 4)
            c.coords("wf_grab_grip2", tx, ty_track - 4, tx, ty_track + 4)
            c.coords("wf_grab_grip3", tx + 3, ty_track - 4, tx + 3, ty_track + 4)
            c.tag_raise("wf_passband")
            c.tag_raise("wf_hairline")
            c.tag_raise("wf_seek_track")
            c.tag_raise("wf_grab")
            c.tag_raise("wf_grab_grip1")
            c.tag_raise("wf_grab_grip2")
            c.tag_raise("wf_grab_grip3")

        if c.find_withtag("wf_tune_lbl"):
            c.itemconfig(
                "wf_tune_lbl",
                text=self._wf_tune_status_text or self._t("wf_all_rx"),
                fill=self._c(self._wf_tune_status_col),
            )
            box_coords = c.coords("wf_meter_box")
            if len(box_coords) == 4:
                mx1, my1, mx2, my2 = box_coords
                mmid = (mx1 + mx2) * 0.5
                half_m = (mx2 - mx1) * 0.5 - 4
                if self.wf_submode == "all":
                    c.coords("wf_meter_needle", mmid - 3, my1 + 2, mmid + 3, my2 - 2)
                    c.itemconfig("wf_meter_needle", fill=self._c("green"))
                elif self._wf_tune_offset_u is None:
                    c.coords("wf_meter_needle", mx1 + 2, my1 + 2, mx1 + 6, my2 - 2)
                    c.itemconfig("wf_meter_needle", fill=self._c("red"))
                else:
                    clamped_u = max(-1.0, min(1.0, self._wf_tune_offset_u))
                    nx = mmid + clamped_u * half_m
                    ncol = self._c("green") if abs(clamped_u) <= 0.24 else self._c("yellow")
                    c.coords("wf_meter_needle", nx - 3, my1 + 2, nx + 3, my2 - 2)
                    c.itemconfig("wf_meter_needle", fill=ncol)

    def _set_wf_dial_pos(self, dial_pos: float, follow: bool = True) -> None:
        vis = self._visible_pane_count()
        n_band = max(vis, len(self._get_band_rooms()))
        max_dial = max(0.05, float(n_band) - 0.05)
        self.wf_dial_pos = max(0.0, min(max_dial, float(dial_pos)))
        if follow:
            self._follow_wf_viewport()
        self._sync_waterfall_audio()
        self._redraw_waterfall(full=False)

    def _on_wf_press(self, e) -> None:
        for x1, y1, x2, y2, act in self._wf_hitboxes:
            if x1 <= e.x <= x2 and y1 <= e.y <= y2:
                if act == "mode_all":
                    self.wf_submode = "all"
                    self.wf_view_offset = 0.0
                    self._save_cfg()
                    self._sync_waterfall_audio()
                    self._redraw_waterfall(full=True)
                elif act == "mode_tuning":
                    self.wf_submode = "tuning"
                    self._follow_wf_viewport()
                    self._save_cfg()
                    self._sync_waterfall_audio()
                    self._redraw_waterfall(full=True)
                elif act == "toggle_noise":
                    self.wf_noise_on = not self.wf_noise_on
                    self._save_cfg()
                    self._sync_waterfall_audio()
                    self._redraw_waterfall(full=True)
                elif act == "toggle_squelch":
                    self.wf_squelch_on = not self.wf_squelch_on
                    self._save_cfg()
                    self._sync_waterfall_audio()
                    self._redraw_waterfall(full=True)
                elif act == "wf_theme":
                    self._show_wf_theme_menu(x1, y1)
                elif act == "wf_home":
                    self.wf_view_offset = 0.0
                    self._set_wf_dial_pos(0.5, follow=False)
                    self._save_cfg()
                    self._redraw_waterfall(full=True)
                elif act == "wf_close":
                    self._toggle_waterfall()
                return

        if self.wf_submode == "tuning" and self.wf_canvas is not None:
            hdr_h = max(24, self.sub_lh + 10)
            if e.y >= hdr_h:
                self._wf_dragging = True
                self._wf_edge_pan_dir = 0
                vis = self._visible_pane_count()
                wf_w = max(40, self.wf_canvas.winfo_width() - 4)
                rel_x = max(0.0, min(1.0, (e.x - 2) / wf_w))
                self._set_wf_dial_pos(self.wf_view_offset + rel_x * vis, follow=False)

    def _on_wf_drag(self, e) -> None:
        if self._wf_dragging and self.wf_submode == "tuning" and self.wf_canvas is not None:
            vis = self._visible_pane_count()
            wf_w = max(40, self.wf_canvas.winfo_width() - 4)
            rel_x = max(0.0, min(1.0, (e.x - 2) / wf_w))
            if rel_x >= 0.91:
                self._wf_edge_pan_dir = 1
            elif rel_x <= 0.09:
                self._wf_edge_pan_dir = -1
            else:
                self._wf_edge_pan_dir = 0
            self._set_wf_dial_pos(self.wf_view_offset + rel_x * vis, follow=False)

    def _on_wf_release(self, e) -> None:
        if self._wf_dragging:
            self._wf_dragging = False
            self._wf_edge_pan_dir = 0
            self._save_cfg()
            self._redraw_waterfall(full=True)

    def _on_wf_motion(self, e) -> None:
        if self.wf_canvas is None:
            return
        hit = any(x1 <= e.x <= x2 and y1 <= e.y <= y2 for x1, y1, x2, y2, _ in self._wf_hitboxes)
        hdr_h = max(24, self.sub_lh + 10)
        if hit:
            self.wf_canvas.config(cursor="hand2")
        elif self.wf_submode == "tuning" and e.y >= hdr_h:
            self.wf_canvas.config(cursor="sb_h_double_arrow")
        else:
            self.wf_canvas.config(cursor="")

    def _on_wf_wheel(self, e) -> None:
        if not self.waterfall_mode or self.wf_submode != "tuning":
            return
        step = 0.08 if e.delta > 0 else -0.08
        self._set_wf_dial_pos(self.wf_dial_pos + step, follow=True)
        self._save_cfg()

    def _show_wf_theme_menu(self, btn_x: int, btn_y: int) -> None:
        if self.wf_canvas is None:
            return
        menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=self._c("hdr_bg"),
            fg=self._c("txt"),
            activebackground=self._c("btn_bg"),
            activeforeground=self._c("cyan"),
            font=self.f_main,
        )
        for wt_key in WF_THEME_ORDER:
            mark = "● " if wt_key == self.wf_theme else "   "
            lbl = WF_THEME_DEFS[wt_key]["name"].get(self.lang, wt_key)
            menu.add_command(
                label=f"{mark}{lbl}",
                command=lambda k=wt_key: self._set_wf_theme(k),
            )
        px = self.wf_canvas.winfo_rootx() + btn_x
        py = max(10, self.wf_canvas.winfo_rooty() + btn_y - 180)
        menu.tk_popup(px, py)

    def _set_wf_theme(self, wf_key: str) -> None:
        if wf_key not in WF_THEME_DEFS:
            return
        self.wf_theme = wf_key
        self._save_cfg()
        self._redraw_waterfall(full=True)

    # =========================================================================

    def _show_update_banner(self) -> None:
        if not self.update_info:
            return
        tag, url = self.update_info
        if self.update_banner is None:
            self.update_banner = tk.Label(
                self.root, bg=self._c("hdr_bg"), fg=self._c("yellow"),
                font=self.f_bold, cursor="hand2",
            )
            self.update_banner.bind(
                "<Button-1>", lambda e: webbrowser.open(self.update_info[1])
            )
            self.update_banner.pack(fill="x", padx=6, pady=(4, 0), before=self.top_bar)
        self.update_banner.config(
            text=L(f"新しいバージョン {tag} があります（現在 {APP_VERSION}）― クリックでGitHubを開く", f"Version {tag} available (current {APP_VERSION}) - click for GitHub", f"Version {tag} disponible (actuelle {APP_VERSION}) - GitHub", f"Доступна версия {tag} (сейчас {APP_VERSION}) - GitHub")
        )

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
            msg = L("取得不可（60秒後に再試行）", "Unavailable (retry in 60 s)", "Indisponible (60 s)", "Недоступно (повтор 60 с)") if self.action_error else L("取得中…", "Loading…", "Chargement…", "Загрузка…")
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
        text(w - 6, y, f"{stamp}{L(' 古い', ' old', ' ancien', ' старое') if old else ''}", "yellow" if old else "muted", "e")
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
        if c is None:
            return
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
        if c is None:
            return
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
            if "[CQ" in line or "モニター" in line or "Монитор" in line or "МОНИТОР" in line or "MONITOR" in line or "MONITEUR" in line or "ALERT" in line:
                col = self._c("yellow")
            elif "UIA:" in line:
                col = self._c("cyan")
            elif "入室" in line or "Вход:" in line or "JOIN" in line or "ENTRÉE" in line:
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
        if self.waterfall_mode:
            self._redraw_waterfall(full=True)
        else:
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
                tx_fg = "#FFFFFF" if (self.blink_phase and self.theme_key not in ("light", "hc_light")) else self._c("orange")
                c.itemconfig("blink_row_tx", fill=tx_fg)

        self.root.after(220, self._tick_blink)

    # --- 自局コールサイン設定 + 自動ミュート登録 ---
    def _prompt_initial_callsign(self) -> None:
        self.callsign_prompted = True
        self._edit_my_callsign()

    def _edit_my_callsign(self) -> None:
        res = simpledialog.askstring(
            self._t("mycall_title"),
            self._t("mycall_prompt"),
            initialvalue=self.my_callsign,
            parent=self.root,
        )
        if res is not None:
            old_call = self.my_callsign
            new_call = res.strip().upper()
            self.my_callsign = new_call
            self.callsign_prompted = True
            self.my_call_auto_muted_done = True

            if old_call and old_call != new_call:
                self.muted_calls.discard(old_call)
            if new_call and not is_call_matched(new_call, self.muted_calls):
                self.muted_calls.add(new_call)
                self._push_event_log(L(f"自局自動ミュート登録: {new_call}", f"Own call auto-muted: {new_call}", f"Votre indicatif coupé : {new_call}", f"Свой позывной заглушён: {new_call}"))

            self.engine.set_muted_calls(self.muted_calls)
            self._save_cfg()
            self._redraw_all()
        else:
            self._save_cfg()

    # --- 謝辞ダイアログ ---
    def _show_credits_dialog(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title(self._t("credits_btn"))
        dlg.configure(bg=self._c("panel_bg"), padx=22, pady=18)
        dlg.resizable(False, False)
        dlg.transient(self.root)

        msg = L(
            "謝辞：KD8JKK Frank氏のQSO Oneのコンパニオンソフトウェア。Frank氏の活躍に賛美を送ります。皆さん、QSO Oneが長らく発展し、アマチュア無線の未来のためにKD8JKK Frank氏を応援しましょう。",
            "Credits: Companion software for KD8JKK Frank's QSO One. Praise to Frank for his great work. Let's support KD8JKK Frank so QSO One thrives for the future of amateur radio.",
            "Remerciements : Logiciel compagnon pour QSO One de KD8JKK Frank. Saluons le travail de Frank. Soutenons KD8JKK Frank pour l'avenir de QSO One et du radioamateurisme.",
            "Благодарность: сопутствующее ПО для QSO One от KD8JKK Frank. Восхищаемся трудом Фрэнка. Поддержим KD8JKK Frank ради развития QSO One и будущего любительского радио.",
        )

        tk.Label(
            dlg,
            text=msg,
            bg=self._c("panel_bg"),
            fg=self._c("txt"),
            font=self.f_main,
            wraplength=500,
            justify="left",
        ).pack(fill="x", pady=(0, 10))

        link = tk.Label(
            dlg,
            text=SUPPORT_URL,
            bg=self._c("panel_bg"),
            fg=self._c("link_qrz"),
            font=self.f_link,
            cursor="hand2",
        )
        link.pack(anchor="w", pady=(0, 14))
        link.bind("<Button-1>", lambda e: webbrowser.open(SUPPORT_URL))

        btn_row = tk.Frame(dlg, bg=self._c("panel_bg"))
        btn_row.pack(fill="x")
        tk.Button(
            btn_row,
            text=L("サポートページを開く", "Open Support Page", "Ouvrir la page", "Открыть страницу"),
            font=self.f_bold,
            bg=self._c("cyan"),
            fg=self._c("btn_active_fg"),
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=lambda: webbrowser.open(SUPPORT_URL),
        ).pack(side="left")
        tk.Button(
            btn_row,
            text="OK",
            font=self.f_bold,
            bg=self._c("btn_bg"),
            fg=self._c("txt"),
            relief="flat",
            padx=14,
            pady=4,
            cursor="hand2",
            command=dlg.destroy,
        ).pack(side="right")

        dlg.update_idletasks()
        x = self.root.winfo_rootx() + max(20, (self.root.winfo_width() - dlg.winfo_reqwidth()) // 2)
        y = self.root.winfo_rooty() + max(20, (self.root.winfo_height() - dlg.winfo_reqheight()) // 3)
        dlg.geometry(f"+{x}+{y}")
        dlg.grab_set()
        dlg.focus_force()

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

    def _on_pane_motion(self, idx: int, x: int, y: int, x_root: int = 0, y_root: int = 0) -> None:
        cv = self.pane_canvases[idx]
        cv.delete("xlxtip")
        slug = self.panes[idx].slug
        if slug.startswith(XLX_PREFIX) and y <= self.lh + 4:
            host = urllib.parse.urlparse(slug[len(XLX_PREFIX):]).netloc
            tid = cv.create_text(8, self.lh + 8, text=host, fill=self._c("txt"), font=self.f_sub, anchor="nw", tags=("xlxtip",))
            box = cv.bbox(tid)
            cv.create_rectangle(box[0] - 4, box[1] - 2, box[2] + 4, box[3] + 2, fill=self._c("btn_bg"), outline=self._c("cyan"), tags=("xlxtip",))
            cv.tag_raise(tid)

        # ADIF ✅ ホバーツールチップ判定
        hovered_call = None
        for x1, y1, x2, y2, action, payload in self.pane_hitboxes[idx]:
            if action == "worked_badge" and x1 <= x <= x2 and y1 <= y <= y2:
                hovered_call = payload
                break
        if hovered_call:
            self._show_adif_tooltip(hovered_call, x_root, y_root)
        else:
            self._schedule_hide_adif_tooltip()

        hit = any(
            x1 <= x <= x2 and y1 <= y <= y2
            for x1, y1, x2, y2, act, _ in self.pane_hitboxes[idx]
            if act != "worked_badge"
        )
        self.pane_canvases[idx].config(cursor=("hand2" if hit else ""))

    def _on_top_click(self, e) -> None:
        self._hide_adif_tooltip()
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
                elif action == "wf":
                    self._toggle_waterfall()
                elif action == "mic_monitor":
                    self._toggle_mic_monitor()
                elif action == "login":
                    self._toggle_login()
                elif action == "credits":
                    self._show_credits_dialog()
                break

    def _on_fkey_click(self, e) -> None:
        self._hide_adif_tooltip()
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
        self._hide_adif_tooltip()
        # ✅バッジはコールサイン行 (toggle_watch) と重なるため最優先で判定し、
        # バッジ上クリックがモニター切替に化けないようにする。
        for x1, y1, x2, y2, action, payload in self.pane_hitboxes[idx]:
            if action == "worked_badge" and x1 <= x <= x2 and y1 <= y <= y2:
                self._show_adif_detail_window(payload)
                return
        for x1, y1, x2, y2, action, payload in self.pane_hitboxes[idx]:
            if action == "worked_badge":
                continue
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
                elif action == "ptt":
                    self._ptt_press(idx)
                elif action == "go_this_room":
                    rname, slug = payload
                    self._trigger_go_this_room(rname, slug)
                break

    def _on_pane_right_click(self, idx: int, x: int, y: int) -> None:
        self._hide_adif_tooltip()
        # ✅バッジ上右クリックはミュート切替にせず詳細を開く (境界の干渉防止)
        for x1, y1, x2, y2, action, payload in self.pane_hitboxes[idx]:
            if action == "worked_badge" and x1 <= x <= x2 and y1 <= y <= y2:
                self._show_adif_detail_window(payload)
                return
        p = self.panes[idx]
        for x1, y1, x2, y2, action, _ in self.pane_hitboxes[idx]:
            if action == "ptt" and x1 <= x <= x2 and y1 <= y <= y2:
                self._ptt_rejoin(idx)
                return
        is_xlx = p.kind == "XLX" or p.slug.startswith(XLX_PREFIX)
        if is_xlx:
            for x1, y1, x2, y2, action, _ in self.pane_hitboxes[idx]:
                if action == "pick_room" and x1 <= x <= x2 and y1 <= y <= y2:
                    self._rename_reflector(idx)
                    return
            hit_call = False
            for x1, y1, x2, y2, action, payload in self.pane_hitboxes[idx]:
                if action == "toggle_watch" and x1 <= x <= x2 and y1 <= y <= y2:
                    hit_call = True
                    break
            if not hit_call:
                self._rename_reflector(idx)
                return

        for x1, y1, x2, y2, action, payload in self.pane_hitboxes[idx]:
            if action == "toggle_watch" and x1 <= x <= x2 and y1 <= y <= y2:
                self._toggle_muted_call(payload)
                break

    def _rename_reflector(self, idx: int) -> None:
        p = self.panes[idx]
        if not p.slug.startswith(XLX_PREFIX):
            return
        cur = p.custom_name or p.room_name
        res = simpledialog.askstring(
            self._t("xlx_rename_title"),
            self._t("xlx_rename_prompt"),
            initialvalue=cur,
            parent=self.root,
        )
        if res is None:
            return
        new_name = res.strip()
        p.custom_name = new_name
        if new_name:
            p.room_name = new_name
        else:
            p.room_name = p.xlx_id or "XLX"
        self._save_cfg()
        self._redraw_pane(idx)
        if self.waterfall_mode:
            self._redraw_waterfall(full=True)

    # --- QSO One バックグラウンド入室 ----------------------------
    def _keep_dashboard_foreground(self) -> None:
        try:
            self.root.deiconify()
            self.root.lift()
            dash_hwnd = self.root.winfo_id()
            _place_qso_behind_dashboard(dash_hwnd)
            self.root.attributes("-topmost", True)
            self.root.after(120, lambda: self.root.attributes("-topmost", self.topmost))
            self.root.focus_force()
        except Exception:
            pass

    def _trigger_go_this_room(self, room_name: str, slug: str) -> None:
        if slug.startswith(XLX_PREFIX):
            webbrowser.open(get_room_web_url(slug))
            return
        if self._qso1_watch_stop is not None:
            self._qso1_watch_stop.set()
        stop_ev = threading.Event()
        self._qso1_watch_stop = stop_ev

        # F12設定の連携モード①/②に従う
        bg_mode = (self.qso1_join_mode == "dash_fg")

        def log_cb(msg: str) -> None:
            self.ui_queue.put(("log_msg", msg))

        def on_entered_cb() -> None:
            self.ui_queue.put(("qso1_auto_mute", room_name, slug, bg_mode))

        def on_left_cb() -> None:
            self.ui_queue.put(("qso1_auto_unmute",))

        def on_keep_fg_cb() -> None:
            self.ui_queue.put(("keep_fg",))

        threading.Thread(
            target=join_room_via_uia,
            args=(room_name, slug, log_cb, on_entered_cb, stop_ev, on_left_cb),
            kwargs={"background": bg_mode, "on_keep_fg_cb": on_keep_fg_cb},
            daemon=True,
        ).start()

    def _handle_qso1_auto_mute(self, room_name: str, slug: str = "", bg_mode: bool = False) -> None:
        if not self.auto_muted_by_qso1:
            self.was_muted_before_auto = self.global_muted
            self.auto_muted_by_qso1 = True
        self.global_muted = True
        self.engine.set_global_muted(True)
        if bg_mode:
            self.qso1_bg_session_active = True
            self.qso1_joined_slug = slug
            self.qso1_joined_room = room_name
            self.qso1_seen_connected = True
            self.qso1_returned_ts = time.monotonic()
            self.qso1_3min_snoozed_until = 0.0
            self._keep_dashboard_foreground()
        self._push_event_log(L(f"QSO One入室({room_name}) -> 自動全消音", f"QSO One joined ({room_name}) -> auto mute", f"QSO One ({room_name}) -> muet auto", f"QSO One ({room_name}) -> автотишина"))
        self._redraw_top_bar()
        self._redraw_fkey_bar()
        self._redraw_event_log()
        self._redraw_action()
        self._update_tray_menu()

    def _handle_qso1_auto_unmute(self) -> None:
        if self.qso1_bg_session_active:
            self.qso1_seen_connected = False
            if not self._is_background():
                self._complete_qso1_unmute()
            else:
                self._push_event_log(L("QSO One切断検知 -> 復帰待ち", "QSO One disconnected -> awaiting focus", "QSO One déconnecté -> attente retour", "QSO One отключён -> ожидание"))
            return

        if not self.auto_muted_by_qso1:
            return
        self._complete_qso1_unmute()

    def _complete_qso1_unmute(self) -> None:
        self.qso1_bg_session_active = False
        self.qso1_seen_connected = False
        self.qso1_returned_ts = None
        if not self.auto_muted_by_qso1:
            return
        self.auto_muted_by_qso1 = False
        if not self.was_muted_before_auto:
            self.global_muted = False
            self.engine.set_global_muted(False)
            self._push_event_log(L("QSO One切断検知 -> 音声ストリーム復帰", "QSO One left -> audio restored", "QSO One quitté -> audio rétabli", "QSO One отключён -> звук включён"))
        else:
            self.global_muted = True
            self.engine.set_global_muted(True)
            self._push_event_log(L("QSO One切断検知 -> 元の全消音を維持", "QSO One left -> staying muted", "QSO One quitté -> reste muet", "QSO One отключён -> звук выключен"))
        self._redraw_top_bar()
        self._redraw_fkey_bar()
        self._redraw_event_log()
        self._redraw_action()
        self._update_tray_menu()

    def _show_3min_mute_reminder(self) -> None:
        if self.qso1_3min_prompt_open or not self.auto_muted_by_qso1:
            return
        self.qso1_3min_prompt_open = True

        dlg = tk.Toplevel(self.root)
        dlg.title(APP_NAME)
        dlg.configure(bg=self._c("panel_bg"), padx=20, pady=16)
        dlg.resizable(False, False)
        dlg.transient(self.root)

        msg = L(
            "交信を終えましたか？Dashboard PROは全ミュートのままです",
            "Have you finished your QSO? Dashboard PRO is still muted.",
            "Avez-vous terminé votre QSO ? Dashboard PRO est toujours muet.",
            "Вы закончили QSO? В Dashboard PRO всё ещё выключен звук.",
        )
        tk.Label(
            dlg,
            text=msg,
            bg=self._c("panel_bg"),
            fg=self._c("txt"),
            font=self.f_bold,
            wraplength=460,
            justify="left",
        ).pack(fill="x", pady=(0, 14))

        def keep_mute():
            self.qso1_3min_prompt_open = False
            self.qso1_returned_ts = time.monotonic()
            self.qso1_3min_snoozed_until = time.monotonic() + QSO1_IDLE_PROMPT_SEC
            dlg.destroy()

        def unmute_except_joined():
            self.qso1_3min_prompt_open = False
            self.auto_muted_by_qso1 = False
            self.qso1_bg_session_active = False
            self.qso1_returned_ts = None
            self.global_muted = False
            self.engine.set_global_muted(False)

            muted_rooms: List[str] = []
            for p in self.panes:
                if p.slug != OFF_SLUG and (
                    (self.qso1_joined_slug and p.slug == self.qso1_joined_slug)
                    or (self.qso1_joined_room and p.room_name == self.qso1_joined_room)
                ):
                    p.muted = True
                    self.engine.set_slot_muted(p.index, True)
                    muted_rooms.append(p.room_name)

            self._save_cfg()
            desc = ", ".join(muted_rooms) if muted_rooms else (self.qso1_joined_room or "-")
            self._push_event_log(L(f"ミュート解除 (入室ルーム除外: {desc})", f"Unmuted (except: {desc})", f"Rétabli (sauf: {desc})", f"Звук включён (кроме: {desc})"))
            dlg.destroy()
            self._redraw_all()
            self._update_tray_menu()
            if self.waterfall_mode:
                self._sync_waterfall_audio()

        btn_row = tk.Frame(dlg, bg=self._c("panel_bg"))
        btn_row.pack(fill="x")
        tk.Button(
            btn_row,
            text=L("ミュート維持", "Keep Mute", "Rester muet", "Оставить тишину"),
            font=self.f_bold,
            bg=self._c("btn_bg"),
            fg=self._c("txt"),
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=keep_mute,
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            btn_row,
            text=L("ミュート解除（ただし入室しているルーム除く）", "Unmute (except joined room)", "Rétablir (sauf salon rejoint)", "Включить звук (кроме текущей комнаты)"),
            font=self.f_bold,
            bg=self._c("orange"),
            fg="#000000",
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=unmute_except_joined,
        ).pack(side="right")

        dlg.protocol("WM_DELETE_WINDOW", keep_mute)
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + max(20, (self.root.winfo_width() - dlg.winfo_reqwidth()) // 2)
        y = self.root.winfo_rooty() + max(20, (self.root.winfo_height() - dlg.winfo_reqheight()) // 3)
        dlg.geometry(f"+{x}+{y}")
        dlg.attributes("-topmost", True)
        dlg.grab_set()
        dlg.focus_force()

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
        for i_m, mode in enumerate(LAYOUT_ORDER):
            spec = LAYOUT_SPECS[mode]
            mark = "● " if mode == self.layout_mode else "   "
            wf_tag = " [WF]" if mode in WATERFALL_ELIGIBLE_LAYOUTS else ""
            menu.add_command(
                label=f"{mark}{self._t(spec['i18n'])}{wf_tag}",
                columnbreak=(1 if i_m == 8 else 0),
                command=lambda m=mode: self._set_layout_mode(m),
            )
        px = self.top_canvas.winfo_rootx() + btn_x
        py = self.top_canvas.winfo_rooty() + btn_bottom_y + 2
        menu.tk_popup(px, py)

    def _cycle_layout_mode(self) -> None:
        if self.layout_mode in LAYOUT_CYCLE_ORDER:
            idx = LAYOUT_CYCLE_ORDER.index(self.layout_mode)
            nxt = LAYOUT_CYCLE_ORDER[(idx + 1) % len(LAYOUT_CYCLE_ORDER)]
        else:
            nxt = "6x1"
        self._set_layout_mode(nxt)

    def _set_layout_mode(self, mode: str) -> None:
        if mode not in LAYOUT_SPECS or mode == self.layout_mode:
            return
        self.layout_mode = mode
        if self.waterfall_mode and not self._waterfall_eligible(mode):
            self.waterfall_mode = False
            self.wf_view_offset = 0.0
            self._push_event_log(self._t("wf_need_col_layout"))

        new_vis = self._visible_pane_count()
        self._follow_wf_viewport()
        self._save_cfg()
        self._build_ui()

        for p in self.panes[:new_vis]:
            if p.enabled and p.slug != OFF_SLUG:
                self.engine.ensure_slot_running(p.index, p.slug, p.muted)
        for i in range(new_vis, MAX_PANES):
            self.engine.stop_slot(i)

        self._sync_waterfall_audio()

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
                columnbreak=(1 if idx_t == 12 else 0),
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
        for i_s, sz in enumerate(FONT_SIZE_OPTIONS):
            mark = "● " if sz == self.font_px else "   "
            menu.add_command(
                label=f"{mark}{sz}px",
                columnbreak=(1 if i_s == 8 else 0),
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
        if self.panes[idx].slug.startswith(XLX_PREFIX):
            menu.add_command(
                label=f"{self._t('xlx_rename_title')}…",
                command=lambda: self._rename_reflector(idx),
            )
        menu.add_separator()
        lang = self.admin.lang if self.admin else self.lang
        menu.add_command(
            label=BAPI_TEXT["menu"][BAPI_LANGS.index(lang if lang in BAPI_LANGS else "en")],
            command=lambda: self._select_pane_room(idx, ADMIN_SLUG, "Beacon API"),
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
            L("XLXダッシュボードのURL（音声なし・表示のみ）", "XLX dashboard URL (display only, no audio)", "URL du tableau XLX (sans audio)", "URL панели XLX (без звука)"),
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
        p.kind = "XLX"
        p.owner = p.country = p.place_slug = p.schedule_next = ""
        url_xlx_id = extract_xlx_id("", "", "", url)
        p.xlx_id = url_xlx_id
        p.custom_name = ""
        disp = url_xlx_id or "XLX"
        self._select_pane_room(idx, XLX_PREFIX + url, disp)

    def _select_pane_room(self, idx: int, slug: str, name: str) -> None:
        if slug == ADMIN_SLUG:
            for o in self.panes:
                if o.index != idx and o.slug == ADMIN_SLUG:
                    self._select_pane_room(o.index, OFF_SLUG, "-- OFF --")
        p = self.panes[idx]
        if p.slug != slug:
            p.custom_name = ""
            p.xlx_id = extract_xlx_id("", "", "", slug[len(XLX_PREFIX):]) if slug.startswith(XLX_PREFIX) else ""
        p.slug = slug
        p.room_name = name
        p.callsigns.clear()
        p.active_speakers.clear()
        p.xlx_nodes, p.xlx_heard, p.xlx_seen = [], [], {}
        p.turns.clear()
        p.scroll_offset = 0
        p.listener_count = 0
        p.telemetry = RtcTelemetry()
        self.cq_states[idx] = {
            "armed": True, "silence_since": None, "last_cq_ts": 0.0, "last_cq_call": ""
        }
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
        if self.waterfall_mode:
            self._sync_waterfall_audio()
            self._redraw_waterfall(full=True)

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
        if self.waterfall_mode:
            self._sync_waterfall_audio()

    def _toggle_pane_mute(self, idx: int) -> None:
        p = self.panes[idx]
        p.muted = not p.muted
        self.engine.set_slot_muted(idx, p.muted)
        self._save_cfg()
        self._redraw_pane(idx)
        if self.waterfall_mode:
            self._sync_waterfall_audio()
            self._redraw_waterfall(full=False)

    def _connect_all(self) -> None:
        self.engine.refresh_catalog([p.slug for p in self.panes])
        vis = self._visible_pane_count()
        for p in self.panes[:vis]:
            if p.slug != OFF_SLUG:
                p.enabled = True
                self.engine.start_slot(p.index, p.slug, p.muted)
        self._save_cfg()
        self._redraw_all()
        self._sync_waterfall_audio()

    def _disconnect_all(self) -> None:
        for p in self.panes:
            p.enabled = False
        self.engine.stop_all()
        self._save_cfg()
        self._redraw_all()
        self._sync_waterfall_audio()

    def _toggle_global_mute(self, manual: bool = True) -> None:
        if manual and self.auto_muted_by_qso1:
            self.auto_muted_by_qso1 = False
            self.was_muted_before_auto = False
            self.qso1_bg_session_active = False
            self.qso1_returned_ts = None
        self.global_muted = not self.global_muted
        self.engine.set_global_muted(self.global_muted)
        self._save_cfg()
        self._redraw_top_bar()
        self._redraw_fkey_bar()
        self._redraw_action()
        self._update_tray_menu()
        if self.waterfall_mode:
            self._sync_waterfall_audio()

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
            self._push_event_log(L(f"ミュート局追加: {cb}", f"Muted: {cb}", f"Coupé : {cb}", f"Заглушён: {cb}"))
        else:
            self._push_event_log(L(f"ミュート局解除: {cb}", f"Unmuted: {cb}", f"Rétabli : {cb}", f"Звук возвращён: {cb}"))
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
        global UI_LANG
        UI_LANG = self.lang
        self._save_cfg()
        self._init_fonts()
        if self.admin is not None:
            self.admin.lang = self.lang
        self._build_ui()
        if self.admin is not None:
            self.admin.rebuild()
        self._update_tray_menu()

    # ---------- 交信成立 & CQ通知 (カーチャンク除外 + ヒステリシス) ----------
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
        active = [p for p in self.panes[: self._visible_pane_count()] if p.enabled and p.slug not in (OFF_SLUG, ADMIN_SLUG)]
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
            self._notify(L(f"交信成立：{pair[0]} ⇄ {pair[1]}（{self.panes[idx].room_name}）", f"QSO: {pair[0]} ⇄ {pair[1]} ({self.panes[idx].room_name})", f"QSO : {pair[0]} ⇄ {pair[1]} ({self.panes[idx].room_name})", f"QSO: {pair[0]} ⇄ {pair[1]} ({self.panes[idx].room_name})"))

    def _evaluate_cq_notifications(self, now_t: float) -> bool:
        vis = self._visible_pane_count()
        ev_dirty = False
        top_dirty = False

        for idx in range(vis):
            p = self.panes[idx]
            st = self.cq_states[idx]
            if p.status != "RX" or p.slug in (OFF_SLUG, ADMIN_SLUG) or p.slug.startswith(XLX_PREFIX):
                st["silence_since"] = None
                continue

            if not p.active_speakers:
                if st["silence_since"] is None:
                    st["silence_since"] = now_t
                elif not st["armed"] and (now_t - st["silence_since"]) >= CQ_REARM_SILENCE_SEC:
                    st["armed"] = True
                continue

            st["silence_since"] = None

            if not self.notify_cq or not st["armed"] or len(p.active_speakers) != 1:
                continue

            c_id = p.active_speakers[0]
            if is_call_matched(c_id, self.muted_calls):
                continue
            if self.my_callsign and is_call_matched(c_id, {self.my_callsign}):
                continue

            start_ts = self.active_speaker_starts.get((idx, c_id))
            if start_ts is None or (now_t - start_ts) < CQ_MIN_TALK_SEC:
                continue

            recent_other = any(
                tc != c_id and (start_ts - te) < CQ_QSO_QUIET_SEC
                for tc, te in p.turns
            )
            if recent_other:
                continue

            if (now_t - st["last_cq_ts"]) < CQ_COOLDOWN_SEC:
                continue

            st["armed"] = False
            st["last_cq_ts"] = now_t
            st["last_cq_call"] = c_id

            ch_s = self._t("ch_fmt").format(idx + 1)
            cq_msg = L(
                f"[CQ通知] {c_id} @ {ch_s} ({p.room_name})",
                f"[CQ] {c_id} @ {ch_s} ({p.room_name})",
                f"[CQ] {c_id} @ {ch_s} ({p.room_name})",
                f"[CQ] {c_id} @ {ch_s} ({p.room_name})",
            )
            self._push_event_log(cq_msg)
            self.alert_text = cq_msg
            self.alert_until = now_t + 8.0
            self._notify(cq_msg)
            ev_dirty = True
            top_dirty = True

        if top_dirty:
            self._redraw_top_bar()
        return ev_dirty

    # ---------- ADIF インポート子ダイアログ ----------
    def _open_adif_dialog(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title(L("ADIFインポート", "ADIF Import", "Import ADIF", "Импорт ADIF"))
        dlg.configure(bg=self._c("panel_bg"), padx=20, pady=16)
        dlg.resizable(False, False)
        dlg.transient(self.root)

        tk.Label(
            dlg,
            text=L("ADIFログ インポート (交信済み局 ✅ 表示＆ホバー詳細)", "ADIF Log Import (Worked ✅ Badge & Hover)", "Import ADIF (Badge ✅ & Survol)", "Импорт ADIF (Значок ✅)"),
            bg=self._c("panel_bg"),
            fg=self._c("cyan"),
            font=self.f_bold,
        ).pack(anchor="w", pady=(0, 8))

        info_lbl = tk.Label(
            dlg,
            text="",
            bg=self._c("panel_bg"),
            fg=self._c("txt"),
            font=self.f_main,
            justify="left",
            wraplength=440,
        )
        info_lbl.pack(anchor="w", pady=(0, 10))

        status_lbl = tk.Label(
            dlg,
            text="",
            bg=self._c("panel_bg"),
            fg=self._c("green"),
            font=self.f_sub_bold,
            justify="left",
            wraplength=440,
        )
        status_lbl.pack(anchor="w", pady=(0, 12))

        def refresh_labels(status_msg: str = "") -> None:
            last_f = self.adif_last_file or L("なし", "None", "Aucun", "Нет")
            dt_s = self.adif_imported_at or "--"
            info_lbl.config(
                text=L(
                    f"登録済みコールサイン: {len(self.worked_calls):,} 局 (詳細記録: {len(self.worked_records):,} 局)\n累積インポートQSO数: {self.adif_qso_count:,} 件\n最終取込ファイル: {last_f}\n最終更新: {dt_s}",
                    f"Unique Callsigns: {len(self.worked_calls):,} (Details: {len(self.worked_records):,})\nTotal Imported QSOs: {self.adif_qso_count:,}\nLast File: {last_f}\nUpdated: {dt_s}",
                    f"Indicatifs uniques : {len(self.worked_calls):,}\nTotal QSO importés : {self.adif_qso_count:,}\nDernier fichier : {last_f}\nMis à jour : {dt_s}",
                    f"Уникальных позывных: {len(self.worked_calls):,}\nВсего QSO: {self.adif_qso_count:,}\nПоследний файл: {last_f}\nОбновлено: {dt_s}",
                )
            )
            if status_msg:
                status_lbl.config(text=status_msg)

        def do_import():
            paths = filedialog.askopenfilenames(
                parent=dlg,
                title=L("ADIFファイルを選択", "Select ADIF file(s)", "Choisir fichier(s) ADIF", "Выберите ADIF файл(ы)"),
                filetypes=[("ADIF files", "*.adi *.adif"), ("All files", "*.*")],
            )
            if not paths:
                return
            added_new = 0
            added_qsos = 0
            last_name = ""
            for pth in paths:
                try:
                    with open(pth, "rb") as f:
                        raw = f.read()
                    recs, qcnt = parse_adif_records(raw)
                    before = len(self.worked_calls)
                    self.worked_calls.update(r["call"] for r in recs)
                    self.worked_records = merge_adif_records(self.worked_records, recs)
                    added_new += len(self.worked_calls) - before
                    added_qsos += qcnt
                    last_name = os.path.basename(pth)
                except Exception as ex:
                    messagebox.showerror("ADIF", f"{os.path.basename(pth)}: {ex}", parent=dlg)
                    return

            self.worked_bases = {base_callsign(c) for c in self.worked_calls}
            self.adif_qso_count += added_qsos
            if last_name:
                self.adif_last_file = last_name
            self.adif_imported_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            save_adif_store(
                self.worked_calls,
                self.worked_records,
                self.adif_qso_count,
                self.adif_last_file,
                self.adif_imported_at,
            )
            self._push_event_log(L(f"ADIF取込: +{added_new}局 (計{len(self.worked_calls)}局)", f"ADIF imported: +{added_new} calls (total {len(self.worked_calls)})", f"ADIF importé : +{added_new} (total {len(self.worked_calls)})", f"ADIF импорт: +{added_new} (всего {len(self.worked_calls)})"))
            refresh_labels(
                L(f"取込完了: {added_qsos:,} QSO / 新規 {added_new:,} 局追加", f"Imported: {added_qsos:,} QSOs / +{added_new:,} new calls", f"Importé : {added_qsos:,} QSO / +{added_new:,}", f"Импорт: {added_qsos:,} QSO / +{added_new:,}")
            )
            self._redraw_all()
            self._refresh_settings()

        def do_clear():
            if not self.worked_calls:
                return
            if not messagebox.askyesno(
                "ADIF",
                L("インポート済みのADIFデータをすべて削除しますか？", "Clear all imported ADIF data?", "Effacer toutes les données ADIF ?", "Удалить все импортированные данные ADIF?"),
                parent=dlg,
            ):
                return
            self.worked_calls.clear()
            self.worked_bases.clear()
            self.worked_records.clear()
            self.adif_qso_count = 0
            self.adif_last_file = ""
            self.adif_imported_at = ""
            save_adif_store(self.worked_calls, self.worked_records, 0, "", "")
            refresh_labels(L("ADIFデータをクリアしました", "ADIF data cleared", "Données ADIF effacées", "Данные ADIF очищены"))
            self._redraw_all()
            self._refresh_settings()

        btn_row = tk.Frame(dlg, bg=self._c("panel_bg"))
        btn_row.pack(fill="x")
        tk.Button(
            btn_row,
            text=L("ADIFファイルを選択して追加", "Select ADIF File(s)...", "Choisir fichier(s) ADIF...", "Выбрать файл(ы) ADIF..."),
            font=self.f_bold,
            bg=self._c("cyan"),
            fg=self._c("btn_active_fg"),
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
            command=do_import,
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            btn_row,
            text=L("データ削除", "Clear", "Effacer", "Очистить"),
            font=self.f_bold,
            bg=self._c("btn_bg"),
            fg=self._c("red"),
            relief="flat",
            padx=10,
            pady=5,
            cursor="hand2",
            command=do_clear,
        ).pack(side="left", padx=(0, 8))
        tk.Button(
            btn_row,
            text=L("閉じる", "Close", "Fermer", "Закрыть"),
            font=self.f_bold,
            bg=self._c("btn_bg"),
            fg=self._c("txt"),
            relief="flat",
            padx=12,
            pady=5,
            cursor="hand2",
            command=dlg.destroy,
        ).pack(side="right")

        refresh_labels()
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + max(20, (self.root.winfo_width() - dlg.winfo_reqwidth()) // 2)
        y = self.root.winfo_rooty() + max(20, (self.root.winfo_height() - dlg.winfo_reqheight()) // 3)
        dlg.geometry(f"+{x}+{y}")
        dlg.grab_set()
        dlg.focus_force()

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

    def _toggle_notify_cq(self) -> None:
        self.notify_cq = not self.notify_cq
        self._save_cfg()
        self._close_settings()
        self._open_settings()

    def _set_qso1_join_mode(self, mode: str) -> None:
        self.qso1_join_mode = mode
        self._save_cfg()
        self._close_settings()
        self._open_settings()

    def _open_settings(self) -> None:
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
            self._notify(L("テスト通知", "Test", "Test", "Тест") + ": QSO JA1ABC ⇄ JL1XYZ")

        mark_qso = "[X]" if self.notify_qso else "[ ]"
        mark_cq = "[X]" if self.notify_cq else "[ ]"
        m1 = "(●)" if self.qso1_join_mode == "dash_fg" else "( )"
        m2 = "(●)" if self.qso1_join_mode == "qso1_handover" else "( )"

        row(L("═══ 高度な設定 ═══", "═══ ADVANCED SETUP ═══", "═══ RÉGLAGES AVANCÉS ═══", "═══ НАСТРОЙКИ ═══"), color="cyan")
        row(mark_qso + " " + L("交信成立をトースト通知", "Toast when a QSO is detected", "Notifier les QSO", "Уведомлять о QSO"), self._toggle_notify_qso)
        row("    " + L("※背面かつ全ミュート時のみ", "(only in background and all muted)", "(en arrière-plan et muet)", "(в фоне и без звука)"), color="muted")
        row(mark_cq + " " + L("CQ通知 (3.5秒以上発話・ヒステリシス制御)", "CQ Notify (3.5s+ anti-kerchunk & hysteresis)", "Notification CQ (anti-kerchunk & hystérésis)", "Уведомление CQ (анти-керчанк и гистерезис)"), self._toggle_notify_cq)

        row(L("── QSO One「この部屋へ入室」連携動作 ──", "── QSO One Room Join Behavior ──", "── Action Rejoindre Salon QSO One ──", "── Вход в комнату QSO One ──"), color="cyan")
        row(
            f"  {m1} ① " + L("裏で入室後 QSO Oneを背面・Dashboard PROを前面維持", "Join in BG, keep QSO One behind & Dashboard PRO in front", "Entrée en fond, Dashboard PRO devant", "В фоне, Dashboard PRO поверх"),
            lambda: self._set_qso1_join_mode("dash_fg"),
            "yellow" if self.qso1_join_mode == "dash_fg" else "txt",
        )
        row(
            f"  {m2} ② " + L("入室後 QSO One本体へハンドオーバー (Dashboard PROは背面)", "Hand over focus to QSO One (Dashboard PRO goes behind)", "Passer la main à QSO One", "Передать фокус QSO One"),
            lambda: self._set_qso1_join_mode("qso1_handover"),
            "yellow" if self.qso1_join_mode == "qso1_handover" else "txt",
        )

        row(
            "< " + L(
                f"ADIFインポート (交信済✅: {len(self.worked_calls):,}局)",
                f"ADIF Import (Worked✅: {len(self.worked_calls):,})",
                f"Import ADIF (Contactés✅: {len(self.worked_calls):,})",
                f"Импорт ADIF (Связи✅: {len(self.worked_calls):,})",
            ) + " >",
            self._open_adif_dialog,
            "green",
        )
        row(f"表示言語 / Language: < {self.lang} >", change_lang)
        for kind, lbl in (("input", L("入力マイク", "Microphone", "Micro", "Микрофон")),
                          ("output", L("出力スピーカー", "Speaker", "Haut-parleur", "Динамик"))):
            cur = AUDIO_DEVICE_NAMES[kind]
            if not cur:
                cur = L("Windowsの既定", "System default", "Par défaut", "По умолчанию")
            elif device_index(kind) is None:
                cur += L("（未接続→既定）", " (missing: default)", " (absent : défaut)", " (нет: по умолч.)")
            row(f"{lbl}: < {cur} >", lambda k=kind: self._show_device_menu(k))
        mon = "[X]" if self.engine.monitoring else "[ ]"
        row(mon + " " + L("マイクテスト（送信しません）", "Mic test (not transmitted)", "Test micro (non émis)", "Тест микрофона (без передачи)"), self._toggle_mic_monitor)
        row(L("< 通知テスト >", "< Test notification >", "< Tester la notification >", "< Проверить уведомление >"), test_notify, "yellow")
        row(L("< 閉じる: ESC >", "< Close: ESC >", "< Fermer : ESC >", "< Закрыть: ESC >"), self._close_settings, "orange")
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

    # ---------- サインイン (Web PTT有効化) ----------
    def _restart_beacon_slots(self) -> None:
        self.engine.dup_slugs.clear()
        for p in self.panes[: self._visible_pane_count()]:
            if p.enabled and p.slug not in (OFF_SLUG, ADMIN_SLUG) and not p.slug.startswith(XLX_PREFIX):
                self.engine.start_slot(p.index, p.slug, p.muted)

    def _toggle_login(self) -> None:
        if self.login_busy:
            self._login_stop.set()
            return
        if self.engine.auth.signed_in:
            self._ptt_release()
            self.engine.auth.close()
            self._push_event_log(L("Web PTT解除: 受信専用に戻ります", "Web PTT disabled: listen-only", "Web PTT désactivé : écoute seule", "Web PTT выкл.: только приём"))
            self._restart_beacon_slots()
        else:
            title, text = LOGIN_NOTICE.get(self.lang, LOGIN_NOTICE["en"])
            if not messagebox.askokcancel(title, text, icon="warning", parent=self.root):
                return
            slugs = [p.slug for p in self.panes[: self._visible_pane_count()]
                     if p.slug not in (OFF_SLUG, ADMIN_SLUG) and not p.slug.startswith(XLX_PREFIX)]
            slug = slugs[0] if slugs else DEFAULT_SLOTS[0]
            self.login_busy = True
            self._login_stop = threading.Event()
            stop_ev = self._login_stop

            def worker():
                try:
                    ident = self.engine.auth.sign_in(
                        slug, stop_ev, lambda msg: self.ui_queue.put(("auth_msg", msg))
                    )
                    self.ui_queue.put(("auth_ok", ident))
                except Exception as ex:
                    self.ui_queue.put(("auth_fail", str(ex)[:60]))

            self._push_event_log(L("Web PTT有効化: 保存済みのサインインを確認しています", "Web PTT: checking saved sign-in", "Web PTT : vérification", "Web PTT: проверка сохранённого входа"))
            threading.Thread(target=worker, daemon=True).start()
        self._redraw_top_bar()
        self._redraw_event_log()

    # ---------- 音声デバイス ----------
    def _refresh_settings(self) -> None:
        if self._settings_open():
            self._close_settings()
            self._open_settings()

    def _show_device_menu(self, kind: str) -> None:
        menu = tk.Menu(self.root, tearoff=0, bg=self._c("hdr_bg"), fg=self._c("txt"),
                       activebackground=self._c("btn_bg"), activeforeground=self._c("cyan"),
                       font=self.f_main)
        default = "Windowsの既定" if self.lang == "ja" else "System default"
        for name in [""] + [n for _, n in list_audio_devices(kind)]:
            mark = "● " if name == AUDIO_DEVICE_NAMES[kind] else "   "
            menu.add_command(label=mark + (name or default),
                             command=lambda n=name: self._set_device(kind, n))
        menu.tk_popup(*self.root.winfo_pointerxy())

    def _set_device(self, kind: str, name: str) -> None:
        AUDIO_DEVICE_NAMES[kind] = name
        self.cfg["mic_device" if kind == "input" else "spk_device"] = name
        self._save_cfg()
        if kind == "output":
            self.engine.loop.call_soon_threadsafe(self.engine.audio_mixer.reopen)
            self.root.after(200, lambda: play_tone("permit"))
        elif self.engine.monitoring:
            self._toggle_mic_monitor()
            self._toggle_mic_monitor()
        self._refresh_settings()

    def _toggle_mic_monitor(self) -> None:
        if self.engine.monitoring:
            self.engine.stop_monitor()
        else:
            try:
                self.engine.start_monitor()
            except Exception as ex:
                self._push_event_log(L(f"マイクを開けません: {str(ex)[:40]}", f"Cannot open mic: {str(ex)[:40]}", f"Micro inaccessible : {str(ex)[:40]}", f"Микрофон недоступен: {str(ex)[:40]}"))
                self._redraw_event_log()
        self._redraw_top_bar()
        self._refresh_settings()

    # ---------- Web PTT ----------
    def _round_rect(self, c, x1, y1, x2, y2, r, **kw) -> None:
        r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
        pts = [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1,
               x2, y1 + r, x2, y1 + r, x2, y2 - r, x2, y2 - r, x2, y2,
               x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2, x1, y2,
               x1, y2 - r, x1, y2 - r, x1, y1 + r, x1, y1 + r, x1, y1]
        c.create_polygon(pts, smooth=True, **kw)

    def _draw_ptt(self, idx: int) -> None:
        if idx >= len(self.pane_canvases) or idx not in self._ptt_geom:
            return
        c = self.pane_canvases[idx]
        c.delete("ptt")
        x1, y1, x2, y2 = self._ptt_geom[idx]
        r = (y2 - y1) * 0.35
        light = self.theme_key in ("light", "solarized_light", "solaris", "hc_light")
        off_bg, off_fg = ("#BFC3C8", "#70757C") if light else ("#4A4D50", "#8E9296")
        sending = self.ptt_idx == idx
        if not (sending or self.engine.ptt_ready(idx)):
            fill, fg, label = off_bg, off_fg, "PTT"
        else:
            fill, fg, label = self._c("orange"), "#000000", "PTT"
        if (not sending and self.engine.auth.signed_in and not self.engine.ptt_ready(idx)
                and self.panes[idx].slug in self.engine.dup_slugs):
            label = L("右クリックで再入室", "Right-click: rejoin", "Clic droit : retour", "ПКМ: перезаход")
        self._round_rect(c, x1, y1, x2, y2, r, fill=fill, outline="", tags=("ptt",))
        if sending:
            if self.ptt_live_ts is None:
                label = "PTT ..."
            else:
                gray_w = (x2 - x1) * self.ptt_frac
                if gray_w >= 2:
                    self._round_rect(c, x1, y1, x1 + gray_w, y2, r, fill=off_bg, outline="", tags=("ptt",))
                left = max(0, math.ceil(PTT_TOT_SEC * (1.0 - self.ptt_frac)))
                label = f"ON AIR  {left}s"
        c.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=label, fill=fg, font=self.f_bold, tags=("ptt",))
        c.tag_raise("blink_border")

    def _ptt_press(self, idx: int) -> None:
        p = self.panes[idx]
        if self.ptt_idx is not None:
            return
        if not self.engine.ptt_ready(idx) or p.status != "RX" or p.active_speakers:
            play_tone("bonk")
            return
        self.qso1_returned_ts = time.monotonic()
        if self.engine.start_tx(idx):
            self.ptt_idx = idx
            self.ptt_live_ts = None
            self.ptt_frac = 0.0
            self.ptt_warned = set()
            for i in range(len(self.pane_canvases)):
                self._redraw_pane(i)
            self.root.after(100, self._tick_ptt)
        else:
            play_tone("bonk")

    def _ptt_rejoin(self, idx: int) -> None:
        p = self.panes[idx]
        if not self.engine.auth.signed_in or self.ptt_idx is not None:
            play_tone("bonk")
            return
        p.enabled = True
        self._push_event_log(L(f"CH{idx + 1}: -WEBで再入室します", f"CH{idx + 1}: rejoining as -WEB", f"CH{idx + 1} : retour en -WEB", f"CH{idx + 1}: перезаход как -WEB"))
        self._redraw_event_log()
        self.engine.start_slot(idx, p.slug, p.muted)

    def _ptt_release(self) -> None:
        if getattr(self, "ptt_idx", None) is not None:
            self.engine.stop_tx()

    def _tick_ptt(self) -> None:
        if self._closing or self.ptt_idx is None:
            return
        if self.ptt_live_ts is not None and not self.engine.tx_stop.is_set():
            sec = time.monotonic() - self.ptt_live_ts
            self.ptt_frac = min(1.0, sec / PTT_TOT_SEC)
            for limit, name in ((PTT_WARN1_SEC, "warn50"), (PTT_WARN2_SEC, "warn55")):
                if sec >= limit and name not in self.ptt_warned:
                    self.ptt_warned.add(name)
                    play_tone(name)
            if sec >= PTT_TOT_SEC:
                self.engine.stop_tx()
                self._push_event_log(L("TOT: 60秒で送信を終了しました", "TOT: transmission ended at 60 s", "TOT : fin à 60 s", "TOT: передача остановлена (60 с)"))
                self._redraw_event_log()
            self._draw_ptt(self.ptt_idx)
        self.root.after(100, self._tick_ptt)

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
            elif kind == "keep_fg":
                self._keep_dashboard_foreground()
            elif kind == "auth_msg":
                self._push_event_log(f"Web PTT: {ev[1]}")
                self.alert_text = ev[1]
                self.alert_until = time.time() + 20.0
                dirty_top = True
                dirty_ev = True
            elif kind in ("auth_ok", "auth_fail", "auth_lost"):
                self.alert_text = ""
                self.login_busy = False
                if kind == "auth_ok":
                    self._push_event_log(L(f"Web PTT有効: {ev[1]}", f"Web PTT ready: {ev[1]}", f"Web PTT prêt : {ev[1]}", f"Web PTT готов: {ev[1]}"))
                    self._restart_beacon_slots()
                elif kind == "auth_lost":
                    self._ptt_release()
                    self._push_event_log(L("サインイン用ブラウザが閉じられました", "Sign-in browser was closed", "Navigateur de connexion fermé", "Браузер входа закрыт"))
                    self._restart_beacon_slots()
                else:
                    self.engine.auth.close()
                    self._push_event_log(L(f"Web PTT有効化失敗: {ev[1]}", f"Web PTT failed: {ev[1]}", f"Échec Web PTT : {ev[1]}", f"Ошибка Web PTT: {ev[1]}"))
                dirty_top = True
                dirty_ev = True
            elif kind == "ptt_live":
                if self.ptt_idx == ev[1]:
                    self.ptt_live_ts = time.monotonic()
                    self._draw_ptt(ev[1])
            elif kind == "ptt_end":
                self.ptt_idx = None
                self.ptt_live_ts = None
                dirty_panes.update(range(vis))
            elif kind == "ptt_error":
                play_tone("bonk")
                self._push_event_log(f"PTT ERR: {ev[2]}")
                dirty_ev = True
            elif kind == "qso1_auto_mute":
                rname = ev[1]
                rslug = ev[2] if len(ev) > 2 else ""
                bg_mode = bool(ev[3]) if len(ev) > 3 else False
                self._handle_qso1_auto_mute(rname, rslug, bg_mode)
            elif kind == "qso1_auto_unmute":
                self._handle_qso1_auto_unmute()
            elif kind == "dial_state":
                slug, st, mslot, rname, spks = ev[1], ev[2], ev[3], ev[4], ev[5]
                self.dial_states[slug] = {
                    "status": st,
                    "mslot": mslot,
                    "room_name": rname,
                    "speakers": spks,
                }
                if spks:
                    self.ws_led_until = now_t + 0.35
                if self.waterfall_mode:
                    self._sync_waterfall_audio()
                    if self.wf_canvas is not None:
                        self._wf_last_ruler_offset = -999.0
            elif kind == "dial_removed":
                self.dial_states.pop(ev[1], None)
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
                if self.waterfall_mode and self.wf_submode == "tuning":
                    self._sync_waterfall_audio()
                    self._wf_last_ruler_offset = -999.0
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
                if self.waterfall_mode:
                    self._sync_waterfall_audio()
            elif kind == "pane_meta":
                idx, rname, node_n, rkind, my_id = ev[1], ev[2], ev[3], ev[4], ev[5]
                xlx_id = ev[6] if len(ev) > 6 else ""
                p = self.panes[idx]
                if xlx_id:
                    p.xlx_id = xlx_id
                if rkind:
                    p.kind = rkind
                if p.custom_name and (p.kind == "XLX" or p.slug.startswith(XLX_PREFIX)):
                    p.room_name = p.custom_name
                else:
                    p.room_name = rname
                if node_n is not None:
                    p.node_num = node_n
                p.my_identity = my_id
                if idx < vis:
                    dirty_panes.add(idx)
                if self.waterfall_mode:
                    self._redraw_waterfall(full=True)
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
                self.cq_states[idx] = {
                    "armed": True, "silence_since": None, "last_cq_ts": 0.0, "last_cq_call": ""
                }
                if st == "OFF":
                    self.notified_sessions = {
                        k for k in self.notified_sessions if k[0] != idx
                    }
                if idx < vis:
                    dirty_panes.add(idx)
                dirty_top = True
                if self.waterfall_mode:
                    self._sync_waterfall_audio()
            elif kind == "xlx_heard":
                idx, nodes, heard = ev[1], ev[2], ev[3]
                p = self.panes[idx]
                latest: Dict[str, float] = {}
                for call, _m, ts in heard:
                    latest[call] = max(ts, latest.get(call, 0.0))
                if p.xlx_seen:
                    for call, ts in latest.items():
                        if ts > p.xlx_seen.get(call, 0.0) and is_call_matched(call, self.watch_calls):
                            self._trigger_watch_alert(idx, call)
                            dirty_top = dirty_ev = True
                p.xlx_nodes, p.xlx_heard, p.xlx_seen = nodes, heard, latest
                if idx < vis:
                    dirty_panes.add(idx)
            elif kind == "pane_roster":
                self.ws_led_until = now_t + 0.35
                idx, calls, listeners = ev[1], ev[2], ev[3]
                p = self.panes[idx]
                for k, info in calls.items():
                    if k in p.callsigns:
                        info.quality_level = p.callsigns[k].quality_level
                p.callsigns = calls
                p.listener_count = listeners
                if p.kind == "XLX" or p.slug.startswith(XLX_PREFIX):
                    p.active_speakers = sorted(
                        c for c, info in calls.items() if info.is_speaking
                    )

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
                    self.cq_states[idx]["silence_since"] = None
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
                if self.waterfall_mode:
                    self._wf_last_ruler_offset = -999.0
                    if self.wf_submode == "tuning":
                        self._sync_waterfall_audio()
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

        if not self.waterfall_mode:
            if dirty_lh:
                self._redraw_last_heard()
            if dirty_ev:
                self._redraw_event_log()
        else:
            if self._wf_dragging and self._wf_edge_pan_dir != 0 and self.wf_submode == "tuning":
                n_band = max(vis, len(self._get_band_rooms()))
                max_off = max(0.0, float(n_band - vis))
                step_pan = 0.09 * self._wf_edge_pan_dir
                new_off = max(0.0, min(max_off, self.wf_view_offset + step_pan))
                actual_delta = new_off - self.wf_view_offset
                if abs(actual_delta) > 1e-4:
                    self.wf_view_offset = new_off
                    self.wf_dial_pos = max(0.0, min(float(n_band) - 0.05, self.wf_dial_pos + actual_delta))
                    self._sync_waterfall_audio()
            self._step_waterfall()

        if self.qso1_bg_session_active and self.auto_muted_by_qso1:
            dash_fg = not self._is_background()
            now_mono = time.monotonic()

            if dash_fg:
                if not self.qso1_seen_connected:
                    self._complete_qso1_unmute()
                else:
                    if not self._last_dash_fg or self.qso1_returned_ts is None:
                        self.qso1_returned_ts = now_mono
                    if self.ptt_idx is not None:
                        self.qso1_returned_ts = now_mono
                    elif (
                        not self.qso1_3min_prompt_open
                        and (now_mono - self.qso1_returned_ts) >= QSO1_IDLE_PROMPT_SEC
                        and now_mono >= self.qso1_3min_snoozed_until
                    ):
                        self._show_3min_mute_reminder()
            else:
                self.qso1_returned_ts = None

            self._last_dash_fg = dash_fg

        if int(time.time()) != self._otn_sec:
            self._otn_sec = int(time.time())
            self._redraw_action()
            now_sec_t = time.time()
            for i, pane in enumerate(self.panes):
                if i >= vis:
                    continue
                view = self._turn_view(i)
                self._check_qso_notify(i, view[2])
                if view != pane.turn_sig:
                    self._redraw_pane(i)
            if self._evaluate_cq_notifications(now_sec_t) and not self.waterfall_mode:
                self._redraw_event_log()

        self.root.after(50, self._poll_ui_queue)

    def _quit_app(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._hide_adif_tooltip()
        self._login_stop.set()
        self.engine.stop_tx()
        self.engine.stop_monitor()
        if self.engine.auth.port is not None:
            self.engine.auth.close()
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