import numpy as np,sys
from proto import *;from layers import stroke_tip
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from figs_common import *
n=512
def g(a):return Image.fromarray((np.clip(a,0,1)*255).astype(np.uint8))
y,x=np.mgrid[:n,:n]/n
def noise(s,o=2,sd=1,st=(1,1,1)):return fbm3(np.c_[x.ravel(),y.ravel(),np.zeros(n*n)].astype(np.float32),s,o,sd,stretch=st).reshape(n,n)
# 1 nét cọ
a=np.zeros((n,n))
for i,cx in enumerate((.2,.5,.8)):
    r=np.random.default_rng(i+5);w=.11;du=(x-cx)/w+(noise(.25,2,i+3)-.5)*.35;dv=(y-.5)/.40
    b=noise(.014,2,i+11,(1,18,1));s=stroke_tip(du.ravel(),dv.ravel(),r).reshape(n,n);a=np.maximum(a,s*(1-.75*ss(b,.55,.8)*ss(dv,-.3,.9)))
I1=g(a)
# 2 mẻ cạnh
im=Image.new('L',(n*2,n*2),0);d=ImageDraw.Draw(im)
def shard(cx,cy,pts,k):
    P=[(cx+a*k,cy+b*k) for a,b in pts];c=(cx+k*.15,cy-k*.05)
    for i,(p,q) in enumerate(zip(P,P[1:]+P[:1])):d.polygon([p,q,c],fill=(255,170,215,120,190,145)[i%6])
shard(260,250,[(-1,-.6),(.1,-.8),(1,-.5),(.5,.5),(-.3,.9)],200);shard(760,260,[(-.8,-.7),(.9,-.7),(.1,1)],190);shard(270,760,[(-1,-.5),(-.2,-.8),(.9,-.6),(.7,.1),(-.1,.6)],190);shard(760,760,[(-.7,-.8),(.5,-.8),(.9,-.1),(.2,.9),(-.5,.3)],200)
I2=im.resize((n,n),1)
# 3 nứt thẳng gãy khúc, dày mỏng
im=Image.new('L',(n*2,n*2),0);d=ImageDraw.Draw(im)
def crack(P,W):
    for k in range(len(P)-1):
        (x0,y0),(x1,y1)=P[k],P[k+1];t=np.array([y0-y1,x1-x0],float);t/=np.linalg.norm(t);a,b=W[k]/2,W[k+1]/2
        d.polygon([(x0+t[0]*a,y0+t[1]*a),(x1+t[0]*b,y1+t[1]*b),(x1-t[0]*b,y1-t[1]*b),(x0-t[0]*a,y0-t[1]*a)],fill=255)
        d.ellipse((x1-b,y1-b,x1+b,y1+b),fill=255)
crack([(150,60),(230,330),(200,520),(330,760),(350,960)],[46,20,26,12,2]);crack([(200,520),(90,700)],[16,2]);crack([(620,70),(560,300),(700,520),(660,760)],[6,30,16,2]);crack([(700,520),(930,640)],[22,3]);crack([(860,90),(900,300)],[18,3])
I3=im.resize((n,n),1)
# 4 loang mảng màu bột
rng=np.random.default_rng(3);S=rng.random((26,2));S=np.concatenate([S+[i,j] for i in (-1,0,1) for j in (-1,0,1)]);val=np.tile(rng.random(26),9)
q=np.stack([x+(noise(.12,2,7)-.5)*.10,(y+(noise(.12,2,8)-.5)*.10)*.6],-1);D=((q[:,:,None]-S*[1,.6])**2).sum(-1);o=np.argsort(D,-1)[...,:2]
v=val[o[...,0]];e=ss(np.sqrt(np.take_along_axis(D,o[...,1:2],-1)[...,0])-np.sqrt(np.take_along_axis(D,o[...,:1],-1)[...,0]),0,.03);I4=g(.25+.55*(v*e+(1-e)*.5)+.12*(noise(.02,2,9,(1,6,1))-.5))
# 5 hạt giấy
I5=g(.5+.35*(noise(.008,2,21)-.5)+.25*(noise(.004,1,22)-.5))
H='/home/user/handpaint-tool/';L_=lambda p:Image.open(H+p).convert('L').resize((n,n))
old=[L_('brushes/tips/bristle.png'),L_('assets/alphas/chip_cluster.png'),L_('assets/alphas/crack_web.png'),L_('assets/alphas/hp01_mask_dust.png'),L_('assets/alphas/stipple.png')]
names=['1. Nét cọ màu bột','2. Mẻ cạnh, góc vỡ','3. Nứt gãy khúc','4. Loang mảng màu','5. Hạt giấy']
W=Image.new('RGB',(5*310+20,760),BG);d=ImageDraw.Draw(W);d.text((12,8),'Hàng trên: đang có trong HandPaint. Hàng dưới: kiểu cần cho đá này (hình minh hoạ do mình tạo).',fill=INK,font=ft(22))
for i in range(5):
    d.text((15+i*310,48),names[i],fill=INK,font=ft(21));W.paste(old[i].resize((300,300),1).convert('RGB'),(12+i*310,84));W.paste([I1,I2,I3,I4,I5][i].resize((300,300),1).convert('RGB'),(12+i*310,410))
W=W.crop((0,0,W.width,725));W.save('out/5_alpha_can.png')
