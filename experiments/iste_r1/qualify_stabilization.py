"""Repeated warm computation, fresh process per case; no GUI SLA claim."""
import argparse
import json
import math
import time
from iste_geometry import Budget, Region, encode, combine, area, plan
from qualify_resources import rss_mib


def q(): return Budget(50_000_000,50_000_000)


def run(case):
    if case=='overlap':
        old=tuple(Region(str(i),str(i%4),encode(6000,10000,[(i,i+1),(59_000_000+i,59_000_001+i)],q())) for i in range(200))
        def operation():
            assert plan(old,old[0],'protect',q())==old
    else:
        n=1_000_000
        a=encode(1000,1000,((i,i+1) for i in range(0,n,2)),q())
        b=encode(1000,1000,((i,i+1) for i in range(1,n,2)),q())
        def operation():
            budget=q()
            assert [area(combine(a,b,op,budget),budget) for op in ('union','intersection','difference')]==[n,0,n//2]
    operation()
    before=rss_mib();times=[]
    for _ in range(20):
        start=time.perf_counter();operation();times.append((time.perf_counter()-start)*1000)
    return {'case':case,'samples_ms':[round(x,3) for x in times],'p95_ms':round(sorted(times)[math.ceil(.95*len(times))-1],3),'rss_highwater_before_mib':round(before,3),'rss_highwater_after_mib':round(rss_mib(),3)}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('case',choices=('overlap','dense'));print(json.dumps(run(p.parse_args().case)))
