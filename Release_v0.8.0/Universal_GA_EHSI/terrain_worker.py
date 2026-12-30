"""Persistent stdin/stdout terrain process; never binds a socket."""
import json, sys
from pathlib import Path
from terrain_engine import Engine
from terrain_grid import max_grid
def main():
    db=Path(sys.argv[1])
    with Engine(db,cache_mb=64,handles=16) as eng:
        for line in sys.stdin:
            try:
                q=json.loads(line)
                frame=max_grid(eng,q['cx'],q['cy'],q['span'],q['range_nm'])
                frame['cache']=eng.stats()
                print(json.dumps(frame,separators=(',',':'),allow_nan=False),flush=True)
            except Exception as exc:
                print(json.dumps({'error':str(exc),'alerts':False}),flush=True)
if __name__=='__main__': main()
