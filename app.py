from __future__ import annotations

import base64
import hashlib
import json
import sys
import uuid
from typing import Any, Callable

from websockets.sync.client import connect as websocket_connect
from PySide6.QtCore import QObject, QRunnable, QSettings, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


APP_NAME = "StreamDex Studio"
APP_VERSION = "0.1.0"


class ObsConnectionError(RuntimeError):
    pass


class ObsWebSocket:
    """Small OBS WebSocket v5 client; only uses the documented public protocol."""

    def __init__(self, host: str, port: int, password: str = "", timeout: float = 4.0):
        self.host = host
        self.port = port
        self.password = password
        self.timeout = timeout
        self.socket = None
        self._request_lock = None

    def connect(self) -> dict[str, Any]:
        from threading import RLock

        self._request_lock = RLock()
        url_host = self.host
        if ":" in url_host and not url_host.startswith("["):
            url_host = f"[{url_host}]"
        url = f"ws://{url_host}:{self.port}"

        try:
            self.socket = websocket_connect(
                url,
                open_timeout=self.timeout,
                close_timeout=1,
                max_size=32 * 1024 * 1024,
                ping_interval=20,
                ping_timeout=20,
            )
            hello = self._receive()
            if hello.get("op") != 0:
                raise ObsConnectionError("OBS hat keinen gültigen WebSocket-Handshake gesendet.")

            data = hello.get("d", {})
            rpc_version = int(data.get("rpcVersion", 1))
            identify: dict[str, Any] = {
                "rpcVersion": rpc_version,
                "eventSubscriptions": 0,
            }

            auth = data.get("authentication")
            if auth:
                if not self.password:
                    raise ObsConnectionError(
                        "OBS verlangt ein WebSocket-Passwort. Bitte trage es in StreamDex Studio ein."
                    )
                secret = base64.b64encode(
                    hashlib.sha256((self.password + auth["salt"]).encode("utf-8")).digest()
                ).decode("ascii")
                identify["authentication"] = base64.b64encode(
                    hashlib.sha256((secret + auth["challenge"]).encode("utf-8")).digest()
                ).decode("ascii")

            self._send({"op": 1, "d": identify})
            while True:
                message = self._receive()
                if message.get("op") == 2:
                    return {
                        "obs_version": data.get("obsStudioVersion", "OBS verbunden"),
                        "websocket_version": data.get("obsWebSocketVersion", ""),
                        "rpc_version": rpc_version,
                    }
                if message.get("op") == 0:
                    raise ObsConnectionError("Unerwartete OBS-Handshake-Nachricht.")
        except ObsConnectionError:
            self.close()
            raise
        except Exception as exc:
            self.close()
            raise ObsConnectionError(
                f"Verbindung zu {self.host}:{self.port} fehlgeschlagen: {exc}"
            ) from exc

    def _send(self, payload: dict[str, Any]) -> None:
        if self.socket is None:
            raise ObsConnectionError("Keine Verbindung zu OBS.")
        self.socket.send(json.dumps(payload, separators=(",", ":")))

    def _receive(self) -> dict[str, Any]:
        if self.socket is None:
            raise ObsConnectionError("Keine Verbindung zu OBS.")
        raw = self.socket.recv(timeout=self.timeout)
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(raw)

    def request(self, request_type: str, request_data: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.socket is None or self._request_lock is None:
            raise ObsConnectionError("OBS ist nicht verbunden.")

        with self._request_lock:
            request_id = str(uuid.uuid4())
            self._send(
                {
                    "op": 6,
                    "d": {
                        "requestType": request_type,
                        "requestId": request_id,
                        "requestData": request_data or {},
                    },
                }
            )

            while True:
                message = self._receive()
                if message.get("op") != 7:
                    continue
                response = message.get("d", {})
                if response.get("requestId") != request_id:
                    continue
                status = response.get("requestStatus", {})
                if not status.get("result", False):
                    reason = status.get("comment") or f"OBS-Fehlercode {status.get('code', '?')}"
                    raise ObsConnectionError(f"{request_type}: {reason}")
                return response.get("responseData", {})

    def snapshot(self) -> dict[str, Any]:
        scene_data = self.request("GetSceneList")
        input_data = self.request("GetInputList")
        stream = self.request("GetStreamStatus")
        recording = self.request("GetRecordStatus")
        version = self.request("GetVersion")

        scenes = []
        for scene in scene_data.get("scenes", []):
            name = scene.get("sceneName", "")
            if name:
                scenes.append(name)

        inputs = []
        for item in input_data.get("inputs", []):
            name = item.get("inputName", "")
            if name:
                inputs.append(
                    {
                        "name": name,
                        "kind": item.get("inputKind", ""),
                    }
                )

        return {
            "scenes": scenes,
            "current_scene": scene_data.get("currentProgramSceneName") or "",
            "inputs": inputs,
            "stream": stream,
            "recording": recording,
            "version": version.get("obsVersion", ""),
            "platform": version.get("platform", ""),
        }

    def scene_screenshot(self, scene_name: str) -> bytes:
        result = self.request(
            "GetSourceScreenshot",
            {
                "sourceName": scene_name,
                "imageFormat": "png",
                "imageWidth": 1600,
                "imageHeight": 900,
                "imageCompressionQuality": 75,
            },
        )
        image_data = result.get("imageData", "")
        if "," in image_data:
            image_data = image_data.split(",", 1)[1]
        return base64.b64decode(image_data)

    def close(self) -> None:
        if self.socket is not None:
            try:
                self.socket.close()
            except Exception:
                pass
            self.socket = None


class WorkerSignals(QObject):
    finished = Signal(str, object, object)


class BackgroundTask(QRunnable):
    def __init__(self, task_id: str, callback: Callable[[], Any]):
        super().__init__()
        self.task_id = task_id
        self.callback = callback
        self.signals = WorkerSignals()

    def run(self) -> None:
        try:
            result = self.callback()
            self.signals.finished.emit(self.task_id, result, None)
        except Exception as exc:
            self.signals.finished.emit(self.task_id, None, str(exc))


def clear_layout(layout: QVBoxLayout | QHBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def make_label(text: str, object_name: str = "") -> QLabel:
    label = QLabel(text)
    if object_name:
        label.setObjectName(object_name)
    return label


def make_button(text: str, accent: bool = False, compact: bool = False) -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.PointingHandCursor)
    button.setObjectName("accentButton" if accent else "actionButton")
    if compact:
        button.setProperty("compact", True)
    return button


def make_panel(title: str, subtitle: str = "") -> tuple[QFrame, QVBoxLayout]:
    panel = QFrame()
    panel.setObjectName("panel")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(16, 15, 16, 16)
    layout.setSpacing(10)
    heading = QLabel(title)
    heading.setObjectName("panelTitle")
    layout.addWidget(heading)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("muted")
        layout.addWidget(sub)
    return panel, layout


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} · Broadcast Control")
        self.setMinimumSize(1180, 720)
        self.resize(1500, 920)

        self.settings = QSettings("FreeSchok", "StreamDexStudio")
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(1)
        self._tasks: list[BackgroundTask] = []
        self.client: ObsWebSocket | None = None
        self.snapshot_data: dict[str, Any] = {}
        self.connected = False
        self.busy = False
        self.current_scene = ""

        self._build_ui()
        self._load_settings()
        self._set_connection_state(False)

        self.status_timer = QTimer(self)
        self.status_timer.setInterval(5000)
        self.status_timer.timeout.connect(self._poll_status)

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(228)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(18, 24, 18, 18)
        side_layout.setSpacing(10)

        brand_row = QHBoxLayout()
        brand_mark = QLabel("SD")
        brand_mark.setObjectName("brandMark")
        brand_mark.setAlignment(Qt.AlignCenter)
        brand_mark.setFixedSize(44, 44)
        brand_text = QVBoxLayout()
        brand_title = QLabel("STREAMDEX")
        brand_title.setObjectName("brandTitle")
        brand_sub = QLabel("BROADCAST STUDIO")
        brand_sub.setObjectName("brandSub")
        brand_text.addWidget(brand_title)
        brand_text.addWidget(brand_sub)
        brand_row.addWidget(brand_mark)
        brand_row.addLayout(brand_text)
        brand_row.addStretch()
        side_layout.addLayout(brand_row)

        divider = QFrame()
        divider.setObjectName("sideDivider")
        divider.setFrameShape(QFrame.HLine)
        side_layout.addWidget(divider)
        side_layout.addSpacing(10)

        side_layout.addWidget(make_label("WORKSPACE", "sectionLabel"))
        self.nav_buttons: list[QPushButton] = []
        nav_items = [
            ("⌂", "Übersicht", 0),
            ("▣", "Live-Regie", 1),
            ("▤", "Szenen", 2),
            ("◖", "Audio-Mixer", 3),
            ("⚙", "Einstellungen", 4),
        ]
        for icon, text, page_index in nav_items:
            button = QPushButton(f"  {icon}     {text}")
            button.setObjectName("navButton")
            button.setCursor(Qt.PointingHandCursor)
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, i=page_index: self._navigate(i))
            side_layout.addWidget(button)
            self.nav_buttons.append(button)

        side_layout.addStretch()
        side_layout.addWidget(make_label("STREAMDEX MODULES", "sectionLabel"))
        roadmap_card = QFrame()
        roadmap_card.setObjectName("roadmapCard")
        roadmap_layout = QVBoxLayout(roadmap_card)
        roadmap_layout.setContentsMargins(12, 12, 12, 12)
        roadmap_layout.setSpacing(6)
        roadmap_layout.addWidget(make_label("Regie 2.0", "roadmapTitle"))
        roadmap_layout.addWidget(make_label("Rundown · Probe · Remote", "muted"))
        roadmap_layout.addWidget(make_label("In Entwicklung", "roadmapStatus"))
        side_layout.addWidget(roadmap_card)
        side_layout.addWidget(make_label(f"STREAMDEX STUDIO  v{APP_VERSION}", "footerText"))

        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(22, 18, 22, 18)
        main_layout.setSpacing(16)

        topbar = QHBoxLayout()
        top_titles = QVBoxLayout()
        self.page_title = QLabel("Übersicht")
        self.page_title.setObjectName("pageTitle")
        self.page_subtitle = QLabel("Deine zentrale Schaltzentrale für den Stream.")
        self.page_subtitle.setObjectName("muted")
        top_titles.addWidget(self.page_title)
        top_titles.addWidget(self.page_subtitle)
        topbar.addLayout(top_titles)
        topbar.addStretch()

        self.connection_chip = QLabel("●  OBS GETRENNT")
        self.connection_chip.setObjectName("statusOffline")
        self.header_connect_button = make_button("Mit OBS verbinden", accent=True)
        self.header_connect_button.clicked.connect(self._header_connect_clicked)
        topbar.addWidget(self.connection_chip)
        topbar.addWidget(self.header_connect_button)
        main_layout.addLayout(topbar)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_home_page())
        self.pages.addWidget(self._build_regie_page())
        self.pages.addWidget(self._build_scenes_page())
        self.pages.addWidget(self._build_audio_page())
        self.pages.addWidget(self._build_settings_page())
        main_layout.addWidget(self.pages, 1)

        root_layout.addWidget(sidebar)
        root_layout.addWidget(main, 1)
        self.setCentralWidget(root)
        self._navigate(0)

    def _build_home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(16)

        hero = QFrame()
        hero.setObjectName("hero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(26, 22, 26, 22)
        hero_copy = QVBoxLayout()
        eyebrow = QLabel("DEIN STREAM. DEINE REGIE.")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Alles im Griff.\nAlles in StreamDex.")
        title.setObjectName("heroTitle")
        description = QLabel(
            "Ein eigener Broadcast-Arbeitsplatz für Szenen, Audio, Aufnahmen und Live-Steuerung."
        )
        description.setObjectName("heroDescription")
        description.setWordWrap(True)
        hero_copy.addWidget(eyebrow)
        hero_copy.addWidget(title)
        hero_copy.addWidget(description)
        open_regie = make_button("Live-Regie öffnen  →", accent=True)
        open_regie.clicked.connect(lambda: self._navigate(1))
        hero_copy.addSpacing(8)
        hero_copy.addWidget(open_regie, 0, Qt.AlignLeft)
        hero_layout.addLayout(hero_copy, 1)

        hero_visual = QFrame()
        hero_visual.setObjectName("heroVisual")
        visual_layout = QVBoxLayout(hero_visual)
        visual_layout.setAlignment(Qt.AlignCenter)
        visual_layout.addWidget(make_label("●  ON AIR", "visualOnAir"))
        visual_big = QLabel("SD")
        visual_big.setObjectName("visualMark")
        visual_big.setAlignment(Qt.AlignCenter)
        visual_layout.addWidget(visual_big)
        visual_small = QLabel("BROADCAST CONTROL")
        visual_small.setObjectName("visualCaption")
        visual_layout.addWidget(visual_small)
        hero_layout.addWidget(hero_visual, 0)
        layout.addWidget(hero)

        stats = QGridLayout()
        stats.setHorizontalSpacing(12)
        stats.setVerticalSpacing(12)
        self.home_scene_value = self._stat_card("SZENEN", "—", "Wird von OBS geladen")
        self.home_stream_value = self._stat_card("STREAM", "Getrennt", "OBS-Verbindung erforderlich")
        self.home_record_value = self._stat_card("AUFNAHME", "Bereit", "Lokale OBS-Aufnahme")
        self.home_input_value = self._stat_card("AUDIO-QUELLEN", "—", "Eingänge und Mikrofone")
        for index, card in enumerate(
            [self.home_scene_value[0], self.home_stream_value[0], self.home_record_value[0], self.home_input_value[0]]
        ):
            stats.addWidget(card, 0, index)
        layout.addLayout(stats)

        lower = QHBoxLayout()
        quick_panel, quick_layout = make_panel("Schnellzugriff", "Direkt zu den wichtigsten Regie-Bereichen")
        quick_buttons = [
            ("▣  Live-Regie", 1),
            ("▤  Szenen verwalten", 2),
            ("◖  Audio-Mixer", 3),
            ("⚙  Verbindung einrichten", 4),
        ]
        for label, page_index in quick_buttons:
            button = make_button(label)
            button.clicked.connect(lambda checked=False, i=page_index: self._navigate(i))
            quick_layout.addWidget(button)
        lower.addWidget(quick_panel, 1)

        info_panel, info_layout = make_panel("StreamDex Broadcast Roadmap", "Die nächsten Ausbaustufen")
        for title_text, description_text in [
            ("01  Intelligentes Rundown", "Ablaufplan mit Zeiten, Segmenten und Warnungen"),
            ("02  Probe-Modus", "Regieabläufe testen, ohne live zu gehen"),
            ("03  Tablet-Fernsteuerung", "Sichere lokale Fernbedienung für die Regie"),
        ]:
            row = QVBoxLayout()
            row.setSpacing(2)
            row.addWidget(make_label(title_text, "roadmapTitle"))
            row.addWidget(make_label(description_text, "muted"))
            info_layout.addLayout(row)
        lower.addWidget(info_panel, 1)
        layout.addLayout(lower)
        layout.addStretch()
        return page

    def _stat_card(self, heading: str, value: str, hint: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName("statCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(5)
        card_layout.addWidget(make_label(heading, "statHeading"))
        value_label = make_label(value, "statValue")
        card_layout.addWidget(value_label)
        card_layout.addWidget(make_label(hint, "muted"))
        return card, value_label

    def _build_regie_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        toolbar = QHBoxLayout()
        toolbar.addWidget(make_label("PROGRAMM-REGIE", "sectionLabel"))
        toolbar.addStretch()
        self.refresh_button = make_button("↻  Aktualisieren", compact=True)
        self.refresh_button.clicked.connect(self._refresh)
        toolbar.addWidget(self.refresh_button)
        layout.addLayout(toolbar)

        workspace = QHBoxLayout()
        workspace.setSpacing(12)

        scene_panel, scene_layout = make_panel("Szenen", "Programm auswählen")
        scene_scroll = QScrollArea()
        scene_scroll.setWidgetResizable(True)
        scene_scroll.setObjectName("cleanScroll")
        scene_container = QWidget()
        self.regie_scene_list = QVBoxLayout(scene_container)
        self.regie_scene_list.setContentsMargins(0, 4, 0, 4)
        self.regie_scene_list.setSpacing(7)
        scene_scroll.setWidget(scene_container)
        scene_layout.addWidget(scene_scroll, 1)
        scene_panel.setMinimumWidth(210)
        scene_panel.setMaximumWidth(260)
        workspace.addWidget(scene_panel, 0)

        preview_panel, preview_layout = make_panel("Live-Vorschau", "Aktuelle OBS-Programmszene")
        preview_header = QHBoxLayout()
        self.preview_scene_label = make_label("Keine Szene ausgewählt", "previewScene")
        preview_header.addWidget(self.preview_scene_label)
        preview_header.addStretch()
        self.preview_button = make_button("Vorschau laden", compact=True)
        self.preview_button.clicked.connect(self._request_preview)
        preview_header.addWidget(self.preview_button)
        preview_layout.addLayout(preview_header)

        self.preview_label = QLabel("VERBINDE STREAMDEX MIT OBS\n\nDeine Programmausgabe erscheint hier.")
        self.preview_label.setObjectName("previewCanvas")
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setMinimumHeight(340)
        self.preview_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        preview_layout.addWidget(self.preview_label, 1)

        controls = QHBoxLayout()
        self.stream_button = make_button("●  STREAM STARTEN", accent=True)
        self.stream_button.clicked.connect(self._toggle_stream)
        self.record_button = make_button("●  AUFNAHME STARTEN")
        self.record_button.clicked.connect(self._toggle_recording)
        controls.addWidget(self.stream_button, 1)
        controls.addWidget(self.record_button, 1)
        preview_layout.addLayout(controls)

        footer = QHBoxLayout()
        self.stream_detail = make_label("Stream: nicht verbunden", "muted")
        self.record_detail = make_label("Aufnahme: bereit", "muted")
        footer.addWidget(self.stream_detail)
        footer.addStretch()
        footer.addWidget(self.record_detail)
        preview_layout.addLayout(footer)
        workspace.addWidget(preview_panel, 1)

        audio_panel, audio_layout = make_panel("Audio", "Eingänge und Mikrofone")
        audio_scroll = QScrollArea()
        audio_scroll.setWidgetResizable(True)
        audio_scroll.setObjectName("cleanScroll")
        audio_container = QWidget()
        self.regie_audio_list = QVBoxLayout(audio_container)
        self.regie_audio_list.setContentsMargins(0, 4, 0, 4)
        self.regie_audio_list.setSpacing(7)
        audio_scroll.setWidget(audio_container)
        audio_layout.addWidget(audio_scroll, 1)
        audio_panel.setMinimumWidth(220)
        audio_panel.setMaximumWidth(285)
        workspace.addWidget(audio_panel, 0)
        layout.addLayout(workspace, 1)
        return page

    def _build_scenes_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        panel, panel_layout = make_panel("Deine Szenen", "Wähle eine Szene, um sie direkt in OBS zu aktivieren.")
        self.scene_page_list = QVBoxLayout()
        self.scene_page_list.setSpacing(8)
        panel_layout.addLayout(self.scene_page_list)
        panel_layout.addStretch()
        layout.addWidget(panel, 1)
        return page

    def _build_audio_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        panel, panel_layout = make_panel("Audio-Mixer", "OBS-Audioquellen verwalten und stummschalten.")
        self.audio_page_list = QVBoxLayout()
        self.audio_page_list.setSpacing(8)
        panel_layout.addLayout(self.audio_page_list)
        panel_layout.addStretch()
        layout.addWidget(panel, 1)
        return page

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        panel, panel_layout = make_panel(
            "OBS-Verbindung",
            "Verbindung zur OBS-WebSocket-Schnittstelle auf deinem Streaming-PC.",
        )

        form = QGridLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(12)
        form.addWidget(make_label("HOST / IP", "fieldLabel"), 0, 0)
        self.host_edit = QLineEdit("127.0.0.1")
        self.host_edit.setPlaceholderText("127.0.0.1")
        form.addWidget(self.host_edit, 0, 1)

        form.addWidget(make_label("PORT", "fieldLabel"), 1, 0)
        self.port_edit = QLineEdit("4455")
        self.port_edit.setMaximumWidth(180)
        form.addWidget(self.port_edit, 1, 1)

        form.addWidget(make_label("WEBSOCKET-PASSWORT", "fieldLabel"), 2, 0)
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setPlaceholderText("OBS WebSocket Passwort")
        form.addWidget(self.password_edit, 2, 1)
        panel_layout.addLayout(form)

        hint = QLabel(
            "In OBS findest du die Einstellung unter Werkzeuge → WebSocket-Server-Einstellungen. "
            "Aktiviere den Server und verwende denselben Port und dasselbe Passwort."
        )
        hint.setObjectName("settingsHint")
        hint.setWordWrap(True)
        panel_layout.addWidget(hint)

        actions = QHBoxLayout()
        self.save_settings_button = make_button("Einstellungen speichern")
        self.save_settings_button.clicked.connect(self._save_settings)
        self.connect_settings_button = make_button("Mit OBS verbinden", accent=True)
        self.connect_settings_button.clicked.connect(self._connect_to_obs)
        actions.addWidget(self.save_settings_button)
        actions.addWidget(self.connect_settings_button)
        actions.addStretch()
        panel_layout.addLayout(actions)

        self.connection_detail = make_label("Noch keine OBS-Verbindung hergestellt.", "muted")
        panel_layout.addWidget(self.connection_detail)
        panel_layout.addStretch()
        layout.addWidget(panel, 1)
        return page

    def _load_settings(self) -> None:
        self.host_edit.setText(str(self.settings.value("host", "127.0.0.1")))
        self.port_edit.setText(str(self.settings.value("port", "4455")))

    def _save_settings(self) -> None:
        host = self.host_edit.text().strip() or "127.0.0.1"
        port_text = self.port_edit.text().strip() or "4455"
        try:
            port = int(port_text)
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, "Ungültiger Port", "Der Port muss zwischen 1 und 65535 liegen.")
            return
        self.settings.setValue("host", host)
        self.settings.setValue("port", str(port))
        self.connection_detail.setText(f"Gespeichert: {host}:{port} · Passwort wird nicht gespeichert.")
        self._log("Verbindungseinstellungen gespeichert.")

    def _header_connect_clicked(self) -> None:
        if self.connected:
            self._disconnect_from_obs()
        else:
            self._navigate(4)

    def _connect_to_obs(self) -> None:
        host = self.host_edit.text().strip() or "127.0.0.1"
        try:
            port = int(self.port_edit.text().strip() or "4455")
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, "Ungültiger Port", "Der Port muss zwischen 1 und 65535 liegen.")
            return
        password = self.password_edit.text()

        self._save_settings()
        self.connect_settings_button.setEnabled(False)
        self.connect_settings_button.setText("Verbinde …")
        self.connection_detail.setText(f"Verbindung zu {host}:{port} wird hergestellt …")

        def connect_job():
            client = ObsWebSocket(host, port, password)
            client.connect()
            snapshot = client.snapshot()
            return {"client": client, "snapshot": snapshot}

        self._launch("connect", connect_job)

    def _disconnect_from_obs(self) -> None:
        if self.client:
            self.client.close()
        self.client = None
        self.snapshot_data = {}
        self.connected = False
        self.status_timer.stop()
        self._set_connection_state(False)
        self._apply_snapshot({})
        self._log("OBS-Verbindung getrennt.")

    def _launch(self, task_id: str, callback: Callable[[], Any]) -> None:
        if self.busy:
            self._log("Bitte den laufenden Vorgang zuerst abschließen.")
            return
        self.busy = True
        self._set_busy(True)
        task = BackgroundTask(task_id, callback)
        task.signals.finished.connect(self._task_finished)
        self._tasks.append(task)
        self.pool.start(task)

    def _task_finished(self, task_id: str, result: Any, error: Any) -> None:
        self.busy = False
        self._set_busy(False)
        self._tasks = [task for task in self._tasks if task.task_id != task_id]

        if error:
            if task_id == "connect":
                self.connect_settings_button.setEnabled(True)
                self.connect_settings_button.setText("Mit OBS verbinden")
                self.connection_detail.setText("Verbindung fehlgeschlagen.")
                self._set_connection_state(False)
            self._log(f"Fehler: {error}")
            QMessageBox.warning(self, "StreamDex Studio", str(error))
            return

        if task_id == "connect":
            self.client = result["client"]
            self.connected = True
            self.password_edit.clear()
            self._set_connection_state(True)
            self.status_timer.start()
            self.connection_detail.setText(
                f"Verbunden mit OBS {result['snapshot'].get('version', '')} · "
                f"{self.host_edit.text()}:{self.port_edit.text()}"
            )
            self.connect_settings_button.setEnabled(True)
            self.connect_settings_button.setText("Verbunden")
            self._log("OBS-Verbindung erfolgreich hergestellt.")
            self._apply_snapshot(result["snapshot"])
            self._request_preview()
            return

        if task_id == "preview":
            if result:
                pixmap = QPixmap()
                if pixmap.loadFromData(result):
                    self.preview_label.setPixmap(
                        pixmap.scaled(
                            self.preview_label.size(),
                            Qt.KeepAspectRatio,
                            Qt.SmoothTransformation,
                        )
                    )
                    self.preview_label.setText("")
                else:
                    self.preview_label.setText("Vorschau konnte nicht dargestellt werden.")
            return

        if task_id == "status":
            stream, recording = result
            self._update_output_status(stream, recording)
            return

        if isinstance(result, dict) and "scenes" in result:
            self.snapshot_data = result
            self._apply_snapshot(result)
            if task_id == "scene":
                self._request_preview()
            self._log("OBS-Daten aktualisiert.")
            return

        if task_id.startswith("mute:"):
            self._log(f"Audioquelle {task_id[5:]} aktualisiert.")
            self._refresh()

    def _set_busy(self, busy: bool) -> None:
        self.refresh_button.setEnabled(not busy)
        self.preview_button.setEnabled(not busy)
        if busy:
            self.connection_chip.setText("●  AKTION LÄUFT")
            self.connection_chip.setObjectName("statusBusy")
        else:
            self._set_connection_state(self.connected)
        self._repolish(self.connection_chip)

    @staticmethod
    def _repolish(widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()

    def _set_connection_state(self, connected: bool) -> None:
        self.connection_chip.setText("●  OBS VERBUNDEN" if connected else "●  OBS GETRENNT")
        self.connection_chip.setObjectName("statusOnline" if connected else "statusOffline")
        self.header_connect_button.setText("OBS trennen" if connected else "Mit OBS verbinden")
        self._repolish(self.connection_chip)
        if hasattr(self, "connect_settings_button"):
            self.connect_settings_button.setText("Verbunden" if connected else "Mit OBS verbinden")
            self.connect_settings_button.setEnabled(True)

    def _refresh(self) -> None:
        if not self.client:
            self._log("Bitte zuerst OBS verbinden.")
            return
        client = self.client
        self._launch("refresh", client.snapshot)

    def _switch_scene(self, scene_name: str) -> None:
        if not self.client:
            self._log("Bitte zuerst OBS verbinden.")
            return
        client = self.client

        def job():
            client.request("SetCurrentProgramScene", {"sceneName": scene_name})
            return client.snapshot()

        self._launch("scene", job)

    def _request_preview(self) -> None:
        if not self.client or not self.current_scene:
            return
        client = self.client
        scene_name = self.current_scene
        self._launch("preview", lambda: client.scene_screenshot(scene_name))

    def _toggle_stream(self) -> None:
        if not self.client:
            self._navigate(4)
            self._log("Verbinde OBS, bevor du den Stream startest.")
            return
        client = self.client
        active = bool(self.snapshot_data.get("stream", {}).get("outputActive", False))
        request = "StopStream" if active else "StartStream"
        self._launch("stream", lambda: (client.request(request), client.snapshot())[1])

    def _toggle_recording(self) -> None:
        if not self.client:
            self._navigate(4)
            self._log("Verbinde OBS, bevor du eine Aufnahme startest.")
            return
        client = self.client
        active = bool(self.snapshot_data.get("recording", {}).get("outputActive", False))
        request = "StopRecord" if active else "StartRecord"
        self._launch("record", lambda: (client.request(request), client.snapshot())[1])

    def _toggle_mute(self, input_name: str) -> None:
        if not self.client:
            return
        client = self.client

        def job():
            state = client.request("GetInputMute", {"inputName": input_name})
            muted = bool(state.get("inputMuted", False))
            client.request(
                "SetInputMute",
                {"inputName": input_name, "inputMuted": not muted},
            )
            return client.snapshot()

        self._launch(f"mute:{input_name}", job)

    def _poll_status(self) -> None:
        if not self.client or self.busy:
            return
        client = self.client
        self._launch(
            "status",
            lambda: (
                client.request("GetStreamStatus"),
                client.request("GetRecordStatus"),
            ),
        )

    def _update_output_status(self, stream: dict[str, Any], recording: dict[str, Any]) -> None:
        if not self.snapshot_data:
            self.snapshot_data = {}
        self.snapshot_data["stream"] = stream
        self.snapshot_data["recording"] = recording
        self._render_output_controls(stream, recording)

    def _apply_snapshot(self, snapshot: dict[str, Any]) -> None:
        self.snapshot_data = snapshot or {}
        self.current_scene = self.snapshot_data.get("current_scene", "")
        scenes = self.snapshot_data.get("scenes", [])
        inputs = self.snapshot_data.get("inputs", [])
        stream = self.snapshot_data.get("stream", {})
        recording = self.snapshot_data.get("recording", {})

        self._render_scenes(scenes, self.current_scene)
        self._render_audio(inputs)
        self._render_output_controls(stream, recording)

        self.home_scene_value[1].setText(str(len(scenes)) if self.connected else "—")
        self.home_input_value[1].setText(str(len(inputs)) if self.connected else "—")
        self.home_stream_value[1].setText(
            "LIVE" if stream.get("outputActive") else ("Bereit" if self.connected else "Getrennt")
        )
        self.home_record_value[1].setText(
            "REC" if recording.get("outputActive") else ("Bereit" if self.connected else "—")
        )
        self.preview_scene_label.setText(self.current_scene or "Keine Szene ausgewählt")
        self.stream_detail.setText(
            "Stream: LIVE" if stream.get("outputActive") else "Stream: nicht aktiv"
        )
        self.record_detail.setText(
            "Aufnahme: läuft" if recording.get("outputActive") else "Aufnahme: bereit"
        )

    def _render_output_controls(
        self,
        stream: dict[str, Any],
        recording: dict[str, Any],
    ) -> None:
        stream_active = bool(stream.get("outputActive", False))
        record_active = bool(recording.get("outputActive", False))
        self.stream_button.setText("■  STREAM BEENDEN" if stream_active else "●  STREAM STARTEN")
        self.record_button.setText("■  AUFNAHME BEENDEN" if record_active else "●  AUFNAHME STARTEN")
        self.home_stream_value[1].setText("LIVE" if stream_active else ("Bereit" if self.connected else "Getrennt"))
        self.home_record_value[1].setText("REC" if record_active else ("Bereit" if self.connected else "—"))
        if stream_active:
            self.stream_detail.setText(f"Stream: LIVE · {stream.get('outputTimecode', '')}")
        else:
            self.stream_detail.setText("Stream: nicht aktiv")
        if record_active:
            self.record_detail.setText(f"Aufnahme: läuft · {recording.get('outputTimecode', '')}")
        else:
            self.record_detail.setText("Aufnahme: bereit")

    def _render_scenes(self, scenes: list[str], current: str) -> None:
        for layout in (self.regie_scene_list, self.scene_page_list):
            clear_layout(layout)
            if not scenes:
                layout.addWidget(make_label("Keine Szenen geladen. Verbinde OBS.", "muted"))
            for name in scenes:
                button = QPushButton(("●  " if name == current else "   ") + name)
                button.setObjectName("sceneButton")
                button.setProperty("active", name == current)
                button.setCursor(Qt.PointingHandCursor)
                button.setToolTip(f"Szene '{name}' aktivieren")
                button.clicked.connect(lambda checked=False, n=name: self._switch_scene(n))
                layout.addWidget(button)
            layout.addStretch()

    def _render_audio(self, inputs: list[dict[str, Any]]) -> None:
        for layout in (self.regie_audio_list, self.audio_page_list):
            clear_layout(layout)
            if not inputs:
                layout.addWidget(make_label("Keine Audioquellen gefunden.", "muted"))
            for item in inputs:
                name = item.get("name", "")
                kind = item.get("kind", "")
                row = QFrame()
                row.setObjectName("audioRow")
                row_layout = QVBoxLayout(row)
                row_layout.setContentsMargins(10, 8, 10, 8)
                row_layout.setSpacing(4)
                row_layout.addWidget(make_label(name, "audioName"))
                if kind:
                    row_layout.addWidget(make_label(kind, "mutedSmall"))
                mute_button = make_button("Mute umschalten", compact=True)
                mute_button.clicked.connect(lambda checked=False, n=name: self._toggle_mute(n))
                row_layout.addWidget(mute_button)
                layout.addWidget(row)
            layout.addStretch()

    def _navigate(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)
        titles = [
            ("Übersicht", "Deine zentrale Schaltzentrale für den Stream."),
            ("Live-Regie", "Szenen, Programmausgabe und Audio live kontrollieren."),
            ("Szenen", "Deine OBS-Szenen wechseln und im Blick behalten."),
            ("Audio-Mixer", "Audioquellen anzeigen und schnell stummschalten."),
            ("Einstellungen", "OBS-Verbindung und lokale StreamDex-Einstellungen."),
        ]
        self.page_title.setText(titles[index][0])
        self.page_subtitle.setText(titles[index][1])

    def _log(self, message: str) -> None:
        self.connection_detail.setText(message)
        if self.connected:
            self.connection_chip.setToolTip(message)

    def closeEvent(self, event) -> None:
        self.status_timer.stop()
        if self.client:
            self.client.close()
        event.accept()


STYLESHEET = """
QMainWindow, QWidget {
    background: #0b1020;
    color: #e8eef8;
    font-family: "Segoe UI";
    font-size: 13px;
}
#sidebar {
    background: #0d1426;
    border-right: 1px solid #1d2940;
}
#brandMark {
    color: #07131d;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #37e0bd, stop:1 #31a8ed);
    border-radius: 13px;
    font-size: 17px;
    font-weight: 900;
}
#brandTitle {
    color: #f4f7fc;
    font-size: 15px;
    font-weight: 900;
    letter-spacing: 1px;
}
#brandSub, #footerText, #sectionLabel, #statHeading, #fieldLabel {
    color: #7385a4;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 1.2px;
}
#sideDivider {
    border: 0;
    border-top: 1px solid #1d2940;
    margin-top: 12px;
    margin-bottom: 4px;
}
#navButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 9px;
    color: #9cabc2;
    text-align: left;
    padding: 12px 10px;
    font-size: 13px;
    font-weight: 600;
}
#navButton:hover {
    background: #151f34;
    color: #eef4fc;
}
#navButton:checked {
    background: #142e3b;
    color: #49e1c0;
    border: 1px solid #245a5a;
}
#roadmapCard {
    background: #121d30;
    border: 1px solid #23324b;
    border-radius: 10px;
}
#roadmapTitle {
    color: #dce8f7;
    font-weight: 750;
}
#roadmapStatus {
    color: #45d9b8;
    font-size: 11px;
    font-weight: 700;
}
#pageTitle {
    color: #f2f6fd;
    font-size: 23px;
    font-weight: 800;
}
#muted {
    color: #8594ae;
    font-size: 12px;
}
#mutedSmall {
    color: #71819b;
    font-size: 10px;
}
#statusOnline, #statusOffline, #statusBusy {
    padding: 8px 12px;
    border-radius: 8px;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: .8px;
}
#statusOnline {
    color: #55e2bf;
    background: #12392f;
    border: 1px solid #23604f;
}
#statusOffline {
    color: #f0ad79;
    background: #3a281f;
    border: 1px solid #63402c;
}
#statusBusy {
    color: #80c9ff;
    background: #172f49;
    border: 1px solid #2d5a82;
}
#panel, #statCard {
    background: #111a2c;
    border: 1px solid #202f48;
    border-radius: 13px;
}
#panelTitle {
    color: #eef4fc;
    font-size: 14px;
    font-weight: 800;
}
#hero {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #142b3b, stop:.55 #14243b, stop:1 #272044);
    border: 1px solid #2d4860;
    border-radius: 16px;
}
#eyebrow {
    color: #5de3c2;
    font-size: 10px;
    font-weight: 900;
    letter-spacing: 1.8px;
}
#heroTitle {
    color: #f5f8fe;
    font-size: 30px;
    font-weight: 900;
}
#heroDescription {
    color: #a9bad0;
    font-size: 13px;
}
#heroVisual {
    min-width: 230px;
    min-height: 170px;
    background: rgba(3, 10, 22, .45);
    border: 1px solid #33536c;
    border-radius: 13px;
}
#visualOnAir {
    color: #5de3c2;
    font-weight: 900;
    letter-spacing: 1px;
}
#visualMark {
    color: #59dfc0;
    font-size: 65px;
    font-weight: 950;
}
#visualCaption {
    color: #8ca2bc;
    font-size: 9px;
    font-weight: 900;
    letter-spacing: 2px;
}
#statHeading {
    color: #8292ac;
}
#statValue {
    color: #f5f8fe;
    font-size: 24px;
    font-weight: 900;
}
#accentButton, #actionButton {
    border-radius: 8px;
    padding: 10px 15px;
    min-height: 18px;
    font-weight: 750;
}
#accentButton {
    background: #34d6b3;
    border: 1px solid #43e6c1;
    color: #071b1a;
}
#accentButton:hover {
    background: #5de5c5;
}
#actionButton {
    background: #1a2840;
    border: 1px solid #2c3d5a;
    color: #dce7f7;
}
#actionButton:hover {
    background: #243650;
    border-color: #45627f;
}
QPushButton[compact="true"] {
    padding: 7px 10px;
    font-size: 11px;
}
#sceneButton {
    background: #17243a;
    color: #adbbcf;
    border: 1px solid #253650;
    border-radius: 8px;
    text-align: left;
    padding: 11px 10px;
    font-weight: 650;
}
#sceneButton:hover {
    background: #1f3249;
    color: #f1f6fc;
}
#sceneButton[active="true"] {
    background: #143b3a;
    border: 1px solid #2c8b7b;
    color: #65e5c4;
}
#previewScene {
    color: #6be4c6;
    font-size: 12px;
    font-weight: 800;
}
#previewCanvas {
    background: #070d18;
    color: #63748f;
    border: 1px dashed #34445f;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 700;
}
#audioRow {
    background: #17243a;
    border: 1px solid #293953;
    border-radius: 8px;
}
#audioName {
    color: #e8eff9;
    font-size: 12px;
    font-weight: 750;
}
#cleanScroll {
    background: transparent;
    border: none;
}
#cleanScroll QWidget {
    background: transparent;
}
#cleanScroll QScrollBar:vertical {
    width: 7px;
    background: transparent;
}
#cleanScroll QScrollBar::handle:vertical {
    background: #34445f;
    border-radius: 3px;
    min-height: 25px;
}
#cleanScroll QScrollBar::add-line:vertical, #cleanScroll QScrollBar::sub-line:vertical {
    height: 0;
}
QLineEdit {
    background: #0d1628;
    border: 1px solid #2a3a56;
    border-radius: 8px;
    color: #edf4fc;
    padding: 10px 12px;
    selection-background-color: #287c75;
}
QLineEdit:focus {
    border: 1px solid #41cdb0;
}
#settingsHint {
    background: #14243a;
    color: #a7bad1;
    border: 1px solid #2a425f;
    border-radius: 8px;
    padding: 12px;
}
#fieldLabel {
    color: #94a6c0;
}
"""


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("FreeSchok")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
