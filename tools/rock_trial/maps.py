import numpy as np,pickle
from proto import *
from handpaint.standard import low_fields
def build(obj,size):
    me=read_obj(obj);P,N,G=low_fields(me,size);ok=G>=0
    lab,R,ar,ed=planes(me);return dict(me=me,P=P,N=N,G=G,ok=ok,plane=np.where(ok,lab[np.maximum(G,0)],-1),pn=R,pa=ar,edges=ed)
if __name__=='__main__':
    import time;t=time.time();M=build('block_low.obj',2048);print('planes',len(M['pa']),'edges',len(M['edges']),M['ok'].mean(),time.time()-t)
    PL=pickle.load(open('solids.pkl','rb'));F=np.load('faces.npy',allow_pickle=True)
    # khối chủ của từng texel: khối mà điểm nằm trên mặt
    X=M['P'][M['ok']];NN=M['N'][M['ok']];D=[];SI=[]
    for pl in PL:
        q=np.stack([(X-q)@n for n,q in pl],1);a=q.argmax(1);m=np.array([n for n,_ in pl])[a];D.append(q[np.arange(len(q)),a]);SI.append(np.linalg.norm(np.cross(NN,m),axis=1))
    D=np.stack(D,1).astype(np.float32);SI=np.stack(SI,1)
    own=np.abs(D).argmin(1);D[np.arange(len(D)),own]=9;kk=D.argmin(1);gap=D.min(1);gap=np.where(gap>0,gap/np.maximum(SI[np.arange(len(D)),kk],.06),gap)      # <0: nằm trong khối khác (khuất)
    g=np.full(M['ok'].shape,9,np.float32);g[M['ok']]=gap;M['gap']=g;o=np.full(M['ok'].shape,-1,np.int16);o[M['ok']]=own;M['own']=o
    pickle.dump(M,open('M.pkl','wb'),4);print('px/m',1/np.median(np.linalg.norm(np.diff(M['P'],axis=1),axis=-1)[M['ok'][:,1:]&M['ok'][:,:-1]]),'visible',(gap>0).mean(),time.time()-t)
