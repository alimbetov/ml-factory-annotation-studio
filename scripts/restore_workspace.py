"""Restore a verified SQLite backup into a new directory. Does not restore external files."""
import argparse
import json
from backend.studio.workspace_restore import restore_workspace

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("backup")
    p.add_argument("destination")
    p.add_argument("--sha256",required=True)
    a=p.parse_args()
    print(json.dumps(restore_workspace(a.backup,a.destination,a.sha256),ensure_ascii=False,indent=2))

if __name__=="__main__":main()
