"""Professional polygon editor: canonical geometry and local guard regression."""
import copy
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from backend.studio.geometry import GeometryError
from desktop.app import Canvas


@pytest.fixture
def canvas():
    app = QApplication.instance() or QApplication([])
    widget = Canvas()
    widget.resize(800, 600)
    widget.image = QImage(600, 400, QImage.Format.Format_RGB32)
    widget.objects = [{"id":"p","categoryId":"class-1","points":[[100.,100.],[300.,100.],[300.,250.],[100.,250.]]}]
    widget.selected_index = 0
    widget.set_tool("MOVE")
    yield widget
    widget.close()


@pytest.mark.parametrize("operation", ["move", "insert", "delete"])
def test_vertex_edit_normalization_isolates_source_and_history(canvas, operation):
    from backend.studio.geometry import validate_objects

    original = canvas.objects
    before = copy.deepcopy(original)
    source = original[0]["points"]
    candidate = [90., 90.] if operation == "move" else [200., 100.]
    if operation == "move":
        canvas.move_vertex(0, candidate)
    elif operation == "insert":
        canvas.insert_vertex(0, candidate)
    else:
        canvas.delete_vertex(0)

    assert original == before
    assert len(canvas._undo) == 1
    assert canvas._undo[-1][0] == before
    expected = copy.deepcopy(before)
    if operation == "move":
        expected[0]["points"][0] = candidate.copy()
    elif operation == "insert":
        expected[0]["points"].insert(1, candidate.copy())
    else:
        expected[0]["points"].pop(0)
    assert canvas.objects == validate_objects(expected, 600, 400, canvas.categories)
    after = copy.deepcopy(canvas.objects)
    assert all(point is not old for point in canvas.objects[0]["points"] for old in source)
    candidate[0] = -999
    assert canvas.objects == after
    canvas.undo()
    assert canvas.objects == before
    canvas.redo()
    assert canvas.objects == after


def test_validate_objects_normalizes_without_mutating_input(canvas):
    from backend.studio.geometry import validate_objects

    original = canvas.objects
    before = copy.deepcopy(original)
    normalized = validate_objects(original, 600, 400, canvas.categories)
    assert original == before
    assert normalized == before
    normalized[0]["points"][0][0] = 42
    assert original == before


def test_projection_translation_and_undo(canvas):
    original = copy.deepcopy(canvas.objects)
    edge = canvas.edge_projection(canvas.map_point([200,100]))
    assert edge[0] == 0 and edge[1] == pytest.approx([200,100])
    canvas.insert_vertex(*edge)
    assert len(canvas.objects[0]["points"]) == 5
    canvas.undo()
    assert canvas.objects == original
    points = canvas.translated_points([200,150],[900,900],original[0]["points"])
    assert max(p[0] for p in points) == 600
    assert max(p[1] for p in points) == 400
    assert points[1][0]-points[0][0] == 200
    canvas.edit_vertices(points)
    canvas.undo()
    assert canvas.objects == original


def test_protected_and_invalid_geometry(canvas):
    original = copy.deepcopy(canvas.objects)
    canvas.locked_objects.add("p")
    assert not canvas.can_insert_midpoints()
    with pytest.raises(ValueError):
        canvas.move_vertex(0,[90,90])
    canvas.remove_object(0)
    assert canvas.objects == original
    canvas.locked_objects.clear()
    canvas.hidden_objects.add("p")
    assert not canvas.can_insert_midpoints()
    canvas.hidden_objects.clear()
    invalid = [[100,100],[300,250],[300,100],[100,250]]
    assert canvas.preview_geometry(invalid)
    with pytest.raises(GeometryError):
        canvas.edit_vertices(invalid)
    assert canvas.objects == original and not canvas.can_undo()
    canvas.focus_object()
    assert canvas.zoom >= 1


def test_actual_mouse_edge_delete_and_translation(canvas):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    canvas.show()
    canvas.list_polygon_edit = True
    QApplication.processEvents()
    original = copy.deepcopy(canvas.objects)
    edge = canvas.map_point([200,100]).toPoint()
    QTest.mouseMove(canvas, edge)
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=edge)
    assert len(canvas.objects[0]["points"]) == 5
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=edge)
    assert canvas.vertex_index == 1
    QTest.keyClick(canvas, Qt.Key.Key_Delete)
    assert canvas.objects == original
    origin = canvas.map_point([200,175]).toPoint()
    target = canvas.map_point([240,195]).toPoint()
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=origin)
    QTest.mouseMove(canvas, target, 20)
    assert canvas.objects == original
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=target)
    assert canvas.objects != original
    for a,b in zip(original[0]["points"], canvas.objects[0]["points"]):
        assert b[0]-a[0] == pytest.approx(40, abs=2)
        assert b[1]-a[1] == pytest.approx(20, abs=2)
    canvas.undo()
    assert canvas.objects == original


def test_selection_identity_and_hidden_history(canvas):
    canvas.set_overlay("POLYGON", 0)
    canvas.list_polygon_edit = True
    other = {"id":"other","categoryId":"class-1","points":[[350.,100.],[450.,100.],[450.,200.]]}
    canvas.objects.insert(0, other)
    canvas.set_overlay("POLYGON", 0)
    assert canvas.selected_object_id == "other"
    assert canvas.list_polygon_edit is False
    canvas.set_overlay("POLYGON", 1)
    canvas.move_vertex(0,[90,90])
    canvas.hidden_objects.add("p")
    assert not canvas.can_undo()
    canvas.hidden_objects.clear()
    assert canvas.can_undo()


