"""Bounded private subprocess bridge; no dependency or port changes to EHSI."""
import json, subprocess, threading, queue, os
from pathlib import Path
RUNTIME=Path(r"D:\TerrainData\Importer\runtime_v1.0.0\Scripts\python.exe")
DATABASE=Path(r"D:\TerrainData\Database\terrain.sqlite3")
class TerrainClient:
    def __init__(self, runtime=RUNTIME, database=DATABASE):
        self.runtime=Path(runtime); self.database=Path(database)
        self.lock=threading.Lock(); self.proc=None; self.answers=None
    def _stop(self):
        p=self.proc; self.proc=None
        if p is not None:
            if p.poll() is None:
                p.kill()
            try:p.wait(timeout=2)
            except subprocess.TimeoutExpired:pass
            for stream in (p.stdin,p.stdout):
                if stream:stream.close()
    def close(self):
        with self.lock:self._stop()
    def _start(self):
        if not self.runtime.is_file(): raise RuntimeError("Terrain runtime missing")
        if not self.database.is_file(): raise RuntimeError("Terrain database missing")
        opts={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
        p=subprocess.Popen([str(self.runtime),'-u',str(Path(__file__).with_name('terrain_worker.py')),str(self.database)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf-8',bufsize=1,**opts)
        answers=queue.Queue(maxsize=1)
        self.proc=p; self.answers=answers
        def read():
            try:
                for line in p.stdout:
                    try:answers.put(line,timeout=1)
                    except queue.Full:break
            except (ValueError,OSError):pass
            try:answers.put_nowait(None)
            except queue.Full:pass
        threading.Thread(target=read,daemon=True).start()
    def query(self,cx,cy,span,range_nm):
        if not self.lock.acquire(blocking=False): return {'error':'Terrain reader busy','alerts':False}
        try:
            if self.proc is None or self.proc.poll() is not None:
                self._stop(); self._start()
            self.proc.stdin.write(json.dumps(dict(cx=cx,cy=cy,span=span,range_nm=range_nm),allow_nan=False)+'\n')
            self.proc.stdin.flush()
            line=self.answers.get(timeout=8)
            if line is None:raise RuntimeError("Terrain worker exited")
            return json.loads(line)
        except Exception as exc:
            self._stop()
            return {'error':str(exc) or 'Terrain query timed out','alerts':False}
        finally:self.lock.release()
