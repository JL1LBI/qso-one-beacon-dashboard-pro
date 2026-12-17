# QSO One Beacon Dashboard PRO

Windows用のコンパニオンモニターです。QSO One本体ではありません。QSO Oneの横に置いて、Beaconの部屋の様子を見るための管制画面です。

無印の QSO One Beacon Dashboard が「見る道具」なら、PROは「管制画面」です。

## 特徴

- Beaconの部屋を最大12部屋まで同時にモニター（6枠／3x2／12枠のレイアウト）
- 各部屋で、誰が話しているか、誰がいるか、マイクの状態、接続品質を表示
- モニターしたい局を登録しておくと、入室したときに通知
- Dashboardから、QSO One本体の部屋へそのまま入室（入室中は二重再生を防ぐ連動消音）
- RTCテレメトリ表示（往復遅延、揺らぎ、パケットロス、受信ビットレートなど）
- Beaconサーバーの応答時間、Kp指数・A指数・太陽フラックスの表示
- OTN（On The Net）のアクティブ表示、XLXリフレクター表示
- 配色テーマ20種類（CRT風、PC-98風、MS-DOS風など）
- 表示言語は日本語／英語／フランス語
- F1〜F12のファンクションキー操作、トレイ常駐、最前面表示
- 無印Dashboardの設定（モニター局リストや枠の並び）を引き継いで読み込みます

## インストール

通常は、[Releases](https://github.com/JL1LBI/qso-one-beacon-dashboard-pro/releases) からEXEをダウンロードして実行してください。

ソースから実行する場合は、Python 3 と以下のライブラリが必要です。

```
pip install livekit sounddevice numpy requests websockets uiautomation pystray Pillow
```

- `uiautomation` は、DashboardからQSO One本体を操作して入室する機能に使います。無い場合も本体は動きますが、入室連携は使えません。
- `websockets` は、OTN表示に使います。無い場合も本体は動きますが、OTN表示は使えません。

```
python qso1_beacon_dashboard_pro.py
```

## 更新確認について

起動時と24時間ごとに、GitHubへ接続して新しいリリースがあるかどうかを確認します。新しいバージョンがある場合は、画面上部に帯を表示します。帯をクリックするとGitHubのリリースページが開きます。

自動更新はしません。ダウンロードと入れ替えは、利用者ご自身の判断で行ってください。送信されるのはバージョン確認のための通常のHTTPSリクエストのみで、個人情報は送信しません。

## 設定

設定はWindowsのアプリケーションデータフォルダ配下（`%APPDATA%\qso1-beacon-pro-poc\config.json`）に保存されます。無印Dashboardの設定ファイルがあれば、それを引き継いで読み込みます。

---

# QSO One Beacon Dashboard PRO (English)

A Windows companion monitor for QSO One Beacon. It is not QSO One itself; it sits next to it as a monitor / control screen.

If the original Dashboard was a tool for looking, PRO is a control screen.

## Features

- Monitor up to 12 Beacon rooms at the same time (6-pane / 3x2 / 12-pane layouts)
- See who is talking, who is in each room, microphone state, and connection quality
- Notifications when a station you want to monitor joins a room
- Jump from the Dashboard into a room in QSO One (with linked muting to avoid double audio)
- RTC telemetry (round-trip time, jitter, packet loss, receive bitrate, and more)
- Beacon server latency, plus Kp index, A index, and solar flux
- OTN (On The Net) activity display and XLX reflector display
- 20 colour themes (CRT, PC-98, MS-DOS, and more)
- Japanese / English / French UI
- F1–F12 function-key operation, system tray, always-on-top
- Inherits your settings from the original Dashboard (monitor list, pane layout)

## Installation

Normally, download the EXE from [Releases](https://github.com/JL1LBI/qso-one-beacon-dashboard-pro/releases) and run it.

To run from source, you need Python 3 and:

```
pip install livekit sounddevice numpy requests websockets uiautomation pystray Pillow
```

- `uiautomation` is used to operate QSO One itself for room entry. Without it, the app still runs, but room-entry integration is unavailable.
- `websockets` is used for the OTN display. Without it, the app still runs, but OTN display is unavailable.

```
python qso1_beacon_dashboard_pro.py
```

## Update check

At startup and every 24 hours, the app connects to GitHub to check whether a newer release is available. If there is one, a banner appears at the top of the window; clicking it opens the GitHub release page.

There is no automatic update. Downloading and replacing the app is left to you. The check is a plain HTTPS request; no personal information is sent.

## Settings

Settings are stored under the Windows application data folder (`%APPDATA%\qso1-beacon-pro-poc\config.json`). If settings from the original Dashboard exist, they are inherited.

JL1LBi, 73&88
