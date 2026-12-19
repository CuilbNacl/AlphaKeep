from pathlib import Path
import tempfile,sys,threading,time
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'src'/'engine'))
import pipeline as p
from PIL import Image
with tempfile.TemporaryDirectory(dir=root/'build') as temp:
    base=Path(temp);src=base/'输入';out=src/'dest';(src/'子目录').mkdir(parents=True)
    (base/'cache').mkdir()
    for img in (src/'1.png',src/'子目录/1.png',src/'2.png'):
        im=Image.new('RGBA',(190,120));im.paste((20,110,230,255),(20,30,50,80));im.save(img)
    bad=src/'x.jpg';bad.write_bytes(b'invalid')
    cfg=dict(p.CFG,**p.EXTRAS)
    cfg.update(preview=True,upscale=2,recursive=True,avoid=True,crop_alpha=True,crop_margin=8,size_mode='width',width=95,template='导出_{name}_{ext}_{scale}_{w}x{h}',_cache=base/'cache',_record=base/'batch.jsonl')
    calls=[]
    def mock(im,**kw):
        for i in range(10):
            kw['progress']('dit',i,10)
            time.sleep(.015)
        calls.append(im.size)
        return im.resize(tuple(s*2 for s in im.size))
    p.V.upscale_pil=mock
    p.V.load_pipeline=lambda **kw:object()
    t=threading.Thread(target=p.gui_worker,args=(cfg,src,out,base))
    t.start()
    def wait(predicate):
        for _ in range(500):
            if predicate():return
            time.sleep(.02)
        raise RuntimeError(p.GUI.lines)
    wait(lambda:p.GUI.cur==2)
    p.GUI.paused=True
    wait(lambda:p.GUI.at_pause)
    assert len(calls)==1
    p.GUI.paused=False
    p.GUI.cancel_flag=True
    t.join()
    assert p.BatchRecord(cfg['_record']).counts()==dict(pending=2,failed=1)
    p.GUI=p.GuiJob()
    p.gui_worker(dict(cfg,_action='resume'),src,out,base)
    assert p.GUI.result['ok']==2 and calls==[(64,66)]*3,p.GUI.lines
    Image.new('RGB',(190,120)).save(bad)
    p.GUI=p.GuiJob()
    p.gui_worker(dict(cfg,_action='retry'),src,out,base)
    assert p.GUI.result['ok']==1 and (out/'导出_x_jpg_2_95x60.png').exists(),p.GUI.lines
    p.GUI=p.GuiJob()
    p.gui_worker(cfg,src,out,base)
    assert p.GUI.result['ok']==4 and (out/'子目录/导出_1_png_2_95x60_1.png').exists(),p.GUI.lines
    print("PASS pause / cancel / resume / retry / recursive / prefetch / numbering / custom sizes")
