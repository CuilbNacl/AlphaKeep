"""Small self-contained Real-ESRGAN Anime 6B inference backend."""
from pathlib import Path
import hashlib, torch
from PIL import Image
import numpy as np

WEIGHTS=Path(__file__).parent.parent/"RealESRGAN_x4plus_anime_6B.pth"
SHA="f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da"

class Dense(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.lrelu=torch.nn.LeakyReLU(.2,inplace=True);self.conv1=torch.nn.Conv2d(64,32,3,1,1)
        self.conv2=torch.nn.Conv2d(96,32,3,1,1)
        self.conv3=torch.nn.Conv2d(128,32,3,1,1)
        self.conv4=torch.nn.Conv2d(160,32,3,1,1)
        self.conv5=torch.nn.Conv2d(192,64,3,1,1)
    def forward(self,x):
        a=[x]
        for c in (self.conv1,self.conv2,self.conv3,self.conv4):
            a.append(self.lrelu(c(torch.cat(a,1))))
        return self.conv5(torch.cat(a,1))*.2+x
class RRDB(torch.nn.Module):
    def __init__(self):
        super().__init__();self.rdb1=Dense();self.rdb2=Dense();self.rdb3=Dense()
    def forward(self,x):
        return (self.rdb3(self.rdb2(self.rdb1(x))))*.2+x
class Net(torch.nn.Module):
    def __init__(self):
        super().__init__();self.lrelu=torch.nn.LeakyReLU(.2,inplace=True);self.conv_first=torch.nn.Conv2d(3,64,3,1,1)
        self.body=torch.nn.ModuleList([RRDB() for _ in range(6)])
        self.conv_body=torch.nn.Conv2d(64,64,3,1,1)
        self.conv_up1=torch.nn.Conv2d(64,64,3,1,1);self.conv_up2=torch.nn.Conv2d(64,64,3,1,1)
        self.conv_hr=torch.nn.Conv2d(64,64,3,1,1);self.conv_last=torch.nn.Conv2d(64,3,3,1,1)
    def forward(self,x):
        f=self.conv_first(x);y=f
        for b in self.body:y=b(y)
        y=self.conv_body(y)+f
        y=torch.nn.functional.interpolate(y,scale_factor=2,mode="nearest");y=self.lrelu(self.conv_up1(y))
        y=torch.nn.functional.interpolate(y,scale_factor=2,mode="nearest");y=self.lrelu(self.conv_up2(y))
        return self.conv_last(self.lrelu(self.conv_hr(y)))
def load(models_root=None):
    weight_path=Path(models_root or WEIGHTS.parent)/"RealESRGAN_x4plus_anime_6B.pth"
    with weight_path.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=SHA:raise ValueError("Real-ESRGAN 权重校验失败")
    m=Net();s=torch.load(weight_path,map_location="cpu",weights_only=True)["params_ema"]
    m.load_state_dict(s,strict=True)
    return m.eval().requires_grad_(False).cuda().float()
@torch.inference_mode()
def upscale(im,model,progress,checkpoint):
    w,h=im.size; tile=256; out=Image.new("RGB",(w*4,h*4)); ref=next(model.parameters())
    count=((w+tile-1)//tile)*((h+tile-1)//tile);done=0
    for y in range(0,h,tile):
      for x in range(0,w,tile):
        if checkpoint:checkpoint()
        crop=np.asarray(im.crop((x,y,min(w,x+tile),min(h,y+tile)))).copy()
        z=torch.from_numpy(crop).permute(2,0,1)[None].to(ref).float()/255
        q=model(z)[0].clamp(0,1).mul(255).byte().permute(1,2,0).cpu().numpy()
        out.paste(Image.fromarray(q),(4*x,4*y));done+=1;progress("Real-ESRGAN",done,count)
    return out
