"""Install only to a new side-by-side folder. Never overwrite v0.6.9."""
import argparse, hashlib, json, shutil, tempfile, os
from pathlib import Path
ROOT=Path(__file__).resolve().parent
PAYLOAD=ROOT/'Universal_GA_EHSI'
MANIFEST='Universal_GA_EHSI_Manifest_v0.7.3.json'
def install(target):
    target=target.resolve()
    if target.exists():raise ValueError('Target already exists; choose a new folder (no overwrite).')
    data=json.loads((PAYLOAD/MANIFEST).read_text())
    for name,info in data['files'].items():
        p=PAYLOAD/name
        if p.parent!=PAYLOAD or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=info['sha256']:
            raise ValueError('Invalid payload: '+name)
    if not target.parent.is_dir():raise ValueError('Target parent must already exist.')
    with tempfile.TemporaryDirectory(prefix='.ehsi073-',dir=target.parent) as tmp:
        stage=Path(tmp)/'copy';stage.mkdir()
        for name in [*data['files'],MANIFEST]:shutil.copy2(PAYLOAD/name,stage/name)
        # Windows rename does not overwrite existing target. Also refuse explicit repeat.
        if target.exists():raise ValueError('Target appeared during install; no overwrite.')
        stage.rename(target)
    print('Installed:',target)
    print('Close any earlier EHSI before launching. Rollback: close v0.7.3 and start the original v0.7.1 or v0.6.9.')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--target',type=Path,default=Path(r'K:\Downloads\Universal_GA_EHSI_v0.7.3_Installed'))
    args=p.parse_args()
    try:install(args.target)
    except (ValueError,OSError) as e:p.error(str(e))
