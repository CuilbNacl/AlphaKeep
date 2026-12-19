from pathlib import Path
import sys,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"/"engine"))
from PIL import Image
import pipeline as p
from preview_files import Leases
with tempfile.TemporaryDirectory() as td:
    root=Path(td)
    a,b=root/"a.webp",root/"b.tiff"
    Image.new("RGB",(50,90),"blue").save(a)
    Image.new("RGB",(100,180),"green").save(b)
    cfg=dict(p.CFG,_cache=root)
    gui=p.GuiJob()
    p.preview_card(gui,cfg,a,b)
    pv=gui.previews[-1]
    for field,value in dict(align='nofix',seed=101,dtype='fp32',mask_erode=2,
            fill='flat',mask_mode='nearest',tile_size=200,vae_tile_overlap=48,
            jpeg_quality=75,crop_alpha=True).items():
        assert p.preview_parameters(dict(cfg,**{field:value}))!=p.preview_parameters(cfg),field
    assert p.preview_parameters(dict(cfg,monitor=True))==p.preview_parameters(cfg)
    assert not pv["edge_path"] and pv["orig_path"] and pv["hashes"],gui.lines
    p.preview_card(gui,cfg,a,b,skipped=True)
    assert gui.previews[-1]["orig_path"]
    leases=Leases(root)
    x,l=leases.open([a,b],pv["hashes"])
    y,k=leases.open([a,b],pv["hashes"])
    assert x!=y and l!=k
    leases.release(l)
    assert not Path(x[0]).exists() and Path(y[0]).exists()
    leases.close()
    assert not Path(y[0]).exists()
    print("PASS independent WebP/TIFF and opaque image")
    Image.new("RGB",(50,90),"red").save(a)
    p.preview_card(gui,cfg,a,b,skipped=True)
    assert not gui.previews[-1]["orig_path"]
    try: leases.open([a,b],pv["hashes"])
    except ValueError: pass
    else: raise AssertionError("stale compare")
    print("PASS changed input blocked on skip and click")
    p.make_preview=lambda *a: (_ for _ in ()).throw(IOError("disk full"))
    p.preview_card(gui,cfg,a,b)
    assert gui.preview_errors==2 and gui.previews[-1]["orig_path"] and "disk full" in gui.lines[-1]
    print("PASS logged thumbnail failure and full comparison retained")

