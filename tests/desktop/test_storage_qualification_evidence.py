"""Negative evidence-gate tests; no synthetic report is actual CI evidence."""
import json
import xml.etree.ElementTree as ET

import pytest

from scripts.check_storage_qualification import (
    LIFECYCLE, STORAGE, TWO_ROLE, validate_junit, validate_rss,
)


def xml(expected):
    root=ET.Element("testsuites")
    suite=ET.SubElement(root,"testsuite",tests=str(len(expected)),errors="0",failures="0",skipped="0")
    for c,n in sorted(expected):
        ET.SubElement(suite,"testcase",classname=c,name=n,time="0.1")
    return root,suite


@pytest.mark.parametrize("expected",[LIFECYCLE,TWO_ROLE,STORAGE],ids=["lifecycle","review","storage"])
def test_exact_junit_identity(expected):
    root,_=xml(expected)
    assert len(validate_junit(ET.tostring(root),expected))==len(expected)


@pytest.mark.parametrize("tamper",["duplicate","replacement","missing","skip","error","failure","summary","nested","nan-time"])
def test_junit_rejects_invalid_evidence(tamper):
    root,suite=xml(LIFECYCLE)
    first,second=list(suite)[:2]
    if tamper=="duplicate":
        first.attrib.update(second.attrib)
    elif tamper=="replacement":
        first.set("name","unrelated")
    elif tamper=="missing":
        suite.remove(first)
    elif tamper in ("skip","error","failure"):
        ET.SubElement(first,"skipped" if tamper=="skip" else tamper)
    elif tamper=="summary":
        suite.set("failures","1")
    elif tamper=="nested":
        ET.SubElement(ET.SubElement(suite,"testsuite"),"testcase",name="hidden")
    else:
        first.set("time","nan")
    with pytest.raises(ValueError):
        validate_junit(ET.tostring(root),LIFECYCLE)


@pytest.mark.parametrize("tamper",["sha","os","duplicate","scope","runtime"])
def test_rss_rejects_wrong_scope_or_identity(tamper):
    report=rss_fixture()
    if tamper=="sha":
        report["sha"]="b"*40
    elif tamper=="os":
        report["os"]="Windows"
    elif tamper=="scope":
        report["resourceThresholdAdmission"]="PASS"
    elif tamper=="runtime":
        report["python"]="3.13.0"
    else:
        report["cases"][1]=dict(report["cases"][0])
    reason={"sha":"RSS SHA/platform/runtime mismatch","os":"RSS SHA/platform/runtime mismatch",
            "runtime":"RSS SHA/platform/runtime mismatch","scope":"RSS scope mismatch",
            "duplicate":"RSS case identity"}[tamper]
    with pytest.raises(ValueError,match=reason):
        validate_rss(json.dumps(report).encode(),"a"*40,"Linux",RUN)


# Frozen synthetic evidence shape; digests from the actual 2cc237b Windows
# measurement, not invented measurement results or current CI evidence.
RUN={"runId":"123","attempt":"1","job":"isolated"}
DIGESTS={
    8:"7ab83b5f3493eade762aa5b360e74bd16f43929af66b0f057135a6a1bab74861",
    64:"843412f971fe72894b3ed5450a65f30ceb0efe3de979e759bdcffd750020d1f8",
    256:"08ce61c016e4123cdca533a827e897feb0e5792e934a2154ce75a2c91a32b4ba",
}


def rss_fixture():
    return {"sha":"a"*40,"os":"Linux","python":"3.12.0","run":dict(RUN),
            "scope":"ISOLATED_SYNTHETIC_STREAMING_NOT_CAS_ADMISSION",
            "memoryMetric":"process peak working set (Windows) / ru_maxrss (POSIX)",
            "resourceThresholdAdmission":"OPEN",
            "cases":[{"bytes":n*1024**2,"sha256":digest,"integrity":"PASS",
                      "baselineRssBytes":100,"peakBeforeBytes":200,
                      "peakAfterWriteBytes":210,"peakAfterCopyBytes":220,
                      "incrementalPeakBytes":20,"writeSeconds":0.1,"copySeconds":0.2}
                     for n,digest in DIGESTS.items()]}


def test_rss_full_evidence():
    report=rss_fixture()
    assert validate_rss(json.dumps(report).encode(),"a"*40,"Linux",RUN)==report["cases"]


@pytest.mark.parametrize("tamper",["run","attempt","metric","digest","peak","increment",
                                   "time","nonfinite","boolean","duplicate-key"])
def test_rss_rejects_full_evidence_tamper(tamper):
    report=rss_fixture()
    row=report["cases"][0]
    if tamper=="run":
        report["run"]["runId"]="456"
    elif tamper=="attempt":
        report["run"]["attempt"]="2"
    elif tamper=="metric":
        report["memoryMetric"]="current RSS"
    elif tamper=="digest":
        row["sha256"]="0"*64
    elif tamper=="peak":
        row["peakAfterWriteBytes"]=221
    elif tamper=="increment":
        row["incrementalPeakBytes"]=21
    elif tamper=="time":
        row["copySeconds"]=0
    elif tamper=="nonfinite":
        row["writeSeconds"]=float("inf")
    elif tamper=="boolean":
        row["baselineRssBytes"]=True
    raw=json.dumps(report).encode()
    if tamper=="duplicate-key":
        raw=b'{"sha":"'+b'a'*40+b'",'+raw[1:]
    reason={"run":"RSS run provenance mismatch","attempt":"RSS run provenance mismatch",
            "metric":"RSS metric identity","digest":"RSS fixture digest",
            "peak":"RSS peak consistency","increment":"RSS peak consistency",
            "time":"RSS timing","nonfinite":"Nonfinite JSON constant",
            "boolean":"RSS byte metric","duplicate-key":"Duplicate JSON key"}[tamper]
    with pytest.raises(ValueError,match=reason):
        validate_rss(raw,"a"*40,"Linux",RUN)


def test_junit_rejects_hidden_suite_error():
    root,suite=xml(LIFECYCLE)
    ET.SubElement(suite,"error",message="unreported suite error")
    with pytest.raises(ValueError):
        validate_junit(ET.tostring(root),LIFECYCLE)
