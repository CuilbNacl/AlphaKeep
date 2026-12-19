"""Local single-client named pipe worker. Only the desktop process owns the server."""
import sys, pathlib, os, json, time, threading, traceback, sqlite3, contextlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
root = Path(sys.argv[2])
root.mkdir(parents=True,exist_ok=True)
pipe=open(r'\\.\pipe'+'\\'+sys.argv[1],'r+b',buffering=0)
events=open(r'\\.\pipe'+'\\'+sys.argv[1]+'-events','r+b',buffering=0)
write_lock=threading.Lock()
def send(kind,**data):
    payload=(json.dumps(dict(event=kind,**data),ensure_ascii=False)+'\n').encode()
    with write_lock:
        try:
            while payload:
                payload=payload[events.write(payload):]
        except OSError:
            os._exit(0)

send('starting')
import pipeline as p
from preview_files import Leases
from PIL import Image, ImageOps
if p.V is None:
    send('error',message=p.V_IMPORT_ERROR)
    sys.exit(2)
cache = root/'cache'
cache.mkdir(exist_ok=True)
leases=Leases(cache)
dbpath=root/'history.db'
def history():
    with contextlib.closing(sqlite3.connect(dbpath)) as db:
        db.execute("create table if not exists runs(ts text, mode text, status text, output text, duration real)")
        items=db.execute('select * from runs order by rowid desc limit 80').fetchall()
        send('history',rows=items)
def record(mode):return root/(mode+'.jsonl')
def summary():
    send('records',**{mode:p.BatchRecord(record(mode)).counts() for mode in ('upscale','compress')})

def run(req):
    mode=req['mode']
    try:
        action=req.get('action','')
        data=req['settings']
        if action:
            job=p.BatchRecord(record(mode))
            if not job.restore(action)[0]:raise ValueError('没有可恢复的任务')
            data=job.meta['data']
        comp=mode=='compress'
        src=Path(data['c_in' if comp else 'in'])
        out=Path(data['c_out' if comp else 'out'])
        tasks=None if action else req.get('tasks')
        if tasks:
            for t in tasks:
                if not Path(t['path']).is_file():raise FileNotFoundError(t['path'])
        if not action and not tasks and (not data['c_in' if comp else 'in'].strip() or not src.is_dir()):raise ValueError('请选择有效的输入文件夹')
        if not out.is_absolute() or (not tasks and not action and not src.is_absolute()):
            raise ValueError('请使用完整的本地文件夹路径')
        cfg=(dict(max_mb=data['c_max_mb'],fmt=data['c_fmt'],keep_alpha=data['c_keep_alpha'],
                  bg=data['c_bg'],q_min=data['c_qmin']) if comp else p.resolve(data))
        cfg.update(p.options(data))
        cfg["prefetch"]=data.get("prefetch",True)
        cfg["keep_temp"]=data.get("keep_temp",False)
        cfg.update(_record=record(mode),_settings=data,_cache=cache,_action=action)
        if action: cfg['clean_output']=False
        if not comp and cfg.get('force') and cfg.get('avoid'):raise ValueError('覆盖和重名编号不能同时开启')
        if req.get('dry'):
            pairs=[(Path(t['path']),out if t['mode']=='drop' else Path(t['path']).parent,False) for t in tasks] if tasks else list(p.scan_tree(src,out,False,cfg['recursive']))
            mapping=p.plan_outputs(pairs,cfg)
            if cfg.get('avoid'):p.avoid_existing(mapping)
            for path,dst in mapping.items():
                try:
                    with Image.open(path) as im:
                        dims=im.size[::-1] if im.getexif().get(274,1) in (5,6,7,8) else im.size
                    w,h=p.target_size(dims,cfg)
                    status='跳过' if p.should_skip_upscale(path,dst,cfg) else '待处理'
                    p.GUI.log(f"{status} · {path.name} → {dst}  {w}×{h}")
                except Exception as e:p.GUI.log(str(e))
            p.GUI.stat=f'预检完成 · 共 {len(pairs)} 张，未写入图片'
        elif comp:p.gui_compress_worker(cfg,src,out,tasks)
        else:p.gui_worker(cfg,src,out,Path(req['models']),tasks)
        if not req.get('dry'):
            with contextlib.closing(sqlite3.connect(dbpath)) as db:
                db.execute("insert into runs values(datetime('now','localtime'),?,?,?,?)",
                           (mode,('已取消 · ' if p.GUI.cancel_flag else '')+p.GUI.stat,str(out),p.GUI.elapsed))
                db.commit()
            if record(mode).exists() and not any(p.BatchRecord(record(mode)).counts().values()):
                record(mode).unlink()
            history()
        summary()
        state=p.GUI.snapshot()
        state['previews']=p.GUI.previews
        send('finished',state=state,output=str(out))
    except BaseException as e:
        traceback.print_exc()
        send('error',message=str(e))

def stream():
    last=None
    while True:
        time.sleep(.2)
        if worker and worker.is_alive():
            state=p.GUI.snapshot()
            state.pop('previews')
            state['log']=state['log'][-60:]
            if state!=last:
                send('progress',state=state)
                last=state
worker=None
threading.Thread(target=stream,daemon=True).start()
history()
summary()
send('ready',hardware=p.V.torch.cuda.get_device_name() if p.V.torch.cuda.is_available() else 'CPU')
buf=b''
while True:
    try: chunk=pipe.read(65536)
    except OSError: break
    if not chunk:break
    buf+=chunk
    while b'\n' in buf:
        raw,buf=buf.split(b'\n',1)
        try:
            req=json.loads(raw)
            op=req['op']
            if op=='start':
                if worker and worker.is_alive():raise ValueError('任务尚未完成')
                p.GUI=p.GuiJob()
                p.GUI.running=True
                p.GUI.started_at=time.time()
                worker=threading.Thread(target=run,args=(req,),daemon=True)
                worker.start()
            elif op=='cancel':p.GUI.cancel_flag=True
            elif op=='pause':p.GUI.paused=not p.GUI.paused
            elif op=='monitor':send('monitor',text=p.resource_text())
            elif op=='preview':
                paths,lease=leases.open(req['paths'],req.get('hashes'))
                send('preview',paths=paths,lease=lease)
            elif op=='release':leases.release(req['lease'])
            elif op=='exit':sys.exit(0)
        except Exception as e:send('notice',message=str(e))


leases.close()
