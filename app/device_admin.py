"""Create/rotate/revoke device keys: python -m app.device_admin create DEVICE_ID"""
import argparse
from app.config import get_settings
from app.store import StateStore
p=argparse.ArgumentParser();p.add_argument('action',choices=['create','rotate','revoke']);p.add_argument('device_id');a=p.parse_args()
s=StateStore(get_settings().state_db_path)
if a.action in ('create','rotate'):
 kid,key=s.issue_key(a.device_id);print(f'Device: {a.device_id}\nKey ID: {kid}\nCopy this key now; it is shown once:\n{key}')
else:print('Revoked keys:',s.revoke_keys(a.device_id))
