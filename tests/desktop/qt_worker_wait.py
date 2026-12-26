"""Pump the real Qt event loop while allowing Python worker threads to run."""

def worker_tick(milliseconds=10):
    # PySide6 QTest.qWait can retain the GIL during its wait. Repeated use
    # in a worker polling loop starves the Python QThread, unlike app.exec().
    # A bounded nested event loop dispatches queued signals/timers and releases
    # the GIL; callers retain their original timeout and terminal assertions.
    from PySide6.QtCore import QEventLoop, QTimer, Qt

    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.setTimerType(Qt.TimerType.PreciseTimer)
    timer.timeout.connect(loop.quit)
    timer.start(milliseconds)
    loop.exec()