def test_noop_and_gesture_mutation_guards(canvas):
    original = copy.deepcopy(canvas.objects)
    canvas.edit_vertices(copy.deepcopy(original[0]["points"]))
    assert not canvas.can_undo()
    canvas.translation = ([200,150], "p", copy.deepcopy(original[0]["points"]))
    assert not canvas.can_undo()
    with pytest.raises(ValueError):
        canvas.delete_vertex(0)
    canvas.remove_object(0)
    assert canvas.objects == original
    canvas.zoom = 2
    canvas.reset_view()
    assert canvas.zoom == 2
    canvas.cancel_pending()
    assert not canvas.geometry_gesture_active()
    canvas.reset_view()
    assert canvas.zoom == 1


def test_nonpolygon_overlay_leaves_edit_mode(canvas):
    canvas.set_overlay("POLYGON", 0)
    canvas.list_polygon_edit = True
    canvas.set_overlay("MASK", 0)
    assert canvas.list_polygon_edit is False
    assert canvas.mask_preview.isNull() is False


@pytest.mark.parametrize("zoom,pan", [(1,(0,0)),(2,(31,-20)),(4,(-40,30)),(8,(80,-60)),(16,(-100,90))])
def test_canonical_coordinate_matrix(canvas, zoom, pan):
    canvas.zoom = zoom
    canvas.pan = QPointF(*pan)
    for point in [(0,0),(100.25,125.75),(300,200),(600,400)]:
        assert canvas.canonical_point(canvas.map_point(point)) == pytest.approx(point, abs=1e-9)
    before = copy.deepcopy(canvas.objects)
    edge = canvas.edge_projection(canvas.map_point([200,100]))
    assert edge[1] == pytest.approx([200,100])
    canvas.insert_vertex(*edge)
    canvas.undo()
    assert canvas.objects == before


@pytest.mark.parametrize("flag", ["hidden_objects","locked_objects"])
def test_protection_mutation_matrix(canvas, flag):
    before = copy.deepcopy(canvas.objects)
    getattr(canvas,flag).add("p")
    for action in (lambda:canvas.move_vertex(0,[90,90]),
                   lambda:canvas.insert_vertex(0,[200,100]),
                   lambda:canvas.delete_vertex(0),
                   lambda:canvas.insert_all_midpoints(),
                   lambda:canvas.paint_stroke([[150,150]]),
                   lambda:canvas.paint_stroke([[150,150]],erase=True)):
        with pytest.raises(ValueError):
            action()
        assert canvas.objects == before
    canvas.remove_object(0)
    assert canvas.objects == before and not canvas.can_undo()
    getattr(canvas,flag).clear()
    canvas.move_vertex(0,[90,90])
    assert canvas.objects != before
    getattr(canvas,flag).add("p")
    assert not canvas.can_undo()
    getattr(canvas,flag).clear()
    canvas.undo()
    assert canvas.objects == before
    getattr(canvas,flag).add("p")
    assert not canvas.can_redo()
    getattr(canvas,flag).clear()
    canvas.redo()
    assert canvas.objects != before


def test_actual_invalid_drag_and_other_object_isolation(canvas):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    canvas.objects.append({"id":"other","categoryId":"class-1","points":[[400.,100.],[500.,100.],[500.,200.],[400.,200.]]})
    canvas.set_overlay("POLYGON",0)
    canvas.list_polygon_edit = True
    canvas.show()
    QApplication.processEvents()
    before = copy.deepcopy(canvas.objects)
    errors = []
    canvas.editFailed = lambda exc: errors.append(str(exc))
    QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=canvas.map_point([400,100]).toPoint())
    assert canvas.objects == before and canvas.selected_index == 0
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=canvas.map_point([100,100]).toPoint())
    end = canvas.map_point([350,200]).toPoint()
    QTest.mouseMove(canvas,end,20)
    assert canvas.objects == before
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
    assert errors and canvas.objects == before and not canvas.can_undo()
    assert not canvas.geometry_gesture_active() and not canvas.preview_error


@pytest.mark.parametrize("level",[2,4,8,16])
def test_magnifier_pixel_alignment(canvas,level):
    canvas.magnifier=level
    for x,y in [(0,0),(123.7,145.2),(600,400)]:
        r=canvas.magnifier_source(x,y)
        assert r.x()==int(r.x()) and r.y()==int(r.y())
        assert r.width()*level == 128 and r.height()*level == 128
        assert 0<=r.left()<=r.right()<=600 and 0<=r.top()<=r.bottom()<=400
    canvas.cursor_point=canvas.map_point([100,100])
    canvas.grab()


def test_coco_semantic_before_after(canvas):
    import numpy as np
    from pycocotools import mask as coco_mask
    from backend.studio.geometry import coco_stats
    def raster():
        return coco_mask.decode(coco_stats(canvas.objects[0],600,400)["rle"])
    initial=raster()
    canvas.insert_vertex(0,[200,100])
    assert np.array_equal(initial,raster())
    canvas.delete_vertex(1)
    assert np.array_equal(initial,raster())
    before=copy.deepcopy(canvas.objects)
    canvas.edit_vertices(canvas.translated_points([200,175],[220,185],before[0]["points"]))
    expected=np.zeros_like(initial)
    expected[10:,20:]=initial[:-10,:-20]
    assert np.array_equal(expected,raster())
    canvas.undo()
    assert canvas.objects==before and np.array_equal(initial,raster())
    canvas.redo()
    assert np.array_equal(expected,raster())


