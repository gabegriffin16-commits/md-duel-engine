"""The engine library (mdd.dll / libmdd.so / libmdd.dylib, include/mdd.h) behind the interface the tests use for the
program, a subprocess.Popen with text pipes, so selfplay.py / replay_check.py / parity.py can run either.

  p = libengine.start(path)   # the program (any other path) or the library (.dll / .so / .dylib)
  p.stdin.write(json + "\\n"); p.stdin.flush(); p.stdout.readline(); p.wait(10)

Each full line written runs as one mdd_send right away, in the writing thread; its output lines queue up for readline,
which blocks until one is there ("" once the engine got quit and every line was read).
"""
import ctypes
import os
import queue
import subprocess

LIB_EXT = (".dll", ".so", ".dylib")


def is_library(path):
    return path.lower().endswith(LIB_EXT)


def start(path):
    if is_library(path):
        return LibProcess(path)
    return subprocess.Popen([os.path.abspath(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)


_libs = {}


def load(path):
    """The library with mdd_* typed (loaded once per path)."""
    path = os.path.abspath(path)
    if path not in _libs:
        lib = ctypes.CDLL(path)
        lib.mdd_open.restype = ctypes.c_void_p
        lib.mdd_open.argtypes = []
        lib.mdd_send.restype = ctypes.c_int
        lib.mdd_send.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.mdd_poll.restype = ctypes.c_char_p   # copied into a bytes object right away
        lib.mdd_poll.argtypes = [ctypes.c_void_p]
        lib.mdd_close.restype = None
        lib.mdd_close.argtypes = [ctypes.c_void_p]
        lib.mdd_version.restype = ctypes.c_char_p
        lib.mdd_version.argtypes = []
        _libs[path] = lib
    return _libs[path]


class _Stdin:
    def __init__(self, owner): self.owner, self.buf = owner, ""

    def write(self, text):
        self.buf += text
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self.owner.send_line(line)
        return len(text)

    def flush(self): pass

    def close(self): pass


class _Stdout:
    def __init__(self, owner): self.owner = owner

    def readline(self):
        s = self.owner.lines.get()
        return "" if s is None else s + "\n"


class LibProcess:
    def __init__(self, path):
        self.lib = load(path)
        self.h = self.lib.mdd_open()
        if not self.h:
            raise RuntimeError("mdd_open failed")
        self.lines = queue.Queue()
        self.done = False
        self.stdin, self.stdout = _Stdin(self), _Stdout(self)
        self.returncode = None

    def send_line(self, line):
        if self.done:
            return
        quit_ = self.lib.mdd_send(self.h, line.encode("utf-8"))
        while True:
            out = self.lib.mdd_poll(self.h)
            if out is None:
                break
            self.lines.put(out.decode("utf-8"))
        if quit_:
            self.close()

    def close(self):
        if not self.done:
            self.done = True
            self.lib.mdd_close(self.h)
            self.h = None
            self.lines.put(None)
            self.returncode = 0

    def wait(self, timeout=None):
        self.close()
        return 0

    def poll(self): return self.returncode

    def kill(self): self.close()
