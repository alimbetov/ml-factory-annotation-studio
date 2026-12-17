"""Independent fresh-process sparse-object and dense-run workload measurements."""
import argparse
import json
import time
from iste_geometry import Budget, Region, encode, plan, combine, area
from qualify_resources import rss_mib


def budget(): return Budget(40_000_000,40_000_000)


def run(case):
    baseline=rss_mib(); t=time.perf_counter()
    if case=='objects':
        h,w=6000,10000
        old=tuple(Region(str(i),str(i%4),encode(h,w,[(i*300000,i*300000+50)],budget())) for i in range(200))
        q=budget();out=plan(old,old[0],'protect',q)
        assert out==old and all(a is b for a,b in zip(out,old))
        checks={'pixels':h*w,'objects':len(out),'unchanged':True}
    elif case=='combined':
        from iste_runtime import lift, crop, patch
        h,w=6000,10000; box=(9000,5000,256,256)
        blank=encode(h,w,[],budget())
        local=encode(256,256,((i,i+1) for i in range(0,65536,2)),budget())
        large=lift(local,blank,box,budget())
        old=tuple(Region(str(i),str(i%4),encode(h,w,[(i*250000,i*250000+50)],budget())) for i in range(199))+(Region('dense','D',large),)
        q=budget();out=plan(old,old[0],'protect',q)
        assert out==old and all(a is b for a,b in zip(out,old))
        assert crop(large,box,q)==local
        inverse=encode(256,256,((i,i+1) for i in range(1,65536,2)),budget())
        updated=patch(large,box,inverse,q)
        assert crop(updated,box,q)==inverse and area(updated,q)==32768
        checks={'pixels':h*w,'objects':len(out),'dense_roi':[256,256],'foreground_runs':32768,'unchanged':True}
    else:
        h=w=1000;n=h*w
        a=encode(h,w,((i,i+1) for i in range(0,n,2)),budget())
        b=encode(h,w,((i,i+1) for i in range(1,n,2)),budget())
        q=budget();u=combine(a,b,'union',q);i=combine(a,b,'intersection',q);d=combine(a,b,'difference',q)
        assert [area(v,q) for v in (u,i,d)]==[n,0,n//2]
        assert d==a
        checks={'pixels':n,'foreground_runs_per_mask':n//2,'input_chars':len(a.counts)+len(b.counts),'areas':[n,0,n//2]}
    return {'case':case,**checks,'elapsed_ms':round((time.perf_counter()-t)*1000,3),'work_used':40_000_000-q.work,'chars_used':40_000_000-q.chars,'rss_highwater_before_mib':round(baseline,3),'rss_highwater_after_mib':round(rss_mib(),3)}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('case',choices=('objects','dense','combined'));print(json.dumps(run(p.parse_args().case)))
