"""Conservative admission estimates, not a disk reservation.
Check after materialization as well as before it. SQLite rollback remains the
last line of defense if another process consumes the remaining space."""
from .storage_inventory import require_ingest_capacity

def sqlite_write_budget(path,*sizes):
    if any(type(n) is not int or n<0 for n in sizes):raise ValueError("Invalid write budget")
    # data + WAL / checkpoint headroom, plus page/index overhead
    return require_ingest_capacity(path,estimated_bytes=2*sum(sizes)+16*1024**2)

def video_temp_budget(path,source_size,output_budget):
    return require_ingest_capacity(path,estimated_bytes=source_size+output_budget)
