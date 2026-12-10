from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter, QPainterPath

from dawvas.ui import tosco
from dawvas.ui.tosco import Paint


def _points(path: QPainterPath) -> list[tuple[float, float]]:
    return [(path.elementAt(i).x, path.elementAt(i).y) for i in range(path.elementCount())]


def test_line_is_deterministic() -> None:
    a, b = QPointF(0, 0), QPointF(200, 30)
    assert _points(tosco.line_path(a, b, seed=7)) == _points(tosco.line_path(a, b, seed=7))
    assert _points(tosco.line_path(a, b, seed=7)) != _points(tosco.line_path(a, b, seed=8))


def test_line_stays_near_the_straight_line() -> None:
    path = tosco.line_path(QPointF(0, 50), QPointF(300, 50), seed=3, amp=1.2)
    assert all(abs(y - 50) <= 1.2 + 1e-9 for _, y in _points(path))


def test_circle_and_rect_are_deterministic() -> None:
    c = QPointF(50, 50)
    assert _points(tosco.circle_path(c, 30, seed=1)) == _points(tosco.circle_path(c, 30, seed=1))
    r = QRectF(10, 10, 80, 40)
    assert _points(tosco.rect_path(r, seed=2)) == _points(tosco.rect_path(r, seed=2))


def test_circle_radius_stays_close() -> None:
    c = QPointF(100, 100)
    for x, y in _points(tosco.circle_path(c, 40, seed=5)):
        assert 40 * 0.95 < ((x - 100) ** 2 + (y - 100) ** 2) ** 0.5 < 40 * 1.05


def _render_fill(seed: int) -> QImage:
    img = QImage(120, 120, QImage.Format.Format_ARGB32)
    img.fill(Paint.WHITE)
    p = QPainter(img)
    tosco.scribble_fill(p, QRectF(20, 20, 80, 80), Paint.RED, seed=seed, bleed=3)
    p.end()
    return img


def test_scribble_fill_covers_shape_and_spills_a_little() -> None:
    img = _render_fill(seed=4)
    assert img.pixelColor(60, 60) == Paint.RED  # inside is filled
    assert img.pixelColor(2, 2) == Paint.WHITE  # far outside is untouched
    assert img == _render_fill(seed=4)  # deterministic


def test_hand_font_loads_bundled_font(qapp) -> None:
    assert tosco.hand_font(12).family() == "Comic Neue"


def test_sketch_screen_renders(qapp) -> None:
    from dawvas.ui.sketch_test import SketchTest

    pixmap = SketchTest().render_cache()
    assert not pixmap.isNull()
