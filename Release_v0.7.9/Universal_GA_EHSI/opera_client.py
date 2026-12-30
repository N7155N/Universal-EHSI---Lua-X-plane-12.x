"""Lazy private OPERA worker; reuses v0.7.7 runtime without modifying it."""
import json, os, queue, subprocess, threading
from pathlib import Path
class OperaClient:
    def __init__(self,enabled,runtime=None):
        self.enabled=enabled
        base=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'UniversalGAEHSI'
        dedicated=base/'Opera078'/'venv'
        fallback=base/'Research077'/'venv'
        chosen=dedicated if (dedicated/'.ready-078').is_file() else fallback
        self.runtime=Path(runtime or chosen/'Scripts'/'python.exe')
        self.proc=None;self.lock=threading.Lock();self.closed=False
    def available(self):return self.enabled and self.runtime.is_file()
    def _stop(self):
        p=self.proc;self.proc=None
        if p:
            if p.poll() is None:p.kill()
            try:p.wait(timeout=2)
            except subprocess.TimeoutExpired:pass
            for s in (p.stdin,p.stdout):
                if s:s.close()
    def close(self):
        self.closed=True
        # Kill an active network request on shutdown rather than wait for it.
        p=self.proc
        if p and p.poll() is None:
            try:p.kill()
            except OSError:pass
        with self.lock:self._stop()
    def _start(self):
        opts={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
        self.proc=subprocess.Popen([str(self.runtime),'-u',str(Path(__file__).with_name('opera_worker.py'))],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf-8',**opts)
        self.answers=queue.Queue(1);p=self.proc;q=self.answers
        def read():
            try:
                for line in p.stdout:q.put(line,timeout=1)
            except Exception:pass
            try:q.put_nowait(None)
            except queue.Full:pass
        threading.Thread(target=read,daemon=True).start()
    def query(self,cx,cy,span):
        if self.closed or not self.available():return {'error':'OPERA unavailable (Hybrid mode and v0.7.7 research runtime required)'}
        if not self.lock.acquire(False):return {'error':'OPERA worker busy'}
        try:
            if self.closed:return {'error':'OPERA worker closed'}
            if not self.proc or self.proc.poll() is not None:self._stop();self._start()
            self.proc.stdin.write(json.dumps(dict(cx=cx,cy=cy,span=span),allow_nan=False)+'\n');self.proc.stdin.flush()
            line=self.answers.get(timeout=70)
            if line is None:raise RuntimeError('OPERA worker exited; verify research runtime')
            return json.loads(line)
        except Exception:
            self._stop();return {'error':'OPERA worker unavailable or timed out'}
        finally:self.lock.release()
