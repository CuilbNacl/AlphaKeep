from pathlib import Path
import json, subprocess, concurrent.futures, re
root=Path(__file__).resolve().parents[1]
def fetch(url):
    return subprocess.check_output(['curl.exe','--max-time','40','--retry','2','-fsSL',url]).decode()
def lock(item):
    name,ver=item.split(':')
    data=json.loads(fetch(f'https://pypi.org/pypi/{name}/{ver}/json'))
    w=next(w for w in data['urls'] if w['filename'].endswith(('cp311-cp311-win_amd64.whl','py3-none-any.whl','py2.py3-none-any.whl','cp38-abi3-win_amd64.whl','cp39-abi3-win_amd64.whl')))
    print(w['filename'])
    return dict(name=w['filename'],size=w['size'],hash=w['digests']['sha256'],urls=[w['url']])
names='filelock:3.18.0 fsspec:2025.3.2 jinja2:3.1.6 MarkupSafe:3.0.3 mpmath:1.3.0 networkx:3.4.2 numpy:2.2.6 pillow:12.3.0 safetensors:0.6.2 setuptools:78.1.0 sympy:1.14.0 typing_extensions:4.14.0'.split()
with concurrent.futures.ThreadPoolExecutor(6) as pool:
    wheels=list(pool.map(lock,names))
wheels.insert(0,dict(name='python.zip',size=(root/'tools/python.zip').stat().st_size,hash='009D6BF7E3B2DDCA3D784FA09F90FE54336D5B60F0E0F305C37F400BF83CFD3B',urls=['https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip']))
for flavor in ['cu128','cpu']:
    html=fetch('https://download.pytorch.org/whl/'+flavor+'/torch/')
    url,sha=re.search(r'href="([^"]+torch-2\.11\.0%2B'+flavor+r'-cp311-cp311-win_amd64.whl)#sha256=(\w+)"',html,re.I).groups()
    headers=subprocess.check_output(['curl.exe','--max-time','25','-fsSIL',url]).decode()
    size=int(re.findall('content-length: (\\d+)',headers,re.I)[-1])
    pkg=dict(name=url.split('/')[-1],size=size,hash=sha,urls=[url,url.replace('download-r2.','download.')])
    print(pkg)
    (root/f'src/{flavor}.json').write_text(json.dumps(wheels+[pkg],indent=2))