def test_5000_vertex_kernel_benchmark(canvas,record_property):
    import math
    import time
    from backend.studio.geometry import validate_objects
    points=[[300+140*math.cos(i*2*math.pi/5000),200+140*math.sin(i*2*math.pi/5000)] for i in range(5000)]
    canvas.objects[0]["points"]=points
    assert not canvas.can_insert_midpoints()
    timings=[]
    for _ in range(12):
        start=time.perf_counter()
        assert not canvas.preview_geometry(points)
        candidate=canvas.translated_points([300,200],[305,205],points)
        assert len(validate_objects([dict(canvas.objects[0],points=candidate)],600,400))==1
        timings.append((time.perf_counter()-start)*1000)
    p95=sorted(timings)[math.ceil(.95*len(timings))-1]
    record_property("vertices",5000)
    record_property("kernel_p95_ms",round(p95,3))
    assert p95<500, f"5000-vertex kernel p95 {p95:.1f} ms exceeds provisional CI budget"

@pytest.mark.parametrize("gesture",["vertex","translation"])
@pytest.mark.parametrize("cancel",["explicit","focus","overlay","ungrab"])
def test_geometry_capture_cancel_preserves_history(canvas,gesture,cancel):
    """Characterize existing cancellation, including a late mouse release."""
    from PySide6.QtCore import QEvent,Qt
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtTest import QTest

    canvas.show()
    QApplication.processEvents()
    canvas.set_overlay("POLYGON",0)
    canvas.set_tool("MOVE")
    canvas.list_polygon_edit=True
    # Keep both a completed history entry and a redo entry. Cancellation must
    # not merely leave the objects intact while destroying either history.
    canvas.move_vertex(0,[90,90])
    canvas.move_vertex(0,[80,80])
    canvas.undo()
    assert canvas.can_undo() and canvas.can_redo()
    before=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo))
    changed=[]
    canvas.changed.connect(lambda:changed.append(True))
    start=canvas.map_point(canvas.objects[0]["points"][0] if gesture=="vertex" else [200,175]).toPoint()
    end=canvas.map_point([70,80] if gesture=="vertex" else [240,195]).toPoint()
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=start)
    QTest.mouseMove(canvas,end,20)
    assert canvas.geometry_gesture_active()
    assert (canvas._vertex_drag is not None)==(gesture=="vertex")
    assert (canvas.translation is not None)==(gesture=="translation")
    assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before
    assert not changed
    assert not canvas.can_undo() and not canvas.can_redo()
    with pytest.raises(ValueError):
        canvas.set_tool("BOX")
    canvas.undo()
    canvas.redo()
    canvas.remove_object(0)
    assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before
    if cancel=="explicit":
        canvas.cancel_geometry_gesture()
    elif cancel=="focus":
        QApplication.sendEvent(canvas,QFocusEvent(QEvent.Type.FocusOut))
    elif cancel=="ungrab":
        QApplication.sendEvent(canvas,QEvent(QEvent.Type.UngrabMouse))
    else:
        canvas.set_overlay("MASK",0)
    assert not canvas.geometry_gesture_active()
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
    assert not canvas.geometry_gesture_active()
    assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before
    assert not changed


