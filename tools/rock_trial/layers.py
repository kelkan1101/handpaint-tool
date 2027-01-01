import numpy as np
from proto import *
PAL=dict(top=hx('#d8ba92'),lit=hx('#b38f6b'),half=hx('#785e49'),shade=hx('#624c3c'),rim=hx('#7d7072'),ink=hx('#473424'),edge=hx('#e2c79c'))
PX=1/440.
L=np.array([-.52,-.55,.65]);L/=np.linalg.norm(L)
class Plane:
    def __init__(s,M,k):
        s.k=k;s.n=M['pn'][k];s.i=np.flatnonzero((M['plane']==k).ravel())
        v=np.array([0,0,-1.])+s.n[2]*s.n
        if np.linalg.norm(v)<.35:v=np.array([.35,-1.,0])-s.n@np.array([.35,-1.,0])*s.n      # mặt nằm: vệt cọ chạy về phía trước
        s.v=v/np.linalg.norm(v);s.u=np.cross(s.v,s.n);X=M['P'].reshape(-1,3)[s.i];s.X=X
        s.U=X@s.u;s.V=X@s.v;s.area=M['pa'][k]
def rng_for(pl,seed):return np.random.default_rng([seed,int(abs(pl.X.mean(0)@[7919,104729,1299709])*1000)%2**31])
def planes_of(M):
    return [Plane(M,k) for k in range(len(M['pa'])) if (M['plane']==k).sum()>30]
# ---- A. Đèn theo mặt phẳng
MODE=dict(light='one')     # 'one' = một đèn cố định, 'view4' = mỗi phía nhìn đều có đèn từ trên trái
def plane_tone(n,rim=.55,j=0.):
    hz=np.linalg.norm(n[:2])+1e-9
    if MODE['light']=='one':
        az=(n[0]*L[0]+n[1]*L[1])/hz/np.linalg.norm(L[:2])
        c=PAL['shade']+(PAL['half']-PAL['shade'])*ss(az,-.9,.05);c=c+(PAL['lit']-c)*ss(az,.10,.60);r=rim*ss(n[0]/hz,.86,.99)
    else:
        a=np.degrees(np.arctan2(n[0],-n[1]));r0=(a+45)%90-45;x=r0/45+j             # -1 = ngả trái so với phía nhìn gần nhất, +1 = ngả phải
        c=PAL['lit']+(PAL['half']-PAL['lit'])*ss(x,-.10,.34);c=c+(PAL['shade']-c)*ss(x,.45,1.)
        e=ss(abs(r0),38,45)*.5;mid=(PAL['lit']+PAL['half'])/2;c=c+(mid-c)*e;r=rim*ss(x,.62,.9)*(1-e)
    r=r*(1-ss(n[2],.3,.6));c=c*(1-r)+PAL['rim']*r
    return c+(PAL['top']-c)*ss(n[2],.42,.82)
