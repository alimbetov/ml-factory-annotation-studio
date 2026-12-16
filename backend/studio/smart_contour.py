"""Research candidate V2. Profiles describe geometry, not semantic classes."""
import cv2 as cv
import numpy as np

POLICY = 'SC_GEOMETRY_V2_1'
PROFILES = ('CRACK', 'SPOT', 'SILHOUETTE', 'UNIVERSAL')


def skeleton_graph(mask):
    """Zhang-Suen thinning; 8-neighbour digital graph, not physical crack topology."""
    a = np.pad(np.asarray(mask, dtype=bool), 1)
    for _ in range(max(a.shape)):
        changed = False
        for phase in (0, 1):
            p = [a[:-2,1:-1], a[:-2,2:], a[1:-1,2:], a[2:,2:], a[2:,1:-1], a[2:,:-2], a[1:-1,:-2], a[:-2,:-2]]
            n = sum(x.astype(np.uint8) for x in p)
            t = sum((~p[i] & p[(i+1)%8]).astype(np.uint8) for i in range(8))
            lock = (p[0]&p[2]&p[4]) | (p[2]&p[4]&p[6]) if phase == 0 else (p[0]&p[2]&p[6]) | (p[0]&p[4]&p[6])
            remove = a[1:-1,1:-1] & (n>=2) & (n<=6) & (t==1) & ~lock
            if remove.any():
                a[1:-1,1:-1][remove] = False
                changed = True
        if not changed: break
    s = a[1:-1,1:-1].copy()
    # Count the eight neighbours exactly, independent of OpenCV convolution
    # kernels, SIMD and platform-specific filtering dispatch.
    padded = np.pad(s, 1)
    h, w = s.shape
    degree = np.zeros(s.shape, dtype=np.uint8)
    for dy in range(3):
        for dx in range(3):
            if (dy, dx) != (1, 1):
                degree += padded[dy:dy+h, dx:dx+w]
    return s, s&(degree==1), s&(degree>=3)


def _noise(a):
    r=a-cv.GaussianBlur(a,(0,0),1.)
    return max(1., float(np.median(abs(r-np.median(r)))*1.4826))


def _ridge(a, scale, noise):
    out=np.zeros(a.shape,np.float32)
    for sigma in (.8,1.5,2.8,4.):
        s=max(.65,sigma*scale); g=cv.GaussianBlur(a,(0,0),s)
        xx=cv.Sobel(g,cv.CV_32F,2,0,ksize=3)*s*s/4
        yy=cv.Sobel(g,cv.CV_32F,0,2,ksize=3)*s*s/4
        xy=cv.Sobel(g,cv.CV_32F,1,1,ksize=3)*s*s/4
        d=np.sqrt((xx-yy)**2+4*xy**2); e1=(xx+yy+d)/2; e2=(xx+yy-d)/2
        major=np.maximum(abs(e1),abs(e2)); minor=np.minimum(abs(e1),abs(e2))
        vessel=np.exp(-.5*(minor/(major+1e-6)/.5)**2)*(1-np.exp(-.5*(major/max(2.,noise*2))**2))
        out=np.maximum(out,major*vessel)
    return out


def _components(binary):
    n, labels, stats, _=cv.connectedComponentsWithStats(binary.astype(np.uint8),connectivity=8)
    for i in range(1,n):
        yield labels==i, stats[i]


