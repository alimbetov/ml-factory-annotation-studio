"""Bounded MOCK SERVER_IMAGE preparation lineage; replay from authority source bytes."""
from __future__ import annotations

from dataclasses import fields
import json
import re

from .images import digest, import_image
from .preparation import Recipe, render

MAX_STEPS = 8
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def json_value(value):
    return json.loads(json.dumps(value, allow_nan=False, sort_keys=True))


def same_json(left, right):
    return json.dumps(left, allow_nan=False, sort_keys=True, separators=(",", ":")) == json.dumps(right, allow_nan=False, sort_keys=True, separators=(",", ":"))


def identifier(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def collect(db, asset):
    """Collect exact persisted PREPARE edges, rejecting unsupported ancestry."""
    current = asset
    seen = set()
    chain = []
    while current["parent_id"] is not None:
        require(len(chain) < MAX_STEPS and current["id"] not in seen,
                "Preparation lineage cycle or depth limit")
        seen.add(current["id"])
        require(current["kind"] == "CANONICAL_IMAGE" and current["operation"] == "PREPARE"
                and current["parent_revision"] is None and current["source_blob"] is None,
                "Only PREPARE canonical descendants supported")
        parent = db.execute("SELECT * FROM assets WHERE id=? AND project_id=?",
                            (current["parent_id"], asset["project_id"])).fetchone()
        stored = db.execute("SELECT * FROM preparation_recipes WHERE asset_id=?",
                            (current["id"],)).fetchone()
        require(parent is not None and stored is not None and stored["parent_id"] == parent["id"],
                "Preparation parent/recipe missing")
        require(parent["source_id"] == current["source_id"] and
                parent["source_sha"] == current["source_sha"] and
                parent["source_format"] == current["source_format"] and
                parent["group_id"] == current["group_id"], "Preparation source/group mismatch")
        require(digest(current["canonical_blob"]) == current["canonical_sha"] and
                digest(parent["canonical_blob"]) == parent["canonical_sha"],
                "Preparation canonical checksum mismatch")
        metadata = json.loads(stored["recipe_json"])
        require(isinstance(metadata, dict) and metadata.get("inputSha256") == parent["canonical_sha"]
                and metadata.get("outputSha256") == current["canonical_sha"],
                "Preparation recipe hash mismatch")
        chain.append({"parentImageId": parent["id"], "imageId": current["id"], "metadata": metadata})
        current = parent
    require(current["kind"] == "CANONICAL_IMAGE" and current["id"] not in seen
            and ((current["source_format"] == "VIDEO_FRAME" and current["source_blob"] is None)
                 or (current["source_blob"] is not None and digest(current["source_blob"]) == current["source_sha"]))
            and digest(current["canonical_blob"]) == current["canonical_sha"],
            "Invalid preparation source root")
    if not chain:
        return current, None
    return current, {"rootImageId": current["id"], "rootCanonicalSha256": current["canonical_sha"],
                     "chain": list(reversed(chain))}


def replay(original, provenance, image, expected_bytes):
    """Verify canonical pixels AND byte digest from immutable source plus recipe chain.

    Replay is tied to the installed preparation engine; cross-version historical replay
    needs a retained compatible runtime, not a silent acceptance fallback.
    """
    canonical = import_image(original)
    data = canonical["canonical"]
    if provenance is not None:
        require(isinstance(provenance, dict) and set(provenance) ==
                {"rootImageId", "rootCanonicalSha256", "chain"}, "Invalid preparation provenance")
        previous = provenance["rootImageId"]
        require(identifier(previous) and provenance["rootCanonicalSha256"] == digest(data),
                "Preparation root mismatch")
        chain = provenance["chain"]
        require(isinstance(chain, list) and 1 <= len(chain) <= MAX_STEPS, "Preparation depth limit")
        seen = {previous}
        recipe_fields = {field.name for field in fields(Recipe)}
        for edge in chain:
            require(isinstance(edge, dict) and set(edge) == {"parentImageId", "imageId", "metadata"},
                    "Invalid preparation edge")
            child = edge["imageId"]
            require(edge["parentImageId"] == previous and identifier(child) and child not in seen,
                    "Preparation chain identity mismatch")
            metadata = edge["metadata"]
            require(isinstance(metadata, dict) and set(metadata) ==
                    {"recipe", "engine", "inputSha256", "outputSha256", "steps"},
                    "Invalid preparation metadata")
            params = metadata["recipe"]
            require(isinstance(params, dict) and set(params) == recipe_fields
                    and type(params["version"]) is int
                    and all(params[key] is None or isinstance(params[key], list) for key in ("crop", "output")),
                    "Invalid preparation recipe")
            require(metadata["inputSha256"] == digest(data), "Preparation input hash mismatch")
            data, _, actual = render(data, Recipe(**params))
            require(same_json(metadata, json_value(actual)), "Preparation replay metadata mismatch")
            seen.add(child)
            previous = child
        require(previous == image["imageId"], "Preparation terminal identity mismatch")
    require(digest(data) == image["sha256"] and data == expected_bytes,
            "Canonical/source derivation mismatch")
