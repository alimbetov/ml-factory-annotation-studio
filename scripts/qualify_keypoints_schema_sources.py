"""Offline G0 source qualification; no third-party execution or runtime preset."""
import argparse
import ast
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PINS = {
    "mmpose-300w.py": "a811ec73feb48056350a47655598adc588ec98cdbc69ce4af7678af511e8a0f3",
    "mmpose-coco_wholebody.py": "8c73971296517eadef6b7df6de92eb8943119cb467b3f4d488a6e062470cf179",
    "mmpose-coco_wholebody_face.py": "c73ac04cbdae79c5a65d05cc906a07c0e77dfa76d2315eadabcc77bf202e1f2a",
    "mmpose-coco_wholebody_hand.py": "558d450f859058d23172fe82efb720c3311044cd11b335728ab7f2dc0a95d030",
    "mmpose-LICENSE": "aa2c6f3408169b96e5547c875deb481c91502514c1885fa0acb4b596c8909cb9",
    "mediapipe-LICENSE": "8707eef0533987efc5b155d64761eeb6e20793f50b9bd1a68dad1cf4719d0ed8",
    "mediapipe-face_mesh.py": "81473ff2c9f1f04359d8bd96eaa70c6d7839d3706f2867434393266855696187",
    "mediapipe-face_mesh_connections.py": "cc7171e44d0612db38720cb2fd2516c395992cdd7457efe341543be6f3c22d87",
    "mediapipe-hands.py": "4eea13e0f63eae5cf2dc21448ea78df38f4c90a2a36f43f1db8d8797f788b51a",
    "mediapipe-hands_connections.py": "2874a1a5ee28492ca464624d46561280f3586eec9a2be809d800240551f63d3d",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_sources(root):
    result = {}
    for name, expected in PINS.items():
        raw = (root / name).read_bytes()
        require(digest(raw) == expected, f"source hash mismatch: {name}")
        if name.endswith(".py"):
            result[name] = ast.parse(raw)
    return result


def metadata(tree):
    call = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                and isinstance(n.targets[0], ast.Name)
                and n.targets[0].id == "dataset_info")
    require(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
            and call.func.id == "dict", "unexpected metadata format")
    def parse_map(name):
        node = next(k.value for k in call.keywords if k.arg == name)
        require(isinstance(node, ast.Dict), "expected literal dict")
        result = {}
        for key, value in zip(node.keys, node.values):
            key = ast.literal_eval(key)
            require(key not in result, "duplicate metadata index")
            require(isinstance(value, ast.Call) and isinstance(value.func, ast.Name)
                    and value.func.id == "dict" and not value.args, "unexpected entry")
            require(len({k.arg for k in value.keywords}) == len(value.keywords),
                    "duplicate metadata field")
            result[key] = {k.arg: ast.literal_eval(k.value) for k in value.keywords}
        return result
    return parse_map("keypoint_info"), parse_map("skeleton_info")


def slots(data, offset=0):
    require(sorted(data) == list(range(offset, offset + len(data))), "index sequence")
    rows = [data[i] for i in sorted(data)]
    ids = [r["id"] for r in rows]
    require(len(set(ids)) == len(ids), "duplicate numeric slot ID")
    require(ids == list(range(offset, offset + len(rows))), "slot ID order")
    names = [r["name"] for r in rows]
    require(len(set(names)) == len(names), "duplicate slot name")
    by_name = {name: i for i, name in enumerate(names)}
    flip = [by_name[r["swap"] or r["name"]] for r in rows]
    validate_flip(flip, [])
    return names, flip


def validate_flip(flip, edges):
    require(sorted(flip) == list(range(len(flip))), "flip not bijective")
    require(all(flip[flip[i]] == i for i in range(len(flip))), "flip not involutive")
    require({tuple(sorted((flip[a], flip[b]))) for a,b in edges} == set(edges),
            "flip changes graph")


def normalize(edges, count, strict=True):
    out = set()
    for a,b in edges:
        require(type(a) is int and type(b) is int and 0 <= a < count
                and 0 <= b < count and a != b, "edge outside domain or self-edge")
        edge = tuple(sorted((a,b)))
        require(not strict or edge not in out, "duplicate undirected edge")
        out.add(edge)
    return sorted(out)


