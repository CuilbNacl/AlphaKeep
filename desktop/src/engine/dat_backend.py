"""Local inference for the pinned IllustrationJaNai V1 DAT2 checkpoint."""
from pathlib import Path
import hashlib, zipfile
import torch
import numpy as np
from PIL import Image

WEIGHTS = Path(__file__).parent.parent / "DAT2.pth"
SHA = "a82f3a2d8d1c676171b86a00048b7a624e3c62c87ec701012f106a171c309fbe"

def load(models_root=None):
    from dat_arch import DAT
    weight_path=Path(models_root or WEIGHTS.parent)/"DAT2.pth"
    if zipfile.is_zipfile(weight_path):
        with zipfile.ZipFile(weight_path) as archive:
            entry = next(name for name in archive.namelist() if name.endswith("_DAT2_190k.pth"))
            extracted = weight_path.with_name("DAT2-extracted.pth")
            if not extracted.exists():
                extracted.write_bytes(archive.read(entry))
            weight_path = extracted
    with weight_path.open("rb") as stream:
        if hashlib.file_digest(stream,"sha256").hexdigest()!=SHA:
            raise ValueError("DAT2 权重校验失败")
    model=DAT(img_size=64,embed_dim=180,split_size=[8,32],depth=[6]*6,
              num_heads=[6]*6,expansion_factor=2,upscale=4,upsampler="pixelshuffle",drop_path_rate=0)
    model.load_state_dict(torch.load(weight_path,map_location="cpu",weights_only=True),strict=True)
    device="cuda" if torch.cuda.is_available() else "cpu"
    return model.eval().requires_grad_(False).to(device=device,dtype=torch.float32)

@torch.inference_mode()
def upscale(im,model,progress,checkpoint):
    w,h=im.size
    result=Image.new("RGB",(4*w,4*h))
    tile,halo=192,32
    count=((w+tile-1)//tile)*((h+tile-1)//tile)
    ref=next(model.parameters())
    done=0
    for y in range(0,h,tile):
        for x in range(0,w,tile):
            if checkpoint:checkpoint()
            r,b=min(w,x+tile),min(h,y+tile)
            l,t=max(0,x-halo),max(0,y-halo)
            crop=np.array(im.crop((l,t,min(w,r+halo),min(h,b+halo))))
            src=torch.from_numpy(crop).permute(2,0,1).unsqueeze(0).to(ref).div_(255)
            ph,pw=src.shape[-2:]
            src=torch.nn.functional.pad(src,(0,(-pw)%32,0,(-ph)%32),mode="replicate")
            out=model(src)[0,:,4*(y-t):4*(b-t),4*(x-l):4*(r-l)]
            if not torch.isfinite(out).all():raise ValueError("DAT2 输出非有限值")
            data=out.float().clamp_(0,1).mul_(255).round_().byte().permute(1,2,0).cpu().numpy()
            result.paste(Image.fromarray(data),(4*x,4*y))
            done+=1;progress("DAT2",done,count)
    return result