def a_planes(M,PLS,jit=.05,seed=3,grad=.10,smooth=False):
    c=np.zeros((M['P'].size//3,3),np.float32);z=M['P'][...,2].ravel();z1=z[M['ok'].ravel()].max()
    for p in PLS:
        r=rng_for(p,seed);b=plane_tone(p.n,j=r.uniform(-.14,.14))*(1+r.uniform(-jit,jit))
        b=b*np.array([1,1,1])+r.uniform(-.012,.012)*np.array([1,0,-1.3]);c[p.i]=b
    lit=(c@LUM)[:,None];return c*(1-grad*ss(lit,.38,.55)*(1-ss(z/z1,0,.75))[:,None])
# ---- C. Mảng đẽo ảo + vết nứt chia mảng
def c_facets(M,PLS,col,size=.165,stretch=1.9,tone=.075,crack=.62,w=.0062,seed=11,bev=.011):
    out=col.copy();info=np.zeros(len(col),np.float32);cells=np.zeros(len(col),np.int32)
    for p in PLS:
        if p.area<.6*size**2:continue
        r=rng_for(p,seed);n=int(np.clip(round(p.area/(size**2*stretch*.55)),1,9))
        cells[p.i]=p.k*16
        if n<2:continue
        Q=np.c_[p.U,p.V/stretch].astype(np.float32);wv=np.stack([fbm3(p.X.astype(np.float32),.16,2,seed+q)-.5 for q in (0,1)],-1)*.020
        cand=Q[r.choice(len(Q),min(400,len(Q)),False)];S=[cand[0]]                # điểm gieo rải đều
        for _ in range(n-1):S.append(cand[np.min([((cand-s)**2).sum(1) for s in S],0).argmax()]*.8+cand[r.integers(len(cand))]*.2)
        S=np.array(S);D=np.linalg.norm((Q+wv)[:,None]-S[None],axis=-1);o=np.argsort(D,1);a,b=o[:,0],o[:,1]
        d1,d2=D[np.arange(len(D)),a],D[np.arange(len(D)),b];sep=np.linalg.norm(S[a]-S[b],axis=1)
        dist=(d2**2-d1**2)/(2*sep+1e-6)                                           # khoảng cách tới ranh giới (không gian nén)
        nx=(S[b]-S[a])/(sep[:,None]+1e-6);real=dist*np.sqrt(nx[:,0]**2+(nx[:,1]*stretch)**2)**-1*1.0 if False else dist/np.sqrt(nx[:,0]**2+(nx[:,1]/stretch)**2)
        m=np.c_[nx[:,0],nx[:,1]/stretch];m/=np.linalg.norm(m,axis=1,keepdims=True)+1e-9
        Lp=np.array([L@p.u,L@p.v]);Lp=Lp/(np.linalg.norm(Lp)+1e-9) if np.linalg.norm(Lp)>.15 else np.array([-.5,-.85])
        face=m@Lp                                                                # >0: gờ của mảng này quay về phía đèn
        tl=r.uniform(-1,1,n);tl-=tl.mean();tl/=max(np.abs(tl).max(),1e-6);hue=r.uniform(-1,1,n)
        lumb=float((col[p.i]@LUM).mean());k=1+tl[a]*tone
        c=out[p.i]*k[:,None]+hue[a][:,None]*.022*np.array([1,.1,-1.2])
        ty=r.random((n,n));ty=np.maximum(ty,ty.T);isc=(ty[a,b]<crack**.5)
        al=p.X@(p.v*.8+p.u*.6);nz=fbm3(p.X.astype(np.float32),.07,2,seed+5);nl=fbm3(p.X.astype(np.float32),.22,1,seed+6)
        px=PX;ww=w*(.35+1.1*nz)*np.where(isc,1,0)*ss(nl,.18,.42)
        bw=bev*(.4+1.3*fbm3(p.X.astype(np.float32),.10,2,seed+8))*np.where(isc,1,.55)
        bandL=ss(bw-real,-px,px*1.2)*ss(face,.12,.55)*ss(nl,.10,.35)
        bandD=ss(bw*1.2-real,-.004,.006)*ss(-face,.05,.6)
        c=c*(1+bandL[:,None]*np.array([.20,.19,.17])*(1 if lumb>.48 else .75));c=c*(1-.10*bandD*isc)[:,None]
        # rãnh nêm: một phần ranh giới mở rộng thành mặt khuất, nằm phía không quay ra đèn
        wt=(ty[a,b]*7.3)%1;wg=.026*ss(fbm3(p.X.astype(np.float32),.15,1,seed+9),.38,.75)*(wt<.55)*isc
        wd=np.clip((wg-real)/(px*1.3)+.5,0,1)*(wg>.003)*(face<.10);sd=c*.50+PAL['shade']*.28*min(1,lumb/.5);c=c+(sd-c)*wd[:,None]*.85
        line=np.clip((ww/2-real)/(px*1.1)+.5,0,1)*(ww>.0012)
        dk=c*.50+PAL['ink']*.16;c=c*(1-line[:,None]*.85)+dk*line[:,None]*.85
        out[p.i]=c;cells[p.i]=p.k*16+a+1;info[p.i]=np.maximum(line,bandL)
    return out,cells,info
# ---- B. Nét cọ có màu, chạy dọc mặt
TINT=dict(cam=(.026,-.006,-.026),taupe=(-.040,-.018,.026),be=(.050,.046,.040),toi=(-.060,-.058,-.050),reu=(-.022,-.002,-.022))
def stroke_tip(du,dv,r,alpha=None):
    """Hình nét cọ: du,dv trong [-1,1]; một mép sắc, một mép tan, đuôi xơ"""
    sh=r.uniform(.35,.9);top=r.uniform(.5,1);wid=(1-.55*np.abs(dv)**2.2)*(1-sh*.5*ss(dv,0,1))
    br=.10*np.sin(du*r.uniform(9,15)+r.uniform(0,6))+.07*np.sin(du*r.uniform(23,31)+r.uniform(0,6))
    s=1 if r.random()<.5 else -1;e=du*s
    return ss(wid-e,-.02,.05)*ss(wid+e,-.05,.38)*ss(1+br-dv,.0,.10+.35*(1-top))*ss(1+br*.6+dv,0,.08)
def b_strokes(M,PLS,col,cells,size=.034,ratio=3.2,cover=1.15,op=.75,seed=23,tip=stroke_tip):
    out=col.copy();names=list(TINT);P_=[.24,.27,.20,.20,.09];cnt=0
    for p in PLS:
        r=rng_for(p,seed);lum=float((col[p.i]@LUM).mean());amp=.55+.75*lum
        for w0,cv,o in ((size*1.5,cover*.6,op),(size*.8,cover*.6,op*.8)):
            n=int(np.clip(round(p.area/(w0*w0*ratio*2.2)*cv*2),1,160))
            for q in r.choice(len(p.i),n):
                w=w0*r.uniform(.55,1.35)/1;l=w*ratio*r.uniform(.7,1.5);t=r.normal(0,.14)
                a=p.U-p.U[q];b=p.V-p.V[q];du=(a*np.cos(t)-b*np.sin(t));dv=(a*np.sin(t)+b*np.cos(t))
                s=(np.abs(du)<w)&(np.abs(dv)<l*1.25)&(cells[p.i]==cells[p.i[q]])
                if s.sum()<8:continue
                al=tip(du[s]/w,dv[s]/l,r)*o*r.uniform(.5,1);c=np.array(TINT[names[r.choice(5,p=P_)]])*amp*r.uniform(.7,1.3)
                i=p.i[s];out[i]=out[i]+((col[i]+c)-out[i])*al[:,None];cnt+=1
        m=out[p.i]-col[p.i];out[p.i]-=m.mean(0)
    return out,cnt
# ---- D. Cạnh vát sáng: rộng hẹp, có mẻ góc, mặt đá tối đi ngay trước cạnh
def d_edges(M,PLS,col,w=.0070,gain=.20,seed=31,halo=.07):
    out=col.copy();by={}
    for a,b,i,j,conv in M['edges']:
        if conv:by.setdefault(i,[]).append((a,b,j));by.setdefault(j,[]).append((a,b,i))
    px=PX
    for p in PLS:
        if p.k not in by:continue
        X=p.X.astype(np.float32);nz=fbm3(X,.075,2,seed);n2=fbm3(X,.30,1,seed+1);best=np.zeros(len(X),np.float32);hal=np.zeros(len(X),np.float32)
        me=plane_tone(p.n)@LUM
        for a,b,j in by[p.k]:
            e=b-a;l=np.linalg.norm(e);t=np.clip((X-a)@e/l**2,0,1);d=np.linalg.norm(X-(a+t[:,None]*e),axis=1)
            nb=M['pn'][j];bi=p.n+nb;bi=bi/np.linalg.norm(bi);ot=plane_tone(nb)@LUM
            facing=ss(bi@L,-.25,.55);own=ss(me-ot,-.10,.06)                       # dải sáng nằm ở mặt sáng hơn
            turn=ss(1-p.n@nb,.03,.28);s=facing*(.35+.65*own)*turn
            if s<.05:continue
            cor=np.minimum(t,1-t)*l;ed=e/l;ed=ed*np.sign(ed[np.abs(ed).argmax()]);s1=X@ed-(a@ed if False else -2.);r=np.random.default_rng([seed,p.k,int(j)]);kn=np.cumsum(r.uniform(.02,.10,90));kv=r.choice([.25,.5,.8,1.1,1.5,2.0],90,p=[.18,.24,.24,.18,.10,.06]);pw=np.interp(s1,kn,kv);wd=w*pw*(.85+.3*nz)*(.5+.6*turn)*(1+(1.3*(1-np.clip(cor/.030,0,1)) if l>.09 else 0))*(1 if own>.5 else .6)
            best=np.maximum(best,np.clip((wd-d)/(px*1.3)+.5,0,1)*s*(.45+.55*ss(n2,.15,.45)));hal=np.maximum(hal,(1-ss(d-wd,0,.022))*s)
        c=out[p.i];c=c*(1-halo*hal*(1-best))[:,None];tg=np.clip(.45*c*(1+gain)+.55*PAL['edge']*(.35+.72*(c@LUM)[:,None]/.60),0,1)
        out[p.i]=c+(tg-c)*best[:,None]
    return out
# ---- E. Khe giữa các khối: nét mực + bóng
def e_grooves(M,col,ink=.0075,shadow=.030,amount=.24,seed=41):
    g=M['gap'].ravel();ok=(M['ok'].ravel())&(g<.2);X=M['P'].reshape(-1,3)[ok].astype(np.float32);d=np.maximum(g[ok],0)
    nz=fbm3(X,.12,2,seed);N=M['N'].reshape(-1,3)[ok];out=col.copy();c=out[ok]
    sh=(1-ss(d/(shadow*(.5+nz)),0,1))**1.3*amount*(.75+.5*ss(-(N@L),-.5,.5));c=c*(1-sh[:,None]*np.array([.92,1,1.06]))
    w=ink*(.35+1.1*nz);sh=sh;a=np.clip((w-d)/(PX*1.3)+.5,0,1);out[ok]=c+(PAL['ink']-c)*a[:,None]*.92
    return out
def e_khe(M,col,ink=.9,shadow=.50,seed=41):
    """Khe lấy từ map khe (đáy khe) và AO của bake"""
    ok=M['ok'].ravel();X=M['P'].reshape(-1,3)[ok].astype(np.float32);k=M['khe'].ravel()[ok];a=M['ao'].ravel()[ok]
    nz=fbm3(X,.12,2,seed);out=col.copy();c=out[ok];sh=(1-ss(a,.25,.85))*shadow;c=c*(1-sh[:,None]*np.array([.92,1,1.06]))
    i=np.clip((k-.45+.2*nz)/.35,0,1)*ink;out[ok]=c+(PAL['ink']-c)*i[:,None];return out
def f_grain(M,col,amt=.007,seed=51):
    ok=M['ok'].ravel();X=M['P'].reshape(-1,3)[ok].astype(np.float32);out=col.copy()
    g=(fbm3(X,.0045,1,seed)-.5)*1.3+(fbm3(X,.028,2,seed+1,stretch=(1,1,2.5))-.5)
    out[ok]=out[ok]*(1+g*amt*2.2)[:,None];return out
def pad(M,c):
    im=c.reshape(M['P'].shape).copy();ok=M['ok'].copy()
    for _ in range(6):
        for ax,s in ((0,1),(0,-1),(1,1),(1,-1)):
            r=np.roll(ok,s,ax)&~ok;im[r]=np.roll(im,s,ax)[r];ok|=r
    return np.clip(im,0,1)
