"""Independent code/title resolution for COCO evidence (no Studio adapter import)."""
import re

def require(ok,message):
    if not ok: raise ValueError(message)

def instance_category(annotation, instance, taxonomy):
    cats=[c for c in taxonomy["categories"] if c["active"] and c["assignable"] and c["scope"] in ("INSTANCE","BOTH")]
    if annotation.get("schemaVersion")=="2.0.0":
        require(set(instance)=={"instanceId","category_code","category_title","iscrowd","geometry"},
                "Invalid v2 instance fields")
        code=instance["category_code"]
        require(isinstance(code,str) and re.fullmatch(r"(?!000)[0-9]{3}(?:000000|(?!000)[0-9]{3}[0-9]{3})",code),
                "Invalid numeric category")
        found=[c for c in cats if c["code"]==code and c["name"]==instance["category_title"]]
    else:
        require(annotation.get("schemaVersion")=="1.0.0" and set(instance)=={
            "instanceId","categoryId","iscrowd","geometry"},"Invalid v1 instance fields")
        found=[c for c in cats if c["categoryId"]==instance["categoryId"]]
    require(len(found)==1,"Unknown or mismatched category")
    return found[0]["cocoId"]

def validate_category_profile(annotation, metadata, taxonomy):
    """Independent MOCK profile check; no import of the production compiler.
    The family allowlist is intentionally local, not LIVE negotiation.
    """
    project=taxonomy.get("projectId")
    family=taxonomy.get("taxonomyId")
    is_mlh915=project in ("plants","industrial") and family==project+"-mlh915-h9-333-taxonomy"
    if not is_mlh915:
        require("categoryCodeProfile" not in metadata,"Unexpected mlH915 profile")
        return
    require(annotation.get("schemaVersion")=="2.0.0"
            and metadata.get("categoryCodeProfile")=="H9_333_V1"
            and metadata.get("categoryContractVersion")=="2.0.0","mlH915 profile mismatch")
    require(annotation.get("projectId")==metadata.get("projectId")==project
            and metadata.get("taxonomyId")==family
            and annotation.get("taxonomyVersion")==metadata.get("taxonomyVersion")==taxonomy.get("taxonomyVersion"),
            "mlH915 context mismatch")
    cats=taxonomy["categories"]
    by_id={c["categoryId"]:c for c in cats}
    require(len(by_id)==len(cats) and len({c["code"] for c in cats})==len(cats),"Duplicate category")
    for c in cats:
        code=c["code"]
        require(isinstance(code,str) and re.fullmatch(r"(?!000)[0-9]{3}(?:000000|(?!000)[0-9]{3}[0-9]{3})",code),
                "Invalid mlH915 code")
        expected_parent=None if code[3:]=="000000" else (
            code[:3]+"000000" if code[6:]=="000" else code[:6]+"000")
        parent=by_id.get(c["parentId"])
        require((c["parentId"] is None or parent is not None)
                and (parent["code"] if parent else None)==expected_parent,"mlH915 parent mismatch")
        require(c["scope"] in ("MATERIAL","INSTANCE","BOTH") and type(c["assignable"]) is bool,
                "Invalid category eligibility")
        expected=int(code) if c["assignable"] and c["scope"] in ("INSTANCE","BOTH") else None
        require(type(c["cocoId"]) is type(expected) and c["cocoId"]==expected,"mlH915 COCO ID mismatch")
