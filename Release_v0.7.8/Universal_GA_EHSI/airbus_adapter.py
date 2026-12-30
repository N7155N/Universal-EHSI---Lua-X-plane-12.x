"""Read-only, evidence-limited ToLiss A320 adapter; no simulator commands."""
import base64, math, re, threading, time
from urllib.parse import urlencode
from fms_api import Inspector

PREFIX='AirbusFBW/'
IDENT='sim/aircraft/view/acf_relative_path'
ICAO='sim/aircraft/view/acf_ICAO'
NAMES={IDENT,ICAO,*[PREFIX+n for n in ('APLateralMode','HDGmanaged','FMA1g','WPT_ID','WPT_Dist','WPT_ID_FO','WPT_Dist_FO')]}
def decode(v):
    if not isinstance(v,str):return ''
    try:return base64.b64decode(v,validate=True).decode('utf-8','replace').rstrip('\0')
    except ValueError:return ''
def supported(path,icao):
    return icao=='A320' and bool(re.search(r'(?:^|[/\\])ToLissA320(?:[_/\\]|$)',path,re.I))
def guidance(data):
    mode=data.get(PREFIX+'APLateralMode')
    managed=data.get(PREFIX+'HDGmanaged')
    words=decode(data.get(PREFIX+'FMA1g')).split()
    if mode==2 and managed==1 and 'NAV' in words:return 'NAV'
    if mode==101 and managed==0 and 'HDG' in words:return 'HDG'
    return 'UNVERIFIED'
def overlay(nav, observation, side='pilot'):
    if not observation.get('recognized'):return nav
    result=dict(nav)
    # Do not use native HSI receiver guidance or selected heading bug on this adapter.
    result.update(source='FMS',gps=True,course=None,course_kind='WPT',nav_reference=None,
        course_mismatch=False,lateral=False,vertical=False,cdi=None,vdi=None,direction='',
        dme=None,gs_flag=False,bug=None,fms_mode='UNAVAIL',fms_waypoint=None,fms_distance_nm=None)
    if nav.get('power')==0 or not observation.get('fresh'):return result
    d=observation.get('data',{})
    result['fms_mode']=guidance(d)
    # Do not claim waypoint validity for unobserved modes (LOC, APPR, etc).
    if result['fms_mode']=='UNVERIFIED':return result
    suffix='_FO' if side=='copilot' else ''
    waypoint=decode(d.get(PREFIX+'WPT_ID'+suffix)).strip()
    dist=d.get(PREFIX+'WPT_Dist'+suffix)
    if re.fullmatch(r'[A-Za-z0-9_-]{1,8}',waypoint):
        result['fms_waypoint']=waypoint
        if isinstance(dist,(float,int)) and not isinstance(dist,bool) and math.isfinite(dist) and 0<=dist<=10000:
            result['fms_distance_nm']=dist
    return result

class AirbusReceiver:
    def __init__(self,port,enabled=True):
        self.api=Inspector(port);self.enabled=enabled;self.stop=threading.Event()
        self.lock=threading.Lock();self.ids={};self.last_resolve=0;self.data={};self.last=0;self.recognized=False
        self.thread=threading.Thread(target=self.run,daemon=True,name='EHSI-Airbus');self.thread.start()
    def resolve(self):
        if self.api.version is None:
            refs,_=self.api.discover()
        else:
            refs=self.api.get('/datarefs?'+urlencode([('filter[name]',n) for n in sorted(NAMES)]))
            if not {IDENT,ICAO}<={r.get('name') for r in refs} or (self.recognized and not NAMES<={r.get('name') for r in refs}):
                refs,_=self.api.discover()
        self.ids={r['name']:int(r['id']) for r in refs if r['name'] in NAMES}
        if not {IDENT,ICAO}<=self.ids.keys():raise ValueError('Aircraft identity unavailable')
        self.last_resolve=time.monotonic()
    def read(self,name):
        return self.api.get('/datarefs/'+str(self.ids[name])+'/value')
    def scan(self):
        if not self.ids or time.monotonic()-self.last_resolve>15:self.resolve()
        path,icao=decode(self.read(IDENT)),decode(self.read(ICAO))
        if not path or not icao:raise ValueError('Empty aircraft identity')
        matched=supported(path,icao)
        with self.lock:
            if matched!=self.recognized:self.data={};self.last=0
            self.recognized=matched
        if not matched:return {}
        data={n:self.read(n) for n in NAMES-{IDENT,ICAO} if n in self.ids}
        if not {PREFIX+'APLateralMode',PREFIX+'HDGmanaged',PREFIX+'FMA1g'}<=data.keys():raise ValueError('FMGS unavailable')
        if decode(self.read(IDENT))!=path or self.read(PREFIX+'APLateralMode')!=data[PREFIX+'APLateralMode']:raise ValueError('Aircraft or mode changed')
        return data
    def run(self):
        while not self.stop.is_set():
            if self.enabled:
                try:
                    start=time.monotonic();d=self.scan()
                    if time.monotonic()-start>3:raise ValueError('FMGS snapshot too slow')
                    with self.lock:self.data=d;self.last=start
                except Exception:
                    self.ids={}
                    with self.lock:self.data={};self.last=0
                    if self.stop.wait(2):break
            self.stop.wait(.8)
    def snapshot(self):
        with self.lock:return {'recognized':self.recognized,'fresh':bool(self.last and time.monotonic()-self.last<3),'data':dict(self.data)}
    def close(self):
        self.stop.set();self.thread.join(timeout=1)
