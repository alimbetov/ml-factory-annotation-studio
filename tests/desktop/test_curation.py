"""Advisory metrics: actual image bytes, deterministic results, no auto-rejection."""
import io
from PIL import Image
from backend.studio.curation import measure,suggest_frames

def png(image):
    f=io.BytesIO()
    image.save(f,format="PNG")
    return f.getvalue()

def test_quality_metrics_and_duplicate_candidates():
    dark=measure(png(Image.new("RGB",(256,256),"black")))
    bright=measure(png(Image.new("RGB",(256,256),"white")))
    assert dark["darkFraction"]==1 and "DARK_CANDIDATE" in dark["warnings"]
    assert bright["brightFraction"]==1 and "BRIGHT_CANDIDATE" in bright["warnings"]
    assert dark["laplacianVariance"]==0
    # High-frequency image with no dark or saturated highlights.
    checker=Image.new("L",(256,256))
    checker.putdata([64 if (x//8+y//8)%2 else 192 for y in range(256) for x in range(256)])
    raw=png(checker)
    quality=measure(raw)
    assert quality==measure(raw)
    assert quality["warnings"]==[]
    results=suggest_frames([("a",quality),("b",measure(raw)),("c",dark)])
    assert results[0]["recommendation"]=="KEEP_CANDIDATE"
    assert results[1]["referenceAssetId"]=="a"
    assert "EXACT_DUPLICATE" in results[1]["flags"]
    assert results[2]["recommendation"]=="MANUAL_REVIEW"

def test_small_images_have_finite_metrics():
    report=measure(png(Image.new("RGB",(1,1),(100,100,100))))
    assert report["laplacianVariance"] is None
    assert "LOW_RESOLUTION_CANDIDATE" in report["warnings"]
