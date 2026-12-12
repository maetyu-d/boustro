"""Audio scheduling for the desktop editor, independent of Tk's event loop."""
import threading

from .server import Transport


class EditorTransport(Transport):
    def __init__(self, engine, server=None):
        super().__init__(engine, server)
        self.state_lock = threading.RLock()
        self._stop = threading.Event()
        self._worker = None
        self._error = None

    def start(self, count_in=0):
        self.stop_worker()
        self._error = None
        super().start(count_in)
        if self.server:
            self._stop.clear()
            self._worker = threading.Thread(target=self._schedule, name="boustro transport", daemon=True)
            self._worker.start()

    def _schedule(self):
        try:
            while self.playing and not self._stop.is_set():
                with self.state_lock:
                    super().pump()
                self._stop.wait(0.003)
        except Exception as exc:
            self.playing = False
            self._error = exc
            if self.server and not self.server.exited:
                try:
                    self.server.silence()
                except Exception:
                    pass

    def pump(self):
        if self._error is not None:
            error, self._error = self._error, None
            raise error
        if not self.server:
            super().pump()

    def stop_worker(self):
        if self._worker is not None:
            self._stop.set()
            self._worker.join()
            self._worker = None

    def pause(self):
        self.stop_worker()
        super().pause()
