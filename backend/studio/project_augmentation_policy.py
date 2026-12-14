"""Pinned MOCK project policy: explicit dimensions, angles and photometric sequences."""
import json
from .rotation_augmentation import photo_sequence, MAX_PIXELS

def reject(reason):
    raise ValueError("PROJECT_AUGMENTATION_POLICY: "+reason)

def sequence_key(sequence):
    return json.dumps(photo_sequence(sequence),sort_keys=True,separators=(",",":"),allow_nan=False)

def validate(policy):
    if not isinstance(policy,dict) or set(policy)!={"version","targetSizes","angles","photometricVariants"} or type(policy["version"]) is not int or policy["version"]!=1:
        reject("INVALID_FIELDS")
    sizes=policy["targetSizes"]
    if not isinstance(sizes,list) or not 1<=len(sizes)<=32:
        reject("INVALID_TARGET_SIZES")
    for size in sizes:
        if not isinstance(size,list) or len(size)!=2 or any(type(v) is not int or not 1<=v<=8192 for v in size) or size[0]*size[1]>MAX_PIXELS:
            reject("INVALID_TARGET_SIZE")
    if len({tuple(s) for s in sizes})!=len(sizes):
        reject("DUPLICATE_TARGET_SIZE")
    angles=policy["angles"]
    if not isinstance(angles,list) or not 1<=len(angles)<=360 or any(type(a) is not int or not 0<=a<360 for a in angles) or len(set(angles))!=len(angles):
        reject("INVALID_ANGLES")
    variants=policy["photometricVariants"]
    if not isinstance(variants,list) or len(variants)>6 or any(not v for v in variants):
        reject("INVALID_VARIANTS")
    if len({sequence_key(v) for v in variants})!=len(variants):
        reject("DUPLICATE_VARIANTS")
    return policy

def pinned(db, identifier):
    from .semantic_binding import binding, snapshot_for
    bound=binding(db,identifier)
    return (bound,snapshot_for(db,bound).get("augmentationPolicy")) if bound else (None,None)

def require_target(db,identifier,w,h):
    _,policy=pinned(db,identifier)
    if policy is not None and [w,h] not in policy["targetSizes"]:
        reject("TARGET_SIZE_NOT_ALLOWED")

def require_candidate(db,identifier,w,h,params,*,creation=False):
    bound,policy=pinned(db,identifier)
    check_candidate(bound,policy,w,h,params,creation=creation)

def check_candidate(bound,policy,w,h,params,*,creation=False):
    if bound is None:
        return
    if not isinstance(params,dict) or set(params)!={"degrees","photometric"} or type(params["degrees"]) is not int or not 0<=params["degrees"]<360:
        reject("INVALID_CANDIDATE")
    sequence=sequence_key(params["photometric"])
    if policy is None:
        # Existing snapshots remain replayable. Newly created project variants
        # cannot use photometric changes without an explicit policy.
        if creation and params["photometric"]:
            reject("PHOTOMETRIC_POLICY_REQUIRED")
        return
    if [w,h] not in policy["targetSizes"]:
        reject("TARGET_SIZE_NOT_ALLOWED")
    if type(params["degrees"]) is not int or params["degrees"] not in policy["angles"]:
        reject("ANGLE_NOT_ALLOWED")
    if params["photometric"] and sequence not in {sequence_key(v) for v in policy["photometricVariants"]}:
        reject("PHOTOMETRIC_VARIANT_NOT_ALLOWED")
