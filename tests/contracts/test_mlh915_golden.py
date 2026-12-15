"""Frozen mlH915 acceptance vectors and independent arithmetic oracle; stdlib only."""
import csv
import itertools
import json
from pathlib import Path
import random
import sqlite3
import unittest

from backend.studio.mlh915 import ACTIVE, PROFILES, decompose, restore, rank_codes, category_coco_id

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "docs/contracts/examples/mlh915-code-v1.psv"
# Independent fixed expectations: never obtain widths from production for oracle.
WIDTHS = {"H9_333_V1": (3,3,3), "H9_2223_V1": (2,2,2,3),
          "H12_3333_V1": (3,3,3,3), "H15_33333_V1": (3,3,3,3,3)}


class MlH915Golden(unittest.TestCase):
    def test_frozen_vectors(self):
        with GOLDEN.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f, delimiter="|"))
        self.assertEqual(len(rows),11)
        self.assertEqual(dict(PROFILES), WIDTHS)
        for r in rows:
            with self.subTest(profile=r["profile"], code=r["code"]):
                p = decompose(r["code"],r["profile"],preview=True)
                self.assertEqual(p.segments,tuple(r["segments"].split(",")))
                self.assertEqual(p.depth,int(r["depth"]))
                self.assertEqual(p.parent,None if r["parent"]=="-" else r["parent"])
                self.assertEqual(p.decimal_id,int(r["decimal_id"]))
                self.assertEqual(p.path,tuple(r["path"].split(",")))
                self.assertEqual(restore(p.decimal_id,r["profile"],preview=True),r["code"])

    def test_every_zero_occupancy_pattern(self):
        for profile,w in WIDTHS.items():
            for occupancy in itertools.product((0,1),repeat=len(w)):
                code = "".join(str(bit).zfill(n) for bit,n in zip(occupancy,w))
                # A valid pattern is exactly a nonempty prefix of ones.
                expected = any(occupancy == (1,)*d+(0,)*(len(w)-d) for d in range(1,len(w)+1))
                with self.subTest(profile=profile,code=code):
                    if expected:
                        self.assertEqual(decompose(code,profile,preview=True).depth,sum(occupancy))
                    else:
                        with self.assertRaises(ValueError):
                            decompose(code,profile,preview=True)

    def test_independent_arithmetic_oracle(self):
        rng = random.Random(9152026)
        for profile,w in WIDTHS.items():
            total=sum(w)
            samples=set()
            while len(samples)<4096:
                segments=[rng.randrange(1,10**n) for n in w]
                samples.add(tuple(segments))
            for values in sorted(samples):
                # Build integer by positional arithmetic, not the implementation's slicing.
                number=0
                for v,n in zip(values,w):
                    number=number*10**n+v
                code=str(number).zfill(total)
                p=decompose(code,profile,preview=True)
                self.assertEqual(tuple(map(int,p.segments)),values)
                expected=tuple(str(number//10**sum(w[i:])*10**sum(w[i:])).zfill(total)
                               for i in range(1,len(w)+1))
                self.assertEqual(p.path,expected)
                self.assertEqual(p.decimal_id,number)
                self.assertEqual(restore(number,profile,preview=True),code)
            self.assertEqual(len({sum(v*10**sum(w[i+1:]) for i,v in enumerate(s)) for s in samples}),4096)

    def test_integer_storage_and_transport(self):
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE ids (profile TEXT, code TEXT, coco INTEGER, PRIMARY KEY(profile,code))")
            for profile,w in WIDTHS.items():
                code="9"*sum(w)
                value=10**sum(w)-1
                self.assertLess(value,2**53)
                self.assertEqual(json.loads(json.dumps({"code":code,"id":value})),{"code":code,"id":value})
                db.execute("INSERT INTO ids VALUES (?,?,?)",(profile,code,value))
                self.assertEqual(db.execute("SELECT code,coco,typeof(coco) FROM ids WHERE profile=?",(profile,)).fetchone(),(code,value,"integer"))
                self.assertEqual(restore(value,profile,preview=True),code)

    def test_reserved_profiles_never_admitted(self):
        for profile,w in WIDTHS.items():
            if profile==ACTIVE:
                continue
            code="9"*sum(w)
            for fn,args in [(decompose,(code,profile)),(restore,(int(code),profile)),
                            (rank_codes,([code],profile)),(category_coco_id,(code,"INSTANCE",True,profile))]:
                with self.subTest(profile=profile,fn=fn.__name__),self.assertRaisesRegex(ValueError,"Reserved"):
                    fn(*args)

    def test_scope_ranks_and_offsets(self):
        codes=["002001003","001001001","002002005","002001001"]
        old={"001001001":0,"002001001":1,"002001003":2,"002002005":3}
        for order in itertools.permutations(codes):
            self.assertEqual(rank_codes(order),old)
        subtree=rank_codes(["002001003","002001001"])
        self.assertEqual(subtree,{"002001001":0,"002001003":1})
        self.assertEqual(rank_codes(["002001003"]),{"002001003":0})
        expanded=rank_codes(codes+["002001002"])
        self.assertEqual(expanded["002001003"],3)
        self.assertEqual(old["002001003"],2)
        for code,rank in old.items():
            self.assertEqual(category_coco_id(code,"INSTANCE",True),int(code))
            self.assertEqual(category_coco_id(code,"MATERIAL",True),None)
            self.assertEqual(category_coco_id(code,"BOTH",True),int(code))
            self.assertEqual(category_coco_id(code,"INSTANCE",False),None)
            self.assertEqual((rank,rank+1,rank),(old[code],old[code]+1,old[code]))


if __name__ == "__main__":
    unittest.main()
