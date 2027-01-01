# đo bậc sáng theo hướng mặt trên bản thử (trung vị độ sáng, cùng cách đo với ảnh)
import pickle,numpy as np
from proto import *
M=pickle.load(open('M.pkl','rb'));S=np.load('Mone_tex.npz');T=S['F'].reshape(-1,3)/255.;ok=M['ok'].ravel()&(M['gap'].ravel()>.03)
pl=M['plane'].ravel();n=M['pn'][np.maximum(pl,0)];lum=T@LUM*255
L=np.array([-.52,-.55]);L/=np.linalg.norm(L);hz=np.linalg.norm(n[:,:2],axis=1)+1e-9;az=(n[:,:2]@L)/hz;side=n[:,2]<.4
for nm,m in (('mặt trên',n[:,2]>.8),('mặt sáng',side&(az>.65)),('nửa tối',side&(az<.10)&(az>-.35)&(n[:,0]/hz<.85)),('khuất',side&(az<-.6))):
    q=ok&m;c=np.median(T[q],0);print(nm,round(float(np.median(lum[q]))),'#%02x%02x%02x'%tuple((c*255).astype(int)),q.sum())
