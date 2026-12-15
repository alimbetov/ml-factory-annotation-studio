"""Opt-in candidate category-code adapter. No LIVE capability or package negotiation.

The caller supplies an authenticated, pinned descriptor and exact snapshot bytes.
Historic snapshots retain assigned IDs; explicit mlH915 validates derived IDs.
"""
from copy import deepcopy
import re

from .project_taxonomy import parse_snapshot
from .semantic_binding import validate_material, instance_rows
from .typed_attributes import check_payload
from .geometry import validate_objects
from .mlh915 import ACTIVE, decompose, mock_profile, validate_categories

CODE = re.compile(r"(?!000)[0-9]{3}(?:000000|(?!000)[0-9]{3}[0-9]{3})\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parent_code(code):
    return decompose(code, ACTIVE).parent


def same_json(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same_json(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same_json(x, y) for x, y in zip(a, b))
    return a == b


class CategoryCodeAdapter:
    def __init__(self, descriptor, raw, *, profile_code=None):
        self.descriptor = descriptor
        self._snapshot = parse_snapshot(descriptor, raw)
        self._by_id = {c["categoryId"]: c for c in self._snapshot["categories"]}
        self._by_code = {c["code"]: c for c in self._by_id.values()}
        bound = mock_profile(descriptor.project_id, descriptor.taxonomy_id)
        require(bound is None or profile_code in (None, bound), "mlH915 profile binding mismatch")
        self.profile_code = bound if profile_code is None else profile_code
        if self.profile_code is not None:
            validate_categories(self._snapshot["categories"], self.profile_code)
        for c in self._by_id.values():
            parent = self._by_id[c["parentId"]]["code"] if c["parentId"] else None
            require(parent_code(c["code"]) == parent, "Numeric taxonomy parent mismatch")

    def decompose(self, code):
        """Inspect hierarchy without treating a group as an assignable class."""
        return decompose(code, self.profile_code or ACTIVE)

    def _eligible(self, c, scope):
        require(scope in ("MATERIAL", "INSTANCE"), "Invalid category scope")
        require(c is not None and c["active"] and c["assignable"]
                and c["scope"] in (scope, "BOTH"), "Unknown or ineligible category")
        return c

    def reference(self, internal_id, scope):
        require(isinstance(internal_id, str), "Invalid internal category identity")
        c = self._eligible(self._by_id.get(internal_id), scope)
        return {"category_code": c["code"], "category_title": c["name"]}

    def resolve(self, reference, scope):
        require(isinstance(reference, dict) and set(reference) == {"category_code", "category_title"},
                "Invalid category reference fields")
        code = reference["category_code"]
        parent_code(code)
        c = self._eligible(self._by_code.get(code), scope)
        require(isinstance(reference["category_title"], str)
                and reference["category_title"] == c["name"], "Category title mismatch")
        return c["categoryId"]

    @staticmethod
    def _geometry(instance):
        require(type(instance.get("iscrowd")) is int and instance["iscrowd"] == 0, "Unsupported iscrowd")
        geometry = instance.get("geometry")
        require(isinstance(geometry,dict), "Invalid geometry")
        if geometry.get("type") == "POLYGON":
            require(set(geometry) == {"type","components"} and isinstance(geometry["components"],list)
                    and len(geometry["components"]) == 1, "Unsupported polygon")
        else:
            require(geometry.get("type") == "MASK_RLE" and set(geometry) == {"type","encoding","size","counts"}
                    and geometry["encoding"] == "COCO_COMPRESSED_RLE", "Unsupported geometry")

    def _annotation(self, annotation, version):
        require(isinstance(annotation, dict) and set(annotation) == {
            "schemaVersion", "annotationId", "revision", "projectId", "image",
            "taxonomyVersion", "environment", "reviewStatus", "imageDisposition", "instances"},
            "Invalid annotation envelope")
        require(annotation["schemaVersion"] == version
                and annotation["projectId"] == self.descriptor.project_id
                and annotation["taxonomyVersion"] == self.descriptor.version,
                "Annotation version or scope mismatch")
        require(isinstance(annotation["instances"], list), "Invalid instances")
        return deepcopy(annotation)

    def encode_annotation(self, annotation):
        result = self._annotation(annotation, "1.0.0")
        result["schemaVersion"] = "2.0.0"
        for i in result["instances"]:
            require(isinstance(i, dict) and set(i) == {"instanceId", "categoryId", "iscrowd", "geometry"},
                    "Unsupported v1 instance fields")
            self._geometry(i)
            i.update(self.reference(i.pop("categoryId"), "INSTANCE"))
        return result

    def decode_annotation(self, annotation):
        result = self._annotation(annotation, "2.0.0")
        result["schemaVersion"] = "1.0.0"
        for i in result["instances"]:
            require(isinstance(i, dict) and set(i) == {
                "instanceId", "category_code", "category_title", "iscrowd", "geometry"},
                "Unsupported v2 instance fields")
            self._geometry(i)
            i["categoryId"] = self.resolve({k: i.pop(k) for k in ("category_code", "category_title")},
                                           "INSTANCE")
        return result

    def encode_material(self, ids):
        validate_material(self._snapshot, ids, complete=True)
        refs = [self.reference(i, "MATERIAL") for i in ids]
        return {"materialCategoryCodes": [r["category_code"] for r in refs],
                "materialCategoryReferences": refs}

    def decode_material(self, fragment):
        require(isinstance(fragment, dict) and set(fragment) == {
            "materialCategoryCodes", "materialCategoryReferences"}, "Invalid material classification")
        refs = fragment["materialCategoryReferences"]
        require(isinstance(refs, list) and len(refs) <= 2000, "Invalid material references")
        ids = [self.resolve(r, "MATERIAL") for r in refs]
        require(fragment["materialCategoryCodes"] == [r["category_code"] for r in refs],
                "Material codes/references mismatch")
        return validate_material(self._snapshot, ids, complete=True)

    def validate_semantics(self, annotation, material, attributes, coco, *, taxonomy_id, taxonomy_sha256):
        """Candidate semantic gate; not a full package, image, QC or auth validator."""
        from .mock_submission import geometry_local, coco_for
        require(taxonomy_id == self.descriptor.taxonomy_id
                and taxonomy_sha256 == self.descriptor.sha256, "Pinned taxonomy mismatch")
        ann = self.decode_annotation(annotation)
        ids = self.decode_material(material)
        image = ann["image"]
        require(isinstance(image, dict) and all(type(image.get(k)) is int and image[k] > 0
                for k in ("width", "height")), "Invalid image dimensions")
        rows = instance_rows(self._snapshot)
        require(all(type(i["iscrowd"]) is int for i in ann["instances"]), "Invalid iscrowd")
        objects = validate_objects([geometry_local(i) for i in ann["instances"]],
                                   image["width"], image["height"], {c["id"]: c["name"] for c in rows})
        from .semantic_binding import validate_disposition
        validate_disposition(self._snapshot, ann["imageDisposition"], objects)
        check_payload(self._snapshot, ids, objects, attributes, complete=True)
        require(same_json(coco, coco_for(image, rows, objects)), "COCO semantic mismatch")
        return ann, ids
