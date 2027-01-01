import pickle,time,numpy as np,layers,sys
from layers import *;from view import shot
from PIL import Image
def go(name,groove):
    M=pickle.load(open(name+'.pkl','rb'));d=np.linalg.norm(np.diff(M['P'],axis=1),axis=-1)[M['ok'][:,1:]&M['ok'][:,:-1]];layers.PX=float(np.median(d))
    PLS=planes_of(M);S={};c=a_planes(M,PLS);S['A']=c;c,cells,_=c_facets(M,PLS,c,**(dict(size=.185,crack=.55) if name=='M' else dict(size=.30,crack=.45,tone=.06)));S['B']=c;c,n=b_strokes(M,PLS,c,cells);S['C']=c;c=d_edges(M,PLS,c);S['D']=c;c=groove(M,c);S['E']=c;c=f_grain(M,c);S['F']=c
    return M,{k:pad(M,v) for k,v in S.items()}
if __name__=='__main__':
    which=sys.argv[1];layers.MODE['light']=sys.argv[2];M,S=go(which,e_grooves if which=='M' else e_khe);np.savez_compressed(which+sys.argv[2]+'_tex.npz',**{k:(v*255).astype(np.uint8) for k,v in S.items()})
    kw=dict(pitch=10,res=1000,width=1.6,centre=(0,0,.56));W=Image.new('RGB',(2000,2000))
    for i,(y,k) in enumerate(((0,'F'),(180,'F'),(35,'F'),(0,'A'))):W.paste(shot(M['me'],S[k],line=4,yaw=y,**kw),((i%2)*1000,(i//2)*1000))
    W.save(which+sys.argv[2]+'_v.png');shot(M['me'],S['F'],line=5,yaw=0,pitch=12,res=1400).save(which+sys.argv[2]+'_big.png')
