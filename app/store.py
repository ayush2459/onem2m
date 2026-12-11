"""SQLite persistence for device credentials, command state and audit events."""
import hashlib,json,secrets,sqlite3
from pathlib import Path
from datetime import datetime,timezone,timedelta

def now(): return datetime.now(timezone.utc).isoformat()
class StateStore:
 def __init__(self,path):
  self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
  with self.db() as c:
   c.executescript("""
   CREATE TABLE IF NOT EXISTS commands(request_id TEXT PRIMARY KEY,device_id TEXT NOT NULL,payload TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',result TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
   CREATE TABLE IF NOT EXISTS device_credentials(key_id TEXT PRIMARY KEY,device_id TEXT NOT NULL,key_hash TEXT NOT NULL,created_at TEXT NOT NULL,revoked_at TEXT);
   CREATE INDEX IF NOT EXISTS ix_credentials_device ON device_credentials(device_id,revoked_at);
   CREATE TABLE IF NOT EXISTS audit_events(id INTEGER PRIMARY KEY,occurred_at TEXT NOT NULL,event TEXT NOT NULL,device_id TEXT,request_id TEXT,detail TEXT);
   """)
 def db(self):
  c=sqlite3.connect(self.path,timeout=15);c.row_factory=sqlite3.Row;c.execute('PRAGMA journal_mode=WAL');return c
 @staticmethod
 def digest(key): return hashlib.sha256(key.encode()).hexdigest()
 def issue_key(self,device):
  raw=secrets.token_urlsafe(32);kid=secrets.token_hex(8)
  with self.db() as c:c.execute('INSERT INTO device_credentials VALUES(?,?,?,?,NULL)',(kid,device,self.digest(raw),now()))
  self.audit('device_key_created',device,None,{'key_id':kid});return kid,raw
 def revoke_keys(self,device):
  with self.db() as c:r=c.execute('UPDATE device_credentials SET revoked_at=? WHERE device_id=? AND revoked_at IS NULL',(now(),device)).rowcount
  self.audit('device_keys_revoked',device,None,{'count':r});return r
 def authenticate(self,device,key):
  if not device or not key:return False
  with self.db() as c:return c.execute('SELECT 1 FROM device_credentials WHERE device_id=? AND key_hash=? AND revoked_at IS NULL',(device,self.digest(key))).fetchone() is not None
 def audit(self,event,device=None,rid=None,detail=None):
  with self.db() as c:c.execute('INSERT INTO audit_events(occurred_at,event,device_id,request_id,detail) VALUES(?,?,?,?,?)',(now(),event,device,rid,json.dumps(detail or {})))
 def save_command(self,rid,device,payload):
  raw=json.dumps(payload,sort_keys=True);t=now()
  with self.db() as c:
   c.execute("INSERT OR IGNORE INTO commands(request_id,device_id,payload,status,created_at,updated_at) VALUES(?,?,?,'pending',?,?)",(rid,device,raw,t,t))
   row=c.execute('SELECT device_id,payload FROM commands WHERE request_id=?',(rid,)).fetchone()
   if row['device_id']!=device or row['payload']!=raw:raise ValueError('request_id already exists with different command content')
 def command(self,rid):
  with self.db() as c:r=c.execute('SELECT * FROM commands WHERE request_id=?',(rid,)).fetchone()
  if not r:return None
  d=dict(r);d['payload']=json.loads(d['payload']);d['result']=json.loads(d['result']) if d['result'] else None;return d
 def pending(self,device=None):
  q="SELECT payload FROM commands WHERE status='pending'";a=()
  if device:q+=' AND device_id=?';a=(device,)
  with self.db() as c:return [json.loads(x[0]) for x in c.execute(q+' ORDER BY created_at',a)]
 def reserve_acknowledgement(self,rid,device,lease_seconds=120):
  cutoff=(datetime.now(timezone.utc)-timedelta(seconds=lease_seconds)).isoformat()
  with self.db() as c:
   r=c.execute('SELECT device_id,status FROM commands WHERE request_id=?',(rid,)).fetchone()
   if not r:raise KeyError(rid)
   if r['device_id']!=device:raise ValueError('Acknowledgement device_id does not match queued command')
   changed=c.execute("UPDATE commands SET status='acknowledging',updated_at=? WHERE request_id=? AND device_id=? AND (status='pending' OR (status='acknowledging' AND updated_at<?))",(now(),rid,device,cutoff)).rowcount
   if changed!=1:raise ValueError('This command has already been acknowledged or is being acknowledged')
  return True
 def release_acknowledgement(self,rid,device):
  with self.db() as c:
   c.execute("UPDATE commands SET status='pending',updated_at=? WHERE request_id=? AND device_id=? AND status='acknowledging'",(now(),rid,device))
 def acknowledge(self,rid,device,result):
  with self.db() as c:
   r=c.execute('SELECT device_id,status FROM commands WHERE request_id=?',(rid,)).fetchone()
   if not r:raise KeyError(rid)
   if r['device_id']!=device:raise ValueError('Acknowledgement device_id does not match queued command')
   if r['status']!='acknowledging':raise ValueError('Command acknowledgement was not reserved')
   changed=c.execute("UPDATE commands SET status=?,result=?,updated_at=? WHERE request_id=? AND device_id=? AND status='acknowledging'",(result['status'],json.dumps(result),now(),rid,device)).rowcount
   if changed!=1:raise ValueError('Command acknowledgement reservation was lost')
  self.audit('command_acknowledged',device,rid,{'status':result['status']})
