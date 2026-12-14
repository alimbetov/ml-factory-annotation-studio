"""Pinned public photo mechanical qualification, no domain label claim."""
import hashlib,io,json,math,os,sys,zipfile
from pathlib import Path
import urllib.request
import urllib.error
import time
import numpy as np
from PIL import Image
from pycocotools import mask as cm
from backend.studio.service import Studio
from backend.studio.preparation import Recipe
from backend.studio.geometry import coco_stats
from backend.studio.images import import_image
from desktop.rotation_preview_dialog import RotationPreviewDialog
from PySide6.QtWidgets import QApplication

ARCHIVE_SHA="18d6849cf28609c77fecfd35106a99d422b6a8fb68918b0d99dcd6b33652d96f"
PHOTO_SHA="7102211c2eae1da52baba522c993d571c61513458b06ff307f9f5639ddeddfef"
URL="https://zenodo.org/records/19931904/files/CoffeeLeaf-CO.zip?download=1"
MEMBER="CoffeeLeaf-CO/images/train/ROYA_RECORTES_14.jpg"

def acquire(out):
    archive=out/"public-source.zip"
    if not archive.exists():
        partial=archive.with_suffix(".part")
        for attempt in range(3):
            total=0
            try:
                with urllib.request.urlopen(URL,timeout=90) as response, partial.open("wb") as f:
                    while chunk:=response.read(1024*1024):
                        total+=len(chunk)
                        if total>256*1024**2:raise ValueError("Public archive size exceeded")
                        f.write(chunk)
                with partial.open("rb") as f:
                    if hashlib.file_digest(f,"sha256").hexdigest()!=ARCHIVE_SHA:
                        raise ValueError("Archive checksum mismatch")
                partial.replace(archive)
                break
            except (urllib.error.URLError,TimeoutError,ConnectionError):
                if attempt==2:raise
                time.sleep(2**attempt)
            finally:
                partial.unlink(missing_ok=True)
    with archive.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=ARCHIVE_SHA:raise ValueError("Archive checksum mismatch")
    with zipfile.ZipFile(archive) as z:
        if z.getinfo(MEMBER).file_size>2*1024**2:raise ValueError("Photo too large")
        return z.read(MEMBER)

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    cached=out/"C087.jpg"
    raw=Path(sys.argv[2]).read_bytes() if len(sys.argv)>2 else (cached.read_bytes() if cached.is_file() else acquire(out))
    if hashlib.sha256(raw).hexdigest()!=PHOTO_SHA:raise ValueError("Photo checksum mismatch")
    photo=out/"C087.jpg";photo.write_bytes(raw)
    canonical=import_image(raw)
    assert (canonical["width"],canonical["height"])==(960,960)
    original=np.asarray(Image.open(io.BytesIO(canonical["canonical"])))
    # Demonstration polygon only: engineering coordinate/mask oracle, not
    # verified disease/leaf label. Never approve/export as real training data.
    points=[[150,180],[220,180],[220,250],[150,250]]
    with Studio(out/"workspace") as s:
        root=s.import_file(photo);a=s.prepare_image(root["id"],0,Recipe(crop=(224,224,512,512)))
        d=s.save(a["id"],0,[{"id":"p","categoryId":"class-1","points":points}])
        a=s.approve_mock(a["id"],d["revision"])
        p=s.inspect_rotation_profile(a["id"],a["revision"],"EXPERT")
        assert p["report"]["admitted"]==35
        app=QApplication.instance() or QApplication([])
        sample=p["sample"];sample.update(plan=p["plan"],report=p["report"])
        dialog=RotationPreviewDialog(sample);dialog.show();app.processEvents()
        assert all(not v.pixmap().isNull() for v in dialog.views)
        dialog.grab().save(str(out/"qt-preview.png"));dialog.reject()
        children=s.augment_rotation_profile(a["id"],a["revision"],"EXPERT",confirmation_token=p["confirmationToken"])
        base=cm.decode(cm.merge(cm.frPyObjects([[v for p in points for v in p]],512,512)))
        rows=[]
        for arow,child in zip(p["report"]["entries"],children):
            angle=arow["parameters"]["degrees"]
            assert (child["width"],child["height"],child["status"])==(512,512,"DRAFT")
            theta=math.radians(angle);c,t=math.cos(theta),math.sin(theta)
            if angle%90==0:c,t={90:(0,1),180:(-1,0),270:(0,-1)}[angle]
            yy,xx=np.indices((512,512),dtype=np.float64)
            ax=np.floor(c*(xx+.5-256)-t*(yy+.5-256)+256).astype(int)
            by=np.floor(t*(xx+.5-256)+c*(yy+.5-256)+256).astype(int)
            valid=(ax>=0)&(ax<512)&(by>=0)&(by<512)
            mask=np.zeros_like(base);mask[valid]=base[by[valid],ax[valid]]
            np.testing.assert_array_equal(cm.decode(coco_stats(child["objects"][0],512,512)["rle"]),mask)
            data=s.get_image(child["id"])
            actual=np.asarray(Image.open(io.BytesIO(data)))
            if angle%90==0:expected=np.rot90(original[224:736,224:736],angle//90)
            else:expected=np.asarray(Image.fromarray(original).transform((512,512),Image.Transform.AFFINE,
                (c,-t,480-c*256+t*256,t,c,480-t*256-c*256),resample=Image.Resampling.BICUBIC))
            np.testing.assert_array_equal(actual,expected)
            if angle in (10,20,90):(out/f"sample-{angle}.png").write_bytes(data)
            rows.append({"angle":angle,"imageSha256":hashlib.sha256(data).hexdigest(),"status":"PASS","draft":True})
        assert len(rows)==35
        report={"sourceDoi":"10.5281/zenodo.19931904","license":"CC-BY-4.0","sourcePhotoSha256":PHOTO_SHA,
                "commit":os.getenv("GITHUB_SHA","LOCAL"),"status":"PASS","cases":rows,
                "annotationScope":"DEMONSTRATION_POLYGON_NOT_DOMAIN_GROUND_TRUTH","trainingAuthorized":False,
                "physicalDesktopQualified":False}
        (out/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        print("SARA_REAL_PHOTO: 35/35 mechanical source and mask checks; drafts only")

if __name__=="__main__":main()