def proposals(rgb, profile='UNIVERSAL', sensitivity=1., *, adaptive_contrast=True):
    if type(adaptive_contrast) is not bool: raise ValueError('Invalid contrast option')
    if profile not in PROFILES or not np.isfinite(sensitivity) or not .5<=sensitivity<=2: raise ValueError('Invalid policy')
    if rgb.dtype!=np.uint8 or rgb.ndim!=3 or rgb.shape[2]!=3 or min(rgb.shape[:2])<16 or rgb.shape[0]*rgb.shape[1]>2_000_000: raise ValueError('Expected bounded RGB')
    h,w=rgb.shape[:2]; scale=max(.5,min(h,w)/256); lab=cv.cvtColor(rgb,cv.COLOR_RGB2LAB).astype(np.float32)
    smooth=cv.GaussianBlur(lab,(0,0),max(.7,.8*scale)); noises=np.array([_noise(lab[:,:,i]) for i in range(3)])
    threshold=max(5.,float(noises[0])*4.5)/sensitivity
    residual=smooth-cv.GaussianBlur(smooth,(0,0),max(8.,20*scale)); out=[]
    def admit(m,kind,score):
        if profile not in (kind,'UNIVERSAL'): return
        out.append((m,kind,float(score)))
    if profile in ('CRACK','UNIVERSAL'):
        a=lab[:,:,0]; raw=abs(smooth[:,:,0]-cv.GaussianBlur(smooth[:,:,0],(0,0),max(3.,5*scale)))
        ridge=_ridge(a,scale,noises[0]); support=raw>=threshold*.65
        # Only weak-contrast images get a second ridge view; original support mandatory.
        if adaptive_contrast and np.quantile(raw,.95)<threshold*2 and noises[0]<8:
            enh=cv.createCLAHE(clipLimit=2.,tileGridSize=(8,8)).apply(a.astype(np.uint8)).astype(np.float32)
            ridge=np.maximum(ridge,.55*_ridge(enh,scale,_noise(enh))*support)
        for sign in (-1,1):
            signed=sign*(smooth[:,:,0]-cv.GaussianBlur(smooth[:,:,0],(0,0),max(3.,5*scale)))
            binary=(ridge>=threshold*.55)&support&(signed>0)
            binary=cv.morphologyEx(binary.astype(np.uint8),cv.MORPH_CLOSE,np.ones((3,3),np.uint8))>0
            for m,(_,_,bw,bh,area) in _components(binary):
                if area<max(15,28*scale**2) or max(bw,bh)<max(12,24*scale): continue
                # Long narrow axis-aligned ridges can fill their bounding box.
                # Keep the compact-region veto only for non-elongated components.
                if (area/(bw*bh)>.70 and max(bw,bh)/min(bw,bh)<4.) or np.quantile(raw[m],.75)<threshold*.9: continue
                # Local crop keeps thinning bounded even on large images.
                ys,xs=np.where(m); crop=m[ys.min():ys.max()+1,xs.min():xs.max()+1]; sk,_,_=skeleton_graph(crop)
                if sk.sum()<max(12,20*scale) or area/max(1,sk.sum())>12*scale: continue
                admit(m,'CRACK',np.quantile(raw[m],.8)/threshold)
    if profile in ('SPOT','UNIVERSAL'):
        # Normalize LAB chromatic and luminance residuals by robust per-channel noise.
        thresholds=np.maximum(5.,noises*4.5)/sensitivity
        z=abs(residual)/thresholds
        response=np.maximum(z[:,:,0],np.sqrt(z[:,:,1]**2+z[:,:,2]**2))
        for m,(_,_,bw,bh,area) in _components(response>=1.2):
            if not max(24,55*scale**2)<=area<=.45*h*w or min(bw,bh)<max(4,6*scale) or area/(bw*bh)<.25: continue
            ring=(cv.dilate(m.astype(np.uint8),np.ones((5,5),np.uint8))>0)&~m
            if not ring.any(): continue
            delta=np.linalg.norm((np.median(lab[m],axis=0)-np.median(lab[ring],axis=0))/thresholds)
            if delta<.8: continue
            # Smooth luminance-only transitions (shadows) need a sharper original edge.
            if np.median(z[m,1:])<.5 and np.quantile(z[:,:,0][m],.75)<1.8: continue
            admit(m,'SPOT',delta)
    if profile in ('SILHOUETTE','UNIVERSAL'):
        a=smooth[:,:,0]; gx=cv.Sobel(a,cv.CV_32F,1,0,ksize=3); gy=cv.Sobel(a,cv.CV_32F,0,1,ksize=3)
        gradient=np.hypot(gx,gy); hi=max(18.,threshold*4,float(np.quantile(gradient,.90)))
        edges=cv.Canny(a.astype(np.uint8),hi*.5,hi,L2gradient=True)
        contours,_=cv.findContours(edges,cv.RETR_LIST,cv.CHAIN_APPROX_SIMPLE)
        for c in contours:
            area=cv.contourArea(c); perimeter=cv.arcLength(c,True)
            if not max(60,100*scale**2)<=area<=.6*h*w or perimeter<=0 or 4*np.pi*area/perimeter**2<.08: continue
            if cv.norm(c[0],c[-1])>max(3.,3*scale): continue
            m=np.zeros((h,w),np.uint8); cv.drawContours(m,[c],-1,1,cv.FILLED); m=m>0
            band=(cv.dilate(m.astype(np.uint8),np.ones((7,7),np.uint8))>0)&~m
            if not band.any(): continue
            delta=np.linalg.norm(np.median(lab[m],axis=0)-np.median(lab[band],axis=0))
            boundary=m&~(cv.erode(m.astype(np.uint8),np.ones((3,3),np.uint8))>0)
            edge_support=(cv.dilate(edges,np.ones((3,3),np.uint8))>0)
            if delta<threshold or (boundary&edge_support).sum()/max(1,boundary.sum())<.8: continue
            admit(m,'SILHOUETTE',delta/threshold)
    selected=[]
    for m,kind,score in sorted(out,key=lambda x:-x[2]):
        if any((m&n).sum()/max(1,min(m.sum(),n.sum()))>.7 for n,_,_ in selected): continue
        selected.append((m,kind,score))
        if len(selected)==4: break
    return selected


