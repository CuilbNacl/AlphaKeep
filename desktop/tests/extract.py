from pathlib import Path
import textwrap,hashlib
root=Path(__file__).resolve().parents[1]
bat=Path(r'E:\VOSR2一键放大-发布包\一键放大.bat').read_bytes()
assert hashlib.sha256(bat).hexdigest().upper()=='C0A45C946C321316110CA46F11445742E7E7343F42653DBBC99BB95431F4BE73'
s,module=bat.decode().replace('\r\n','\n').split('\n#MODSTART\n')
a=['']+s.split('\n#PYSTART\n')[1].splitlines()
def part(i,j):return '\n'.join(a[i:j+1])+'\n'
assert a[3415].startswith('def gui_worker')
a[3422]='        cache = Path(cfg["_cache"])\n        work = cache / WORK_DIR_NAME'
a[3424]=a[3424].replace('out_root','cache')
a[3462]=a[3462].replace('out_root','cache')
for i in [3465,3757,3758]:a[i]=a[i].replace('out_root','cache')
a[3771]=a[3771].replace('out_root','Path(ccfg["_cache"])')
a[3450]='                pairs.append((p, out_root if drop else p.parent, False))'
a[3796]='                pairs.append((p, out_root if is_drop else (p.parent / "_压缩"), False))'
a[3594]='                preview_dir = preview_root / str(len(gui.previews)+1)'
a[3677]='''                    # 低内存或显存压力较高时释放缓存，避免每张图都强制同步。
                    total,free = vram_info()
                    physical,avail = mem_info_gb()
                    if (free is not None and free < 1.2) or (avail is not None and avail < 2):
                        gc.collect()'''
a[3678]='                        if free is not None: V.torch.cuda.empty_cache()'
a[3699]='            shutil.rmtree(work, ignore_errors=True)'
a[3713]='        # 根据用户设置保留模型。'
code=part(1,39)+part(45,1112)+part(1113,1170)+part(1290,1383)+part(2026,2027)+part(3215,3311)+part(3415,3628)+part(3630,3630)+part(3646,3678)+part(3682,3684)+part(3693,3844)+part(3846,3846)+part(3860,3911)+'\nbase=CFG\n'+textwrap.dedent(part(3990,4037))
code=code.replace('        if cfg.get("clean_output", True) and out_root.is_dir():','        if cfg.get("clean_output", True) and cache.is_dir():')
compile(code,'pipeline','exec')
for name,txt in [('pipeline',code),('vosr2_standalone',module)]:
    (root/f'src/engine/{name}.py').write_text(txt,encoding='utf8')
