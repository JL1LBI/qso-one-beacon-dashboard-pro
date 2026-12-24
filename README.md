# QSO One Beacon Dashboard PRO

このREADME.mdは日本語と英語、フランス語で書かれています。 / This README.md is written in Japanese, English, and French. / Ce README.md est rédigé en japonais, en anglais et en français.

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

なお、EXEはPyInstallerのonefile形式で作成しているため、ウイルスバスターなどのウイルス対策ソフトに誤検知されることがあります。ソースコードはこのリポジトリで公開していますので、気になる方は中身を確認したうえで、ソースから実行してください。

ソースから実行する場合は、Python 3 と以下のライブラリが必要です。

```
pip install livekit sounddevice numpy requests websockets uiautomation pystray Pillow
```

- `uiautomation` は、DashboardからQSO One本体を操作して入室する機能に使います。無い場合も本体は動きますが、入室連携は使えません。
- `websockets` は、OTN表示に使います。無い場合も本体は動きますが、OTN表示は使えません。

```
python QSO-One-Beacon-Dashboard-PRO.py
```

## 操作ガイド

詳しい操作は [MANUAL.md](MANUAL.md)（日本語）をご覧ください。ここでは要点だけ紹介します。

- ファンクションキー：F1 一括接続、F2 全切断、F3 全消音、F4 モニター局、F5 ミュート局、F6 枠数切替（6枠／3x2／12枠）、F7 文字拡大（Shift+F7で縮小、10〜36px・11段階）、F8 配色変更（20テーマ）、F9 最前面、F10 トレイ、F11 全画面、F12 高度な設定。Ctrl+R で右側パネルを表示／非表示します。
- 枠（ペイン）の見方：外枠の色は停止（暗灰）／接続中（黄）／受信中（緑）／異常（赤）、発話中は橙と赤に点滅します。枠内には局数、発話中の局、ビットレートや遅延などの通信状態、在籍局リストが表示されます。ルーム名をクリックすると部屋を選べます。
- 在籍局の操作：コールサインを左クリックでモニター局に登録／解除、右クリックでミュート局に登録／解除できます。「QRZ」「Google」からその局の情報を開けます。
- 入室：「この部屋へ入室」で QSO One 本体のその部屋へ入り、入室中は二重再生を防ぐため自動で全消音します。XLXリフレクター表示時は「DASH BOARD WEB」でそのダッシュボードを開きます。
- 右側パネル：WHERE THE ACTION IS（全ネットワークの活動状況）と LAST HEARD（直近15分の発話一覧）を表示します。
- 下段ログ：左に直近の発話履歴、右に通信・操作ログを表示します。

## 更新確認について

起動時と24時間ごとに、GitHubへ接続して新しいリリースがあるかどうかを確認します。新しいバージョンがある場合は、画面最下部に案内を表示します。クリックするとGitHubのリリースページが開きます。

自動更新はしません。ダウンロードと入れ替えは、利用者ご自身の判断で行ってください。送信されるのはバージョン確認のための通常のHTTPSリクエストのみで、個人情報は送信しません。

なお、以前のバージョンでは、アップデート機能を有効化するフラグの立て忘れにより、アップデート機能が動作していませんでした。現在の配布版が、アップデート機能搭載の最初の正式版です。以前のバージョンをお使いの方は、Releasesから最新版をダウンロードして入れ替えてください。

## 設定

設定はWindowsのアプリケーションデータフォルダ配下（`%APPDATA%\qso-one-beacon-dashboard-pro\config.json`）に保存されます。旧フォルダ（`qso1-beacon-pro-poc`）の設定があれば自動で引き継ぎます。無印Dashboardの設定ファイルがあれば、それも引き継いで読み込みます。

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

Please note: the EXE is built with PyInstaller in onefile mode, so antivirus software (such as Virus Buster) may flag it as a false positive. The source code is published in this repository, so if this concerns you, please review it and run from source instead.

To run from source, you need Python 3 and:

```
pip install livekit sounddevice numpy requests websockets uiautomation pystray Pillow
```

- `uiautomation` is used to operate QSO One itself for room entry. Without it, the app still runs, but room-entry integration is unavailable.
- `websockets` is used for the OTN display. Without it, the app still runs, but OTN display is unavailable.

```
python QSO-One-Beacon-Dashboard-PRO.py
```

## Quick guide

For full details, see [MANUAL.md](MANUAL.md) (Japanese). The essentials:

- Function keys: F1 connect all, F2 disconnect all, F3 mute all, F4 monitor stations, F5 mute stations, F6 layout (6 / 3x2 / 12 panes), F7 larger text (Shift+F7 smaller, 10–36 px in 11 steps), F8 colour theme (20 themes), F9 always on top, F10 tray, F11 fullscreen, F12 advanced settings. Ctrl+R shows/hides the right panel.
- Reading a pane: the frame colour shows stopped (dark grey) / connecting (yellow) / receiving (green) / error (red), flashing orange-red while someone is talking. Each pane shows station counts, who is talking, link statistics, and the roster. Click the room name to choose a room.
- Roster actions: left-click a callsign to add/remove it as a monitor station; right-click to add/remove it as a mute station. "QRZ" and "Google" open information about that station.
- Entering a room: "Enter this room" joins that room in QSO One itself, muting the Dashboard meanwhile to avoid double audio. With an XLX reflector shown, "DASH BOARD WEB" opens its web dashboard.
- Right panel: WHERE THE ACTION IS (activity across all networks) and LAST HEARD (transmissions in the last 15 minutes).
- Bottom logs: recent transmission history on the left, communication/operation log on the right.

## Update check

At startup and every 24 hours, the app connects to GitHub to check whether a newer release is available. If there is one, a notice appears at the bottom of the window; clicking it opens the GitHub release page.

