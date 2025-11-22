import sys

import cv2
import numpy as np
import ctypes
import sounddevice as sd
import time
import json
from pathlib import Path

from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtGui import QImage, QPixmap, QIcon
from PyQt5.QtWidgets import QApplication, QMainWindow, QLabel, QAction, QSizePolicy


win = "switchr"

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys._MEIPASS) 
    CONFIG_PATH = Path(sys.executable).with_name("config.json")
else:
    BASE_DIR = Path(__file__).resolve().parent
    CONFIG_PATH = BASE_DIR.with_name("config.json")

ICON_PATH = BASE_DIR / "icon.png"

AUDIO_OUTPUT_DEVICE = None


def load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            with CONFIG_PATH.open("r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_default_camera(index: int) -> None:
    data = {"default_camera": int(index)}
    try:
        with CONFIG_PATH.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"Could not save config: {e}")


def start_audio_loop(
    output_device=AUDIO_OUTPUT_DEVICE,
    samplerate: int = 48000,
    blocksize: int = 256,
) -> sd.Stream:

    def callback(indata, outdata, frames, time_info, status):
        if status:
            print(status, flush=True)
        outdata[:] = indata

    stream = sd.Stream(
        samplerate=samplerate,
        blocksize=blocksize,
        dtype="float32",
        channels=1,
        device=(None, output_device),
        callback=callback,
        latency="low",
    )
    stream.start()
    return stream


def enable_dark_title_bar(hwnd: int) -> None:
    DWMWA_USE_IMMERSIVE_DARK_MODE = 20
    try:
        value = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
    except Exception:
        pass


def open_camera(index: int):
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW) 

    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    cap.set(cv2.CAP_PROP_FPS, 120)

    if hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    ok, frame = cap.read()
    if not ok:
        cap.release()
        return None, None
    return cap, frame


