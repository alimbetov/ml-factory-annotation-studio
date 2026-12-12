"""Small reference rules for synthetic scenarios, not the Studio implementation."""

from collections import deque
from fractions import Fraction


def crop_decision(before, after, threshold):
    """Fail closed when an object is visible but below the requested threshold."""
    if before <= 0 or after < 0 or after > before or not 0 <= threshold <= 1:
        raise ValueError("invalid area or threshold")
    if after == 0:
        return "REMOVE_INVISIBLE_INSTANCE"
    if Fraction(after, before) < threshold:
        return "REJECT_VARIANT"
    return "KEEP_VISIBLE_INSTANCE"


def topology(rows):
    """Return (8-connected foreground components, 4-connected enclosed background holes)."""
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("mask must be a nonempty rectangle")
    if any(ch not in ".#" for row in rows for ch in row):
        raise ValueError("unsupported mask symbol")
    height, width = len(rows), len(rows[0])

    def components(value, directions):
        seen, found = set(), []
        for y in range(height):
            for x in range(width):
                if rows[y][x] != value or (x, y) in seen:
                    continue
                seen.add((x, y))
                queue = deque([(x, y)])
                touches_border = False
                while queue:
                    px, py = queue.popleft()
                    touches_border |= px in (0, width - 1) or py in (0, height - 1)
                    for dx, dy in directions:
                        nx, ny = px + dx, py + dy
                        if 0 <= nx < width and 0 <= ny < height and rows[ny][nx] == value and (nx, ny) not in seen:
                            seen.add((nx, ny))
                            queue.append((nx, ny))
                found.append(touches_border)
        return found

    directions4 = ((0, 1), (0, -1), (1, 0), (-1, 0))
    directions8 = directions4 + ((1, 1), (1, -1), (-1, 1), (-1, -1))
    foreground = components("#", directions8)
    background = components(".", directions4)
    return len(foreground), sum(not touches_border for touches_border in background)


def resize_decision(before_rows, after_rows):
    before = topology(before_rows)
    after = topology(after_rows)
    if before[0] == 0:
        raise ValueError("input object has no visible pixels")
    return "KEEP_VARIANT" if before == after else "REJECT_TOPOLOGY_CHANGE"