def smart_prompts(mask, blocked):
    m=np.asarray(mask,dtype=bool); b=np.asarray(blocked,dtype=bool)
    if m.ndim!=2 or m.shape!=b.shape or not m.any() or m.all() or np.any(m&~b): raise ValueError('Invalid candidates')
    h,w=m.shape; ys,xs=np.where(m); y0,y1,x0,x1=ys.min(),ys.max()+1,xs.min(),xs.max()+1
    dist=cv.distanceTransform(np.pad(m.astype(np.uint8),1),cv.DIST_L2,5)[1:-1,1:-1]
    s,e,j=skeleton_graph(m[y0:y1,x0:x1]); medial=np.zeros_like(m); medial[y0:y1,x0:x1]=s
    endpoints=np.zeros_like(m); endpoints[y0:y1,x0:x1]=e
    branches=np.zeros_like(m); branches[y0:y1,x0:x1]=j
    pool=medial if medial.any() else m
    y,x=np.unravel_index(np.argmax(np.where(pool,dist,-1)),m.shape)
    if branches.any() and dist[branches].max()>=.6*dist[y,x]: y,x=np.unravel_index(np.argmax(np.where(branches,dist,-1)),m.shape)
    yy,xx=np.where(pool); weights=np.sqrt(dist[yy,xx])*(1+.35*endpoints[yy,xx]); scores=((yy-y)**2+(xx-x)**2)*weights
    k=int(np.argmax(scores)); pos=[(x,y)]
    if scores[k]>0: pos.append((int(xx[k]),int(yy[k])))
    near=cv.distanceTransform((~m).astype(np.uint8),cv.DIST_L2,5); far=cv.distanceTransform((~b).astype(np.uint8),cv.DIST_L2,5)
    yy,xx=np.where((near>=4)&(near<=12)&(far>=3)&~b); neg=[]
    if len(xx):
        k=int(np.argmax(far[yy,xx])); a,c=int(xx[k]),int(yy[k]); neg=[(a,c)]
        k=int(np.argmax((xx-a)**2+(yy-c)**2)); point=(int(xx[k]),int(yy[k]))
        if point!=(a,c): neg.append(point)
    pts=tuple((float(a)+.5,float(c)+.5,l) for l,ps in ((1,pos),(0,neg)) for a,c in ps)
    return pts,(max(0,int(x0)-3),max(0,int(y0)-3),min(w,int(x1)+3),min(h,int(y1)+3))


def detect_prompts(identity,png,profile='UNIVERSAL',sensitivity=1.,*,adaptive_contrast=True,search_box=None,checkpoint=lambda:None):
    """Immutable input; return original-coordinate prompts for explicit operator selection."""
    import io,hashlib,math
    from PIL import Image
    from .segmentation import Prompts
    if hashlib.sha256(png).hexdigest()!=identity.sha256: raise ValueError("Smart Contour input digest mismatch")
    if search_box is None:
        l,t,r,b=0,0,identity.width,identity.height
    else:
        Prompts(box=search_box).arrays(identity)
        l,t,r,b=math.floor(search_box[0]),math.floor(search_box[1]),math.ceil(search_box[2]),math.ceil(search_box[3])
    if min(r-l,b-t)<16 or (r-l)*(b-t)>2_000_000:
        raise ValueError("Smart Contour: select a search ROI of 16px or larger, at most 2 megapixels")
    checkpoint()
    with Image.open(io.BytesIO(png)) as im:
        if im.size!=(identity.width,identity.height): raise ValueError("Smart Contour input dimensions mismatch")
        rgb=np.array(im.crop((l,t,r,b)).convert("RGB"))
    rows=proposals(rgb,profile,sensitivity,adaptive_contrast=adaptive_contrast)
    blocked=np.zeros(rgb.shape[:2],bool)
    for mask,_,_ in rows: blocked|=mask
    out=[]
    for mask,kind,score in rows:
        checkpoint()
        points,box=smart_prompts(mask,blocked)
        p=Prompts(tuple((x+l,y+t,label) for x,y,label in points),(box[0]+l,box[1]+t,box[2]+l,box[3]+t))
        p.arrays(identity)
        out.append((kind,score,p))
    checkpoint()
    return tuple(out)