def find_active_inputs(max_index: int = 10) -> list:
    active = []
    for i in range(max_index):
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        if hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        ok, _ = cap.read()
        cap.release()
        if ok:
            active.append(i)
    return active


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(win)
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))

        self.audio_stream = None
        self.cap = None
        self.cam_index = 0
        self.inputs = []
        self.prev_time = time.time()
        self.fps = 0.0
        self.last_frame = None
        self.show_fps = False
        self.sound_passthrough = True

        config = load_config()
        default_cam = int(config.get("default_camera", 0))


        self.inputs = find_active_inputs()
        if not self.inputs:
            raise SystemExit("No active video inputs found")


        self.cam_index = default_cam if default_cam in self.inputs else self.inputs[0]

        cap, frame = open_camera(self.cam_index)
        if cap is None:
            raise SystemExit("No camera")
        self.cap = cap
        self.last_frame = frame

        self.label = QLabel(self)
        self.label.setAlignment(Qt.AlignCenter)

        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.label.setMinimumSize(1, 1)
        self.label.setStyleSheet("background-color: black;")
        self.setCentralWidget(self.label)

        self._setup_menu()

        if self.sound_passthrough:
            try:
                self.audio_stream = start_audio_loop()
            except Exception as e:
                print(f"Could not start audio loop: {e}")

        hwnd = int(self.winId())
        enable_dark_title_bar(hwnd)

        self._update_label()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(0) 

    def _setup_menu(self) -> None:
        menubar = self.menuBar()


        file_menu = menubar.addMenu("File")
        exit_action = QAction("Exit", self)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)


        input_menu = menubar.addMenu("Input")

        set_default_action = QAction("Set current as default", self)
        set_default_action.triggered.connect(self.set_current_as_default)
        input_menu.addAction(set_default_action)

        input_menu.addSeparator()
        for idx in self.inputs:
            action = QAction(f"Input {idx}", self)
            action.setData(idx)
            action.triggered.connect(self._select_camera_action)
            input_menu.addAction(action)

        view_menu = menubar.addMenu("View")
        self.show_fps_action = QAction("Show FPS", self, checkable=True)
        self.show_fps_action.setChecked(self.show_fps)
        self.show_fps_action.triggered.connect(self.toggle_show_fps)
        view_menu.addAction(self.show_fps_action)

        self.sound_action = QAction("Sound passthrough", self, checkable=True)
        self.sound_action.setChecked(self.sound_passthrough)
        self.sound_action.triggered.connect(self.toggle_sound_passthrough)
        view_menu.addAction(self.sound_action)

        self._apply_dark_style()

    def _select_camera_action(self) -> None:
        action = self.sender()
        if not action:
            return
        index = int(action.data())
        self.switch_camera(index)

    def set_current_as_default(self) -> None:
        save_default_camera(self.cam_index)
        print(f"Saved default camera index: {self.cam_index}")

    def switch_camera(self, new_index: int) -> None:
        if new_index == self.cam_index:
            return
        new_cap, frame = open_camera(new_index)
        if new_cap is None:
            print(f"Could not open camera {new_index}")
            return
        if self.cap is not None:
            self.cap.release()
        self.cap = new_cap
        self.cam_index = new_index
        self.last_frame = frame
        self._update_label()

    def toggle_show_fps(self, checked: bool) -> None:
        self.show_fps = checked
        self._update_label()

    def toggle_sound_passthrough(self, checked: bool) -> None:
        self.sound_passthrough = checked
        if checked:
            if self.audio_stream is None:
                try:
                    self.audio_stream = start_audio_loop()
                except Exception as e:
                    print(f"Could not start audio loop: {e}")
        else:
            if self.audio_stream is not None:
                self.audio_stream.stop()
                self.audio_stream.close()
                self.audio_stream = None

    def _apply_dark_style(self) -> None:

        self.setStyleSheet(
            """
            QMainWindow {
                background-color: #000000;
            }
            QMenuBar {
                background-color: #202020;
                color: #ffffff;
            }
            QMenuBar::item {
                background: transparent;
            }
            QMenuBar::item:selected {
                background: #404040;
            }
            QMenu {
                background-color: #202020;
                color: #ffffff;
            }
            QMenu::item:selected {
                background-color: #404040;
            }
            """
        )

    def update_frame(self) -> None:
        if self.cap is None:
            return
        ret, frame = self.cap.read()
        if not ret:
            return

        now = time.time()
        dt = now - self.prev_time
        if dt > 0:
            self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt) if self.fps > 0 else 1.0 / dt
        self.prev_time = now

        self.last_frame = frame
        self._update_label()

    def _update_label(self) -> None:
        if self.last_frame is None:
            return

        frame = self.last_frame.copy()

        if self.show_fps:
            fps_text = f"{self.fps:.1f} FPS"
            font = cv2.FONT_HERSHEY_SIMPLEX
            font_scale = 0.7
            thickness = 2
            (text_w, text_h), baseline = cv2.getTextSize(
                fps_text, font, font_scale, thickness
            )
            h, w, _ = frame.shape
            tx = w - text_w - 10
            ty = 10 + text_h

            cv2.putText(
                frame,
                fps_text,
                (tx, ty),
                font,
                font_scale,
                (255, 255, 255),
                thickness,
                cv2.LINE_AA,
            )

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        bytes_per_line = ch * w
        qimg = QImage(rgb.data, w, h, bytes_per_line, QImage.Format_RGB888)
        pix = QPixmap.fromImage(qimg)
        if not self.label.size().isEmpty():
            pix = pix.scaled(
                self.label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        self.label.setPixmap(pix)

    def resizeEvent(self, event) -> None:
        self._update_label()
        super().resizeEvent(event)

    def closeEvent(self, event) -> None:
        if hasattr(self, "timer") and self.timer is not None:
            self.timer.stop()
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        if self.audio_stream is not None:
            self.audio_stream.stop()
            self.audio_stream.close()
            self.audio_stream = None
        super().closeEvent(event)


def main() -> None:
    app = QApplication(sys.argv)

    app.setWindowIcon(QIcon(str(ICON_PATH)))

    window = MainWindow()
    window.resize(1280, 720)
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()