"""Khối thử kiểu trụ đá như ảnh mẫu: các khối lồi cắt bằng mặt phẳng. Pure numpy. -> block_low.obj (UV), pieces.npz"""
import numpy as np
rng=np.random.default_rng(4)
def clip(polys,n,d):
    out=[];cut=[]
    for P in polys:
        s=P@n-d; Q=[]
        for i in range(len(P)):
            a,b=P[i],P[(i+1)%len(P)]; sa,sb=s[i],s[(i+1)%len(P)]
            if sa<=1e-9:Q.append(a)
            if (sa<-1e-9 and sb>1e-9) or (sa>1e-9 and sb<-1e-9):
                q=a+(b-a)*sa/(sa-sb);Q.append(q);cut.append(q)
            elif abs(sa)<=1e-9:cut.append(a)
        if len(Q)>=3:out.append(np.array(Q))
    if len(cut)>=3:
        C=np.array(cut);c=C.mean(0);u=np.cross(n,[0,0,1.] if abs(n[2])<.9 else [1.,0,0]);u/=np.linalg.norm(u);v=np.cross(n,u)
        a=np.arctan2((C-c)@v,(C-c)@u);C=C[np.argsort(a)]
        keep=[0]
        for i in range(1,len(C)):
            if np.linalg.norm(C[i]-C[keep[-1]])>1e-5:keep.append(i)
        if len(keep)>1 and np.linalg.norm(C[keep[-1]]-C[keep[0]])<1e-5:keep.pop()
        if len(keep)>=3:out.append(C[keep])
    return out
def box(lo,hi):
    x0,y0,z0=lo;x1,y1,z1=hi
    f=[[(x0,y0,z0),(x0,y1,z0),(x1,y1,z0),(x1,y0,z0)],[(x0,y0,z1),(x1,y0,z1),(x1,y1,z1),(x0,y1,z1)],[(x0,y0,z0),(x1,y0,z0),(x1,y0,z1),(x0,y0,z1)],
       [(x0,y1,z0),(x0,y1,z1),(x1,y1,z1),(x1,y1,z0)],[(x0,y0,z0),(x0,y0,z1),(x0,y1,z1),(x0,y1,z0)],[(x1,y0,z0),(x1,y1,z0),(x1,y1,z1),(x1,y0,z1)]]
    return [np.array(p,float) for p in f]
# cx,cy,w,d,yaw(deg: góc quay mặt trước sang trái),h,taper, tilt(x,y) của mặt trên
PC=[(0,.20,.86,.46,20,1.08,.10,(.10,.02)),(-.06,-.06,.42,.36,30,1.05,.07,(.12,-.10)),(-.34,.04,.30,.32,26,1.00,.08,(.16,-.05)),(.21,-.02,.34,.34,32,1.10,.08,(.10,-.08)),
(.42,.12,.30,.36,28,1.19,.09,(.06,-.05)),(-.47,-.02,.23,.27,24,.70,.10,(.12,-.20)),(-.57,-.09,.23,.25,30,.38,.13,(.18,-.22)),(-.23,-.27,.42,.30,28,.58,.13,(-.16,-.16)),
(-.07,-.42,.19,.17,34,.25,.16,(.10,-.2)),(.27,-.33,.31,.26,33,.31,.14,(-.05,-.2)),(.53,-.02,.20,.30,30,.82,.13,(.2,-.2)),(.64,-.05,.18,.24,25,.34,.16,(-.3,-.15)),(.075,-.22,.13,.16,34,.88,.05,(.2,-.3)),(.06,-.25,.26,.2,35,.66,.10,(.0,-.6))]
pieces=[]
for k,(cx,cy,w,d,yaw,h,tp,tl) in enumerate(PC):
    tp=min(tp,.30*min(w,d)/2/h*1.6)
    P=box((-1.5,-1.5,0),(1.5,1.5,2)); R=np.radians(-yaw)
    for j,(a,half) in enumerate(((-90,d/2),(0,w/2),(90,d/2),(180,w/2))):
        a=np.radians(a)+R+np.radians(rng.uniform(-7,7)); n=np.array([np.cos(a),np.sin(a),tp*rng.uniform(.6,1.4)]); n/=np.linalg.norm(n)
        c=np.array([cx,cy,0])+np.array([np.cos(a),np.sin(a),0])*half
        P=clip(P,n,n@c)
    n=np.array([-tl[0],-tl[1]*-1 if False else tl[1]*1.,1.]);n/=np.linalg.norm(n); P=clip(P,n,n@np.array([cx,cy,h]))
    # vài nhát đẽo ở góc và một mặt đẽo lệch trên mặt lớn
    for m in range(3 if h>.5 else 2):
        a=np.radians(rng.choice([-45,45,-135,135]))+R; e=rng.uniform(.0,.5)
        n=np.array([np.cos(a),np.sin(a),e]);n/=np.linalg.norm(n)
        V=np.concatenate(P); s=V@n; P=clip(P,n,s.max()-rng.uniform(.008,.022)*(1 if m else 1.5))
    if h>.5:                                  # mặt trước sáng gãy nhẹ làm hai mảng (mặt đẽo)
        a=np.radians(-90)+R+np.radians(rng.uniform(8,14)*rng.choice([-1,1])); n=np.array([np.cos(a),np.sin(a),rng.uniform(.02,.2)]);n/=np.linalg.norm(n)
        V=np.concatenate(P); s=V@n; P=clip(P,n,s.max()-.018)
    pieces.append([p for p in P if not (p[:,2].max()<1e-6)])
