"""Read real verified weights; contend only on a disposable install target."""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

from filelock import FileLock
from backend.studio import model_manager as manager
from desktop.jobs import JobControl

source=Path(sys.argv[1]).resolve()
verified=threading.Event()
outcomes=[]
control=JobControl()
real_verify=manager.verify_weights

def observe_verification(spec,path):
    result=real_verify(spec,path)
    if Path(path).resolve()==source:
        verified.set()
    return result

manager.verify_weights=observe_verification
with tempfile.TemporaryDirectory(prefix="mlf-audit-lock-") as directory:
    root=Path(directory)
    model="sam21-tiny-onnx-fp32"
    lock=FileLock(str(root/(".pack-"+model+".lock")))
    def install():
        try:
            manager.install_weights(model,root,source=source,
                checkpoint=control.checkpoint,publish=control.publish)
            outcomes.append("COMPLETED")
        except Exception as exc:
            outcomes.append(type(exc).__name__)
    worker=threading.Thread(target=install,daemon=True)
    with lock:
        worker.start()
        if not verified.wait(15):
            raise RuntimeError("Real model verification did not finish")
        time.sleep(.05)
        cancelled=control.cancel()
        start=time.monotonic()
        time.sleep(.3)
        report={"realWeightsVerified":True,"cancelAccepted":cancelled,
            "stillWaitingAfterCancellation":worker.is_alive(),
            "observationSeconds":time.monotonic()-start,
            "targetPublishedWhileLocked":manager.checkpoint_path(model,root).exists()}
    worker.join(10)
    report.update(workerExitedAfterUnlock=not worker.is_alive(),outcomeAfterUnlock=outcomes,
                  targetPublished=manager.checkpoint_path(model,root).exists())
    if worker.is_alive():
        raise RuntimeError("Worker failed to exit after releasing audit lock")
print(json.dumps(report,indent=2))