def connections(tree):
    values = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        name = node.targets[0].id
        expr = node.value
        if isinstance(expr, ast.Call):
            if isinstance(expr.func, ast.Name) and expr.func.id == "frozenset":
                value = ast.literal_eval(expr.args[0])
            else:
                require(isinstance(expr.func, ast.Attribute) and expr.func.attr == "union"
                        and isinstance(expr.func.value, ast.Call)
                        and isinstance(expr.func.value.func, ast.Name)
                        and expr.func.value.func.id == "frozenset"
                        and not expr.func.value.args and len(expr.args) == 1
                        and isinstance(expr.args[0], ast.Starred)
                        and isinstance(expr.args[0].value, ast.List), "unexpected union")
                value = set().union(*(values[n.id] for n in expr.args[0].value.elts))
        else:
            value = ast.literal_eval(expr)
        values[name] = value
    return values


def assignments(tree):
    return {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
            and isinstance(n.value, ast.Constant)}


def rejected(action, expected):
    try:
        action()
    except ValueError as exc:
        require(expected in str(exc), f"unexpected rejection: {exc}")
    else:
        raise ValueError(f"did not reject {expected}")
    return expected


def body_reference(whole, graph):
    record = json.loads((ROOT / "docs/qualification/keypoints-g0-reference-candidates.json").read_text())
    schema = record["sourceSchema"]
    sha = digest(json.dumps(schema, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    require(sha == record["sourceSchemaSha256"] == "7760052210ae2007c4db4e30bb731a3d49ca2dc7f9b1dddd82a3930fefa21c22",
            "COCO source schema digest")
    names, flip = slots({i: whole[i] for i in range(17)})
    edges = normalize([(a-1,b-1) for a,b in schema["skeletonOneBased"]],17)
    other = normalize([(names.index(a),names.index(b)) for r in graph.values()
                       for a,b in [r["link"]] if a in names and b in names],17)
    require(names == schema["orderedNames"] and flip == schema["hflipZeroBased"]
            and edges == other and len(edges) == 19, "COCO WholeBody body cross-check")
    validate_flip(flip, edges)
    return {"sourceSchemaSha256":sha,"slots":names,"edges":edges,"flip":flip,
            "wholeBodyMatches":True,"domainReviewRequired":True}


def runtime_candidates(report):
    """Test fixtures only: never register or admit an anatomical policy."""
    from backend.studio.cv2d_keypoints import DEFINITION_VERSION, normalize_definition, read_definition
    from backend.studio.training_class_mapping import canonical
    definitions = {}
    for key, row, flip in [
        ("body17",report["body17"],report["body17"]["flip"]),
        ("hand21-mmpose",report["hand21"]["mmpose"],None),
        ("hand21-mediapipe",report["hand21"]["mediapipe"],None),
        ("face68",report["face68"],report["face68"]["flip"]),
        ("face468",report["face468"],None),
        ("face478",report["face478"],None),
    ]:
        names = row["slots"] if "slots" in row else [str(i) for i in range(row["count"])]
        ids = [str(i) for i in range(len(names))]
        definition = normalize_definition({
            "schemaVersion":DEFINITION_VERSION,"categoryCode":"001001001",
            "definitionId":key+"-source-candidate","version":1,"minSupervised":1,
            "slots":[{"id":i,"name":name,"required":False,"allowNA":False} for i,name in zip(ids,names)],
            "edges":[[ids[a],ids[b]] for a,b in row["edges"]],
            "hflip":None if flip is None else [ids[i] for i in flip]})
        raw = canonical(definition)
        require(read_definition(raw,digest(raw)) == definition, "runtime codec mismatch")
        definitions[key]=definition
    return definitions


def qualify(root):
    s = read_sources(root)
    face, graph = metadata(s["mmpose-300w.py"])
    names68, flip68 = slots(face)
    whole, whole_graph = metadata(s["mmpose-coco_wholebody.py"])
    _, whole_flip = slots({i: whole[i] for i in range(23,91)}, 23)
    require(len(names68) == 68 and flip68 == whole_flip and not graph, "face cross-check")
    broken, _ = metadata(s["mmpose-coco_wholebody_face.py"])
    require(broken[51]["id"] == broken[52]["id"] == 52, "unexpected broken source")
    negatives = [rejected(lambda: slots(broken), "duplicate numeric slot ID")]
    hand, hand_graph = metadata(s["mmpose-coco_wholebody_hand.py"])
    hn,hf = slots(hand)
    hand_edges = normalize([(hn.index(r["link"][0]),hn.index(r["link"][1]))
                            for r in hand_graph.values()],21)
    validate_flip(hf,hand_edges)
    cls = next(n for n in s["mediapipe-hands.py"].body
               if isinstance(n, ast.ClassDef) and n.name == "HandLandmark")
    enum = assignments(cls)
    require(sorted(enum.values()) == list(range(21)), "hand enum ordering")
    mp_hn = sorted(enum, key=enum.get)
    mp_he = normalize(connections(s["mediapipe-hands_connections.py"])["HAND_CONNECTIONS"],21)
    require(len(hand_edges) == 20 and len(mp_he) == 21 and mp_hn != hn, "distinct hand schema")
    counts = assignments(s["mediapipe-face_mesh.py"])
    require(counts["FACEMESH_NUM_LANDMARKS"] == 468
            and counts["FACEMESH_NUM_LANDMARKS_WITH_IRISES"] == 478, "face count mismatch")
    c = connections(s["mediapipe-face_mesh_connections.py"])
    contour = normalize(c["FACEMESH_CONTOURS"],468)
    iris = normalize(c["FACEMESH_IRISES"],478)
    dense = normalize(c["FACEMESH_TESSELATION"],468,strict=False)
    require((len(contour),len(iris),len(dense)) == (124,8,1322), "topology count mismatch")
    require(len(dense) > 512, "dense graph unexpectedly fits")
    basic = ["subject_left_eye_center","subject_right_eye_center","nose_tip",
             "subject_left_mouth_corner","subject_right_mouth_corner"]
    basic_flip = [1,0,2,4,3]
    validate_flip(basic_flip,[])
    negatives += [rejected(lambda: normalize([(0,21)],21), "edge outside domain"),
                  rejected(lambda: normalize([(0,1),(1,0)],21), "duplicate undirected edge"),
                  rejected(lambda: validate_flip([0,0],[]), "flip not bijective"),
                  rejected(lambda: validate_flip([1,2,0],[]), "flip not involutive")]
    report = {
        "status":"SOURCE_VALIDATION_ONLY_NOT_ADMITTED",
        "body17":body_reference(whole, whole_graph),
        "pins":{"mmpose":{"revision":"5408bc76f5b848cf925a0d1857899011d8c5b497","license":"Apache-2.0"},
                "mediapipe":{"revision":"cad7f3ab99ebf175947e40c5252c642612aae927","license":"Apache-2.0"}},
        "sourceSha256":PINS,
        "faceBasic":{"status":"LOCAL_CANDIDATE_REVIEW_REQUIRED","slots":basic,"flip":basic_flip,"edges":[]},
        "face68":{"source":"mmpose-300w.py","slots":names68,"flip":flip68,"edges":[],
                  "wholeBodyFlipMatches":True,"rejectedSource":"mmpose-coco_wholebody_face.py",
                  "duplicateId":52,"indices":[51,52],"domainReviewRequired":True},
        "face468":{"count":468,"orderedIds":"0..467","edges":contour,"flip":None},
        "face478":{"count":478,"orderedIds":"0..477","edges":normalize(contour+iris,478),"flip":None},
        "denseTessellation":{"undirectedEdges":len(dense),"limit":512,"admitted":False},
        "hand21":{"mediapipe":{"slots":mp_hn,"edges":mp_he},
                  "mmpose":{"slots":hn,"edges":hand_edges,"slotFlip":hf},
                  "equivalenceAdmitted":False,"handednessFlipRequiresReview":True},
        "negativeChecks":negatives,
        "limitations":["Numeric dense IDs are not independently reviewed anatomical definitions.",
                       "No dense flip inferred; no silent graph reduction or schema remapping.",
                       "Code license does not license datasets, photos, model weights or personal likeness.",
                       "Face/hand real labels and independent review remain open."]}
    from backend.studio.training_class_mapping import canonical
    report["runtimeQualification"] = {
        "status":"STRUCTURAL_RUNTIME_CANDIDATES_ONLY",
        "fixtureRules":"Synthetic category and supervision policy; no registry or training admission.",
        "definitions":{key:{"sha256":digest(canonical(d)),"slots":len(d["slots"]),
                            "edges":len(d["edges"]),"hflipPresent":d["hflip"] is not None}
                       for key,d in runtime_candidates(report).items()}}
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sources",type=Path)
    p.add_argument("output",type=Path)
    a = p.parse_args()
    a.output.write_text(json.dumps(qualify(a.sources),sort_keys=True,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
