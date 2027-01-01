import numpy as np,pickle
from PIL import Image,ImageDraw,ImageFont
import glob,os
fp=[f for f in ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf','/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf') if os.path.exists(f)][0]
ft=lambda s:ImageFont.truetype(fp,s)
BG=(240,239,235);INK=(45,35,28)

O='/home/user/trial/out/';os.makedirs(O,exist_ok=True)
def panel(ims,labels,size,name,cols,h=44):
    rows=(len(ims)+cols-1)//cols;W=Image.new('RGB',(cols*size+(cols-1)*8,rows*(size+h)),BG);d=ImageDraw.Draw(W)
    for i,(im,l) in enumerate(zip(ims,labels)):
        x=(i%cols)*(size+8);y=(i//cols)*(size+h);d.text((x+10,y+9),l,fill=INK,font=ft(24 if size>500 else 19));W.paste(im.resize((size,size),Image.LANCZOS),(x,y+h))
