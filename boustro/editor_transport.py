"""Audio scheduling for the desktop editor, independent of Tk's event loop."""
import sys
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
        # Dense live arrangements can spend over 100 ms computing a section boundary.
        # Timestamp farther ahead on the private server's larger processing block.
        self.lookahead = 0.4 if getattr(self.server, "processing_block", 0) == 64 else 0.1
        super().start(count_in)
        if self.server or self.osc_output:
            self._stop.clear()
            self._worker = threading.Thread(target=self._schedule, name="boustro transport", daemon=True)
            self._worker.start()

    def _schedule(self):
        try:
            if sys.platform == "darwin":
                # This thread sends timestamped audio events. Keep its short bursts
                # responsive even when the macOS editor window is in the background.
                try:
                    import ctypes
                    set_qos = ctypes.CDLL(None).pthread_set_qos_class_self_np
                except (ImportError, AttributeError):
                    pass  # Optional on non-bundled Python builds.
                else:
                    set_qos(0x21, 0)  # QOS_CLASS_USER_INTERACTIVE
            while self.playing and not self._stop.is_set():
                with self.state_lock:
                    super().pump()
                self._stop.wait(0.003)
        except Exception as exc:
            self.playing = False
            self._error = exc
            if self.osc_output:
                self.osc_output.silence()
            if self.server and not self.server.exited:
                try:
                    self.server.silence()
                except Exception:
                    pass

    def pump(self):
        if self._error is not None:
            error, self._error = self._error, None
            raise error
        if not self.server and not self.osc_output:
            super().pump()

    def stop_worker(self):
        if self._worker is not None:
            self._stop.set()
            self._worker.join()
            self._worker = None

    def pause(self):
        self.stop_worker()
        super().pause()
