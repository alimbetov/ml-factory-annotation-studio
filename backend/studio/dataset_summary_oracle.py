"""Independent statistical verification of the archived COCO/provenance.
Intentionally does not import dataset_summary or call its summarizer.
"""
from collections import defaultdict
from .mock_submission import require

def verify_statistics(summary,coco,files,frozen,taxonomy,provenance):
    """Recompute all count fields using direct sets of image/annotation IDs."""
    items={i["imageId"]:i for i in frozen["items"]}
    require(len(items)==len(frozen["items"]),"Oracle duplicate snapshot items")
    by_image={i["id"]:i for i in coco["images"]}
    require(len(by_image)==len(coco["images"]),"Oracle duplicate image IDs")
    canonical=set();augmented=set();negative=set();source={};group={};sizes={};split={}
    category_images=defaultdict(set);category_anns=defaultdict(set);material_images=defaultdict(set)
    all_annotations=defaultdict(set)
    coco_categories_by_image=defaultdict(list)
    for ann in coco["annotations"]:
        coco_categories_by_image[ann["image_id"]].append(ann["category_id"])
    categories=[c for c in taxonomy["categories"] if c["active"] and c["assignable"]]
    inst={c["cocoId"]:c for c in categories if c["scope"] in ("INSTANCE","BOTH")}
    mat={c["categoryId"]:c for c in categories if c["scope"] in ("MATERIAL","BOTH")}
    codes={c["code"]:c for c in mat.values()}
    require(len(inst)==sum(c["scope"] in ("INSTANCE","BOTH") for c in categories),"Oracle duplicate COCO category")
    require(len(coco["categories"])==len(inst) and {c["id"]:c["name"] for c in coco["categories"]}=={k:v["name"] for k,v in inst.items()},"Oracle taxonomy")
    seen_assets=set();seen_paths=set()
    for key,im in by_image.items():
        path=im["file_name"];f=files[path];asset=f["imageId"];item=items[asset];p=provenance[asset]
        require(asset not in seen_assets and path not in seen_paths and p["datasetItem"]==item,"Oracle provenance identity")
        seen_assets.add(asset);seen_paths.add(path)
        a=p["annotation"];m=p["submissionMetadata"]
        require(a["revision"]==item["annotationRevision"] and a["image"]["sha256"]==item["imageSha256"]==f["sha256"] and a["image"]["imageId"]==asset,"Oracle revision identity")
        require(f["split"]==item["split"] and f["groupId"]==item["groupId"] and m["sourceSha256"]==item["sourceSha256"] and m["groupId"]==item["groupId"],"Oracle source identity")
        is_aug=m.get("format")=="MLF_MOCK_SEMANTIC_SUBMISSION_8"
        require(is_aug==(f["kind"]=="AUGMENTED_IMAGE") and (not is_aug or item["split"]=="TRAIN"),"Oracle SARA")
        (augmented if is_aug else canonical).add(key)
        source[key]=(item["sourceId"],item["sourceVersion"]);group[key]=item["groupId"];sizes[key]=(im["width"],im["height"]);split[key]=item["split"]
        require(sizes[key]==(f["width"],f["height"]),"Oracle dimensions")
        if a["imageDisposition"]=="NEGATIVE":negative.add(key)
        else:require(a["imageDisposition"]=="ANNOTATED","Oracle disposition")
        if "materialCategoryCodes" in m:
            labels=m["materialCategoryCodes"];refs=m["materialCategoryReferences"]
            require(refs==[{"category_code":code,"category_title":codes[code]["name"]} for code in labels],"Oracle material titles")
        else:labels=[mat[v]["code"] for v in m["materialCategoryIds"]]
        require(len(labels)==len(set(labels)) and all(v in codes for v in labels),"Oracle material categories")
        for code in labels:material_images[code].add(key)
        # Verify annotation category multiplicity against independent original annotation.
        wire=[]
        for obj in a["instances"]:
            if a["schemaVersion"]=="2.0.0":
                matches=[c["cocoId"] for c in inst.values() if (c["code"],c["name"])==(obj["category_code"],obj["category_title"])]
            else:matches=[c["cocoId"] for c in inst.values() if c["categoryId"]==obj["categoryId"]]
            require(len(matches)==1,"Oracle wire category")
            wire.append(matches[0])
        require(sorted(wire)==sorted(coco_categories_by_image[key]),"Oracle annotation multiplicity")
    require(seen_assets==set(items) and seen_paths==set(files),"Oracle incomplete inventory")
    seen=set()
    for a in coco["annotations"]:
        key=a["image_id"];cat=a["category_id"];aid=a["id"]
        require(key in by_image and key not in negative and cat in inst and aid not in seen,"Oracle invalid annotation")
        seen.add(aid);all_annotations[key].add(aid)
        category_images[cat].add(key);category_anns[cat].add((key,aid))
    universe=set(by_image)
    require(all(key in negative or all_annotations[key] for key in universe),"Oracle empty positive")
    def same(actual,expected):
        require(isinstance(actual,dict) and all(type(actual.get(k)) is int and actual[k]==v for k,v in expected.items()),"Independent summary statistics mismatch")
    def totals(keys):
        return {"originalSourceCount":len({source[k] for k in keys}),"independentGroupCount":len({group[k] for k in keys}),
                "canonicalImageCount":len(keys&canonical),"augmentedImageCount":len(keys&augmented),
                "totalImageCount":len(keys),"totalInstanceCount":sum(len(all_annotations[k]) for k in keys),
                "negativeImageCount":len(keys&negative)}
    def per_class(keys,selected,anns):
        present=keys&selected;base=present&canonical;derived=present&augmented
        x=sum(k in base for k,_ in anns);y=sum(k in derived for k,_ in anns)
        return {"independentGroupCount":len({group[k] for k in present}),
                "canonicalIndependentGroupCount":len({group[k] for k in base}),
                "canonicalImageCount":len(base),"augmentedImageCount":len(derived),
                "canonicalInstanceCount":x,"augmentedInstanceCount":y,"totalInstanceCount":x+y}
    same(summary["summary"],totals(universe))
    partitions={s:{k for k in universe if split[k]==s} for s in ("TRAIN","VAL","TEST")}
    require(set(summary["splits"])==set(partitions),"Oracle splits")
    for s,keys in partitions.items():same(summary["splits"][s],totals(keys))
    by_size={(x["width"],x["height"]):x for x in summary["dimensions"]}
    require(len(by_size)==len(summary["dimensions"]) and set(by_size)==set(sizes.values()),"Oracle size inventory")
    for size,row in by_size.items():same(row,totals({k for k in universe if sizes[k]==size}))
    for field,classes,images,anns,by_key in (
        ("classDistribution",inst,category_images,category_anns,lambda c:c["cocoId"]),
        ("materialClassDistribution",codes,material_images,{},lambda c:c["code"])):
        rows={x["category_code"]:x for x in summary[field]}
        require(len(rows)==len(summary[field]) and set(rows)=={c["code"] for c in classes.values()},"Oracle class inventory")
        for c in classes.values():
            row=rows[c["code"]];key=by_key(c)
            require(row["category_title"]==c["name"] and set(row["splits"])==set(partitions),"Oracle class title/split")
            selected=images[key];objects=anns.get(key,set())
            same(row,per_class(universe,selected,objects))
            for s,keys in partitions.items():same(row["splits"][s],per_class(keys,selected,objects))
    return True
