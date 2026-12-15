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
