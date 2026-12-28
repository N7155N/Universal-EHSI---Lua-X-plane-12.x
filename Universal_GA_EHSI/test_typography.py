"""Read-only static and optional Node synthetic tests; no production database or simulator access."""
from pathlib import Path
import ast, argparse, hashlib, json, re, shutil, subprocess, tempfile
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'Universal_GA_EHSI_v0.7.4_External.py'
FROZEN_TERRAIN={
 'terrain_engine.py':'977452cebaa8224faf63b649dfb3201d09177d6c73aeca462fd8e769a19a4054',
 'terrain_worker.py':'0f3f763a30b82c59eb6f5f026de371e86a3071bf0923e8a15cc36b9a6fd6c653',
 'terrain_grid.py':'ae9c7fc4066700fc524302830902b8fb61861f0dfaa9df942ba1c6070fae66b9',
 'terrain_client.py':'44f60d2a6c195a7ccd7200a781b224f3b8524c33ca27c30c33722dd97f836031',
 'test_terrain.py':'37d4faf8459caaa1b7452deb9384831cf76a02a13c15b2db7fe1a9f1e9a79e45',
 'test_terrain_raster.py':'908b93bc40cd943d8c5c790db61843b51c83ba7b3f26e8c524b7d7995d5a9d40'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def test(require_node=False,parent=None):
 source=SOURCE.read_text(encoding='utf-8');tree=ast.parse(source);compile(tree,str(SOURCE),'exec')
 helper=(ROOT/'typography.js').read_text(encoding='utf-8')
 html=next(n.value.value for n in tree.body if isinstance(n,ast.Assign) and isinstance(n.value,ast.Constant) and any(isinstance(t,ast.Name) and t.id=='HTML' for t in n.targets))
 assert html.count('/* TYPOGRAPHY_HELPER */')==1
 assert not re.search(r'ctx\.(?:font\s*=|fillText\(|strokeText\(|measureText\()',html)
 ids=set(re.findall(r"'([\w.]+)'\s*:\s*\[\d+",helper))
 used=set(re.findall(r"type(?:Text|Measure|Status)\('([\w.]+)'",html))
 assert used<=ids,used-ids
 assert len(ids)==28,ids
 for name,digest in FROZEN_TERRAIN.items():assert sha(ROOT/name)==digest,name
 assert "alerts:false" in html and "default=8768" in source and re.search(r"TELEMETRY_PORT\s*=\s*49103",source)
 assert "if(!terrOn&&wxOn)$('wx').click();setTerrain(!terrOn)" in html
 assert "const TERR_RANGES=[5,10,20,40,80,160]" in html
 print('PASS: Python syntax, centralized token calls, frozen terrain hashes, alert and port invariants')
 if parent:raise ValueError("Parent-diff check was specific to v0.7.2; use v0.7.4 source-boundary checks.")
 manifest=ROOT/'Universal_GA_EHSI_Manifest_v0.7.4.json'
 if manifest.exists():
  data=json.loads(manifest.read_text(encoding='utf-8'))
  assert data['version']=='0.7.4' and data['alerts'] is False
  for name,info in data['files'].items():
   p=ROOT/name;assert p.parent==ROOT and p.stat().st_size==info['bytes'] and sha(p)==info['sha256'],name
  print('PASS: package payload manifest')
 node=shutil.which('node')
 if not node:
  if require_node:raise RuntimeError('Node.js required for synthetic JavaScript tests')
  print('SKIP: Node.js unavailable; JS synthetic tests were run at packaging. No installation required.')
 else:
  html=html.replace('/* TYPOGRAPHY_HELPER */',helper)
  with tempfile.TemporaryDirectory() as tmp:
   for i,script in enumerate(re.findall(r'<script>(.*?)</script>',html,re.S)):
    p=Path(tmp)/f'script{i}.js';p.write_text(script,encoding='utf-8')
    subprocess.run([node,'--check',str(p)],check=True)
  subprocess.run([node,str(ROOT/'test_typography_node.js')],check=True)
 print('TYPOGRAPHY STATIC/SYNTHETIC TESTS COMPLETE — not Windows/WebView validation')
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--require-node',action='store_true');p.add_argument('--parent',type=Path)
 args=p.parse_args();test(args.require_node,args.parent)
