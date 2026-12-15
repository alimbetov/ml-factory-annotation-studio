"""Research-only candidate generation; RGB remains immutable, no SAM or product state."""
import cv2 as cv
import numpy as np

POLICY='SC_GEOMETRY_V1'
PROFILES=('CRACK','SPOT','SILHOUETTE','UNIVERSAL')

def robust_noise(a):
    residual=a-cv.GaussianBlur(a,(0,0),1.)
    return max(1.,float(np.median(np.abs(residual-np.median(residual)))*1.4826))

def iou(a,b):
    return np.count_nonzero(a&b)/max(1,np.count_nonzero(a|b))

def regions(binary):
    n,lab,stats,_=cv.connectedComponentsWithStats(binary.astype(np.uint8),connectivity=8)
    for k in range(1,n):
        x,y,w,h,area=map(int,stats[k]);yield lab==k,(x,y,w,h,area)

def proposals(rgb,profile='UNIVERSAL',sensitivity=1.):
    if profile not in PROFILES or not np.isfinite(sensitivity) or not .5<=sensitivity<=2: raise ValueError('Invalid profile or sensitivity')
    if rgb.dtype!=np.uint8 or rgb.ndim!=3 or rgb.shape[2]!=3 or min(rgb.shape[:2])<16 or rgb.shape[0]*rgb.shape[1]>2_000_000: raise ValueError('Expected bounded RGB')
    h,w=rgb.shape[:2]; scale=max(.5,min(h,w)/256); lab=cv.cvtColor(rgb,cv.COLOR_RGB2LAB).astype(np.float32); out=[]
    def add(m,profile,score):
        out.append((m,profile,float(score)))
    for a in [lab[:,:,i] for i in range(3)]:
        if float(a.max()-a.min())<4: continue
        noise=robust_noise(a); smooth=cv.GaussianBlur(a,(0,0),max(.7,scale*.8)); threshold=max(5.,noise*4.5)/sensitivity
        if profile in ('CRACK','UNIVERSAL'):
            # Signed multiscale Hessian ridge response; require original contrast support.
            ridge=np.zeros(a.shape,np.float32)
            for s in (.9,1.7,3.):
                s=max(.7,s*scale); g=cv.GaussianBlur(a,(0,0),s)
                xx=cv.Sobel(g,cv.CV_32F,2,0,ksize=3)*s*s/4; yy=cv.Sobel(g,cv.CV_32F,0,2,ksize=3)*s*s/4; xy=cv.Sobel(g,cv.CV_32F,1,1,ksize=3)*s*s/4
                d=np.sqrt((xx-yy)**2+4*xy**2); e1=(xx+yy+d)/2; e2=(xx+yy-d)/2; major=np.maximum(abs(e1),abs(e2)); minor=np.minimum(abs(e1),abs(e2))
                ridge=np.maximum(ridge,major*np.maximum(0,1-minor/(major+1e-6)))
            residual=abs(smooth-cv.GaussianBlur(smooth,(0,0),max(3,5*scale)))
            binary=(ridge>=threshold*.55)&(residual>=threshold*.48)
            binary=cv.morphologyEx(binary.astype(np.uint8),cv.MORPH_CLOSE,np.ones((3,3),np.uint8))>0
            for m,(_,_,bw,bh,area) in regions(binary):
                if area<max(15,35*scale**2) or max(bw,bh)<max(12,25*scale) or area/(bw*bh)>.65: continue
                # Reject compact patches and weak background ridges.
                if float(np.quantile(residual[m],.75))<threshold*.8: continue
                add(m,'CRACK',np.quantile(residual[m],.8)/threshold)
        if profile in ('SPOT','SILHOUETTE','UNIVERSAL'):
            # Difference from smooth local background, split polarities to avoid merging halos.
            residual=smooth-cv.GaussianBlur(smooth,(0,0),max(8,20*scale))
            for sign in (-1,1):
                signed=sign*residual
                for m,(_,_,bw,bh,area) in regions(signed>=threshold):
                    if area<max(24,60*scale**2) or area>.45*h*w or min(bw,bh)<max(4,6*scale): continue
                    if area/(bw*bh)<.26: continue
                    band=(cv.dilate(m.astype(np.uint8),np.ones((5,5),np.uint8))>0)&~m
                    if not band.any(): continue
                    delta=abs(float(np.median(a[m])-np.median(a[band])))
                    if delta<threshold*.5: continue
                    add(m,'SPOT' if area<.035*h*w else 'SILHOUETTE',delta/threshold)
    allowed=[p for p in out if profile=='UNIVERSAL' or p[1]==profile]
    selected=[]
    for m,p,s in sorted(allowed,key=lambda q:-q[2]):
        if any(iou(m,n)>.35 or np.count_nonzero(m&n)/min(m.sum(),n.sum())>.75 for n,_,_ in selected): continue
        selected.append((m,p,s))
        if len(selected)==4: break
    return selected

def smart_prompts(mask, blocked):
    """Two separated medial foreground points and up to two local background points."""
    m=np.asarray(mask,dtype=bool); blocked=np.asarray(blocked,dtype=bool)
    if m.ndim!=2 or m.shape!=blocked.shape or not m.any() or m.all() or np.any(m&~blocked): raise ValueError('Invalid candidates')
    h,w=m.shape; dist=cv.distanceTransform(np.pad(m.astype(np.uint8),1),cv.DIST_L2,5)[1:-1,1:-1]
    y,x=np.unravel_index(int(np.argmax(dist)),m.shape)
    yy,xx=np.where(m & (dist>=max(1.,dist[y,x]*.35)))
    scores=((yy-y)**2+(xx-x)**2)*np.sqrt(dist[yy,xx]); j=int(np.argmax(scores))
    pos=[(x,y)]
    if scores[j]>0: pos.append((int(xx[j]),int(yy[j])))
    near=cv.distanceTransform((~m).astype(np.uint8),cv.DIST_L2,5)
    far=cv.distanceTransform((~blocked).astype(np.uint8),cv.DIST_L2,5)
    yy,xx=np.where((near>=3)&(near<=10)&(far>=2)&~blocked)
    neg=[]
    if len(xx):
        j=int(np.argmax(far[yy,xx])); a,b=int(xx[j]),int(yy[j]); neg.append((a,b))
        k=int(np.argmax((xx-a)**2+(yy-b)**2)); c,d=int(xx[k]),int(yy[k]);
        if (c,d)!=(a,b): neg.append((c,d))
    ys,xs=np.where(m)
    pts=tuple((float(a)+.5,float(b)+.5,label) for label,p in [(1,pos),(0,neg)] for a,b in p)
    box=(max(0,int(xs.min())-3),max(0,int(ys.min())-3),min(w,int(xs.max())+4),min(h,int(ys.max())+4))
    return pts,box
