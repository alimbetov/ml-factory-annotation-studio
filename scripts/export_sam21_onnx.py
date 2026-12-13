"""Reproducible candidate export of official pinned SAM 2.1 encoder and decoder.
PyTorch required only in export environment. Never downloads weights implicitly.
"""
import argparse
import json
from pathlib import Path
import numpy as np
import torch
import torchvision
import onnx
from sam2.build_sam import build_sam2
from backend.studio.sam_cpu import MODELS,SAM_CODE_COMMIT,verify_checkpoint
from backend.studio.sam_onnx_cpu import FEATURES,file_sha


class Encoder(torch.nn.Module):
    def __init__(self,model):
        super().__init__();self.model=model

    def forward(self,image):
        backbone=self.model.forward_image(image)
        _,features,_,_=self.model._prepare_backbone_features(backbone)
        if self.model.directly_add_no_mem_embed:
            features[-1]=features[-1]+self.model.no_mem_embed
        return tuple(f.permute(1,2,0).reshape(shape) for f,shape in zip(features,FEATURES.values()))


class Decoder(torch.nn.Module):
    def __init__(self,model):
        super().__init__();self.prompt=model.sam_prompt_encoder;self.decoder=model.sam_mask_decoder

    def forward(self,high_res_0,high_res_1,image_embed,point_coords,point_labels,mask_input,has_mask):
        # Padding is supplied by caller. Always evaluate both dense prompt paths.
        sparse=self.prompt._embed_points(point_coords,point_labels,pad=False)
        dense=self.prompt._embed_masks(mask_input)
        no_mask=self.prompt.no_mask_embed.weight.reshape(1,-1,1,1).expand_as(dense)
        flag=has_mask.reshape(1,1,1,1)
        dense=flag*dense+(1-flag)*no_mask
        masks,scores,_,_=self.decoder.predict_masks(image_embeddings=image_embed,
            image_pe=self.prompt.get_dense_pe(),sparse_prompt_embeddings=sparse,
            dense_prompt_embeddings=dense,repeat_image=False,
            high_res_features=[high_res_0,high_res_1])
        return masks,scores


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("variant",choices=MODELS)
    p.add_argument("checkpoint",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args();path=verify_checkpoint(a.checkpoint,a.variant)
    a.output.mkdir(parents=True,exist_ok=False)
    torch.set_num_threads(4);torch.manual_seed(0)
    model=build_sam2(MODELS[a.variant][0],str(path),device="cpu",apply_postprocessing=False).eval()
    if model.sam_mask_decoder.dynamic_multimask_via_stability:
        raise ValueError("Unexpected dynamic stability policy")
    encoder=Encoder(model).eval();decoder=Decoder(model).eval()
    sample=torch.zeros((1,3,1024,1024),dtype=torch.float32)
    with torch.no_grad():
        feats=encoder(sample)
        assert [tuple(f.shape) for f in feats]==list(FEATURES.values())
        opts=dict(opset_version=17,dynamo=False,external_data=False,do_constant_folding=True)
        torch.onnx.export(encoder,(sample,),str(a.output/"encoder.onnx"),
                          input_names=["image"],output_names=list(FEATURES),**opts)
        torch.onnx.export(decoder,(*feats,torch.tensor([[[512.,512.],[0.,0.]]]),
            torch.tensor([[1,-1]],dtype=torch.int32),torch.zeros((1,1,256,256)),
            torch.zeros(1)),str(a.output/"decoder.onnx"),
            input_names=[*FEATURES,"point_coords","point_labels","mask_input","has_mask"],
            output_names=["low_res_masks","scores"],
            dynamic_axes={"point_coords":{1:"prompts"},"point_labels":{1:"prompts"}},**opts)
    graphs={}
    for name in ("encoder.onnx","decoder.onnx"):
        file=a.output/name
        graph=onnx.load(str(file),load_external_data=False)
        assert all(t.data_location!=onnx.TensorProto.EXTERNAL for t in graph.graph.initializer)
        onnx.checker.check_model(str(file))
        graphs[name]={"sha256":file_sha(file),"sizeBytes":file.stat().st_size}
    manifest={"schema":"SAM21_ONNX_SPLIT_FP32_1","variant":a.variant,"sourceCommit":SAM_CODE_COMMIT,
              "checkpointSha256":MODELS[a.variant][2],"opset":17,
              "exporter":{"torch":torch.__version__,"torchvision":torchvision.__version__,
                          "onnx":onnx.__version__},"graphs":graphs}
    file=a.output/"manifest.json"
    file.write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(dict(manifest,manifestSha256=file_sha(file))),flush=True)

if __name__=="__main__": main()
