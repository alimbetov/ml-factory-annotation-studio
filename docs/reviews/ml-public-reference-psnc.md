# Public external reference benchmark — PSNC
Source PSNC, Plant leaves image segmentation dataset (2025), version 0.1.0, DOI 10.5281/zenodo.14707857, CC BY 4.0. Dataset description reports 397 images and expert-verified field annotations. Original archive published MD5 ea5fa4b2b38cf9be498a20af37ceb183; SHA-256 calculated and retained. Dataset and model bytes are not committed or uploaded by workflow.
 
Public reference is NOT independently adjudicated project golden data. Use only disease segmentation pairs, reject ambiguous orientation or dimensions, nonbinary masks, tiny/empty targets and exact duplicates. Explicit derived protocol: RGB long edge <=1024, nearest mask resize, largest 8-connected lesion, area-ranked 50 cases, 5 area strata, fixed oracle prompts from reference mask, no model-dependent selection. This measures interactive single-region segmentation on resized published images, not all lesions, diagnostic accuracy or human productivity. Observation IDs identify public files, not verified independent plants; potential pretraining overlap unknown. No assertion of commercial training clearance beyond source license terms. Original paths and hashes, source attribution, derivation and selection report retained. Public reference flag separate from existing independent gate, never mark R3D accepted from this experiment.
 
Commands from root with installed pinned CPU runtime and weights:
```bash
curl -fL -o psnc.zip 'https://zenodo.org/records/14707857/files/dataset.zip?download=1'
python -m scripts.prepare_psnc_reference psnc.zip public-reference
python -m scripts.qualify_ai_suite public-reference ~/MLF_Models public-suite --threads 4 --public-reference
```
 
CI runs sequential four models on same Linux runner and fixed manifest, retains actual reports, failures and sampled RSS. Target 50/200/1200, no actual result declared until logs/artifacts. Existing engineering SHA 4cf66cec7679c0f9c136cfb5b4b24b56fa610f25 4/4 green; this new SHA requires fresh qualification. Real project golden/physical UAT/LIVE remain separate.
