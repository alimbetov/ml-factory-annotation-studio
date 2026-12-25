"""G1 landmark value contract (KP.02–05/08). No policy or revision authority.

The caller must obtain instance bindings, schema bytes, image dimensions and
revision digest from the existing authority. These pure functions neither
persist data nor approve a revision, training target, preset or transform.
Legacy Polygon/RLE objects are not changed.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

from .mlh915 import decompose
from .project_taxonomy import ID
from .training_class_mapping import SHA, canonical, digest, json_object, require

DEFINITION_VERSION = "CV2D_LANDMARK_DEFINITION_1"
CONTENT_VERSION = "CV2D_LANDMARK_CONTENT_1"
MAX_SLOTS = 512
MAX_EDGES = 512
MAX_IMAGE_SLOTS = 4096
MAX_IMAGE_EDGES = 8192
MAX_INSTANCES = 200
MAX_POINT_BYTES = 1024 * 1024
MAX_DEFINITION_BYTES = 2 * 1024 * 1024
SLOT_ID = re.compile(r"[A-Za-z0-9._:-]{1,64}\Z")
LABELED = ("VISIBLE", "OCCLUDED_LABELED")
UNLOCATED = ("NOT_LABELED", "UNKNOWN", "NOT_APPLICABLE")
REGION_ROLES = ("BBOX_SUPPORT_ONLY", "TRUE_SEGMENTATION")


@dataclass(frozen=True)
class InstanceBinding:
    """Transient context from the existing revision and pinned policy.

    bbox is the verified positive continuous support XYWH, not inferred from
    landmarks. This value is not a receipt or geometric proof by itself.
    """
    category_code: str
    definition_sha256: str
    region_role: str
    bbox: tuple[float, float, float, float]


# These field sets are immutable and used for every point in a dense draft.
# Keep exact-key validation but do not split/allocate a new set 4096 times.
_POINT_FIELDS = frozenset(("id", "state", "xy"))


def _fields(value, names, error):
    require(type(value) is dict and value.keys() == set(names.split()), error)


def _sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def _name(value):
    require(isinstance(value, str) and 0 < len(value) <= 128
            and bool(value.strip()), "KEYPOINT_SLOT_NAME")
    # A lone surrogate is not a UTF-8 canonical name.
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("KEYPOINT_SLOT_NAME") from exc
    return value


def _canonical_bytes(value, maximum, error):
    raw = canonical(value)
    require(len(raw) <= maximum, error)
    return raw


def _read(raw, sha, maximum):
    require(type(raw) is bytes and 0 < len(raw) <= maximum
            and _sha(sha) and digest(raw) == sha, "KEYPOINT_DIGEST_OR_SIZE")
    try:
        return json_object(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("KEYPOINT_INVALID_JSON") from exc


def normalize_definition(value):
    """Validate and copy the v1 definition; normalize undirected edge order."""
    _fields(value, "schemaVersion categoryCode definitionId version slots edges hflip minSupervised",
            "KEYPOINT_DEFINITION_FIELDS")
    require(value["schemaVersion"] == DEFINITION_VERSION, "KEYPOINT_DEFINITION_VERSION")
    decompose(value["categoryCode"])
    require(isinstance(value["definitionId"], str) and ID.fullmatch(value["definitionId"]),
            "KEYPOINT_DEFINITION_ID")
    require(type(value["version"]) is int and value["version"] > 0,
            "KEYPOINT_DEFINITION_REVISION")
    slots = value["slots"]
    require(type(slots) is list and 1 <= len(slots) <= MAX_SLOTS, "KEYPOINT_SLOT_LIMIT")
    by_id, names, result_slots = {}, set(), []
    for slot in slots:
        _fields(slot, "id name required allowNA", "KEYPOINT_SLOT_FIELDS")
        sid, name = slot["id"], _name(slot["name"])
        require(isinstance(sid, str) and SLOT_ID.fullmatch(sid) and sid not in by_id,
                "KEYPOINT_SLOT_ID")
        require(name not in names, "KEYPOINT_DUPLICATE_NAME")
        require(type(slot["required"]) is bool and type(slot["allowNA"]) is bool,
                "KEYPOINT_SLOT_FLAGS")
        by_id[sid] = len(result_slots)
        names.add(name)
        result_slots.append(dict(slot))
    minimum = value["minSupervised"]
    require(type(minimum) is int and 1 <= minimum <= len(slots), "KEYPOINT_MIN_SUPERVISED")

    edges = value["edges"]
    require(type(edges) is list and len(edges) <= MAX_EDGES, "KEYPOINT_EDGE_LIMIT")
    pairs = set()
    for edge in edges:
        require(type(edge) is list and len(edge) == 2
                and all(isinstance(sid, str) and sid in by_id for sid in edge)
                and edge[0] != edge[1], "KEYPOINT_EDGE_ENDPOINT")
        pair = tuple(sorted(by_id[sid] for sid in edge))
        require(pair not in pairs, "KEYPOINT_DUPLICATE_EDGE")
        pairs.add(pair)
    ids = list(by_id)
    flip = value["hflip"]
    if flip is not None:
        require(type(flip) is list and len(flip) == len(ids)
                and all(isinstance(sid, str) and sid in by_id for sid in flip)
                and len(set(flip)) == len(ids), "KEYPOINT_HFLIP_BIJECTION")
        indices = [by_id[sid] for sid in flip]
        require(all(indices[indices[i]] == i for i in range(len(ids))),
                "KEYPOINT_HFLIP_INVOLUTION")
        require({tuple(sorted((indices[a], indices[b]))) for a,b in pairs} == pairs,
                "KEYPOINT_HFLIP_GRAPH")
    result = dict(value, slots=result_slots, edges=[[ids[a], ids[b]] for a,b in sorted(pairs)],
                  hflip=None if flip is None else list(flip))
    _canonical_bytes(result, MAX_DEFINITION_BYTES, "KEYPOINT_DEFINITION_SIZE")
    return result


def read_definition(raw, sha):
    value = normalize_definition(_read(raw, sha, MAX_DEFINITION_BYTES))
    require(canonical(value) == raw, "KEYPOINT_NONCANONICAL_DEFINITION")
    return value


def _dimensions(width, height):
    require(type(width) is int and type(height) is int and width > 0 and height > 0
            and width * height <= 60_000_000, "KEYPOINT_IMAGE_DIMENSIONS")


def _number(value):
    if type(value) is float:
        number = value
    else:
        require(type(value) is int, "KEYPOINT_COORDINATE_TYPE")
        try:
            number = float(value)
        except OverflowError as exc:
            raise ValueError("KEYPOINT_COORDINATE_NONFINITE") from exc
    require(math.isfinite(number), "KEYPOINT_COORDINATE_NONFINITE")
    return 0.0 if number == 0 else number


def _xy(value, width, height):
    require(type(value) is list and len(value) == 2, "KEYPOINT_COORDINATE_SHAPE")
    x, y = _number(value[0]), _number(value[1])
    require(0 <= x <= width - 1 and 0 <= y <= height - 1, "KEYPOINT_COORDINATE_DOMAIN")
    return [x, y]


def _bbox(value, width, height):
    require(type(value) is tuple and len(value) == 4, "KEYPOINT_REGION_BBOX")
    x,y,w,h = map(_number, value)
    require(0 <= x < x+w <= width and 0 <= y < y+h <= height, "KEYPOINT_REGION_BBOX")
    return x,y,w,h


def normalize_content(value, *, base_sha, definitions, bindings, width, height,
                      check_supervision=False):
    """Validate and copy a complete scoped candidate."""
    normalized, _ = normalize_content_with_size(
        value, base_sha=base_sha, definitions=definitions, bindings=bindings,
        width=width, height=height, check_supervision=check_supervision)
    return normalized


def normalize_content_with_size(value, *, base_sha, definitions, bindings, width, height,
                                check_supervision=False):
    """Validate a complete scoped candidate against explicit revision context.

    definitions maps pinned SHA to exact canonical definition bytes. bindings
    maps every in-scope existing instance ID to its verified InstanceBinding.
    check_supervision is technical completeness checking, not approval or
    training admission. Empty scope is permitted only for draft checking;
    reviewed absence is a separate policy/coverage decision, never inferred.
    """
    _dimensions(width, height)
    require(type(check_supervision) is bool, "KEYPOINT_SUPERVISION_MODE")
    _fields(value, "schemaVersion baseRevisionContentSha256 instances", "KEYPOINT_CONTENT_FIELDS")
    require(value["schemaVersion"] == CONTENT_VERSION, "KEYPOINT_CONTENT_VERSION")
    require(_sha(base_sha) and value["baseRevisionContentSha256"] == base_sha,
            "KEYPOINT_BASE_REVISION_MISMATCH")
    require(type(bindings) is dict and len(bindings) <= MAX_INSTANCES
            and type(definitions) is dict and len(definitions) <= MAX_INSTANCES,
            "KEYPOINT_CONTEXT_LIMIT")
    rows = value["instances"]
    require(type(rows) is list and len(rows) <= MAX_INSTANCES, "KEYPOINT_INSTANCE_LIMIT")
    require(len(rows) == len(bindings), "KEYPOINT_INSTANCE_COVERAGE")
    require(not check_supervision or bool(rows), "KEYPOINT_EMPTY_POSITIVE_SCOPE")
    seen, verified, result = set(), {}, []
    slots_total = edges_total = 0
    # Schema cardinalities are checked before allocating point copies.
    for row in rows:
        _fields(row, "instanceId definitionSha256 regionRole points", "KEYPOINT_INSTANCE_FIELDS")
        instance = row["instanceId"]
        require(isinstance(instance, str) and 0 < len(instance) <= 128
                and instance not in seen and instance in bindings, "KEYPOINT_INSTANCE_ID")
        try:
            instance.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise ValueError("KEYPOINT_INSTANCE_ID") from exc
        seen.add(instance)
        binding = bindings[instance]
        require(type(binding) is InstanceBinding, "KEYPOINT_INSTANCE_BINDING")
        sha = row["definitionSha256"]
        require(_sha(sha) and sha == binding.definition_sha256 and sha in definitions,
                "KEYPOINT_DEFINITION_MISMATCH")
        if sha not in verified:
            verified[sha] = read_definition(definitions[sha], sha)
        schema = verified[sha]
        require(schema["categoryCode"] == binding.category_code, "KEYPOINT_CATEGORY_MISMATCH")
        require(row["regionRole"] in REGION_ROLES and row["regionRole"] == binding.region_role,
                "KEYPOINT_REGION_ROLE")
        _bbox(binding.bbox,width,height)
        points = row["points"]
        require(type(points) is list and len(points) == len(schema["slots"]), "KEYPOINT_POINT_COUNT")
        slots_total += len(points)
        edges_total += len(schema["edges"])
        require(slots_total <= MAX_IMAGE_SLOTS, "KEYPOINT_IMAGE_SLOT_LIMIT")
        require(edges_total <= MAX_IMAGE_EDGES, "KEYPOINT_IMAGE_EDGE_LIMIT")

    for row in rows:
        schema = verified[row["definitionSha256"]]
        x,y,w,h = _bbox(bindings[row["instanceId"]].bbox,width,height)
        normalized, supervised = [], 0
        for point, slot in zip(row["points"],schema["slots"]):
            require(type(point) is dict and point.keys() == _POINT_FIELDS, "KEYPOINT_POINT_FIELDS")
            require(point["id"] == slot["id"], "KEYPOINT_SLOT_ORDER")
            state = point["state"]
            require(state in LABELED + UNLOCATED, "KEYPOINT_VISIBILITY")
            xy = point["xy"]
            if state in LABELED:
                xy = _xy(xy,width,height)
                if check_supervision:
                    require(x <= xy[0] < x+w and y <= xy[1] < y+h,
                            "KEYPOINT_OUTSIDE_SUPPORT")
                supervised += 1
            else:
                require(xy is None, "KEYPOINT_UNLOCATED_COORDINATES")
                require(state != "NOT_APPLICABLE" or slot["allowNA"], "KEYPOINT_NA_FORBIDDEN")
                if check_supervision:
                    require(state != "UNKNOWN", "KEYPOINT_UNKNOWN_VISIBILITY")
                    require(state != "NOT_LABELED" or not slot["required"],
                            "KEYPOINT_REQUIRED_UNLABELED")
            normalized.append({"id":slot["id"],"state":state,"xy":xy})
        if check_supervision:
            require(supervised >= schema["minSupervised"], "KEYPOINT_INSUFFICIENT_SUPERVISION")
        result.append(dict(row,points=normalized))
    result.sort(key=lambda row:row["instanceId"])
    normalized = dict(value,instances=result)
    raw = _canonical_bytes(normalized, MAX_POINT_BYTES, "KEYPOINT_CONTENT_SIZE")
    # Canonical and compact history encoders differ only by key order.
    # Their exact UTF-8 lengths are identical for this validated value.
    return normalized, len(raw)


def read_content(raw, sha, **context):
    value = normalize_content(_read(raw, sha, MAX_POINT_BYTES), **context)
    require(canonical(value) == raw, "KEYPOINT_NONCANONICAL_CONTENT")
    return value


def orthogonal_xy(xy, width, height, operation):
    """Pixel-center coordinate primitive only; not an augmentation authority.

    A caller must separately apply the reviewed slot/handedness permutation and
    transform the associated region atomically, or deny the operation.
    """
    _dimensions(width,height)
    x,y = _xy(xy,width,height)
    if operation == "HFLIP":
        result, target = [width-1-x,y], (width,height)
    elif operation == "VFLIP":
        result, target = [x,height-1-y], (width,height)
    elif operation == "ROTATE_90_CW":
        result, target = [height-1-y,x], (height,width)
    elif operation == "ROTATE_180":
        result, target = [width-1-x,height-1-y], (width,height)
    elif operation == "ROTATE_270_CW":
        result, target = [y,width-1-x], (height,width)
    else:
        raise ValueError("KEYPOINT_UNSUPPORTED_TRANSFORM")
    return _xy(result,*target), target


def hflip_points_candidate(points, definition, width, height):
    """Build a point-only mirror candidate; the caller must admit the transform.

    Geometry, image, lineage and handedness are not modified by this helper.
    The existing authority must verify the schema and atomically bind all of
    those components before a candidate can be used as an augmentation.
    """
    _dimensions(width, height)
    schema = normalize_definition(definition)
    require(schema["hflip"] is not None, "KEYPOINT_HFLIP_MAPPING_REQUIRED")
    slots = schema["slots"]
    require(type(points) is list and len(points) == len(slots), "KEYPOINT_HFLIP_POINTS")
    source = {}
    for point, slot in zip(points, slots):
        require(type(point) is dict and point.keys() == _POINT_FIELDS and
                point["id"] == slot["id"] and point["state"] in LABELED + UNLOCATED,
                "KEYPOINT_HFLIP_POINTS")
        state = point["state"]
        if state in LABELED:
            xy = _xy(point["xy"], width, height)
        else:
            require(point["xy"] is None, "KEYPOINT_HFLIP_POINTS")
            require(state != "NOT_APPLICABLE" or slot["allowNA"], "KEYPOINT_HFLIP_POINTS")
            xy = None
        source[slot["id"]] = (state, xy)
    result = []
    for slot, source_id in zip(slots, schema["hflip"]):
        state, xy = source[source_id]
        require(state != "NOT_APPLICABLE" or slot["allowNA"], "KEYPOINT_HFLIP_NA_POLICY")
        transformed = None if xy is None else orthogonal_xy(xy, width, height, "HFLIP")[0]
        result.append({"id": slot["id"], "state": state, "xy": transformed})
    return result
