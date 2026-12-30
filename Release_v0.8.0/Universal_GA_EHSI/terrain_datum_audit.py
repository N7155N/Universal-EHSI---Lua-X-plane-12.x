"""Read-only terrain evidence collector; never certifies or changes the runtime datum."""
import argparse, csv, hashlib, json, math, sqlite3
from pathlib import Path
from contextlib import closing

def inspect_database(db):
    with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as conn:
        conn.execute('PRAGMA query_only=ON')
        cols=[r[1] for r in conn.execute('PRAGMA table_info(metadata)')]
        metadata={str(k):str(v) for k,v in conn.execute('SELECT key,value FROM metadata')} if {'key','value'}<=set(cols) else {}
        count=conn.execute('SELECT COUNT(*) FROM tiles').fetchone()[0]
    return {'path':str(db.resolve()),'tile_count':count,'metadata':metadata,'sha256':sha(db)}

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def compare(db,points):
    from terrain_engine import Engine
    rows=[]
    with Engine(db) as engine,points.open(newline='',encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            lat,lon,ref=map(float,(row['lat'],row['lon'],row['reference_m']))
            if not all(map(math.isfinite,(lat,lon,ref))) or not (-90<=lat<=90 and -180<=lon<=180):raise ValueError('Invalid reference point')
            if not row['reference_source'].strip() or not row['reference_datum'].strip():raise ValueError('Reference provenance required')
            q=engine.point(lat,lon)
            observed=q['max_m']
            residual=observed-ref if observed is not None and q['complete'] else None
            # Optional contemporaneous simulator ground elevation, not indicated barometric altitude.
            sim_m=float(row['sim_ground_m']) if row.get('sim_ground_m','').strip() else None
            if sim_m is not None and not math.isfinite(sim_m):raise ValueError('Invalid simulator elevation')
            rows.append(dict(row,terrain_m=observed,complete=q['complete'],seam_conflict=q['conflict'],residual_m=residual,sim_minus_terrain_m=sim_m-observed if sim_m is not None and residual is not None else None))
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database',type=Path,default=Path(r'D:\TerrainData\Database\terrain.sqlite3'))
    p.add_argument('--points',type=Path,help='CSV: lat,lon,reference_m,reference_source,reference_datum,sim_ground_m (optional)')
    p.add_argument('--bridge',type=Path,help='Optional installed Lua bridge to hash and identify relevant lines without writing it')
    p.add_argument('--out',type=Path,default=Path('terrain_datum_evidence.json'))
    args=p.parse_args()
    report={'status':'UNVERIFIED','alerts':False,'database':inspect_database(args.database),'points':compare(args.database,args.points) if args.points else [],'notes':['Point residuals are not a geoid transformation or certification. Verify source editions and vertical references independently.','X-Plane ground elevation evidence may be derived from geometric elevation minus AGL, using compatible units and collocated samples. Do not use barometric indicated altitude.']}
    if args.bridge:
        report['bridge']={'sha256':sha(args.bridge),'relevant_lines':[{'line':i,'text':line} for i,line in enumerate(args.bridge.read_text(encoding='utf-8',errors='replace').splitlines(),1) if any(k in line.lower() for k in ('elevation','y_agl','alt_ft','3.280','vertical_speed','vs_fpm'))]}
    if args.out.exists():raise FileExistsError('Output already exists; choose another name')
    with args.out.open('x',encoding='utf-8') as f:json.dump(report,f,indent=2,allow_nan=False)
    print('Evidence saved:',args.out,'— datum remains UNVERIFIED')
if __name__=='__main__':main()
