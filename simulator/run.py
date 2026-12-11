"""Authenticated simulator with persistent idempotency by request_id."""
import asyncio,json,os,random,sqlite3
from pathlib import Path
from datetime import datetime,timezone
import httpx
URL=os.getenv('INTEGRATION_URL','http://127.0.0.1:8000');DEVICE=os.getenv('SIMULATOR_DEVICE_ID','sim-meter-01');KEY=os.getenv('SIMULATOR_DEVICE_KEY','');DB=Path(os.getenv('SIMULATOR_STATE_DB','state/simulator.sqlite3'))
def headers():
 if not KEY:raise RuntimeError('SIMULATOR_DEVICE_KEY is missing; provision a key first')
 return {'X-Device-ID':DEVICE,'X-Device-Key':KEY}
def connect():
 DB.parent.mkdir(parents=True,exist_ok=True);c=sqlite3.connect(DB,timeout=15);c.execute('PRAGMA journal_mode=WAL');c.execute('CREATE TABLE IF NOT EXISTS executed(request_id TEXT PRIMARY KEY,outcome TEXT NOT NULL,created_at TEXT NOT NULL)');c.execute('CREATE TABLE IF NOT EXISTS simulator_settings(name TEXT PRIMARY KEY,value TEXT NOT NULL)');return c
async def execute(command,state):
 name=command['command'];p=command.get('parameters',{})
 if name=='ping':return {'status':'succeeded','result':{'device_status':'online'}}
 if name=='set_reporting_interval':
  n=p.get('seconds')
  if not isinstance(n,int) or isinstance(n,bool) or not 1<=n<=3600:return {'status':'failed','result':{'error':'seconds must be an integer from 1 to 3600'}}
  state['reporting_interval_seconds']=n
  with connect() as c:c.execute("INSERT INTO simulator_settings(name,value) VALUES('reporting_interval_seconds',?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",(str(n),))
  return {'status':'succeeded','result':{'reporting_interval_seconds':n,'applied':True}}
 return {'status':'failed','result':{'error':f'Unsupported command: {name}'}}
async def telemetry(client,state):
 i=0
 while True:
  i+=1;body={'device_id':DEVICE,'sensor_id':'energy-main','metric':'energy','value':round(random.uniform(.4,2.5),3),'unit':'kWh','timestamp':datetime.now(timezone.utc).isoformat(),'metadata':{'sequence':i}}
  try:r=await client.post(URL+'/integration/simulator/publish',json=body,headers=headers());print('TELEMETRY',r.status_code,r.text)
  except (httpx.HTTPError,RuntimeError) as e:print('TELEMETRY ERROR',e)
  await asyncio.sleep(state['reporting_interval_seconds'])
async def poll(client,state):
 while True:
  try:
   r=await client.get(URL+'/integration/simulator/commands',params={'device_id':DEVICE},headers=headers());r.raise_for_status()
   for cmd in r.json().get('commands',[]):
    rid=cmd['request_id']
    with connect() as c:row=c.execute('SELECT outcome FROM executed WHERE request_id=?',(rid,)).fetchone()
    if row:outcome=json.loads(row[0])
    else:
     outcome=await execute(cmd,state)
     with connect() as c:c.execute('INSERT OR IGNORE INTO executed VALUES(?,?,?)',(rid,json.dumps(outcome),datetime.now(timezone.utc).isoformat()))
    a=await client.post(URL+'/integration/simulator/commands/ack',json={'request_id':rid,'device_id':DEVICE,**outcome},headers=headers())
    if a.status_code!=409:a.raise_for_status()
    print('COMMAND',rid,outcome,'ACK',a.status_code)
  except (httpx.HTTPError,RuntimeError) as e:print('COMMAND POLL ERROR',e)
  await asyncio.sleep(1)
async def main():
 with connect() as c:row=c.execute("SELECT value FROM simulator_settings WHERE name='reporting_interval_seconds'").fetchone()
 state={'reporting_interval_seconds':int(row[0]) if row else 3}
 async with httpx.AsyncClient(timeout=10) as c:await asyncio.gather(telemetry(c,state),poll(c,state))
if __name__=='__main__':asyncio.run(main())
