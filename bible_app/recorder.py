"""Sermon recording with Qt Multimedia.

Audio is recorded to AAC in an .m4a file in db.recordings_dir(). On Android the app
also creates files/recording.flag while recording: RecordingWatcher (android/java,
added by p4a_hooks.py) sees it and runs RecordingService, the microphone foreground
service Android requires to keep recording with the screen off or another app open.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, Qt, QTimer, QUrl, Signal

from bible_app import db

try:
    from PySide6.QtCore import QMicrophonePermission
except ImportError:  # Qt built without permission support
    QMicrophonePermission = None


def multimedia_error(check_devices=True):
    """Why recording can't work here, or "" if it can. Android lists input devices only
    once the app may use the microphone, so check devices after asking for that."""
    try:
        from PySide6.QtMultimedia import QMediaDevices
    except ImportError as e:
        return f"Qt Multimedia is not available ({e})."
    if check_devices and not QMediaDevices.audioInputs():
        return "No microphone was found."
    return ""


def _flag_path():
    private = os.environ.get("ANDROID_PRIVATE")  # the activity's getFilesDir()
    return Path(private) / "recording.flag" if private else None


def _set_service(on):
    flag = _flag_path()
    if flag is None:
        return
    if on:
        flag.write_text("1")
    else:
        flag.unlink(missing_ok=True)


class Recorder(QObject):
    """Starts, pauses and stops one recording at a time and records it in the database."""

    changed = Signal()            # state or elapsed time changed
    failed = Signal(str)
    finished = Signal(int)        # recording id, once the file is complete

    def __init__(self, parent=None):
        super().__init__(parent)
        self._session = None
        self._input = None
        self._recorder = None
        self.rec_id = None
        self.elapsed_ms = 0
        self._pending = None      # (title, book, chapter) while waiting for permission
        self._error = ""
        # durationChanged arrives irregularly, so also read the duration twice a second.
        self._tick = QTimer(self, interval=500, timeout=self._poll)

    # ----- state -----

    @property
    def active(self):
        """True from record() until the file is finalised."""
        return self.rec_id is not None

    @property
    def paused(self):
        if not self._recorder:
            return False
        from PySide6.QtMultimedia import QMediaRecorder
        return self._recorder.recorderState() == QMediaRecorder.PausedState

    # ----- control -----

    def start(self, title, book_number, chapter):
        if self.active:
            return
        error = multimedia_error(check_devices=False)
        if error:
            self.failed.emit(error)
            return
        self._pending = (title, book_number, chapter)
        app = QCoreApplication.instance()
        if QMicrophonePermission is None:
            self._begin()
            return
        status = app.checkPermission(QMicrophonePermission())
        if status == Qt.PermissionStatus.Granted:
            self._begin()
        elif status == Qt.PermissionStatus.Denied:
            self._pending = None
            self.failed.emit("VerseLens isn't allowed to use the microphone. Allow it in Android "
                             "Settings › Apps › VerseLens › Permissions, then try again.")
        else:
            app.requestPermission(QMicrophonePermission(), self, self._permission_answered)

    def _permission_answered(self, permission):
        if permission.status() == Qt.PermissionStatus.Granted:
            self._begin()
        else:
            self._pending = None
            self.failed.emit("Recording needs permission to use the microphone.")

    def _ensure_pipeline(self):
        if self._recorder:
            return
        from PySide6.QtMultimedia import QAudioInput, QMediaCaptureSession, QMediaFormat, QMediaRecorder
        self._session = QMediaCaptureSession(self)
        self._input = QAudioInput(self)
        self._session.setAudioInput(self._input)
        self._recorder = QMediaRecorder(self)
        self._session.setRecorder(self._recorder)
        fmt = QMediaFormat(QMediaFormat.FileFormat.Mpeg4Audio)
        fmt.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        self._recorder.setMediaFormat(fmt)
        # Speech: mono at 64 kbit/s is about 29 MB an hour.
        self._recorder.setAudioChannelCount(1)
        self._recorder.setAudioBitRate(64000)
        self._recorder.setQuality(QMediaRecorder.Quality.NormalQuality)
        self._recorder.durationChanged.connect(self._duration)
        self._recorder.recorderStateChanged.connect(self._state)
        self._recorder.errorOccurred.connect(self._recorder_error)

    def _begin(self):
        title, book_number, chapter = self._pending
        self._pending = None
        error = multimedia_error()
        if error:
            self.failed.emit(error)
            return
        try:
            self._ensure_pipeline()
        except Exception as e:  # missing backend plugin and the like
            self.failed.emit(f"Recording isn't available: {e}")
            return
        name = datetime.now().strftime("sermon-%Y%m%d-%H%M%S.m4a")
        path = db.recordings_dir() / name
        self._recorder.setOutputLocation(QUrl.fromLocalFile(str(path)))
        self.rec_id = db.add_recording(name, title, book_number, chapter)
        self.elapsed_ms = 0
        self._error = ""
        _set_service(True)
        self._recorder.record()
        self._tick.start()
        self.changed.emit()

    def toggle_pause(self):
        if not self.active:
            return
        if self.paused:
            self._recorder.record()
        else:
            self._recorder.pause()

    def stop(self):
        if self.active and self._recorder:
            self._recorder.stop()

    # ----- recorder signals -----

    def _duration(self, ms):
        if int(ms) != self.elapsed_ms:
            self.elapsed_ms = int(ms)
            self.changed.emit()

    def _poll(self):
        if self._recorder:
            self._duration(self._recorder.duration())

    def _recorder_error(self, error, text):
        self._error = text or "The recording failed."
        print(f"VerseLens: recorder error {error}: {text}")

    def _state(self, state):
        from PySide6.QtMultimedia import QMediaRecorder
        if state == QMediaRecorder.StoppedState and self.active:
            rec_id, self.rec_id = self.rec_id, None
            self._tick.stop()
            self.elapsed_ms = max(self.elapsed_ms, int(self._recorder.duration()))
            _set_service(False)
            row = db.get_recording(rec_id)
            path = db.recordings_dir() / row["file_name"] if row else None
            if self._error or not path or not path.exists() or path.stat().st_size == 0:
                db.delete_recording(rec_id)
                self.failed.emit(self._error or "Nothing was recorded.")
            else:
                db.update_recording(rec_id, duration_ms=self.elapsed_ms)
                self.finished.emit(rec_id)
        self.changed.emit()

    def shutdown(self):
        """Called when the window closes: finish the file rather than leave it unplayable."""
        if self.active:
            self.stop()
        _set_service(False)
