"""Restore a verified SQLite backup into a new directory. Does not restore external files."""
import argparse
import json
from backend.studio.workspace_restore import restore_workspace

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("backup")
    p.add_argument("destination")
    p.add_argument("--sha256",required=True)
    p.add_argument("--geometry-intent-v8",action="store_true",
                   help="Explicitly restore verified SQLite v8 local data; no submission admission")
    p.add_argument("--iste-evidence-v9",action="store_true",
                   help="Explicitly restore verified SQLite v9 ISTE revision evidence; no submission admission")
    a=p.parse_args()
    print(json.dumps(restore_workspace(a.backup,a.destination,a.sha256,
        allow_candidate_v8=a.geometry_intent_v8,allow_candidate_v9=a.iste_evidence_v9),ensure_ascii=False,indent=2))

if __name__=="__main__":main()
