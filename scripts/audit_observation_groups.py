"""Fail-closed check of declared observation identities, not independent proof."""
import re

def verify_observations(records,manifest,archive_sha,dataset_sha):
    if not isinstance(manifest,dict) or set(manifest)!={"schemaVersion","archiveSha256","datasetManifestSha256","reviewer","items"}:
        raise ValueError("Invalid observation manifest")
    if (manifest["schemaVersion"]!="OBSERVATION_GROUPS_1" or manifest["archiveSha256"]!=archive_sha
            or manifest["datasetManifestSha256"]!=dataset_sha):
        raise ValueError("Observation manifest bound to another export")
    def stable(v):
        if not isinstance(v,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}",v) or v.casefold() in {"unknown","unassigned","none","null","na","n/a","unverified"}:
            raise ValueError("Unresolved observation identity")
        return v
    stable(manifest["reviewer"])
    by_sha={};items=manifest["items"]
    if not isinstance(items,list) or len(items)>100:raise ValueError("Observation inventory")
    for row in items:
        if not isinstance(row,dict) or set(row)!={"sourceSha256","collectionId","siteId","subjectId","sessionId","observationId","evidenceRef"}:
            raise ValueError("Observation fields")
        key=row["sourceSha256"]
        if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{64}",key) or key in by_sha:
            raise ValueError("Duplicate/invalid observation source")
        for k in ("collectionId","siteId","subjectId","sessionId","observationId","evidenceRef"):stable(row[k])
        by_sha[key]=row
    expected={r["sourceSha"] for r in records}
    if set(by_sha)!=expected:raise ValueError("Observation source coverage mismatch")
    seen={};leak=[]
    for record in records:
        row=by_sha[record["sourceSha"]]
        # Collection-wide subject ID (same plant may be photographed across sites),
        # and collection-wide session and observation IDs. Conservative grouping.
        for field in ("subjectId","sessionId","observationId"):
            key=(field,row["collectionId"],row[field])
            prior=seen.setdefault(key,record)
            if prior["split"]!=record["split"]:
                leak.append({"kind":field,"first":prior["id"],"second":record["id"]})
    return {"status":"FAIL" if leak else "DECLARED_GROUPS_CONSISTENT",
            "sourceCount":len(expected),"crossSplitObservationLeakage":leak,
            "reviewer":manifest["reviewer"],"independentIdentityVerified":False,
            "trainingAuthorized":False}
