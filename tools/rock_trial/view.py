"""Ảnh không đèn, trực giao, có viền mô phỏng viền của shader"""
import numpy as np
from PIL import Image,ImageFilter
def raster(me,yaw=0,pitch=12,res=1400,width=1.55,centre=(0,0,.56)):
    V=me['V'];T=me['tris'];uv=me['uv'];y=np.radians(yaw);p=np.radians(pitch)
    e=np.array([np.sin(y)*np.cos(p),-np.cos(y)*np.cos(p),np.sin(p)]);x=np.cross([0,0,1.],e);x/=np.linalg.norm(x);u=np.cross(e,x)
    Q=V-np.array(centre);S=np.c_[res/2+Q@x*res/width,res/2-Q@u*res/width];Z=Q@e
    zb=np.full((res,res),-1e9,np.float32);UV=np.zeros((res,res,2),np.float32);ID=np.full((res,res),-1,int)
    for i,t in enumerate(T):
        a,b,c=S[t];ar=(b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1])
        if ar>=0:continue
        x0,y0=np.maximum(np.floor(S[t].min(0)).astype(int),0);x1,y1=np.minimum(np.ceil(S[t].max(0)).astype(int)+1,res)
        if x0>=x1 or y0>=y1:continue
        gx,gy=np.meshgrid(np.arange(x0,x1)+.5,np.arange(y0,y1)+.5)
        w1=((gx-a[0])*(c[1]-a[1])-(c[0]-a[0])*(gy-a[1]))/ar;w2=((b[0]-a[0])*(gy-a[1])-(gx-a[0])*(b[1]-a[1]))/ar;w0=1-w1-w2
        z=w0*Z[t[0]]+w1*Z[t[1]]+w2*Z[t[2]];m=(w0>=-1e-6)&(w1>=-1e-6)&(w2>=-1e-6)&(z>zb[y0:y1,x0:x1])
        zb[y0:y1,x0:x1][m]=z[m];UV[y0:y1,x0:x1][m]=(w0[...,None]*uv[i,0]+w1[...,None]*uv[i,1]+w2[...,None]*uv[i,2])[m];ID[y0:y1,x0:x1][m]=i
    return zb,UV,ID
def shot(me,tex,line=5,bg=(.945,.94,.925),cache={},**kw):
    key=(id(me),tuple(sorted(kw.items())))
    if key not in cache:cache[key]=raster(me,**kw)
    zb,UV,ID=cache[key];h=tex.shape[0];x=np.clip(UV[...,0]*h-.5,0,h-1.001);y=np.clip(UV[...,1]*h-.5,0,h-1.001)
    i,j=x.astype(int),y.astype(int);fx,fy=(x-i)[...,None],(y-j)[...,None]
    im=(tex[j,i]*(1-fx)+tex[j,i+1]*fx)*(1-fy)+(tex[j+1,i]*(1-fx)+tex[j+1,i+1]*fx)*fy
    m=ID>=0;im[~m]=bg
    if line:
        k=line;z=np.where(m,zb,-9);big=np.asarray(Image.fromarray(z.astype(np.float32)).filter(ImageFilter.MaxFilter(3)) if False else z)
        ed=np.zeros(m.shape,bool)
        for a in range(-k,k+1):
            for b in range(-k,k+1):
                if a*a+b*b<=k*k:ed|=np.roll(np.roll(z,a,0),b,1)-z>.075*(1)      # gần hơn hẳn điểm ảnh cạnh: viền lòi ra phía sau
        a=np.asarray(Image.fromarray((ed*255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(.8)),float)[...,None]/255;im=im*(1-a)+np.array([.235,.165,.11])*a
    return Image.fromarray((np.clip(im,0,1)*255).astype(np.uint8)).resize((im.shape[1]//2*1,im.shape[0]//2*1),Image.LANCZOS) if kw.get('res',1400)>1600 else Image.fromarray((np.clip(im,0,1)*255).astype(np.uint8))
