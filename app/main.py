import json,logging,time,uuid
from fastapi import FastAPI,HTTPException,Query,Header,Request
from app.config import get_settings
from app.models import CommandAcknowledgement,DeviceCommand,TelemetryReading
from app.om2m_client import Om2mClient,Om2mError
from app.service import IntegrationService
from app.store import StateStore
settings=get_settings();store=StateStore(settings.state_db_path);app_client=Om2mClient(settings,originator=settings.onem2m_app_originator);simulator_client=Om2mClient(settings,originator=settings.onem2m_simulator_originator);service=IntegrationService(settings,app_client,store,simulator_client)
logging.basicConfig(level=logging.INFO,format='%(message)s');log=logging.getLogger('flowsense.audit')
app=FastAPI(title=settings.app_name,version='0.4.0',description='Secure FlowSense/Eclipse OM2M integration layer')
@app.middleware('http')
async def audit_http(request:Request,call_next):
 t=time.monotonic();rid=request.headers.get('X-Request-ID',str(uuid.uuid4()));status=500
 try:
  response=await call_next(request);status=response.status_code;response.headers['X-Request-ID']=rid;return response
 finally:log.info(json.dumps({'event':'http_request','request_id':rid,'method':request.method,'path':request.url.path,'status':status,'duration_ms':round((time.monotonic()-t)*1000,2)}))
def auth(device,key):
 if not settings.device_auth_required:return device
 if not store.authenticate(device,key):store.audit('device_auth_failed',device);raise HTTPException(401,'Invalid device credentials')
 return device
@app.get('/health')
async def health():return {'status':'ok','service':settings.app_name}
@app.get('/integration/status')
async def status():return service.status()
@app.post('/integration/simulator/publish')
async def publish(reading:TelemetryReading,x_device_id:str|None=Header(default=None),x_device_key:str|None=Header(default=None)):
 did=auth(x_device_id,x_device_key)
 if settings.device_auth_required and reading.device_id!=did:raise HTTPException(403,'Authenticated device does not match payload')
 try:return await service.publish_simulated_reading(reading)
 except Om2mError as e:raise HTTPException(502,str(e)) from e
@app.get('/integration/readings/latest')
async def latest():
 try:
  r=await service.latest_reading()
  if r is None:raise HTTPException(404,'No telemetry reading available yet')
  return r
 except Om2mError as e:raise HTTPException(502,str(e)) from e
@app.post('/integration/commands')
async def command(c:DeviceCommand):
 try:return await service.send_command(c)
 except ValueError as e:raise HTTPException(409,str(e)) from e
 except Om2mError as e:raise HTTPException(502,str(e)) from e
@app.get('/integration/simulator/commands')
async def poll(device_id:str|None=Query(default=None),x_device_id:str|None=Header(default=None),x_device_key:str|None=Header(default=None)):
 did=auth(x_device_id,x_device_key)
 if settings.device_auth_required and device_id!=did:raise HTTPException(403,'Requested device does not match authenticated device')
 try:return {'commands':await service.pending_simulator_commands(did if settings.device_auth_required else device_id)}
 except Om2mError as e:raise HTTPException(502,str(e)) from e
@app.post('/integration/simulator/commands/ack')
async def ack(a:CommandAcknowledgement,x_device_id:str|None=Header(default=None),x_device_key:str|None=Header(default=None)):
 did=auth(x_device_id,x_device_key)
 if settings.device_auth_required and a.device_id!=did:raise HTTPException(403,'Acknowledgement device does not match authenticated device')
 try:return await service.acknowledge_simulator_command(a)
 except KeyError as e:raise HTTPException(404,'Unknown command request_id') from e
 except ValueError as e:raise HTTPException(409,str(e)) from e
 except Om2mError as e:raise HTTPException(502,str(e)) from e
@app.get('/integration/commands/{request_id}')
async def command_status(request_id:str):
 try:
  r=await service.command_status(request_id)
  if r is None:raise HTTPException(404,'Unknown command request_id')
  return r
 except Om2mError as e:raise HTTPException(502,str(e)) from e

