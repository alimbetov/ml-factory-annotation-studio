"""Sparse rectangle experiment; no Qt/AI or dense ceiling claim."""
import argparse
import json
import math
import platform
import resource
import time
from iste_geometry import Budget, Region, encode, area, combine, plan


def rss_mib():
    v=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return v/(1024*1024 if platform.system()=='Darwin' else 1024)


def rect(h,w,x0,y0,x1,y1):
    return encode(h,w,((x*h+y0,x*h+y1) for x in range(x0,x1)),Budget(20_000_000,20_000_000))


def run(mp):
    h,w={1:(1000,1000),10:(2500,4000),25:(5000,5000),60:(6000,10000)}[mp]
    base=rss_mib();a=rect(h,w,0,0,w//2,h//2);b=rect(h,w,w//4,h//4,3*w//4,3*h//4)
    A=(w//2)*(h//2);B=(3*w//4-w//4)*(3*h//4-h//4);I=(w//2-w//4)*(h//2-h//4)
    timings=[];checks=0
    for _ in range(10):
        t=time.perf_counter();q=Budget(20_000_000,20_000_000)
        result=[combine(a,b,op,q) for op in ('union','intersection','difference')]
        assert [area(m,q) for m in result]==[A+B-I,I,A-I]
        timings.append((time.perf_counter()-t)*1000);checks+=3
    t=time.perf_counter();out=plan((Region('a','A',a),),Region('b','B',b),'transfer',Budget(20_000_000,20_000_000))
    transfer_ms=(time.perf_counter()-t)*1000
    assert [area(r.mask,Budget(20_000_000,20_000_000)) for r in out]==[A-I,B]
    try:
        encode(h,w,((i,i+1) for i in range(0,h*w,2)),Budget(100_000,100_000))
    except ValueError as e:
        assert str(e)=='ISTE_BUDGET';denied=True
    else: denied=False
    assert denied
    return {'mp':mp,'shape':[h,w],'checks':checks,'set_batch_p95_ms':round(sorted(timings)[math.ceil(.95*len(timings))-1],3),'transfer_ms':round(transfer_ms,3),'input_encoded_chars':len(a.counts)+len(b.counts),'rss_highwater_before_mib':round(base,3),'rss_highwater_after_mib':round(rss_mib(),3),'rss_highwater_delta_mib':round(rss_mib()-base,3),'dense_run_quota_denied':denied,'python':platform.python_version(),'os':platform.system()}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mp',type=int,choices=(1,10,25,60));print(json.dumps(run(p.parse_args().mp)))
