"""Bound local waits without assuming that a gateway can cancel generation."""
from queue import Empty, Queue
import socket
from threading import Event, Lock, Thread
from time import monotonic


class Interrupted(RuntimeError):
    pass


class AnySignal:
    def __init__(self, *events):
        self.events = events

    def is_set(self):
        return any(event.is_set() for event in self.events)


class RequestControl:
    def __init__(self):
        self.interrupted = Event()
        self.lock = Lock()
        self.response = None

    def check(self):
        if self.interrupted.is_set():
            raise Interrupted()

    @staticmethod
    def shutdown(response):
        # Closing BufferedReader from another thread may block on its read lock.
        # Shut down the underlying socket instead; its owner closes the reader.
        try:
            connection = response.fp.raw._sock
        except AttributeError:
            return
        try:
            connection.shutdown(socket.SHUT_RDWR)
        except (OSError, ValueError):
            pass
        # On Windows, shutdown alone need not release an outstanding recv on a
        # makefile-owned socket. Detach its handle before closesocket so later
        # reader cleanup cannot close a handle that the OS has already reused.
        try:
            handle = connection.detach()
            if handle != -1:
                socket.close(handle)
        except (AttributeError, OSError, ValueError):
            pass

    def bind(self, response):
        with self.lock:
            self.response = response
            aborted = self.interrupted.is_set()
        if aborted:
            self.shutdown(response)
            raise Interrupted()

    def release(self, response):
        with self.lock:
            if self.response is response:
                self.response = None

    def abort(self):
        self.interrupted.set()
        with self.lock:
            response = self.response
        if response is not None:
            self.shutdown(response)


def run_controlled(operation, *, interrupt=None, stop=None, timeout=None, control=None):
    """Return completed results first; abandon a blocked local transport on pause.

    A pre-header connect cannot always be interrupted by urllib. Its daemon owns
    no job state and must check the control before emitting any later callbacks.
    A local interruption is deliberately not reported as a server cancellation.
    """
    control = control or RequestControl()
    results = Queue(maxsize=1)

    def work():
        try:
            results.put((True, operation(control)))
        except BaseException as error:
            results.put((False, error))

    if stop is not None and stop.is_set() or interrupt is not None and interrupt.is_set():
        control.abort()
        raise Interrupted()
    started = monotonic()
    Thread(target=work, name="model-transport", daemon=True).start()
    while True:
        try:
            ok, value = results.get_nowait()
        except Empty:
            if stop is not None and stop.is_set() or interrupt is not None and interrupt.is_set():
                control.abort()
                raise Interrupted()
            if timeout is not None and monotonic() - started >= timeout:
                control.abort()
                raise TimeoutError("本地等待已达到截止时间。")
            try:
                ok, value = results.get(timeout=0.05)
            except Empty:
                continue
        if ok:
            return value
        raise value


def parallel_controlled(items, operation, *, interrupt=None, stop=None):
    """Parallel public downloads, without executor threads that delay shutdown."""
    controls = [RequestControl() for _ in items]
    results = Queue()
    def work(item, control):
        try:
            results.put((item, True, operation(item, control)))
        except BaseException as error:
            results.put((item, False, error))
    for item, control in zip(items, controls):
        Thread(target=work, args=(item, control), name="public-source", daemon=True).start()
    completed = {}
    try:
        while len(completed) < len(items):
            if stop is not None and stop.is_set() or interrupt is not None and interrupt.is_set():
                raise Interrupted()
            try:
                item, ok, value = results.get(timeout=0.05)
            except Empty:
                continue
            if not ok:
                raise value
            completed[item] = value
        return completed
    finally:
        for control in controls:
            control.abort()