There is no automatic update. Downloading and replacing the app is left to you. The check is a plain HTTPS request; no personal information is sent.

Note: in earlier versions, the update check did not work because the flag that enables it had not been set. The current release is the first official version with a working update check. If you are using an earlier version, please download the latest release from Releases and replace it manually.

## Settings

Settings are stored under the Windows application data folder (`%APPDATA%\qso-one-beacon-dashboard-pro\config.json`). Settings from the old folder (`qso1-beacon-pro-poc`) are migrated automatically, and settings from the original Dashboard are also inherited if present.

---

# QSO One Beacon Dashboard PRO (Français)

Un écran de contrôle compagnon pour Windows, destiné à QSO One Beacon. Ce n'est pas QSO One lui-même ; il se place à côté, comme un écran de surveillance et de contrôle des salons Beacon.

Si le Dashboard original était un outil pour regarder, PRO est un écran de contrôle.

## Fonctionnalités

- Surveiller jusqu'à 12 salons Beacon en même temps (affichages 6 panneaux / 3x2 / 12 panneaux)
- Voir qui parle, qui est présent dans chaque salon, l'état du microphone et la qualité de connexion
- Notifications lorsqu'une station que vous souhaitez surveiller entre dans un salon
- Entrer directement dans un salon de QSO One depuis le Dashboard (avec coupure du son liée pour éviter le double audio)
- Télémétrie RTC (temps aller-retour, gigue, perte de paquets, débit de réception, etc.)
- Latence des serveurs Beacon, ainsi que l'indice Kp, l'indice A et le flux solaire
- Affichage de l'activité OTN (On The Net) et des réflecteurs XLX
- 20 thèmes de couleurs (CRT, PC-98, MS-DOS, etc.)
- Interface en japonais / anglais / français
- Commandes par les touches F1 à F12, zone de notification, toujours au premier plan
- Reprend vos réglages du Dashboard original (liste des stations surveillées, disposition des panneaux)

## Installation

En temps normal, téléchargez l'EXE depuis [Releases](https://github.com/JL1LBI/qso-one-beacon-dashboard-pro/releases) et lancez-le.

À noter : l'EXE est construit avec PyInstaller en mode onefile, il peut donc être signalé à tort par certains antivirus (comme Virus Buster). Le code source est publié dans ce dépôt ; si cela vous préoccupe, examinez-le et lancez plutôt le programme depuis les sources.

Pour lancer depuis les sources, il vous faut Python 3 et :

```
pip install livekit sounddevice numpy requests websockets uiautomation pystray Pillow
```

- `uiautomation` sert à piloter QSO One lui-même pour entrer dans un salon. Sans lui, l'application fonctionne toujours, mais l'intégration d'entrée dans les salons est indisponible.
- `websockets` sert à l'affichage OTN. Sans lui, l'application fonctionne toujours, mais l'affichage OTN est indisponible.

```
python QSO-One-Beacon-Dashboard-PRO.py
```

## Guide rapide

Pour le détail, voir [MANUAL.md](MANUAL.md) (en japonais). L'essentiel :

- Touches de fonction : F1 tout connecter, F2 tout déconnecter, F3 tout couper, F4 stations surveillées, F5 stations coupées, F6 disposition (6 / 3x2 / 12 panneaux), F7 texte plus grand (Maj+F7 plus petit, 10 à 36 px en 11 paliers), F8 thème de couleurs (20 thèmes), F9 toujours au premier plan, F10 zone de notification, F11 plein écran, F12 réglages avancés. Ctrl+R affiche/masque le panneau de droite.
- Lire un panneau : la couleur du cadre indique arrêté (gris foncé) / connexion (jaune) / réception (vert) / erreur (rouge), avec clignotement orange-rouge pendant qu'une station parle. Chaque panneau montre le nombre de stations, qui parle, les statistiques de liaison et la liste des présents. Cliquez sur le nom du salon pour en choisir un.
- Actions sur la liste : clic gauche sur un indicatif pour l'ajouter/retirer des stations surveillées ; clic droit pour les stations coupées. « QRZ » et « Google » ouvrent des informations sur la station.
- Entrer dans un salon : « Entrer dans ce salon » rejoint ce salon dans QSO One lui-même, en coupant le son du Dashboard pour éviter le double audio. Avec un réflecteur XLX affiché, « DASH BOARD WEB » ouvre son tableau de bord web.
- Panneau de droite : WHERE THE ACTION IS (activité sur tous les réseaux) et LAST HEARD (émissions des 15 dernières minutes).
- Journaux du bas : historique des émissions récentes à gauche, journal de communication et d'opérations à droite.

## Vérification des mises à jour

Au démarrage et toutes les 24 heures, l'application se connecte à GitHub pour vérifier si une version plus récente est disponible. Si c'est le cas, un avis s'affiche en bas de la fenêtre ; un clic ouvre la page de la version sur GitHub.

Il n'y a pas de mise à jour automatique. Le téléchargement et le remplacement de l'application restent à votre initiative. La vérification est une simple requête HTTPS ; aucune information personnelle n'est envoyée.

Remarque : dans les versions précédentes, la vérification des mises à jour ne fonctionnait pas, car l'option qui l'active n'avait pas été définie. La version actuelle est la première version officielle dotée d'une vérification des mises à jour fonctionnelle. Si vous utilisez une version précédente, téléchargez la dernière version depuis Releases et remplacez-la manuellement.

## Réglages

Les réglages sont conservés dans le dossier de données d'application de Windows (`%APPDATA%\qso-one-beacon-dashboard-pro\config.json`). Les réglages de l'ancien dossier (`qso1-beacon-pro-poc`) sont repris automatiquement, ainsi que ceux du Dashboard original s'ils existent.

JL1LBi, 73&88
