import numpy as np,pickle
from PIL import Image,ImageDraw,ImageFont
import glob,os
fp=[f for f in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf','/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf') if os.path.exists(f)][0]
ft=lambda s:ImageFont.truetype(fp,s)
BG=(240,239,235);INK=(45,35,28)
ref=Image.open('/home/user/ref/hinh_4.png').convert('RGB')
O='/home/user/trial/out/';os.makedirs(O,exist_ok=True)
def panel(ims,labels,size,name,cols,h=44):
    rows=(len(ims)+cols-1)//cols;W=Image.new('RGB',(cols*size+(cols-1)*8,rows*(size+h)),BG);d=ImageDraw.Draw(W)
    for i,(im,l) in enumerate(zip(ims,labels)):
        x=(i%cols)*(size+8);y=(i//cols)*(size+h);d.text((x+10,y+9),l,fill=INK,font=ft(24 if size>500 else 19));W.paste(im.resize((size,size),Image.LANCZOS),(x,y+h))
    W.save(O+name,quality=92)
# 1. ảnh mẫu + số đo
W=Image.new('RGB',(1500,900),BG);W.paste(ref.crop((160,150,880,870)).resize((820,820),3),(0,40));d=ImageDraw.Draw(W);s=820/720
def pt(x,y):return (x-160)*s,(y-150)*s+40
rows=[('Mặt trên','#dabc92','200',(500,298)),('Mặt hướng đèn','#b88e64','155',(455,395)),('Mặt nửa tối','#765b48','105',(640,420)),('Mặt khuất','#614c3b','88',(510,655)),('Rìa phải ngả tím','#7e6f67','118',(760,600)),('Nét mực đáy khe','#473424','55',(535,688))]
d.text((850,20),'Bậc sáng theo hướng mặt (độ sáng 0-255)',fill=INK,font=ft(25))
for i,(n,c,l,p) in enumerate(rows):
    y=65+i*56;d.rectangle((850,y,920,y+44),fill=c);d.text((935,y+8),f'{i+1}. {n}: {l}',fill=INK,font=ft(24));x0,y0=pt(*p);d.ellipse((x0-17,y0-17,x0+17,y0+17),fill='white',outline=INK,width=2);d.text((x0-7,y0-13),str(i+1),fill=INK,font=ft(21))
A=np.asarray(ref,float)@[.299,.587,.114]
def prof(y,x0,x1,top,title,marks):
    v=A[y,x0:x1];px=850;w=610;hh=150;d.text((px,top),title,fill=INK,font=ft(22));b=top+36+hh
    f=lambda i,q:(px+i*w/(len(v)-1),b-(q-40)/170*hh);d.line([(px,b),(px+w,b)],fill=(150,140,130));
    for i in range(len(v)-1):
        d.rectangle((f(i,0)[0],b+4,f(i+1,0)[0]+1,b+22),fill=tuple(ref.getpixel((x0+i,y))))
    d.line([f(i,q) for i,q in enumerate(v)],fill=(150,70,30),width=4)
    for i,t,dy in marks:X,Y=f(i,v[i]);d.text((X,Y+dy),t,fill=INK,font=ft(18),anchor='mm')
prof(400,372,420,412,'Cắt ngang một rãnh lớn (48 điểm ảnh)',[(8,'mặt khuất',-22),(17,'nét mực',16),(32,'dải vát sáng',-16),(43,'mặt đá',28)])
prof(620,440,480,650,'Cắt ngang một cạnh sáng (40 điểm ảnh)',[(7,'mặt đá',-20),(18,'cạnh sáng',-16),(30,'mặt khuất',-22)])
xa,ya=pt(372,400);xb,_=pt(420,400);d.line((xa,ya,xb,ya),fill=(200,40,30),width=4);xa,ya=pt(440,620);xb,_=pt(480,620);d.line((xa,ya,xb,ya),fill=(200,40,30),width=4)
W.save(O+'1_do_tu_anh_mau.png')
# 2. so sánh
M1=Image.open('Mone_big.png');panel([ref.crop((160,160,880,880)),M1],['Ảnh mẫu','Bản thử trên khối mô phỏng (chưa có cỏ)'],960,'2_anh_mau_va_ban_thu.png',2)
panel([ref.crop((280,520,530,770)),M1.crop((240,640,690,1090))],['Ảnh mẫu, cận cảnh','Bản thử, cận cảnh'],760,'2b_can_canh.png',2)
# 3. DaVat
from view import shot
D=pickle.load(open('D.pkl','rb'));T=np.load('Dview4_tex.npz');alb=np.asarray(Image.open('/home/user/davat/DaVat_HandPaint_v2/textures_2K/T_DaVat_HandPaint_v2_BaseColor_2K.png').convert('RGB'),np.float32)/255;t=T['F'].astype(np.float32)/255
ims=[shot(D['me'],x,line=4,yaw=y,pitch=8,res=1000,width=1.55,centre=(0,0,.58)) for y in (0,180) for x in (alb,t)]
panel(ims,['HandPaint bản 2 (hiện có), trước','Bản thử, trước','HandPaint bản 2 (hiện có), sau','Bản thử, sau'],800,'3_da_vat_cu_va_thu.png',2)
# 4. từng lớp
S=np.load('Mone_tex.npz');m=pickle.load(open('M.pkl','rb'));ims=[shot(m['me'],S[k].astype(np.float32)/255,line=4,yaw=0,pitch=12,res=900,width=1.55) for k in 'ABCDEF']
panel(ims,['1. Đèn theo từng mặt đá','2. Thêm mảng đẽo + vết nứt','3. Thêm nét cọ có màu','4. Thêm cạnh vát sáng','5. Thêm khe và nét mực','6. Thêm hạt rất nhẹ'],620,'4_tung_lop.png',3)
