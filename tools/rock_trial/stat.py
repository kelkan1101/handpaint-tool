import numpy as np,sys
from PIL import Image
def st(f,cut=.86):
    A=np.asarray(Image.open(f).convert('RGB'),float)/255;L=A@[.299,.587,.114];S=(A.max(-1)-A.min(-1))/np.maximum(A.max(-1),1e-6);m=~((L>cut)&(S<.1))&(L>.0)
    if 'hinh' in f:m=np.load('/home/user/w/m.npz')['rock']
    c=A[m];r=c/np.maximum(c.mean(1,keepdims=True),1e-6);print(f,'lum',np.percentile(L[m]*255,[5,25,50,75,95]).round(),'sat med %.2f'%np.median(S[m]),'mean #%02x%02x%02x'%tuple((c.mean(0)*255).astype(int)))
for f in sys.argv[1:]:st(f)
