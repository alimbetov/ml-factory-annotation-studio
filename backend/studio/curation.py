"""Bounded, deterministic advisory curation metrics. Never infer semantic truth."""
from __future__ import annotations

import io
import numpy as np
from PIL import Image
from .images import digest, MAX_PIXELS

PROFILE = "ADVISORY_RGB_LUMA_512_V1"

def measure(png):
    with Image.open(io.BytesIO(png)) as source:
        w,h = source.size
        if source.format != "PNG" or w*h > MAX_PIXELS or source.n_frames != 1:
            raise ValueError("Expected bounded canonical PNG")
        source.thumbnail((512,512),Image.Resampling.LANCZOS)
        gray = source.convert("L")
        values = np.asarray(gray,dtype=np.float64)
        tiny = np.asarray(gray.resize((9,8),Image.Resampling.LANCZOS))
    hsh = sum(int(v)<<i for i,v in enumerate((tiny[:,1:] > tiny[:,:-1]).ravel()))
    lap = (values[:-2,1:-1]+values[2:,1:-1]+values[1:-1,:-2]+values[1:-1,2:]-4*values[1:-1,1:-1])
    report = {"profile":PROFILE,"sha256":digest(png),"width":w,"height":h,
              "sampleWidth":values.shape[1],"sampleHeight":values.shape[0],
              "meanLuma":round(float(values.mean()),4),"lumaStd":round(float(values.std()),4),
              "darkFraction":round(float((values<=10).mean()),6),
              "brightFraction":round(float((values>=245).mean()),6),
              "laplacianVariance":round(float(lap.var()),4) if lap.size else None,
              "dHash":f"{hsh:016x}","warnings":[]}
    if report["darkFraction"] >= .8: report["warnings"].append("DARK_CANDIDATE")
    if report["brightFraction"] >= .8: report["warnings"].append("BRIGHT_CANDIDATE")
    if report["laplacianVariance"] is not None and report["laplacianVariance"] < 30:
        report["warnings"].append("LOW_DETAIL_CANDIDATE")
    if min(w,h)<128: report["warnings"].append("LOW_RESOLUTION_CANDIDATE")
    return report


def suggest_frames(items):
    """Ordered frame candidates. No deletion, split or automatic rejection.
    Items contain id and measured report; compare to last recommended frame.
    """
    seen = {}
    previous = None
    result = []
    for identifier, report in items:
        flags = list(report["warnings"])
        duplicate = seen.get(report["sha256"])
        distance = None
        if previous is not None:
            distance = (int(report["dHash"],16)^int(previous[1]["dHash"],16)).bit_count()
        if duplicate is not None:
            flags.append("EXACT_DUPLICATE")
        elif distance is not None and distance <= 4:
            flags.append("NEAR_DUPLICATE_CANDIDATE")
            duplicate = previous[0]
        recommended = not flags
        if recommended:
            previous = (identifier,report)
        seen.setdefault(report["sha256"],identifier)
        result.append({"assetId":identifier,"quality":report,"flags":flags,
                       "referenceAssetId":duplicate,"hashDistance":distance,
                       "recommendation":"KEEP_CANDIDATE" if recommended else "MANUAL_REVIEW"})
    return result
