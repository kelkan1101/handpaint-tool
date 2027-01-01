"""Bản thử các lớp còn thiếu (numpy thuần). Dùng P, N thấp, mặt phẳng, đèn. Không thuộc phần mềm."""
import numpy as np, sys
sys.path.insert(0,'/home/user/handpaint-tool')
from handpaint.noise import fbm3
def ss(x,a,b):
    t=np.clip((x-a)/(b-a if abs(b-a)>1e-9 else 1e-9),0,1);return t*t*(3-2*t)
def hx(h):return np.array([int(h[i:i+2],16) for i in (1,3,5)],np.float32)/255
LUM=np.array([.299,.587,.114],np.float32)

def read_obj(f):
    V=[];T=[];tri=[];uv=[]
    for l in open(f):
        a=l.split()
        if not a:continue
        if a[0]=='v':x,y,z=map(float,a[1:4]);V.append((x,-z,y))
        elif a[0]=='vt':T.append(tuple(map(float,a[1:3])))
        elif a[0]=='f':
            q=[tuple(int(i)-1 for i in b.split('/')[:2]) for b in a[1:]]
            for i in range(1,len(q)-1):
                t=(q[0],q[i],q[i+1]);tri.append([b[0] for b in t]);uv.append([T[b[1]] for b in t])
    V=np.array(V);uv=np.array(uv);uv[...,1]=1-uv[...,1];return dict(V=V,tris=np.array(tri),uv=uv)
def weld(me,tol=1e-5):
    k=np.round(me['V']/tol).astype(np.int64);_,i,inv=np.unique(k,axis=0,return_index=True,return_inverse=True);inv=inv.ravel()
    return me['V'][i],inv[me['tris']]
def planes(me,deg=14,min_share=0.0):
    """Gom tam giác thành mặt phẳng: loang từ tam giác lớn nhất, nhận láng giềng lệch < deg so với pháp tuyến trung bình của mảng"""
    V,T=weld(me);c=np.cross(V[T[:,1]]-V[T[:,0]],V[T[:,2]]-V[T[:,0]]);A=np.linalg.norm(c,axis=1);fn=c/np.maximum(A,1e-12)[:,None];A=A/2
    E={}
    for i,t in enumerate(T):
        for a,b in ((0,1),(1,2),(2,0)):E.setdefault((min(t[a],t[b]),max(t[a],t[b])),[]).append(i)
    nb=[[] for _ in T]
    for e,f in E.items():
        for i in f:
            for j in f:
                if i!=j:nb[i].append(j)
    lab=-np.ones(len(T),int);R=[];cs=np.cos(np.radians(deg))
    for s in np.argsort(-A):
        if lab[s]>=0:continue
        k=len(R);lab[s]=k;m=fn[s]*A[s];st=[s]
        while st:
            i=st.pop()
            for j in nb[i]:
                if lab[j]<0 and fn[j]@m/np.linalg.norm(m)>cs and fn[j]@fn[s]>np.cos(np.radians(deg*1.3)):lab[j]=k;m=m+fn[j]*A[j];st.append(j)
        R.append(m/np.linalg.norm(m))
    ar=np.bincount(lab,A);R=np.array(R)
    edges=[]                                   # cạnh giữa hai mặt phẳng khác nhau: (a,b,mặt i, mặt j, lồi?)
    cen=V[T].mean(1)
    for e,f in E.items():
        for x in range(len(f)):
            for y in range(x+1,len(f)):
                i,j=f[x],f[y]
                if lab[i]!=lab[j]:
                    conv=(cen[j]-cen[i])@fn[i]<0;edges.append((V[e[0]],V[e[1]],lab[i],lab[j],conv))
    return lab,R,ar,edges
