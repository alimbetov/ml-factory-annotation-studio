"""Explicit idle workspace retention operations. Default command is inventory only."""
import argparse
import json
from pathlib import Path
from backend.studio.service import Studio
from backend.studio.retention import RetentionPolicy,WorkspaceRetention

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("workspace",type=Path)
    sub=p.add_subparsers(dest="command")
    report=sub.add_parser("report")
    report.add_argument("--verify-backups",action="store_true")
    sub.add_parser("reference-graph")
    sub.add_parser("managed-backup")
    export=sub.add_parser("managed-export")
    export.add_argument("--asset");export.add_argument("--revision",type=int)
    schedule=sub.add_parser("schedule")
    schedule.add_argument("mode",choices=("off","quarantine","purge"))
    schedule.add_argument("--confirm",action="store_true",required=True)
    sub.add_parser("tick")
    policy=sub.add_parser("policy")
    policy.add_argument("--material-days",type=int,default=180)
    policy.add_argument("--temporary-days",type=int,default=1)
    policy.add_argument("--quarantine-days",type=int,default=7)
    for command,field in (("quarantine","relative_path"),("restore","id"),("recover","id"),("purge","id")):
        action=sub.add_parser(command);action.add_argument(field)
        if command=="purge":action.add_argument("--confirm",action="store_true",required=True)
    m=sub.add_parser("maintenance");m.add_argument("--vacuum",action="store_true")
    a=p.parse_args()
    # Never initialize a new path or open a symlink database.
    root=a.workspace.expanduser()
    db=root/"studio.sqlite3"
    if root.is_symlink() or not db.is_file() or db.is_symlink():p.error("Existing workspace required")
    with Studio(root) as studio:
        retention=WorkspaceRetention(studio)
        if a.command=="policy":
            retention.set_policy(RetentionPolicy(a.material_days,a.temporary_days,a.quarantine_days))
            result=retention.report()
        elif a.command=="quarantine":result={"id":retention.quarantine(a.relative_path)}
        elif a.command in ("restore","recover","purge"):result={"state":getattr(retention,a.command)(a.id)}
        elif a.command=="maintenance":result=retention.maintenance(vacuum=a.vacuum)
        elif a.command=="reference-graph":
            from backend.studio.storage_inventory import reference_graph
            result=reference_graph(studio.db_path)
        elif a.command=="schedule":
            retention.configure_schedule(a.mode!="off",purge=a.mode=="purge")
            result=retention.schedule()
        elif a.command=="tick":result=retention.scheduled_tick()
        elif a.command in ("managed-backup","managed-export"):
            from backend.studio.managed_files import ManagedFileRegistry
            registry=ManagedFileRegistry(studio)
            result=registry.create_backup() if a.command=="managed-backup" else registry.create_export(a.asset,a.revision)
        else:result=retention.report(verify_backups=getattr(a,"verify_backups",False))
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":main()
