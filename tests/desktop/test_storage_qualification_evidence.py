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
    row={"bytes":8*1024**2}
    report={"sha":"a"*40,"os":"Linux","python":"3.12.0",
            "scope":"ISOLATED_SYNTHETIC_STREAMING_NOT_CAS_ADMISSION",
            "resourceThresholdAdmission":"OPEN","cases":[row,{"bytes":64*1024**2},{"bytes":256*1024**2}]}
    if tamper=="sha":
        report["sha"]="b"*40
    elif tamper=="os":
        report["os"]="Windows"
    elif tamper=="scope":
        report["resourceThresholdAdmission"]="PASS"
    elif tamper=="runtime":
        report["python"]="3.13.0"
    else:
        report["cases"][1]=row
    with pytest.raises(ValueError):
        validate_rss(json.dumps(report).encode(),"a"*40,"Linux")
