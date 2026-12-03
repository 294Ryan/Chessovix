# -*- coding: utf-8 -*-
"""safe_thread.py — Common base class for every background QThread.

Why it is needed:
  If the last Python reference to a PyQt QThread object is dropped (for example self._worker is
  set to None or replaced by the next worker) while the background thread has not really
  finished, the C++ object is destroyed right away. Qt then prints "QThread: Destroyed while
  thread is still running" and the whole program aborts (crashes).

  The most typical trigger: a worker emits its finished signal at the end of run(), and the slot
  on the main thread sets self._xxxWorker to None. Although the emit is the last line of run(),
  the thread itself has not wound down yet, so the object gets reclaimed first.

How it works:
  Every worker inherits from SafeThread. On creation it registers itself in a module-level list
  and is removed only once isFinished() is True (run() has really ended), so dropping references
  elsewhere can never reclaim a running thread. When the window closes, waitAll() can be called
  to wait for the threads to wind down within a time limit.
"""

import time

from PyQt5.QtCore import QThread

_KEEPER = []


def _prune():
    _KEEPER[:] = [t for t in _KEEPER if not t.isFinished()]


class SafeThread(QThread):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _prune()
        _KEEPER.append(self)


def waitAll(totalMs=1500):
    """Wait for all running background threads to finish within totalMs milliseconds.

    Used at shutdown. Threads are not force-terminated, to avoid hangs.
    """
    deadline = time.monotonic() + totalMs / 1000.0
    for t in list(_KEEPER):
        if t.isRunning():
            remaining = int((deadline - time.monotonic()) * 1000)
            if remaining <= 0:
                break
            t.wait(remaining)