@pytest.mark.parametrize("gesture",["vertex","translation"])
def test_geometry_capture_commit_one_history_one_signal(canvas,gesture):
    """Real pointer capture must not publish geometry until release."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    canvas.show()
    QApplication.processEvents()
    canvas.set_overlay("POLYGON",0)
    canvas.set_tool("MOVE")
    canvas.list_polygon_edit=True
    original=copy.deepcopy(canvas.objects)
    before_mask=copy.deepcopy(canvas.mask_operation)
    changed=[]
    canvas.changed.connect(lambda:changed.append(True))
    start=canvas.map_point(original[0]["points"][0] if gesture=="vertex" else [200,175]).toPoint()
    end=canvas.map_point([80,90] if gesture=="vertex" else [240,195]).toPoint()
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=start)
    QTest.mouseMove(canvas,end,20)
    assert canvas.geometry_gesture_active()
    assert canvas.objects==original and not canvas._undo and not changed
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
    assert not canvas.geometry_gesture_active()
    committed=copy.deepcopy(canvas.objects)
    assert committed!=original and len(canvas._undo)==1 and not canvas._redo
    assert canvas.mask_operation==before_mask and changed==[True]
    # A duplicate release must not create a second commit.
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
    assert canvas.objects==committed and len(canvas._undo)==1 and changed==[True]
    canvas.undo()
    assert canvas.objects==original and canvas.mask_operation==before_mask
    canvas.redo()
    assert canvas.objects==committed and canvas.mask_operation==before_mask
    assert len(canvas._undo)==1 and changed==[True,True,True]

@pytest.mark.parametrize("erase,point",[(False,[200,175]),(True,[20,20])])
def test_pixel_noop_preserves_polygon_and_redo(canvas,erase,point):
    canvas.brush_radius=4
    # Create and undo an unrelated vertex edit; a pixel no-op must not clear
    # redo or replace the original Polygon with an equivalent RLE.
    canvas.move_vertex(0,[90,100])
    canvas.undo()
    before=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo))
    assert canvas._redo
    changes=[]
    canvas.changed.connect(lambda:changes.append(True))
    canvas.paint_stroke([point],erase=erase)
    assert (canvas.objects,canvas.mask_operation,canvas._undo,canvas._redo,canvas._pending_redo)==before
    assert not changes
    canvas.redo()
    assert canvas.objects[0]["points"][0]==[90,100]
    assert changes==[True]

def test_unified_draft_claim_invalidation_and_history(canvas):
    original=copy.deepcopy(canvas.objects)
    claim={"p":{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
    canvas.geometry_intent=copy.deepcopy(claim)
    canvas.move_vertex(0,[90,100])
    assert canvas.geometry_intent=={} and len(canvas._undo)==1
    canvas.undo()
    assert canvas.objects==original and canvas.geometry_intent==claim
    canvas.redo()
    assert canvas.geometry_intent=={}
    canvas.undo()
    canvas.remove_object(0)
    assert canvas.objects==[] and canvas.geometry_intent=={}
    canvas.undo()
    assert canvas.objects==original and canvas.geometry_intent==claim
    before=copy.deepcopy((canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo))
    assert canvas._commit_draft(copy.deepcopy(canvas.objects)) is False
    assert (canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo)==before


def test_history_byte_preflight_rejects_without_mutation(canvas,monkeypatch):
    canvas.move_vertex(0,[90,100])
    canvas.undo()
    original=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas.geometry_intent,
                            canvas._undo,canvas._redo,canvas._pending_redo))
    # Exercise the same production preflight with a small deterministic cap.
    monkeypatch.setattr(canvas,"HISTORY_BYTE_LIMIT",1)
    events=[]
    canvas.changed.connect(lambda:events.append("changed"))
    with pytest.raises(ValueError,match="256 MiB"):
        canvas.move_vertex(0,[80,100])
    assert (canvas.objects,canvas.mask_operation,canvas.geometry_intent,
            canvas._undo,canvas._redo,canvas._pending_redo)==original
    assert not events
    blocked=[]
    canvas.editBlocked.connect(blocked.append)
    canvas.redo()
    assert blocked and not events
    assert (canvas.objects,canvas.mask_operation,canvas.geometry_intent,
            canvas._undo,canvas._redo,canvas._pending_redo)==original


def test_history_bytes_bound_every_reachable_position(canvas,monkeypatch):
    from backend.studio.training_class_mapping import canonical
    original=copy.deepcopy(canvas.objects)
    old_size=canvas._history_size(canvas._history_state())
    assert old_size==len(canonical(canvas._history_state()))
    candidate=copy.deepcopy(original)
    candidate[0]["points"][0]=[90.,100.]
    next_size=canvas._history_size((candidate,None,{}))
    monkeypatch.setattr(canvas,"HISTORY_BYTE_LIMIT",max(old_size,next_size))
    assert canvas._commit_draft(candidate)
    assert sum(entry[3] for entry in canvas._undo+canvas._redo)<=canvas.HISTORY_BYTE_LIMIT
    before=copy.deepcopy((canvas.objects,canvas._undo,canvas._redo))
    another=copy.deepcopy(candidate)
    another[0]["points"][0]=[80.,100.]
    with pytest.raises(ValueError,match="256 MiB"):
        canvas._commit_draft(another)
    assert (canvas.objects,canvas._undo,canvas._redo)==before
    canvas.undo()
    assert canvas.objects==original
    canvas.redo()
    assert canvas.objects==candidate


@pytest.mark.parametrize("mode",["MASK","COMBINED","DIFF","ALL_MASKS"])
def test_overlay_byte_preflight_before_decode(canvas,monkeypatch,mode):
    import desktop.app as module
    original=copy.deepcopy((canvas.objects,canvas.mask_operation,canvas.geometry_intent,
                            canvas._undo,canvas._redo))
    monkeypatch.setattr(canvas,"OVERLAY_BYTE_LIMIT",1)
    def forbidden(*args,**kwargs):
        pytest.fail("raster allocation entered before budget preflight")
    monkeypatch.setattr(module,"coco_stats",forbidden)
    with pytest.raises(ValueError,match="512 MiB"):
        canvas.set_overlay(mode,0)
    assert canvas.overlay_mode=="POLYGON" and canvas.mask_preview.isNull()
    assert (canvas.objects,canvas.mask_operation,canvas.geometry_intent,
            canvas._undo,canvas._redo)==original


def test_actual_canvas_draw_intent_and_unified_history(canvas):
    canvas.intent_enabled=True
    canvas.set_tool("DRAW")
    canvas.pending=[[10.,10.],[40.,10.],[40.,40.],[10.,40.]]
    canvas.finish_polygon()
    identifier=canvas.objects[-1]["id"]
    assert canvas.geometry_intent=={identifier:{"intent":"REGION_CONTOUR","sourceTool":"DRAW"}}
    canvas.undo()
    assert identifier not in canvas.geometry_intent
    canvas.redo()
    assert canvas.geometry_intent[identifier]["sourceTool"]=="DRAW"


def test_overlay_budget_includes_retained_ai_buffer(canvas,monkeypatch):
    import desktop.app as module
    canvas.ai_preview=QImage(600,400,QImage.Format.Format_Indexed8)
    w,h=canvas.image.width(),canvas.image.height()
    monkeypatch.setattr(canvas,"OVERLAY_BYTE_LIMIT",4*w*h)
    monkeypatch.setattr(module,"coco_stats",lambda *a,**k:pytest.fail("Decode before combined overlay preflight"))
    with pytest.raises(ValueError,match="512 MiB"):
        canvas.set_overlay("MASK",0)
    assert canvas.mask_preview.isNull() and not canvas.ai_preview.isNull()


def test_display_cache_preserves_source_pixels_and_invalidates_view(canvas,monkeypatch):
    from PySide6.QtGui import QColor
    canvas.image=QImage(2400,1600,QImage.Format.Format_RGB32)
    canvas.image.fill(QColor("#305070"))
    canvas.overlays_visible=False
    canvas.show()
    app=QApplication.instance()
    app.processEvents()
    first=canvas.grab().toImage()
    cached=canvas._paint_cache["source"][1]
    assert canvas.grab().toImage()==first
    assert canvas._paint_cache["source"][1] is cached
    # Same Qt drawing operation on the uncached path, opaque source.
    with monkeypatch.context() as uncached:
        uncached.setattr(canvas,"PAINT_CACHE_BYTES",0)
        canvas._paint_cache.clear()
        assert canvas.grab().toImage()==first
    canvas.grab()
    cached=canvas._paint_cache["source"][1]
    before=canvas.map_point([100.,100.])
    canvas.pan=QPointF(13.,-9.)
    canvas.grab()
    assert canvas._paint_cache["source"][1] is not cached
    assert canvas.map_point([100.,100.])==before+QPointF(13.,-9.)
    cached=canvas._paint_cache["source"][1]
    canvas.image.fill(QColor("#703050"))
    changed=canvas.grab().toImage()
    assert canvas._paint_cache["source"][1] is not cached
    assert changed!=first
    canvas._install_asset_image(canvas.image,[])
    assert not canvas._paint_cache


@pytest.mark.parametrize("pan",[(0.,0.),(13.25,-9.75),(-650.,0.)])
def test_dense_vertex_cache_fits_retina_budget_and_matches_direct(canvas,monkeypatch,pan):
    import math

    canvas.resize(1440,900)
    canvas.image=QImage(6000,4000,QImage.Format.Format_RGB32)
    canvas.image.fill(0xff305070)
    points=[[3000+600*math.cos(i*2*math.pi/5000),2000+600*math.sin(i*2*math.pi/5000)]
            for i in range(5000)]
    canvas.objects=[{"id":"complex","categoryId":"class-1","points":points}]
    canvas.set_overlay("POLYGON",0)
    canvas.set_tool("MOVE")
    canvas.pan=QPointF(*pan)
    canvas.show()
    QApplication.instance().processEvents()
    before=copy.deepcopy(canvas.objects)
    original=canvas._draw_cached_layer
    def full_viewport(*args,**kwargs):
        kwargs.pop("bounds",None)
        return original(*args,**kwargs)
    def assert_original_raster(actual):
        # Compare exact pixels with the retained full-viewport Qt raster.
        # Premultiplied handle raster vs direct RGB32 has existing <=4-channel
        # rounding differences. Cropping must add no further pixel change.
        with monkeypatch.context() as reference:
            reference.setattr(canvas,"_draw_cached_layer",full_viewport)
            # Reference-only allowance materializes the old full viewport at
            # DPR2. Production above must still fit the unchanged 32 MiB.
            reference.setattr(canvas,"PAINT_CACHE_BYTES",64*1024*1024)
            canvas._paint_cache.clear()
            assert canvas.grab().toImage()==actual
        canvas._paint_cache.clear()
    for selected in (-1,0,4999):
        canvas.vertex_index=selected
        actual=canvas.grab().toImage()
        raster=canvas._paint_cache["vertices"][1]
        assert raster.width()<canvas.width()*canvas.devicePixelRatioF()/2
        assert raster.height()<canvas.height()*canvas.devicePixelRatioF()/2
        assert canvas._display_cache_bytes()<=canvas.PAINT_CACHE_BYTES
        canvas.grab()
        assert canvas._paint_cache["vertices"][1] is raster
        assert_original_raster(actual)
        assert canvas.objects==before and not canvas._undo
    # Coordinate labels keep the original unbounded raster/direct fallback;
    # only handle-only layers use the bounded allocation.
    canvas.show_coordinates=True
    calls=[]
    def capture(*args,**kwargs):
        if args[1]=="vertices":calls.append(kwargs.get("bounds"))
        return original(*args,**kwargs)
    monkeypatch.setattr(canvas,"_draw_cached_layer",capture)
    canvas.grab()
    assert calls and all(bounds is None for bounds in calls)


def test_display_cache_vertex_mutation_and_overlay_budget(canvas,monkeypatch):
    import math
    points=[[300+90*math.cos(i*2*math.pi/256),200+90*math.sin(i*2*math.pi/256)]
            for i in range(256)]
    canvas.objects=[{"id":"complex","categoryId":"class-1","points":points}]
    canvas.set_overlay("POLYGON",0)
    canvas.set_tool("MOVE")
    canvas.show()
    QApplication.instance().processEvents()
    canvas.grab()
    first=canvas._paint_cache["vertices"][1]
    canvas.grab()
    assert canvas._paint_cache["vertices"][1] is first
    before=copy.deepcopy(canvas.objects)
    canvas.move_vertex(0,[391.,200.])
    canvas.grab()
    assert canvas._paint_cache["vertices"][1] is not first
    assert canvas.objects!=before
    canvas.undo()
    assert canvas.objects==before
    canvas.grab()
    assert sum(x[1].sizeInBytes() for x in canvas._paint_cache.values())<=canvas.PAINT_CACHE_BYTES
    monkeypatch.setattr(canvas,"OVERLAY_BYTE_LIMIT",1)
    with pytest.raises(ValueError,match="512 MiB"):
        canvas.set_overlay("MASK",0)
    assert not canvas._paint_cache
    assert canvas.objects==before


@pytest.mark.parametrize("handle,delta,expected",[
    ("NW",(10,20),(110,120,300,250)),("N",(10,20),(100,120,300,250)),
    ("NE",(10,20),(100,120,310,250)),("E",(10,20),(100,100,310,250)),
    ("SE",(10,20),(100,100,310,270)),("S",(10,20),(100,100,300,270)),
    ("SW",(10,20),(110,100,300,270)),("W",(10,20),(110,100,300,250)),
    ("MOVE",(10,20),(110,120,310,270))])
def test_eng_c0_rectangle_stable_opposite_edges(handle,delta,expected):
    from backend.studio.cv2d_geometry import rectangle_edit
    x,y,u,v=expected
    assert rectangle_edit((100,100,300,250),handle,(0,0),delta,600,400)==[
        [x,y],[u,y],[u,v],[x,v]]


def test_eng_c0_rectangle_no_inversion_or_inferred_provenance():
    from backend.studio.cv2d_geometry import rectangle_bounds,rectangle_points,rectangle_edit
    claim={"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}
    obj={"points":[[2,2],[10,2],[10,8],[2,8]]}
    assert rectangle_bounds(obj,None,20,20) is None
    assert rectangle_bounds(obj,{"intent":"REGION_CONTOUR","sourceTool":"DRAW"},20,20) is None
    assert rectangle_bounds(obj,claim,20,20)==(2,2,10,8)
    assert rectangle_bounds(dict(obj,points=[obj["points"][i] for i in (0,2,1,3)]),claim,20,20) is None
    assert rectangle_bounds(dict(obj,maskRle={}),claim,20,20) is None
    assert rectangle_points((10,8),(2,2),20,20)==obj["points"]
    for handle,target in [("W",(9,0)),("E",(-9,0)),("N",(0,7)),("MOVE",(-3,0))]:
        with pytest.raises(GeometryError):
            rectangle_edit((2,2,10,8),handle,(0,0),target,20,20)
    with pytest.raises(GeometryError):rectangle_points((0,0),(21,1),20,20)
    with pytest.raises(GeometryError):rectangle_points((0,0),(0,1),20,20)


@pytest.mark.parametrize("creation",["drag","two_click"])
def test_eng_c0_actual_qt_rectangle_creation_edit_history(canvas,creation):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    canvas.professional_box=True
    canvas.intent_enabled=True
    canvas.objects=[];canvas.selected_index=-1
    canvas.set_tool("BOX")
    canvas.show();QApplication.processEvents()
    errors=[];canvas.editBlocked.connect(errors.append);canvas.editFailed=lambda exc:errors.append(str(exc))
    a=canvas.map_point((100,100)).toPoint();b=canvas.map_point((300,250)).toPoint()
    if creation=="drag":
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=a)
        assert canvas.pointer_capture_active() and not canvas.can_undo()
        QTest.mouseMove(canvas,b)
        assert canvas.objects==[]
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=b)
    else:
        QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=a)
        assert len(canvas.pending)==1
        QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=b)
    assert len(canvas.objects)==1 and not errors
    assert len(canvas._undo)==1 and not canvas.pending
    original=copy.deepcopy(canvas.objects)
    identifier=original[0]["id"]
    assert canvas.geometry_intent[identifier]=={"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}
    canvas.set_overlay("POLYGON",0)
    bounds=canvas.selected_box_bounds()
    assert bounds is not None
    x,y,u,v=bounds
    start=canvas.map_point((u,(y+v)/2)).toPoint()
    end=canvas.map_point((u+40,(y+v)/2)).toPoint()
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=start)
    assert canvas._box_gesture["handle"]=="E"
    QTest.mouseMove(canvas,end)
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
    assert not errors
    changed=canvas.selected_box_bounds()
    assert changed[:2]==bounds[:2] and changed[3]==v and changed[2]>u
    assert len(canvas._undo)==2
    assert canvas.geometry_intent[identifier]=={"intent":"AXIS_ALIGNED_BOUND","sourceTool":"BOX"}
    canvas.undo();assert canvas.objects==original
    canvas.redo();assert canvas.selected_box_bounds()==changed
    # A cancelled drag never modifies the canonical draft or history.
    before=copy.deepcopy((canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo))
    start=canvas.map_point((changed[2],(y+v)/2)).toPoint()
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=start)
    canvas.cancel_geometry_gesture()
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
    assert (canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo)==before
    canvas.locked_objects.add(identifier)
    QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=start)
    assert not canvas.pointer_capture_active() and errors
    assert (canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo)==before


@pytest.mark.parametrize("failure",["cancel","overflow","timeout","outside"])
def test_eng_c2_freehand_capture_abort_preserves_history(canvas,monkeypatch,failure):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from backend.studio import cv2d_geometry
    canvas.freehand_enabled=True;canvas.intent_enabled=True
    canvas.set_tool("FREEHAND")
    canvas.show();QApplication.processEvents()
    before=copy.deepcopy((canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo))
    requests=[];errors=[]
    canvas.freehandRequested.connect(requests.append);canvas.editBlocked.connect(errors.append)
    a=canvas.map_point((100,100)).toPoint();b=canvas.map_point((300,250)).toPoint()
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=a)
    assert canvas.pointer_capture_active() and canvas._lasso_timer.isActive()
    if failure=="cancel":canvas.cancel_geometry_gesture()
    elif failure=="overflow":
        monkeypatch.setattr(cv2d_geometry,"LASSO_RAW_LIMIT",1)
        canvas._box_move(b)
    elif failure=="timeout":canvas._lasso_expired()
    else:canvas._box_move(canvas.map_point((-1,50)))
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=b)
    assert not requests and not canvas.pointer_capture_active() and not canvas._lasso_timer.isActive()
    assert (canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo)==before
    assert bool(errors)==(failure!="cancel")


def test_eng_c3_actual_qt_manual_obb_create_rotate_resize_undo(canvas):
    import math
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    canvas.obb_enabled=True;canvas.intent_enabled=True
    canvas.objects=[];canvas.selected_index=-1
    canvas.objectSelected.connect(lambda index:canvas.set_overlay("POLYGON",index))
    canvas.set_tool("OBB")
    canvas.show();QApplication.processEvents()
    errors=[];canvas.editBlocked.connect(errors.append);canvas.editFailed=lambda exc:errors.append(str(exc))
    def drag(a,b,modifier=Qt.KeyboardModifier.NoModifier):
        QTest.mousePress(canvas,Qt.MouseButton.LeftButton,modifier,a)
        assert canvas.pointer_capture_active() and not canvas.can_undo()
        QTest.mouseMove(canvas,b)
        QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,modifier,b)
        QApplication.processEvents()
    drag(canvas.map_point((150,120)).toPoint(),canvas.map_point((350,250)).toPoint())
    assert len(canvas.objects)==1 and len(canvas._undo)==1 and not errors,errors
    original=copy.deepcopy(canvas.objects)
    identifier=original[0]["id"]
    claim={"intent":"ORIENTED_BOUND","sourceTool":"OBB"}
    assert canvas.geometry_intent[identifier]==claim
    frame=canvas.selected_obb_frame();assert frame is not None
    handles=canvas.obb_screen_handles(frame)
    center=canvas.map_point(frame[:2]);delta=handles["ROTATE"]-center
    a=math.radians(30)
    rotated=center+QPointF(delta.x()*math.cos(a)-delta.y()*math.sin(a),
                           delta.x()*math.sin(a)+delta.y()*math.cos(a))
    drag(handles["ROTATE"].toPoint(),rotated.toPoint(),Qt.KeyboardModifier.ShiftModifier)
    changed=canvas.selected_obb_frame();assert changed is not None
    assert changed[:4]==pytest.approx(frame[:4])
    assert math.degrees(changed[4])==pytest.approx(30.)
    assert len(canvas._undo)==2 and not errors,errors
    handles=canvas.obb_screen_handles(changed)
    a=changed[4]
    start=handles["E"].toPoint()
    target=canvas.map_point((changed[0]+(changed[2]/2+30)*math.cos(a),
                             changed[1]+(changed[2]/2+30)*math.sin(a))).toPoint()
    drag(start,target)
    resized=canvas.selected_obb_frame()
    assert resized[2]>changed[2] and resized[3]==pytest.approx(changed[3])
    assert len(canvas._undo)==3 and canvas.geometry_intent[identifier]==claim
    canvas.undo();assert canvas.selected_obb_frame()==pytest.approx(changed)
    canvas.undo();assert canvas.objects==original
    canvas.redo();canvas.redo();assert canvas.selected_obb_frame()==pytest.approx(resized)
    before=copy.deepcopy((canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo))
    canvas.locked_objects.add(identifier)
    start=canvas.obb_screen_handles(resized)["E"].toPoint()
    QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=start)
    assert errors and not canvas.pointer_capture_active()
    assert (canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo)==before


@pytest.mark.parametrize("mode",["ELLIPSE","FREEHAND","OBB"])
def test_rq_versioned_tool_denies_legacy_canvas(canvas,mode):
    canvas.ellipse_enabled=canvas.freehand_enabled=canvas.obb_enabled=True
    canvas.intent_enabled=False
    before=copy.deepcopy((canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo))
    with pytest.raises(ValueError,match="versioned"):canvas.set_tool(mode)
    assert (canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo)==before


@pytest.mark.parametrize("mode",["BOX","ELLIPSE","FREEHAND","OBB"])
def test_rq_midpoints_denied_during_shape_capture(canvas,mode):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    canvas.professional_box=True
    canvas.ellipse_enabled=canvas.freehand_enabled=canvas.obb_enabled=True
    canvas.intent_enabled=True
    canvas.set_tool(mode)
    canvas.show();QApplication.processEvents()
    before=copy.deepcopy((canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo))
    assert canvas.can_insert_midpoints(all_edges=True)
    pos=canvas.map_point((400,100)).toPoint()
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=pos)
    assert canvas.pointer_capture_active()
    assert not canvas.can_insert_midpoints() and not canvas.can_insert_midpoints(all_edges=True)
    with pytest.raises(ValueError):
        canvas.insert_all_midpoints()
    assert (canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo)==before
    canvas.cancel_geometry_gesture()
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=pos)
    assert not canvas.pointer_capture_active() and canvas.can_insert_midpoints(all_edges=True)
    assert (canvas.objects,canvas.geometry_intent,canvas._undo,canvas._redo)==before


@pytest.mark.parametrize("mode",["BOX","OBB"])
@pytest.mark.parametrize("handle",["NW","N","NE","E","SE","S","SW","W","MOVE"])
def test_rq_actual_shape_handle_matrix(canvas,mode,handle):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    canvas.professional_box=True
    canvas.obb_enabled=True
    canvas.intent_enabled=True
    claim={"intent":"AXIS_ALIGNED_BOUND" if mode=="BOX" else "ORIENTED_BOUND","sourceTool":mode}
    canvas.geometry_intent={"p":claim}
    canvas.set_tool(mode)
    canvas.show();QApplication.processEvents()
    before=copy.deepcopy(canvas.objects)
    if mode=="BOX":
        handles={k:canvas.map_point(v) for k,v in canvas.box_handles(canvas.selected_box_bounds()).items()}
    else:
        handles=canvas.obb_screen_handles(canvas.selected_obb_frame())
    origin=(canvas.map_point((200,175)) if handle=="MOVE" else handles[handle]).toPoint()
    dx=-18 if "W" in handle else 18 if "E" in handle else 0
    dy=-18 if "N" in handle else 18 if "S" in handle else 0
    if handle=="MOVE":dx,dy=18,12
    from PySide6.QtCore import QPoint
    target=origin+QPoint(dx,dy)
    errors=[];canvas.editBlocked.connect(errors.append)
    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=origin)
    assert canvas._box_gesture is not None and canvas._box_gesture["handle"]==handle
    QTest.mouseMove(canvas,target)
    assert canvas.objects==before
    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=target)
    assert not errors,errors
    assert canvas.objects!=before and len(canvas._undo)==1
    assert canvas.geometry_intent=={"p":claim}
    changed=copy.deepcopy(canvas.objects)
    canvas.undo();assert canvas.objects==before
    canvas.redo();assert canvas.objects==changed


def test_lab_native_polygon_cache_exact_content_transform_and_bounds():
    from desktop.app import PolygonRenderCache
    from PySide6.QtGui import QPolygonF

    cache=PolygonRenderCache()
    points=[[10.,20.],[30.,14.],[50.,20.],[60.,40.],[40.,50.],[10.,40.]]
    transform=(12.,-7.,.625,1.25)
    def oracle(p, view):
        left,top,sx,sy=view
        return QPolygonF([QPointF(left+x*sx,top+y*sy) for x,y in p])
    first=cache.mapped("p",points,transform,cache.MAX_BYTES)
    assert first==oracle(points,transform)
    assert cache.mapped("p",copy.deepcopy(points),transform,cache.MAX_BYTES) is first
    # This vertex is not first, middle or last: partial fingerprints miss it.
    points[1][1]+=3
    changed=cache.mapped("p",points,transform,cache.MAX_BYTES)
    assert changed!=first and changed==oracle(points,transform)
    native=cache._entries["p"][1]
    shifted=(17.,3.,.75,1.5)
    assert cache.mapped("p",points,shifted,cache.MAX_BYTES)==oracle(points,shifted)
    assert cache._entries["p"][1] is native
    cache.trim(0)
    assert cache.size_bytes==0 and not cache._entries
    assert cache.mapped("p",points,transform,1) is None
    assert cache.size_bytes==0


def test_lab_native_polygon_cache_visible_parity_and_lifecycle(canvas,monkeypatch):
    from PySide6.QtGui import QColor
    canvas.image.fill(QColor("#304050"))
    canvas.objects.append({"id":"q","categoryId":"class-2",
                           "points":[[150.,160.],[330.,160.],[330.,280.],[150.,280.]]})
    canvas.set_overlay("POLYGON",0)
    canvas.set_tool("MOVE")
    canvas.show()
    QApplication.instance().processEvents()

    def compare():
        actual=canvas.grab().toImage()
        with monkeypatch.context() as uncached:
            uncached.setattr(canvas,"PAINT_CACHE_BYTES",0)
            canvas._paint_cache.clear()
            assert canvas.grab().toImage()==actual
            assert canvas._polygon_render_cache.size_bytes==0
        return actual

    first=compare()
    canvas.grab()
    assert canvas._polygon_render_cache.size_bytes>0
    cache_q=canvas._polygon_render_cache._entries["q"][3]
    canvas.move_vertex(1,[275.,88.])
    canvas.grab()
    assert canvas._polygon_render_cache._entries["q"][3] is cache_q
    assert compare()!=first
    canvas.undo()
    assert compare()==first
    canvas.redo()
    compare()
    canvas.pan=QPointF(11.,-9.)
    compare()
    canvas.zoom=1.25
    compare()
    canvas._drag_preview=[120.,110.]
    canvas.vertex_index=0
    compare()
    canvas._drag_preview=None
    canvas.vertex_index=-1
    canvas.grab()
    canvas._install_asset_image(canvas.image,[])
    assert canvas._polygon_render_cache.size_bytes==0
