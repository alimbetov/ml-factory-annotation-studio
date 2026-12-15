"""No-overwrite external publication. Trusted local filesystem, no hostile
same-user concurrent ancestor replacement guarantee."""
from pathlib import Path
import os
import sys
from .content_store import ContentStore

def external_destination(requested,*,roots=(),suffix,allow_existing=False):
    requested=Path(requested).expanduser().absolute()
    for p in (requested,*requested.parents):
        if p.is_symlink() or getattr(p,"is_junction",lambda:False)():
            # macOS standard aliases are not arbitrary user-provided redirects.
            if sys.platform=="darwin" and str(p) in ("/tmp","/var") and p.resolve()==Path("/private"+str(p)):
                continue
            raise ValueError("Нельзя записывать результат через символическую ссылку")
    target=requested.resolve()
    for root in roots:
        root=Path(root).resolve()
        if target==root or root in target.parents:
            raise ValueError("Нельзя записывать результат в служебную рабочую папку")
    for parent in target.parents:
        if any((parent/name).exists() or (parent/name).is_symlink()
               for name in ("studio.sqlite3","mock-authority.sqlite3","scope.json",".studio.lock")):
            raise ValueError("Нельзя записывать результат в служебную рабочую папку")
    if target.suffix.lower()!=suffix:raise ValueError("Недопустимое расширение результата")
    if target.is_symlink() or (target.exists() and (not allow_existing or not target.is_file())):
        raise ValueError("Файл результата уже существует")
    if not target.parent.is_dir():raise ValueError("Каталог результата не существует")
    return target

def publish_new(temporary,target):
    # Atomic create-if-absent, including a race after initial validation.
    # Filesystems without hard-link support fail closed; no replace fallback.
    try:os.link(temporary,target)
    except FileExistsError as exc:raise ValueError("Файл результата уже существует") from exc
    ContentStore._sync_directory(target.parent)
