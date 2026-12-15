"""Independent profile checks, not imports from the production compiler."""
import copy
import unittest
from scripts.category_wire_independent import validate_category_profile

TAX = {"projectId":"plants","taxonomyId":"plants-mlh915-h9-333-taxonomy","taxonomyVersion":"1.0.0",
       "categories":[
           {"categoryId":"root","code":"999000000","parentId":None,"scope":"INSTANCE","assignable":False,"cocoId":None},
           {"categoryId":"group","code":"999999000","parentId":"root","scope":"INSTANCE","assignable":False,"cocoId":None},
           {"categoryId":"a","code":"999999998","parentId":"group","scope":"INSTANCE","assignable":True,"cocoId":999999998},
           {"categoryId":"b","code":"999999999","parentId":"group","scope":"BOTH","assignable":True,"cocoId":999999999}]}
ANN={"schemaVersion":"2.0.0","projectId":"plants","taxonomyVersion":"1.0.0"}
META={"projectId":"plants","taxonomyId":TAX["taxonomyId"],"taxonomyVersion":"1.0.0",
      "categoryCodeProfile":"H9_333_V1","categoryContractVersion":"2.0.0"}

class IndependentProfile(unittest.TestCase):
    def test_valid_and_legacy(self):
        validate_category_profile(ANN,META,TAX)
        old=copy.deepcopy(TAX);old["taxonomyId"]="plants-numeric-taxonomy"
        old["categories"][-1]["cocoId"]=2
        meta=dict(META,taxonomyId=old["taxonomyId"]);meta.pop("categoryCodeProfile")
        validate_category_profile(ANN,meta,old)
        with self.assertRaisesRegex(ValueError,"Unexpected"):
            validate_category_profile(ANN,META,old)

    def test_tampered_taxonomy_even_if_outer_hashes_agree(self):
        for field,value in [("cocoId",2),("cocoId",999999999.0),("cocoId",999999998),
                            ("parentId","root"),("code","999000999"),("code","999999998"),
                            ("assignable",False),("scope","MATERIAL")]:
            changed=copy.deepcopy(TAX);changed["categories"][-1][field]=value
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                validate_category_profile(ANN,META,changed)

    def test_profile_and_context(self):
        for field,value in [("categoryCodeProfile",None),("categoryCodeProfile","H15_33333_V1"),
                            ("categoryContractVersion","1.0.0"),("taxonomyId","other"),
                            ("taxonomyVersion","2.0.0"),("projectId","industrial")]:
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                validate_category_profile(ANN,dict(META,**{field:value}),TAX)

    def test_real_pycoco_sparse_integer_ids(self):
        # This test is in dependency-equipped contract/desktop CI; not stdlib-only CI.
        try:
            from pycocotools.coco import COCO
        except ImportError:
            self.skipTest("pycocotools unavailable in stdlib-only run")
        import json
        ids=[999999998,999999999]
        coco=COCO()
        coco.dataset=json.loads(json.dumps({"images":[{"id":1,"width":16,"height":16}],
            "categories":[{"id":i,"name":str(i)} for i in ids],
            "annotations":[{"id":k+1,"image_id":1,"category_id":i,"iscrowd":0,
                            "segmentation":[[2,2,8,2,8,8,2,8]],"bbox":[2,2,6,6],"area":36}
                           for k,i in enumerate(ids)]}))
        coco.createIndex()
        self.assertEqual(sorted(coco.getCatIds()),ids)
        for k,i in enumerate(ids):
            self.assertEqual(coco.getAnnIds(catIds=[i]),[k+1])
            self.assertEqual(int(coco.annToMask(coco.anns[k+1]).sum()),36)
