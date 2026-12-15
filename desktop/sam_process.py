"""Serialized local SAM subprocess. Parent owns no torch model."""
from __future__ import annotations
import multiprocessing as mp
import time

def _serve(conn,model,checkpoint):
    try:
        from backend.studio.segmentation_registry import create_engine
        engine_id = "sam21-" + model if model in {"tiny", "small"} else model
        engine=create_engine(engine_id, None if engine_id == "grabcut" else checkpoint)
        conn.send(("ready",None))
        while True:
            request=conn.recv()
            if request is None:
                return
            identity,png,category,prompts,refine=request
            try:
                engine.set_image(identity,png)
                conn.send(("ok",engine.predict(identity,category,prompts,refine=refine)))
            except Exception as exc:
                conn.send(("error",str(exc)))
    except (EOFError,BrokenPipeError):
        pass
    except Exception as exc:
        try: conn.send(("error",str(exc)))
        except (EOFError,BrokenPipeError,OSError): pass
    finally:
        conn.close()

def _serve_concept(conn,config):
    try:
        from backend.studio.segmentation_registry import create_concept_engine
        engine=create_concept_engine("sam3-concept",**config)
        conn.send(("ready",None))
        while True:
            request=conn.recv()
            if request is None:return
            try:conn.send(("ok",engine.predict_concepts(*request)))
            except Exception as exc:conn.send(("error",str(exc)))
    except (EOFError,BrokenPipeError):pass
    except Exception as exc:
        try:conn.send(("error",str(exc)))
        except (EOFError,BrokenPipeError,OSError):pass
    finally:conn.close()

class SamProcess:
    def __init__(self):
        self.process=None;self.conn=None;self.key=None

    def close(self):
        if self.conn is not None:
            self.conn.close()
        if self.process is not None:
            if self.process.is_alive():
                self.process.terminate()
            self.process.join(3)
            if self.process.is_alive():
                self.process.kill();self.process.join()
            self.process.close()
        self.process=self.conn=self.key=None

    def _receive(self,control,timeout=180):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            control.checkpoint()
            if self.conn.poll(.1):
                status,value=self.conn.recv()
                if status=="error": raise RuntimeError(value)
                return status,value
            if not self.process.is_alive():
                raise RuntimeError("SAM process exited")
        raise TimeoutError("SAM CPU timeout")

    def predict(self,model,checkpoint,identity,png,category,prompts,refine,control):
        try:
            key=(model,str(checkpoint))
            if self.key!=key or self.process is None or not self.process.is_alive():
                self.close()
                if refine is not None:
                    raise ValueError("Previous inference session lost; clear prompts")
                ctx=mp.get_context("spawn")
                parent,child=ctx.Pipe()
                self.conn=parent
                self.process=ctx.Process(target=_serve,args=(child,model,str(checkpoint)),daemon=True)
                try: self.process.start()
                finally: child.close()
                self.key=key
                if self._receive(control)[0]!="ready": raise RuntimeError("Invalid SAM handshake")
            control.checkpoint()
            self.conn.send((identity,png,category,prompts,refine))
            status,result=self._receive(control)
            if status!="ok": raise RuntimeError("Invalid SAM response")
            control.checkpoint()
            if result.image!=identity or result.category!=category or result.model!=model:
                raise ValueError("SAM result identity mismatch")
            from backend.studio.segmentation import require_consistent_proposal
            require_consistent_proposal(result,prompts)
            return result
        except BaseException:
            self.close()
            raise


    def predict_concepts(self,config,identity,png,category,prompt,control):
        """Use the same serialized cancellable process boundary as legacy SAM."""
        try:
            key=("sam3-concept",tuple(sorted(config.items())))
            if self.key!=key or self.process is None or not self.process.is_alive():
                self.close()
                ctx=mp.get_context("spawn");parent,child=ctx.Pipe()
                self.conn=parent
                self.process=ctx.Process(target=_serve_concept,args=(child,config),daemon=True)
                try:self.process.start()
                finally:child.close()
                self.key=key
                if self._receive(control,300)[0]!="ready":raise RuntimeError("Invalid concept handshake")
            control.checkpoint()
            self.conn.send((identity,png,category,prompt))
            status,batch=self._receive(control,300)
            control.checkpoint()
            if status!="ok":raise RuntimeError("Invalid concept response")
            from backend.studio.concept_segmentation import ConceptBatch,SAM3_MODEL
            if (not isinstance(batch,ConceptBatch) or batch.image!=identity or batch.category!=category
                    or batch.prompt!=prompt or batch.model!=SAM3_MODEL or batch.model_sha256!=config["expected_sha"]):
                raise ValueError("Concept result identity mismatch")
            return batch.validate()
        except BaseException:
            self.close()
            raise
