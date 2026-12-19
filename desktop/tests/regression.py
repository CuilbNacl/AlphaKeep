from pathlib import Path
import io, sys, tempfile, types, concurrent.futures, random
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent/'src'/'engine'))
sys.modules['vosr2_standalone']=types.SimpleNamespace(load_pipeline=lambda **kw:object())
import pipeline as d
from PIL import Image
d.infer_one_pil=lambda im,cfg,*a,**kw:im.resize(tuple(n*cfg['upscale'] for n in im.size))
cfg=dict(d.CFG,preview=False,upscale=2,out_format='png')
with tempfile.TemporaryDirectory(dir=root) as td:
    base=Path(td);cfg['_cache']=base/'cache';cfg['_cache'].mkdir()
    src=base/'src';src.mkdir()
    out=base/'out';out.mkdir()
    for ext in ['jpg','png','webp']:
        Image.new('RGB',(80,60),'blue').save(src/('A.'+ext))
    d.gui_worker(cfg,src,out,base)
    assert d.GUI.result['ok']==3,d.GUI.lines
    assert not list(d.iter_images(out))
    assert {x.name for x in out.glob('*.png')}=={'A_png_x2.png','A_jpg_x2.png','A_webp_x2.png'}
    d.gui_compress_worker(dict(fmt='png',_cache=cfg['_cache']),src,base/'compressed')
    assert d.GUI.result['ok']==3 and len(list((base/'compressed').glob('*.png')))==3,d.GUI.lines
    print('PASS 1 output names (upscale + compress)')
    for m,t,b in [('L',0,255),('RGB',(10,15,20),(1,2,3))]:
        p=base/(m+'.png')
        im=Image.new(m,(96,80),t)
        im.paste(b,(8,8,35,35))
        im.save(p,transparency=t)
        rgb,alpha,info=d.prepare_image(p,cfg)
        assert alpha.getextrema()==(0,255) and info['has_alpha']
        cr=d.shrink_image_smart(p,out/p.name,50000,fmt='webp')
        with Image.open(cr['dst']) as im: assert im.getchannel('A').getextrema()==(0,255)
    print('PASS 2 grayscale and RGB tRNS')
    up=base/d.UPLOAD_DIR_NAME;up.mkdir()
    def receive(i): return d.receive_drop(io.BytesIO(bytes([i])*6),up,'同名.png',6)
    with concurrent.futures.ThreadPoolExecutor(4) as pool: files=list(pool.map(receive,range(8)))
    assert len(set(files))==8 and all(p.read_bytes()==bytes([i])*6 for i,p in enumerate(files))
    try: d.receive_drop(io.BytesIO(b'1'),up,'incomplete.png',20)
    except EOFError: pass
    else: raise AssertionError()
    assert len(list(up.iterdir()))==8
    print('PASS 3 concurrent equal-length uploads and interruption')
    p=out/'A_png_x2.png'
    orig=p.read_bytes()
    for abort in (True,False):
        try:
            with d.atomic_image(p) as tmp:
                tmp.write_bytes(orig[:50])
                if abort: raise OSError('simulated full disk')
        except Exception: pass
        else: raise AssertionError()
        assert p.read_bytes()==orig and not list(out.glob('.ak-*'))
    p.write_bytes(orig[:50])
    assert not d.can_skip(p)
    d.gui_worker(cfg,src,out,base)
    assert d.GUI.result['ok']==1 and d.GUI.result['skip']==2 and d.can_skip(p)
    print('PASS 4 failed write, invalid data, reprocess damaged output')
    p=up/'limit.png'
    Image.new('RGBA',(90,100),(20,25,50,100)).save(p)
    tasks=[dict(path=str(p),mode='drop')]
    dst=out/'limit_x2.png'
    dst.write_bytes(orig)
    d.gui_worker(dict(cfg,max_mb=0.00001),base,out,base,tasks)
    assert d.GUI.result['failed']==1 and d.GUI.result['ok']==0 and p.exists() and dst.read_bytes()==orig,d.GUI.lines
    assert any('仍超过' in s for s in d.GUI.lines),d.GUI.lines
    print('PASS 5 automatic size failure retains prior output and input')
    d.gui_worker(cfg,base,out,base,tasks)
    assert d.GUI.result['skip']==1 and d.GUI.result['ok']==0 and p.exists()
    p2=up/'new.png';p2.write_bytes(orig)
    d.gui_worker(cfg,base,out,base,tasks+[dict(path=str(p2),mode='drop')])
    assert d.GUI.result['completed']==[str(p2)] and p.exists() and p2.exists()
    print('PASS 6 skipped and mixed queue')
    for w,h in ((24,2400),(2400,24)):
        p=base/'thin.png'
        Image.frombytes('RGBA',(w,h),random.Random(3).randbytes(w*h*4)).save(p)
        r=d.shrink_image_smart(p,out/p.name,35000)
        with Image.open(r['dst']) as im:
            assert r['ok'] and im.size==r['size'] and max(im.size)<2400
            assert abs(min(im.size)-max(im.size)/100)<=0.51, im.size
    print('PASS 7 narrow image aspect ratios')
    p=base/'rot.jpg'
    for i in range(1,9):
        ex=Image.Exif();ex[274]=i
        Image.new('RGB',(70,130),'green').save(p,exif=ex)
        rgb,_,_=d.prepare_image(p,cfg)
        expected=(130,70) if i>=5 else (70,130)
        assert rgb.size==expected
        cr=d.shrink_image_smart(p,out/p.name,100000)
        with Image.open(cr['dst']) as im: assert im.size==expected and im.getexif().get(274,1)==1
    print('PASS 8 EXIF 1-8')
    for fmt in ('jpeg','webp','png'):
        p=base/'large.png'
        Image.frombytes('RGB',(500,400),random.Random(4).randbytes(500*400*3)).save(p)
        d.gui_worker(dict(cfg,max_mb=0.1,out_format=fmt),base,out,base,[dict(path=str(p),mode='src')])
        dst=base/('large_x2'+d.OUT_EXTS[fmt])
        assert d.GUI.result['ok']==1 and d.can_skip(dst,0.1),d.GUI.lines[-10:]
    print('PASS auto compress success all three formats')
    # Keep the output name constant so that the second run actually hits skip.
    src=base/'preview-input';src.mkdir()
    out=base/'preview-output';out.mkdir()
    Image.new('RGB',(50,40),'red').save(src/'subject.png')
    preview_cfg=dict(d.CFG,**d.EXTRAS)
    preview_cfg.update(_cache=cfg['_cache'],preview=True,upscale=2,out_format='png',
                       template='{name}',size_mode='long',long_edge=100)
    for length,comparable in [(100,True),(100,True),(200,False)]:
        d.GUI=d.GuiJob()
        d.gui_worker(dict(preview_cfg,long_edge=length),src,out,base)
        assert len(d.GUI.previews)==1,d.GUI.lines
        card=d.GUI.previews[0]
        assert bool(card['orig_path'])==comparable and bool(card['warning'])!=comparable
        with Image.open(out/'subject.png') as im:assert im.size==(100,80)
    print('PASS changed long edge cannot match skipped result')
    import json, subprocess
    cli=root.parent/'src'/'engine'/'cli.py'
    settings={'in':str(src),'out':str(out),'models':str(base),'low_vram':'off',
              'upscale':2,'fmt':'png','max_mb':0.1,'template':'{name}'}
    (base/'settings.json').write_text(json.dumps(settings),'utf8')
    dest=out/'subject.png'
    for size,force,expected in [(256,False,1),(8,False,0),(8,True,1)]:
        Image.frombytes('RGB',(size,size),random.Random(23).randbytes(size*size*3)).save(dest)
        before=dest.read_bytes()
        result=subprocess.run([sys.executable,'-IB','-X','utf8',str(cli),str(base),'--list']
                              +(['--force'] if force else []),capture_output=True,encoding='utf8',check=True)
        assert f'正式运行会处理 {expected} 张图' in result.stdout,result.stdout
        assert dest.read_bytes()==before and not (base/'cli-cache').exists()
        job=dict(d.resolve(settings),**d.options(settings))
        job.update(_cache=cfg['_cache'],force=force,preview=False)
        d.GUI=d.GuiJob()
        d.gui_worker(job,src,out,base)
        assert (d.GUI.result['ok'],d.GUI.result['skip'])==(expected,1-expected),d.GUI.lines
    print('PASS CLI and job agree on oversized, within-limit and forced outputs')

