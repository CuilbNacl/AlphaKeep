"""Generate the offline cleanup inventory from the pinned official archives."""
from pathlib import Path
import hashlib,zipfile,json,gzip,sys
src=Path(__file__).resolve().parents[1]/'src'
cache=Path(sys.argv[1])
for flavor in ['cpu','cu128']:
    paths={}
    for item in json.loads((src/(flavor+'.json')).read_text()):
        file=cache/item['name']
        with file.open('rb') as f:
            assert hashlib.file_digest(f,'sha256').hexdigest()==item['hash'].lower()
        with zipfile.ZipFile(file) as package:
            for entry in package.infolist():
                if entry.is_dir():continue
                name=('' if file.suffix=='.zip' else 'Lib/site-packages/')+entry.filename
                assert not Path(name).is_absolute() and '..' not in Path(name).parts
                with package.open(entry) as f:
                    paths[name]=hashlib.file_digest(f,'sha256').hexdigest()
    paths['python311._pth']=hashlib.sha256(b'python311.zip\r\n.\r\nLib\\site-packages\r\nimport site\r\n').hexdigest()
    with gzip.open(src/(flavor+'.inventory.gz'),'wt') as f:json.dump(paths,f)
    print(flavor,len(paths))
