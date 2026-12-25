import secrets
import os,tempfile
os.environ['WREN_UI_DATA']=tempfile.mkdtemp(prefix='wren-ui-acceptance-')
os.environ['WREN_UI_ADMIN_PASSWORD']=secrets.token_urlsafe(24)

os.environ['NO_PROXY']='127.0.0.1,localhost,::1'
