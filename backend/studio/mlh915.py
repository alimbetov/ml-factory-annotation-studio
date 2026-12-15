"""mlH915 v1: pure hierarchical identity and compact class rank compiler.

Reserved profiles are mathematical previews only, never runtime admission.
No I/O, float conversion, geometry or model dependencies.
"""
from dataclasses import dataclass
from types import MappingProxyType
import re

ACTIVE = "H9_333_V1"
PROFILES = MappingProxyType({
    ACTIVE: (3, 3, 3),
    "H9_2223_V1": (2, 2, 2, 3),
    "H12_3333_V1": (3, 3, 3, 3),
    "H15_33333_V1": (3, 3, 3, 3, 3),
})
ASCII = re.compile(r"[0-9]+\Z")


def widths(profile, *, preview=False):
    if not isinstance(profile, str) or profile not in PROFILES:
        raise ValueError("Unknown mlH915 profile")
    if profile != ACTIVE and preview is not True:
        raise ValueError("Reserved mlH915 profile is not admitted")
    return PROFILES[profile]


@dataclass(frozen=True)
class CodeParts:
    profile: str
    code: str
    segments: tuple
    depth: int
    path: tuple

    @property
    def parent(self):
        return self.path[-2] if self.depth > 1 else None

    @property
    def decimal_id(self):
        return int(self.code)


def decompose(code, profile=ACTIVE, *, preview=False):
    w = widths(profile, preview=preview)
    if not isinstance(code, str) or len(code) != sum(w) or not ASCII.fullmatch(code):
        raise ValueError("Invalid numeric category code")
    segments = []
    pos = 0
    for size in w:
        segments.append(code[pos:pos+size])
        pos += size
    seen_zero = False
    depth = 0
    for segment in segments:
        if int(segment) == 0:
            seen_zero = True
        elif seen_zero:
            raise ValueError("Invalid numeric category code: skipped level")
        else:
            depth += 1
    if not depth:
        raise ValueError("Invalid numeric category code: zero root")
    path = tuple("".join(s if j <= i else "0"*w[j] for j,s in enumerate(segments))
                 for i in range(depth))
    return CodeParts(profile, code, tuple(segments), depth, path)


def restore(coco_id, profile=ACTIVE, *, preview=False):
    w = widths(profile, preview=preview)
    if type(coco_id) is not int or not 0 < coco_id < 10**sum(w):
        raise ValueError("Invalid decimal category ID")
    code = str(coco_id).zfill(sum(w))
    return decompose(code, profile, preview=preview).code


def category_coco_id(code, scope, assignable, profile=ACTIVE):
    parts = decompose(code, profile)
    if scope not in ("MATERIAL", "INSTANCE", "BOTH") or type(assignable) is not bool:
        raise ValueError("Invalid category eligibility")
    return parts.decimal_id if assignable and scope in ("INSTANCE","BOTH") else None


def rank_codes(codes, profile=ACTIVE):
    widths(profile)
    ordered = []
    seen = set()
    for code in codes:
        decompose(code, profile)
        if code in seen:
            raise ValueError("Duplicate training category code")
        seen.add(code)
        ordered.append(code)
    if not ordered:
        raise ValueError("Empty training category scope")
    return {code: rank for rank, code in enumerate(sorted(ordered))}


def mock_profile(project_id, taxonomy_id):
    """Explicit allowlist for new MOCK family, not a server profile inference rule."""
    if project_id in ("plants","industrial") and taxonomy_id == project_id+"-mlh915-h9-333-taxonomy":
        return ACTIVE
    return None


def validate_categories(categories, profile=ACTIVE):
    """Validate exact parent links and derived COCO identity, including retired rows."""
    widths(profile)
    by_id = {c["categoryId"]:c for c in categories}
    if len(by_id) != len(categories) or len({c["code"] for c in categories}) != len(categories):
        raise ValueError("Duplicate category ID/code")
    for c in categories:
        parts = decompose(c["code"], profile)
        parent = by_id.get(c["parentId"])
        if (c["parentId"] is not None and parent is None) or parts.parent != (parent["code"] if parent else None):
            raise ValueError("Numeric taxonomy parent mismatch")
        expected = category_coco_id(c["code"], c["scope"], c["assignable"], profile)
        actual = c["cocoId"]
        if type(actual) is not type(expected) or actual != expected:
            raise ValueError("mlH915 COCO ID mismatch")
