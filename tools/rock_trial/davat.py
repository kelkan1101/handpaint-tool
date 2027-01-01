import numpy as np,pickle,time,sys
from proto import *; import proto
from handpaint.meshio import read_glb
from handpaint.standard import low_fields
from handpaint.maps import read_png
from PIL import Image
H='/home/user/davat/DaVat_HandPaint_v2/DaVat_HandPaint_v2.hpp/';t=time.time()
me=read_glb(H+'mesh/DaVat.glb');print({k:v.shape for k,v in me.items() if hasattr(v,'shape')},me['V'].min(0),me['V'].max(0))
V,T=weld(me);print('welded',len(V))
lab,R,ar,ed=planes(me,deg=11)
# mảng nhỏ / hẹp (dải vát) nhập vào mảng lớn kề bên
A=np.zeros(len(ar));pe=np.zeros(len(ar))
for a,b,i,j,c in ed:l=np.linalg.norm(a-b);pe[i]+=l;pe[j]+=l
wid=2*ar/np.maximum(pe,1e-6);big=(ar>.0035)&(wid>.020);print('planes',len(ar),'big',big.sum(),'share',ar[big].sum()/ar.sum())
# loang từ mảng lớn theo từng tam giác, chọn láng giềng có pháp tuyến gần nhất
fn=np.cross(V[T[:,1]]-V[T[:,0]],V[T[:,2]]-V[T[:,0]]);fn/=np.maximum(np.linalg.norm(fn,axis=1),1e-12)[:,None]
E={}
for i,q in enumerate(T):
    for a,b in((0,1),(1,2),(2,0)):E.setdefault((min(q[a],q[b]),max(q[a],q[b])),[]).append(i)
nb=[[] for _ in T]
for f in E.values():
    for i in f:
        for j in f:
            if i!=j:nb[i].append(j)
L2=np.where(big[lab],lab,-1)
import heapq
hp=[]
def push(i):
    for j in nb[i]:
        if L2[j]<0:heapq.heappush(hp,(1-fn[j]@R[L2[i]],j,L2[i]))
for i in np.flatnonzero(L2>=0):push(i)
while hp:
    c,j,k=heapq.heappop(hp)
    if L2[j]<0:L2[j]=k;push(j)
u,L2=np.unique(L2,return_inverse=True);R=R[u];ar2=np.bincount(L2,.5*np.linalg.norm(np.cross(V[T[:,1]]-V[T[:,0]],V[T[:,2]]-V[T[:,0]]),axis=1))
cen=V[T].mean(1);ed=[]
for e,f in E.items():
    if len(f)==2 and L2[f[0]]!=L2[f[1]]:
        i,j=f;a,b=L2[i],L2[j];ca=(cen[j]-cen[i])@(R[a]-R[b]);ed.append((V[e[0]],V[e[1]],a,b,ca<0))
sz=2048;P,N,G=low_fields(me,sz);ok=G>=0
M=dict(me=me,P=P,N=N,G=G,ok=ok,plane=np.where(ok,L2[np.maximum(G,0)],-1),pn=R,pa=ar2,edges=ed)
M['ao']=read_png(H+'bakes/main/ao.png')[...,0];M['curv']=read_png(H+'bakes/main/curvature.png')[...,0]
M['khe']=read_png(H+'sets/main/images/05_khe.png')[...,0]
pickle.dump(M,open('D.pkl','wb'),4);print('final planes',len(ar2),'convex edges',sum(e[4] for e in ed),len(ed),time.time()-t)
rng=np.random.default_rng(1);C=rng.uniform(.25,1,(len(ar2),3));img=C[np.maximum(M['plane'],0)];img[~ok]=0
from view import shot
kw=dict(yaw=0,pitch=8,res=900,width=1.6,centre=(0,0,.58))
alb=np.asarray(Image.open('/home/user/davat/DaVat_HandPaint_v2/textures_2K/T_DaVat_HandPaint_v2_BaseColor_2K.png').convert('RGB'),np.float32)/255
W=Image.new('RGB',(1800,900));W.paste(shot(me,img,line=0,**kw),(0,0));W.paste(shot(me,alb,line=4,**kw),(900,0));W.save('d0.png')
