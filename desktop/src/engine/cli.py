"""AlphaKeep command line compatibility for the desktop installation."""
import sys, json, argparse, shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
home=Path(sys.argv[1])
parser=argparse.ArgumentParser(prog='AlphaKeep.exe')
parser.add_argument('folder',nargs='?')
parser.add_argument('-u','--upscale',type=int,choices=(1,2,3,4))
parser.add_argument('-f','--format',choices=('same','webp','png','jpeg'))
parser.add_argument('--force',action='store_true')
parser.add_argument('--keep-temp',action='store_true')
parser.add_argument('--allow-no-alpha',action='store_true')
parser.add_argument('--no-preview',action='store_true')
parser.add_argument('--list',action='store_true')
parser.add_argument('--dump',action='store_true')
parser.add_argument('-y','--yes',action='store_true')
parser.add_argument('-o','--output')
args=parser.parse_args(sys.argv[2:])
if args.dump:
    for f in Path(__file__).parent.glob('*.py'):
        with (Path.cwd()/f.name).open('xb') as target:
            target.write(f.read_bytes())
    raise SystemExit(0)
import pipeline as p
data=json.loads((home/'settings.json').read_text(encoding='utf8'))
src=Path(args.folder or data['in']).resolve()
dst=Path(args.output or data['out']).resolve()
if not src.is_dir():parser.error('请指定输入文件夹')
if args.upscale:
    data['upscale']=args.upscale
    data['size_mode']='scale'
if args.format:data['fmt']=args.format
cfg=p.resolve(data)
cfg.update(p.options(data))
cfg.update(keep_temp=args.keep_temp,force=args.force,preview=not args.no_preview,_cache=home/'cli-cache',prefetch=data.get('prefetch',True))
if args.force:cfg['avoid']=False
if args.list:
    pairs=list(p.scan_tree(src,dst,False,cfg['recursive']))
    raise SystemExit(p.print_list(pairs,cfg))
cfg['_cache'].mkdir(exist_ok=True)
log=p.GUI.log
def echo(message=''):
    print(message,flush=True)
    log(message)
p.GUI.log=echo
p.gui_worker(cfg,src,dst,Path(data['models']))
sys.exit(1 if p.GUI.result.get('failed') or p.GUI.result.get('error') else 0)
