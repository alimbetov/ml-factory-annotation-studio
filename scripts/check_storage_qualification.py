"""Strict R1 evidence admission; does not admit CAS Primary or physical UAT."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import xml.etree.ElementTree as ET


def cases(module, names):
    return {(f"tests.desktop.{module}", name) for name in names}


def variants(name, ids):
    return [f"{name}[{i}]" for i in ids]


LIFECYCLE = (
    cases("test_storage_retention", ["test_actual_legacy_mirror_crash_retention_and_retry"])
    | cases("test_storage_retention_r1c", [
        "test_managed_backup_registry_and_restore",
        "test_managed_export_and_external_protection",
        "test_actual_managed_coco_and_backup_reopen"])
    | cases("test_professional_workspace", ["test_remove_uploaded_photo_from_workspace_preserves_history"])
    | cases("test_mock_intake", ["test_image_retry_after_restart_and_idempotency",
                               "test_server_video_real_ffmpeg_and_replay"])
    | cases("test_local_video_submission", ["test_local_video_submission"])
    | cases("test_server_video_submission",
            variants("test_video_submission_replay_and_review", ["False","True"])
            + ["test_group_registry_shared_by_users_not_projects"])
)
TWO_ROLE = cases("test_two_role_review_smoke", ["test_two_role_review_smoke"])
STORAGE = (
    cases("test_content_stream_r3", [
        "test_stream_roundtrip_progress_and_no_overwrite",
        "test_cancel_and_corruption_leave_no_new_destination",
        "test_concurrent_candidate_writers_retry_without_replacing",
        "test_exclusive_rename_race_preserves_existing_file",
        "test_legacy_double_link_fails_closed",
        "test_staged_tampering_refused_before_publish",
        "test_final_copy_detects_published_tamper",
        "test_copy_tamper_after_staging_verify",
        "test_legacy_callback_and_empty_contract",
        "test_mixed_writers_do_not_replace",
        "test_unicode_paths",
        "test_unsupported_rename_fails_closed",
        "test_cancel_at_final_checkpoint",
        "test_independent_process_mixed_writers"]
        + variants("test_reject_bad_stream_without_publication",
                   ["max-size","short","long","wrong-sha","empty","bool-limit","zero-size"])
        + variants("test_native_npy_exact_byte_and_value_parity", ["uint8","<u2","<i2"])
        + variants("test_process_exit_at_exclusive_publication_boundary",
                   [f"{b}-{o}" for b in ("before_rename","after_rename")
                    for o in ("put","legacy","copy")])
        + variants("test_retry_finishes_directory_sync", ["legacy","stream"])
        + variants("test_enospc_before_publication", ["put","copy"]))
    | cases("test_storage_design_cli",
            variants("test_storage_cli_dispatch", ["--fixture","--exchange-fixture","--db-copy"])
            + ["test_storage_cli_rejects_multiple_modes"])
)
SIZES = {8*1024**2,64*1024**2,256*1024**2}
SHA = re.compile(r"[0-9a-f]{64}")
LIMIT = 16*1024**2


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    with path.open("rb") as f:
        raw = f.read(LIMIT+1)
    require(0 < len(raw) <= LIMIT, "Missing or oversized evidence")
    return raw


def unique(pairs):
    out = {}
    for k,v in pairs:
        require(k not in out, "Duplicate JSON key")
        out[k] = v
    return out


def invalid_constant(_):
    raise ValueError("Nonfinite JSON constant")


def validate_junit(raw, expected):
    root = ET.fromstring(raw)
    require(root.tag in ("testsuite","testsuites"), "JUnit root")
    suites = [root] if root.tag == "testsuite" else list(root)
    require(len(suites)==1 and suites[0].tag=="testsuite", "JUnit suite")
    suite = suites[0]
    require(all(c.tag in ("testcase","properties","system-out","system-err") for c in suite),
            "Unexpected JUnit suite child")
    rows = list(suite.findall("testcase"))
    require(len(rows)==len(list(root.iter("testcase"))), "Nested JUnit cases")
    keys = [(r.get("classname"),r.get("name")) for r in rows]
    require(len(keys)==len(set(keys)), "Duplicate JUnit case")
    require(set(keys)==expected, f"Unexpected JUnit case identity: missing={sorted(expected-set(keys),key=str)} extra={sorted(set(keys)-expected,key=str)}")
    for key,n in (("tests",len(expected)),("errors",0),("failures",0),("skipped",0)):
        require(suite.get(key)==str(n), "JUnit summary mismatch: "+key)
    for row in rows:
        require(all(c.tag in ("system-out","system-err","properties") for c in row),
                "Non-passing or unknown JUnit outcome")
        require(math.isfinite(float(row.attrib["time"])) and float(row.attrib["time"])>=0,
                "Invalid JUnit time")
    return [{"class":c,"name":n} for c,n in sorted(keys)]


def validate_rss(raw, sha, system, run):
    x = json.loads(raw,object_pairs_hook=unique,parse_constant=invalid_constant)
    require(x["sha"]==sha and x["os"]==system and x["python"].startswith("3.12."),
            "RSS SHA/platform/runtime mismatch")
    require(x["scope"]=="ISOLATED_SYNTHETIC_STREAMING_NOT_CAS_ADMISSION"
            and x["resourceThresholdAdmission"]=="OPEN", "RSS scope mismatch")
    require(x.get("run")==run, "RSS run provenance mismatch")
    require(x.get("memoryMetric")=="process peak working set (Windows) / ru_maxrss (POSIX)",
            "RSS metric identity")
    rows=x["cases"]
    require(type(rows) is list and len(rows)==3, "RSS case count")
    sizes=[r["bytes"] for r in rows]
    require(all(type(n) is int for n in sizes) and set(sizes)==SIZES, "RSS case identity")
    # Independently rebuild the deterministic fixture digest once for each size.
    import random
    block=random.Random(8271).randbytes(1024**2)
    h=hashlib.sha256()
    expected={}
    for i in range(1,257):
        h.update(block)
        if i*len(block) in SIZES:
            expected[i*len(block)]=h.hexdigest()
    for r in rows:
        require(r["integrity"]=="PASS" and SHA.fullmatch(r["sha256"])
                and r["sha256"]==expected[r["bytes"]], "RSS fixture digest")
        for k in ("baselineRssBytes","peakBeforeBytes","peakAfterWriteBytes",
                  "peakAfterCopyBytes","incrementalPeakBytes"):
            require(type(r[k]) is int and r[k]>=0, "RSS byte metric")
        require(0<r["peakBeforeBytes"]<=r["peakAfterWriteBytes"]<=r["peakAfterCopyBytes"]
                and r["incrementalPeakBytes"]==r["peakAfterCopyBytes"]-r["peakBeforeBytes"],
                "RSS peak consistency")
        for k in ("writeSeconds","copySeconds"):
            require(type(r[k]) in (int,float) and math.isfinite(r[k]) and r[k]>0,
                    "RSS timing")
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("desktop","storage"))
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    require(len(LIFECYCLE)==11 and len(TWO_ROLE)==1 and len(STORAGE)==38,"Case inventory")
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    require(re.fullmatch(r"[0-9a-f]{40}",sha) and sha==os.environ["GITHUB_SHA"],
            "Exact SHA mismatch")
    require(not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip(),
            "Tracked checkout changed")
    system=platform.system()
    require(sys.version_info[:2]==(3,12) and {"Linux":"Linux","Darwin":"macOS","Windows":"Windows"}.get(system)==os.environ["RUNNER_OS"],"Runner mismatch")
    report={"sha":sha,"os":system,"python":platform.python_version(),
            "runId":os.environ["GITHUB_RUN_ID"],"attempt":os.environ["GITHUB_RUN_ATTEMPT"],
            "job":os.environ["GITHUB_JOB"],"scope":"R1_ENGINEERING_ONLY_NOT_PHYSICAL_UAT_OR_CAS_PRIMARY",
            "status":"PASS","artifacts":{},"resourceThresholdAdmission":"OPEN"}
    inputs = (("file-lifecycle-junit.xml",LIFECYCLE),("two-role-review-junit.xml",TWO_ROLE)) if a.mode=="desktop" else (("storage-streaming-junit.xml",STORAGE),)
    for name,expected in inputs:
        raw=read(Path(name))
        report["artifacts"][name]={"sha256":hashlib.sha256(raw).hexdigest(),
                                   "cases":validate_junit(raw,expected)}
    if a.mode=="storage":
        run={k:report[k] for k in ("runId","attempt","job")}
        name="storage-streaming-rss.json"
        raw=read(Path(name))
        report["artifacts"][name]={"sha256":hashlib.sha256(raw).hexdigest(),
                                   "cases":validate_rss(raw,sha,system,run)}
    with a.output.open("x",encoding="utf-8") as out:
        json.dump(report,out,indent=2,sort_keys=True,allow_nan=False)
        out.write("\n")
    print(json.dumps({"status":"PASS","mode":a.mode,"sha":sha,"os":system,
                      "cases":{k:len(v["cases"]) for k,v in report["artifacts"].items()}}))


if __name__=="__main__":
    main()
