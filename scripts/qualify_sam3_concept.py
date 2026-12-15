"""Explicit local CUDA SAM3 qualification. No automatic downloads or quality admission."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import time
from PIL import Image
from backend.studio.images import import_image,digest
from backend.studio.segmentation import ImageIdentity
from backend.studio.concept_segmentation import ConceptPrompt,SAM3_MODEL,SAM3_CODE_REVISION
from backend.studio.segmentation_registry import create_concept_engine

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",required=True);p.add_argument("--checkpoint",required=True)
    p.add_argument("--checkpoint-sha256",required=True);p.add_argument("--license-ack",required=True)
    p.add_argument("--image",type=Path,required=True);p.add_argument("--text",required=True)
    p.add_argument("--box",type=float,nargs=4,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if a.output.exists():p.error("Use a new evidence file")
    report={"scope":"ACTUAL_SAM3_CUDA_EXECUTION_NOT_ACCURACY_OR_COMMERCIAL_ADMISSION",
            "sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "upstreamSha":SAM3_CODE_REVISION,"checkpointSha256":a.checkpoint_sha256,
            "status":"FAIL","controls":[]}
    try:
        canonical=import_image(a.image.read_bytes())
        png=canonical["canonical"];im=ImageIdentity("qualification",digest(png),0,canonical["width"],canonical["height"])
        report["imageSha256"]=im.sha256
        engine=create_concept_engine(SAM3_MODEL,source=a.source,checkpoint=a.checkpoint,expected_sha=a.checkpoint_sha256,license_ack=a.license_ack)
        report["cudaDevice"]=engine.torch.cuda.get_device_name(0);report["torchVersion"]=engine.torch.__version__
        for mode,prompt in (("TEXT",ConceptPrompt(text=a.text)),("VISUAL_BOX",ConceptPrompt(example_box=tuple(a.box)))):
            start=time.perf_counter()
            batch=engine.predict_concepts(im,png,"qualification-category",prompt).validate()
            if not batch.proposals:raise ValueError(mode+": no positive candidate on selected positive fixture")
            report["controls"].append({"mode":mode,"instances":len(batch.proposals),"elapsedMs":(time.perf_counter()-start)*1000,
                "prompt":prompt.evidence(im),"scores":[p.score for p in batch.proposals],
                "maskSha256":[hashlib.sha256(p.counts.encode()).hexdigest() for p in batch.proposals]})
        report["status"]="PASS"
    except Exception as exc:
        report["error"]=str(exc)
    a.output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps(report,allow_nan=False))
    return 0 if report["status"]=="PASS" else 1

if __name__=="__main__":raise SystemExit(main())
