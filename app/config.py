from functools import lru_cache
from pydantic_settings import BaseSettings,SettingsConfigDict
class Settings(BaseSettings):
 model_config=SettingsConfigDict(env_file='.env',env_file_encoding='utf-8',extra='ignore')
 app_name:str='FlowSense oneM2M Integration';app_env:str='development'
 onem2m_mode:str='simulator';onem2m_base_url:str='https://localhost:8443';onem2m_originator:str='CFlowsense';onem2m_app_originator:str='CAE199350013';onem2m_simulator_originator:str='CAE936383615';onem2m_cse_base:str='/~/in-cse'
 onem2m_telemetry_container:str='FlowsenseTelemetry';onem2m_command_container:str='FlowsenseCommands';onem2m_acknowledgement_container:str='FlowsenseAcknowledgements'
 onem2m_content_type:str='application/json';onem2m_username:str='';onem2m_password:str='';onem2m_tls_ca_cert:str='security/certs/caddy-root.crt'
 simulator_base_url:str='http://127.0.0.1:8090';flowsense_backend_base_url:str=''
 state_db_path:str='state/flowsense.sqlite3';device_auth_required:bool=True;simulator_device_id:str='sim-meter-01'
@lru_cache
def get_settings():return Settings()