def area(p): return .5*np.linalg.norm(sum(np.cross(p[i]-p[0],p[i+1]-p[0]) for i in range(1,len(p)-1)))
def normal(p):
    n=sum(np.cross(p[i]-p[0],p[i+1]-p[0]) for i in range(1,len(p)-1)); return n/np.linalg.norm(n)
# hướng mặt ra ngoài
F=[]
for k,P in enumerate(pieces):
    c=np.concatenate(P).mean(0)
    for p in P:
        if area(p)<2e-5: continue
        if normal(p)@(p.mean(0)-c)<0:p=p[::-1]
        F.append((k,p))
PL=[[(normal(p if normal(p)@(p.mean(0)-np.concatenate(P).mean(0))>0 else p[::-1]),p[0]) for p in P if area(p)>=2e-5] for P in pieces]
def hidden(k,p):
    w=rng.dirichlet(np.ones(len(p))*.6,400);X=np.r_[w@p,p*.98+p.mean(0)*.02]; vis=np.ones(len(X),bool)
    for j,pl in enumerate(PL):
        if j!=k: vis&=np.max([(X-q)@n for n,q in pl],0)>0
    return not vis.any()
F=[(k,p) for k,p in F if not hidden(k,p)]
import pickle;pickle.dump(PL,open('solids.pkl','wb'))
# UV: chiếu phẳng từng mặt, trục v hướng lên, xếp kệ
isl=[]
for k,p in F:
    n=normal(p);v=np.array([0,0,1.])-n[2]*n
    if np.linalg.norm(v)<.25:v=np.array([0,1.,0])-n[1]*n
    v/=np.linalg.norm(v);u=np.cross(v,n); q=np.c_[p@u,p@v];q-=q.min(0);isl.append(q)
def pack(S,pad):
    o=sorted(range(len(isl)),key=lambda i:-isl[i][:,1].max());x=y=pad;row=0;pos={}
    for i in o:
        w,h=isl[i].max(0)*S
        if x+w+pad>1:x=pad;y+=row+pad;row=0
        if y+h+pad>1 or w+2*pad>1:return None
        pos[i]=(x,y);x+=w+pad;row=max(row,h)
    return pos
lo,hi=.01,2.
for _ in range(40):
    m=(lo+hi)/2
    if pack(m,.006):lo=m
    else:hi=m
pos=pack(lo,.006)
with open('block_low.obj','w') as f:
    f.write('o KhoiThu\nusemtl M_Da\n'); vi=1
    body=''
    for i,(k,p) in enumerate(F):
        for a,b in zip(p,isl[i]):
            f.write('v %.6f %.6f %.6f\n'%(a[0],a[2],-a[1])); uv=b*lo+pos[i]; f.write('vt %.6f %.6f\n'%tuple(uv))
        body+='f '+' '.join('%d/%d'%(vi+j,vi+j) for j in range(len(p)))+'\n'; vi+=len(p)
    f.write(body)
np.save('faces.npy',np.array([(k,p) for k,p in F],dtype=object),allow_pickle=True)
print('faces',len(F),'tris',sum(len(p)-2 for _,p in F),'uv scale',lo,'px/m ở 1K',lo*1024)
# xem nhanh: trực giao từ trước, tô theo hướng mặt
from PIL import Image,ImageDraw
im=Image.new('RGB',(900,900),(240,240,236));d=ImageDraw.Draw(im);pit=np.radians(14)
e=np.array([0,-np.cos(pit),np.sin(pit)]);x=np.array([1.,0,0]);y=np.cross(e,x);y=-y if y[2]<0 else y
Lt=np.array([-.55,-.6,.75]);Lt/=np.linalg.norm(Lt)
def sub(p):   # chia nhỏ để sắp xếp theo độ sâu
    T=[(p[0],p[i],p[i+1]) for i in range(1,len(p)-1)]
    for _ in range(4):
        T=[t for a,b,c in T for t in ((a,(a+b)/2,(a+c)/2),((a+b)/2,b,(b+c)/2),((a+c)/2,(b+c)/2,c),((a+b)/2,(b+c)/2,(a+c)/2))]
    return T
Q=[]
for k,p in F:
    n=normal(p)
    if n@e<=0:continue
    g=int(70+150*max(n@Lt,0)); 
    for t in sub(p):
        t=np.array(t);Q.append((t.mean(0)@e,t,g))
Q.sort(key=lambda q:q[0])
for _,t,g in Q:d.polygon([(450+a@x*600,800-a@y*600) for a in t],fill=(g,int(g*.85),int(g*.7)))
im.save('block.png')
