"""AST inventory regression; does not claim complete semantic consumer closure."""
import ast
import copy
import json
from pathlib import Path
import subprocess
import sqlite3
from contextlib import closing
from types import SimpleNamespace
import tempfile
import unittest

from scripts.qualify_storage_design import access_candidates, inspect_tree
from scripts.check_inventory_evidence import validate


class ConsumerInventoryTest(unittest.TestCase):
    def test_access_sites_and_nested_scope(self):
        source = '''
class Reader:
    def load(self, db, row, path, sql):
        db.execute("SELECT source_blob FROM assets")
        db.execute(sql)
        def inner():
            return row["canonical_blob"], row.get("archive"), path.read_bytes()
        return inner()
'''
        hits=access_candidates(ast.parse(source))
        self.assertEqual(len(hits),5)
        self.assertEqual([x["sqlForm"] for x in hits if x["kind"]=="SQL"],
                         ["LITERAL","DYNAMIC_OR_UNRESOLVED"])
        self.assertEqual([x["symbol"] for x in hits if x["kind"]=="ROLE_KEY"],
                         ["Reader.load.inner"]*2)
        self.assertTrue(all(x["disposition"]=="REVIEW_REQUIRED" for x in hits))
        self.assertNotIn("SELECT source_blob",json.dumps(hits))

    def test_binary_roles_and_indirect_calls(self):
        hits=access_candidates(ast.parse('''
def work(studio, db, store, row):
    with db.blobopen("assets","canonical_blob",1) as blob:
        store.put_stream(blob)
    return studio.get_image("x"), row["frame_sha"], studio.backup_workspace("x")
'''))
        self.assertEqual({x["kind"] for x in hits},
                         {"BLOB_HANDLE","CAS_WRITE","INDIRECT_IMAGE_READ","ROLE_KEY","INDIRECT_BACKUP"})

    def test_cas_and_unknown_receivers_not_lost(self):
        hits=access_candidates(ast.parse('''
def work(self, stream, row):
    self.store.put(b"x")
    self.store.verify("sha")
    self.store.read("sha")
    stream.read(1)
    return row["metadata"], row.get("metadata_sha")
'''))
        self.assertEqual({x["kind"] for x in hits},
                         {"CAS_WRITE_CANDIDATE","CAS_VERIFY_CANDIDATE",
                          "CAS_READ_CANDIDATE","AMBIGUOUS_READ","ROLE_KEY"})
        self.assertTrue(all(x["disposition"]=="REVIEW_REQUIRED" for x in hits))

    def test_cv2d_structured_role_keys(self):
        hits=access_candidates(ast.parse("""
def read(row):
    return (row["evidence"],row["evidence_sha"],row.get("policies"),
            row["policies_sha"],row["provenance"],row["provenance_sha"])
"""))
        self.assertEqual(len(hits),6)
        self.assertTrue(all(x["kind"]=="ROLE_KEY" and
                            x["disposition"]=="REVIEW_REQUIRED" for x in hits))

    def test_cv2d_draft_role_accounting(self):
        from backend.studio.cv2d_revision_draft import _ensure_table
        from backend.studio.storage_inventory import _role_summary
        # Real table initializer, disposable accounting fixture (not reviewed evidence).
        with closing(sqlite3.connect(":memory:")) as db:
            _ensure_table(db)
            db.execute("INSERT INTO cv2d_revision_drafts VALUES (?,?,?,?,?,?,?,?,?)",
                       ("fixture",1,b"evidence","a"*64,b"policy","b"*64,
                        b"lineage","c"*64,"fixture"))
            report=_role_summary(db,checkpoint=lambda:None)
        for column,size in (("evidence",8),("policies",6),("provenance",7)):
            role=report["roles"]["cv2d_revision_drafts."+column]
            self.assertEqual(role,{"materialized":1,"logicalBytes":size,
                "provenanceOnly":0,"missingRequired":0,"invalidDescriptor":0,
                "withoutStoredDigest":0})
        self.assertEqual(report["purge"],"BLOCKED")

    def test_cv2d_authority_policy_accounting(self):
        from backend.studio.cv2d_policy_authority import _ensure
        from backend.studio.storage_inventory import authority_inventory
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/"mock-authority.sqlite3"
            with closing(sqlite3.connect(path)) as db:
                _ensure(db)
                # Real schema, synthetic BLOB solely for byte accounting.
                db.execute("INSERT INTO cv2d_policy_versions VALUES (?,?,?,?,?,?,?,?)",
                           ("fixture","a"*64,"CLASSIFICATION","fixture","b"*64,
                            b"policy","fixture","fixture"))
                db.commit()
            report=authority_inventory(SimpleNamespace(root=root,db=path))
            self.assertEqual(report["logicalBlobBytes"]["cv2d_policy_versions.payload"],6)
            self.assertEqual(report["purge"],"BLOCKED")
            self.assertNotIn("fixture",json.dumps(report))

    def test_geometry_calls_callbacks_aliases_and_state_candidates(self):
        hits=access_candidates(ast.parse("""
from backend.studio.geometry import validate_objects as check_geometry
from backend.studio.cv2d_revision_draft import save_task_draft
class Editor:
    def mutate(self, studio, row, signal):
        checked=check_geometry(row["objects"],32,32)
        self.objects=checked
        self.objects.append({"id":"private-fixture"})
        signal.connect(self.finish_polygon)
        return studio.save("private-fixture",1,checked)
    def persist(self):
        return save_task_draft(self.studio,self.session,self.authority,"private-fixture",1,[])
    def coverage(self,row):
        return row.get("pixelCoverage"),row["revisionContentSha256"]
"""))
        pairs={(x["kind"],x["name"]) for x in hits}
        self.assertTrue({
            ("GEOMETRY_VALIDATION_CANDIDATE","check_geometry"),
            ("GEOMETRY_KEY_CANDIDATE","objects"),
            ("GEOMETRY_STATE_MUTATION_CANDIDATE","objects"),
            ("GEOMETRY_REFERENCE_CANDIDATE","finish_polygon"),
            ("AMBIGUOUS_GEOMETRY_SAVE","save"),
            ("GEOMETRY_REVISION_WRITE_CANDIDATE","save_task_draft"),
            ("GEOMETRY_KEY_CANDIDATE","pixelCoverage"),
            ("GEOMETRY_KEY_CANDIDATE","revisionContentSha256"),
        } <= pairs)
        self.assertEqual(sum(x["kind"]=="GEOMETRY_STATE_MUTATION_CANDIDATE" for x in hits),2)
        self.assertTrue(all(x["disposition"]=="REVIEW_REQUIRED" for x in hits))
        self.assertNotIn("private-fixture",json.dumps(hits))
        self.assertEqual(access_candidates(ast.parse('def unrelated():\n    return 42\n')),[])

    def test_current_history_and_intent_consumer_candidates(self):
        hits=access_candidates(ast.parse("""
from backend.studio.cv2d_revision_draft import _save_geometry_intent_candidate as persist
class Canvas:
    def mutate(self, i, value):
        self._undo.append(value)
        self._redo.clear()
        self._pending_redo.pop()
        self.canvas.objects[i]["points"]=value
        self.canvas.objects[i]["points"].append(value)
        del self.canvas.objects[i]
        self.locked_objects.add(i)
        return {"geometryIntentSha256": "fixture-private", "sourceTool": "BOX"}
    def save(self, db):
        callback=persist
        return persist(db), self._save_draft_in_transaction(db), self._read_intent_candidate(db)
"""))
        pairs={(r["kind"],r["name"]) for r in hits}
        self.assertTrue({
            ("GEOMETRY_STATE_MUTATION_CANDIDATE","_undo"),
            ("GEOMETRY_STATE_MUTATION_CANDIDATE","_redo"),
            ("GEOMETRY_STATE_MUTATION_CANDIDATE","_pending_redo"),
            ("GEOMETRY_STATE_MUTATION_CANDIDATE","locked_objects"),
            ("GEOMETRY_KEY_CANDIDATE","geometryIntentSha256"),
            ("GEOMETRY_KEY_CANDIDATE","sourceTool"),
            ("GEOMETRY_REFERENCE_CANDIDATE","persist"),
            ("GEOMETRY_REVISION_WRITE_CANDIDATE","persist"),
            ("GEOMETRY_REVISION_WRITE_CANDIDATE","_save_draft_in_transaction"),
            ("GEOMETRY_EVIDENCE_CANDIDATE","_read_intent_candidate"),
        } <= pairs)
        self.assertEqual(sum(r["kind"]=="GEOMETRY_STATE_MUTATION_CANDIDATE"
                             and r["name"]=="objects" for r in hits),3)
        self.assertNotIn("fixture-private",json.dumps(hits))
        self.assertTrue(all(r["disposition"]=="REVIEW_REQUIRED" for r in hits))

    def test_runtime_geometry_and_derived_consumer_candidates(self):
        hits=access_candidates(ast.parse("""
from backend.studio.cv2d_revision_draft import save_runtime_geometry_draft as commit
from backend.studio.cv2d_preview import verify_derived_authority_proof as verify_proof
class Editor:
    def save(self, signal, db):
        self.canvas.geometry_intent = {}
        self.canvas.geometry_intent["private-fixture"] = {}
        self.canvas._derived_view = None
        self.canvas._box_gesture = None
        callback = commit
        signal.connect(self._check_derived_authority)
        verify_proof(db)
        return callback, commit(db), self._history_transfer([],[])
    def read(self, state):
        return runtime_geometry_state(state), state.get("authorityProof")
"""))
        pairs={(r["kind"],r["name"]) for r in hits}
        self.assertTrue({
            ("GEOMETRY_STATE_MUTATION_CANDIDATE","geometry_intent"),
            ("GEOMETRY_STATE_MUTATION_CANDIDATE","_derived_view"),
            ("GEOMETRY_STATE_MUTATION_CANDIDATE","_box_gesture"),
            ("GEOMETRY_REFERENCE_CANDIDATE","commit"),
            ("GEOMETRY_REVISION_WRITE_CANDIDATE","commit"),
            ("GEOMETRY_REFERENCE_CANDIDATE","_check_derived_authority"),
            ("GEOMETRY_CONTEXT_CANDIDATE","verify_proof"),
            ("GEOMETRY_HISTORY_CANDIDATE","_history_transfer"),
            ("GEOMETRY_REVISION_READ_CANDIDATE","runtime_geometry_state"),
            ("GEOMETRY_KEY_CANDIDATE","authorityProof"),
        } <= pairs)
        self.assertEqual(sum(r["kind"]=="GEOMETRY_STATE_MUTATION_CANDIDATE"
                             and r["name"]=="geometry_intent" for r in hits),2)
        self.assertTrue(all(r["disposition"]=="REVIEW_REQUIRED" for r in hits))
        self.assertNotIn("private-fixture",json.dumps(hits))

    def test_nested_call_ranges_are_distinct(self):
        hits=access_candidates(ast.parse('store.read().read()'))
        self.assertEqual(len(hits),2)
        self.assertEqual(len({(h["line"],h["column"],h["endLine"],h["endColumn"])
                              for h in hits}),2)

    def test_inventory_gate_identity_and_negative_cases(self):
        sha="a"*40
        run={"runId":"1","attempt":"1","job":"inventory"}
        tree={"reader.py":"b"*40}
        sites=access_candidates(ast.parse('db.execute("SELECT 1")'))
        report={"sha":sha,"run":run,"trackedChanges":[],"scanStatus":"PASS",
                "semanticClosure":"OPEN","failures":[],"filesScanned":1,
                "files":[{"file":"reader.py","blob":"b"*40}],
                "accessInventory":{"files":[{"file":"reader.py","blob":"b"*40,"sites":sites}],
                                   "countsByKind":{"SQL":1},"sites":1}}
        self.assertEqual(validate(report,sha,run,tree),tree)
        for case,reason in (("sha","Inventory provenance"),("run","Inventory provenance"),
                            ("dirty","Inventory provenance"),("closure","Inventory scope"),
                            ("file","Committed tree identity"),("duplicate","Site identity"),
                            ("counts","Site counts")):
            with self.subTest(case=case):
                bad=copy.deepcopy(report)
                if case=="sha":bad["sha"]="c"*40
                elif case=="run":bad["run"]["attempt"]="2"
                elif case=="dirty":bad["trackedChanges"]=[" M reader.py"]
                elif case=="closure":bad["semanticClosure"]="PASS"
                elif case=="file":bad["files"][0]["blob"]="c"*40
                elif case=="duplicate":bad["accessInventory"]["files"][0]["sites"]*=2
                else:bad["accessInventory"]["sites"]=2
                with self.assertRaisesRegex(ValueError,reason):
                    validate(bad,sha,run,tree)

    def test_exact_tree_not_working_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def git(*args):
                return subprocess.check_output(["git","-C",str(root),*args],stderr=subprocess.STDOUT)
            git("init")
            git("config","user.name","Fixture")
            git("config","user.email","fixture@example.invalid")
            path=root/"reader.py"
            path.write_text('def read(db):\n    return db.execute("SELECT 1")\n',encoding="utf-8")
            git("add","reader.py")
            git("commit","-m","fixture")
            sha=git("rev-parse","HEAD").decode().strip()
            path.write_text("def invalid(:",encoding="utf-8")
            report=inspect_tree(root,sha)
            self.assertEqual(report["scanStatus"],"PASS")
            self.assertEqual(report["semanticClosure"],"OPEN")
            self.assertEqual(report["accessInventory"]["sites"],1)
            self.assertEqual(report["accessInventory"]["files"][0]["sites"][0]["kind"],"SQL")
            self.assertEqual(report["accessInventory"]["files"][0]["blob"],
                             git("rev-parse","HEAD:reader.py").decode().strip())


if __name__=="__main__":
    unittest.main()
