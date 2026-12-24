"""G0 Qt feasibility trial. Not a Keypoints runtime or release qualification.

Uses the actual retained Canvas image/viewport paint path and a disposable sparse
point/edge overlay, with isolated synthetic coordinates and history snapshots.
No workspace, policy, approval, schema preset or dataset mutations.
"""
import argparse
import hashlib
import json
import math
import os
import platform
import resource
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def p95(values):
    return round(sorted(values)[math.ceil(.95 * len(values)) - 1], 3)


def trial(width, height, case):
    import psutil
    from PySide6 import __version__ as qt_version
    from PySide6.QtCore import QLineF, QPoint, QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF, QTransform
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from backend.studio.training_class_mapping import canonical
    from desktop.app import Canvas

    def make_payload(count, slots):
        return {"schemaVersion": "G0_DESIGN_ONLY",
                "baseRevisionContentSha256": "a" * 64,
                "instances": [{
                    "instanceId": f"{i:0128d}", "definitionSha256": "b" * 64,
                    "regionRole": "BBOX_SUPPORT_ONLY",
                    "points": [{"id": f"{j:064d}", "state": "VISIBLE",
                                "xy": [5000., 3000.] if i == j == 0 else
                                [100. + ((i * slots + j) % 100) * 95.25,
                                 100. + ((i * slots + j) // 100) * 50.125]}
                               for j in range(slots)]}
                    for i in range(count)]}

    def validate_budget(payload, edges, raw=None):
        entries = payload["instances"]
        point_count = sum(len(e["points"]) for e in entries)
        assert len(entries) <= 200 and all(len(e["points"]) <= 512 for e in entries)
        assert point_count <= 4096 and len(edges) <= 8192
        assert len(canonical(payload) if raw is None else raw) <= 1048576
        assert len(set(edges)) == len(edges)

    class Probe(Canvas):
        def __init__(self):
            super().__init__()
            self.payload = None
            self.edges = []
            self.start = None
            self.preview = None
            self.history = []
            self.paint_ms = []
            self.base_ms = []
            self.overlay_ms = []
            self.geometry_cache = None
            self.current_bytes = None
            self.incident = []

        def transform(self):
            r = self.image_rect()
            sx, sy = r.width() / self.image.width(), r.height() / self.image.height()
            return QTransform(sx, 0, 0, sy, r.left() + sx / 2, r.top() + sy / 2)

        def points(self):
            return [QPointF(*p["xy"]) for e in self.payload["instances"] for p in e["points"]]

        def geometry(self):
            if self.geometry_cache is None:
                points = QPolygonF(self.points())
                lines = [QLineF(points[a], points[b]) for a, b in self.edges]
                self.geometry_cache = points, lines
            return self.geometry_cache

        def paintEvent(self, event):
            t = time.perf_counter()
            super().paintEvent(event)
            base_end = time.perf_counter()
            if self.payload is not None:
                mapped, lines = self.geometry()
                if self.preview is not None:
                    mapped = QPolygonF(mapped)
                    mapped[0] = QPointF(*self.preview)
                    lines = list(lines)
                    for i in self.incident:
                        a, b = self.edges[i]
                        lines[i] = QLineF(mapped[a], mapped[b])
                painter = QPainter(self)
                try:
                    painter.setWorldTransform(self.transform())
                    pen = QPen(QColor("#80c7fa"), 1)
                    pen.setCosmetic(True)
                    painter.setPen(pen)
                    painter.drawLines(lines)
                    pen = QPen(QColor("#ffdf69"), 3)
                    pen.setCosmetic(True)
                    painter.setPen(pen)
                    painter.drawPoints(mapped)
                finally:
                    painter.end()
            finish = time.perf_counter()
            self.base_ms.append((base_end - t) * 1000)
            self.overlay_ms.append((finish - base_end) * 1000)
            self.paint_ms.append((finish - t) * 1000)

        def mousePressEvent(self, event):
            # Design-only candidate: select nearest slot through viewport mapping.
            pos = event.position()
            points, _ = self.geometry()
            mapped = self.transform().map(points)
            hit = min(range(len(mapped)), key=lambda i:
                      (mapped[i].x() - pos.x()) ** 2 + (mapped[i].y() - pos.y()) ** 2)
            if hit == 0 and (mapped[hit] - pos).manhattanLength() <= 6:
                self.start = self.current_bytes
                self.repaint()

        def mouseMoveEvent(self, event):
            if self.start is not None:
                xy = self.raw_image_point(event.position())
                self.preview = [xy[0] - .5, xy[1] - .5]
                self.repaint()

        def mouseReleaseEvent(self, event):
            if self.start is not None and self.preview is not None:
                x, y = self.preview
                if 0 <= x <= self.image.width() - 1 and 0 <= y <= self.image.height() - 1:
                    self.payload["instances"][0]["points"][0]["xy"] = self.preview
                    raw = canonical(self.payload)
                    validate_budget(self.payload, self.edges, raw)
                    if raw != self.start:
                        if self.geometry_cache is not None:
                            mapped, lines = self.geometry_cache
                            mapped[0] = QPointF(x, y)
                            for i in self.incident:
                                a, b = self.edges[i]
                                lines[i] = QLineF(mapped[a], mapped[b])
                        self.history.append(self.start)
                        self.history = self.history[-50:]
                        self.current_bytes = raw
            self.start = self.preview = None
            self.repaint()

    app = QApplication.instance() or QApplication([])
    canvas = Probe()
    canvas.resize(width, height)
    canvas.show()
    # Actual Canvas boundary transform and separate pixel-center inverse.
    coordinate_cases = 0
    for w, h in [(1, 1), (7, 3), (10000, 6000)]:
        image = QImage(w, h, QImage.Format.Format_RGB32)
        assert not image.isNull()
        image.fill(0xff203040)
        canvas._install_asset_image(image, [])
        for zoom in (1., 2., 4.):
            canvas.zoom = zoom
            canvas.pan = QPointF(13, -9)
            for x, y in [(0., 0.), (w - 1., h - 1.), ((w - 1) / 3, (h - 1) / 3)]:
                screen = canvas.map_point((x + .5, y + .5))
                actual = canvas.raw_image_point(screen)
                q = canvas.transform().map(QPointF(x, y))
                assert abs(screen.x() - q.x()) < 1e-8 and abs(screen.y() - q.y()) < 1e-8
                assert abs(actual[0] - .5 - x) < 1e-8 and abs(actual[1] - .5 - y) < 1e-8
                coordinate_cases += 1
    canvas.reset_view()
    app.processEvents()
    canvas.repaint()
    before = psutil.Process().memory_info().rss
    high_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    count, slots = (8, 512) if case == "slots" else (16, 256)
    canvas.payload = make_payload(count, slots)
    for i in range(count):
        # Synthetic topology: 512 unique undirected edges per instance.
        for j in range(512):
            a, b = j % slots, (j % slots + 1 + j // slots) % slots
            canvas.edges.append(tuple(sorted((i * slots + a, i * slots + b))))
    canvas.incident = [i for i, edge in enumerate(canvas.edges) if 0 in edge]
    validate_budget(canvas.payload, canvas.edges)
    canvas.current_bytes = canonical(canvas.payload)
    rejected = 0
    for bad in (make_payload(9, 512), make_payload(1, 513), make_payload(201, 1)):
        try:
            validate_budget(bad, [])
        except AssertionError:
            rejected += 1
        else:
            raise AssertionError("over-budget payload accepted")
    canvas.repaint()
    canvas.paint_ms.clear()
    canvas.base_ms.clear()
    canvas.overlay_ms.clear()
    origin = canvas.transform().map(QPointF(5000, 3000)).toPoint()
    targets = [origin, origin + QPoint(4, 0)]
    input_ms = []
    for i in range(50):
        start = canvas.transform().map(QPointF(*canvas.payload["instances"][0]["points"][0]["xy"])).toPoint()
        begin = time.perf_counter()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start, delay=0)
        assert canvas.start is not None
        QTest.mouseMove(canvas, targets[1 - i % 2], delay=0)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=targets[1 - i % 2], delay=0)
        app.processEvents()
        assert canvas.start is None and len(canvas.history) == i + 1
        input_ms.append((time.perf_counter() - begin) * 1000)
    drag_paint = p95(canvas.paint_ms)
    drag_base, drag_overlay = p95(canvas.base_ms), p95(canvas.overlay_ms)
    history_bytes = sum(map(len, canvas.history))
    final = canonical(canvas.payload)
    assert canvas.current_bytes == final
    prior = canvas.history[-1]
    canvas.geometry_cache = None
    canvas.payload = json.loads(prior)
    assert canonical(canvas.payload) == prior
    canvas.geometry_cache = None
    canvas.payload = json.loads(final)
    assert canonical(canvas.payload) == final
    canvas.paint_ms.clear()
    canvas.base_ms.clear()
    canvas.overlay_ms.clear()
    for i in range(50):
        canvas.zoom = 1 + (i % 4) * .25
        canvas.pan = QPointF(i % 3 * 5, i % 5 * 3)
        canvas.repaint()
    pan_paint = p95(canvas.paint_ms)
    pan_base, pan_overlay = p95(canvas.base_ms), p95(canvas.overlay_ms)
    worst_pan = max(zip(canvas.paint_ms, canvas.base_ms, canvas.overlay_ms))
    high_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    report = {
        "scope": "G0 design-only overlay on actual Canvas; synthetic; offscreen Linux",
        "sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "qt": qt_version, "platform": platform.platform(),
        "hostRamBytes": psutil.virtual_memory().total, "viewport": [width, height],
        "dpr": canvas.devicePixelRatioF(), "case": case, "sourcePixels": 60000000,
        "slots": count * slots, "edges": len(canvas.edges), "coordinateCases": coordinate_cases,
        "budgetRejections": rejected, "payloadBytes": len(final),
        "payloadSha256": hashlib.sha256(final).hexdigest(),
        "historyCanonicalBytes": history_bytes, "historyEntries": len(canvas.history),
        "actualCanvasDisplayCacheBytes": canvas._display_cache_bytes(),
        "dragPaintP95Ms": drag_paint, "panPaintP95Ms": pan_paint,
        "fullGestureP95Ms": p95(input_ms), "gestureSamples": len(input_ms),
        "dragBaseP95Ms": drag_base, "dragOverlayP95Ms": drag_overlay,
        "panBaseP95Ms": pan_base, "panOverlayP95Ms": pan_overlay,
        "worstPanPaintBaseOverlayMs": list(worst_pan), "panSamples": len(canvas.paint_ms),
        "baselineRssBytes": before, "peakProcessRssBytes": high_after,
        "peakMinusBaselineBytes": max(0, high_after - before),
        "priorProcessHighWaterBytes": high_before,
    }
    report["observedTargetsMet"] = (
        drag_paint <= 33 and pan_paint <= 33 and p95(input_ms) <= 100
        and history_bytes <= 256 * 1024**2
        and report["actualCanvasDisplayCacheBytes"] <= 512 * 1024**2
        and report["peakMinusBaselineBytes"] <= 768 * 1024**2
    )
    print(json.dumps(report, sort_keys=True))
    canvas.close()
    return report["observedTargetsMet"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--viewport", choices=("1280x800", "1440x900"), default="1440x900")
    parser.add_argument("--case", choices=("slots", "edges"), default="slots")
    args = parser.parse_args()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.exit(0 if trial(*map(int, args.viewport.split("x")), args.case) else 1)
