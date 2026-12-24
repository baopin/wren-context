import re

from fastapi.responses import JSONResponse

_CSV_UPLOAD = re.compile(r"/api/projects/[A-Za-z0-9_-]+/setup/csv/[0-9a-f]{32}")
class BodyLimitMiddleware:
    """Bound actual received bytes, including chunked uploads."""
    def __init__(self,app,max_bytes=10*1024*1024):self.app=app;self.max_bytes=max_bytes
    async def __call__(self,scope,receive,send):
        if scope['type']!='http':return await self.app(scope,receive,send)
        # CSV uploads enforce their own limit while streaming authenticated requests to disk.
        if scope['method']=='PUT' and _CSV_UPLOAD.fullmatch(scope['path']):
            return await self.app(scope,receive,send)
        chunks=[];size=0
        while True:
            message=await receive()
            if message['type']=='http.disconnect':return
            chunk=message.get('body',b'');size+=len(chunk)
            if size>self.max_bytes:
                return await JSONResponse({'error':{'code':'too_large','message':'请求超过 10 MiB'}},413)(scope,receive,send)
            chunks.append(chunk)
            if not message.get('more_body',False):break
        sent=False
        async def replay():
            nonlocal sent
            if not sent:
                sent=True;return {'type':'http.request','body':b''.join(chunks),'more_body':False}
            return await receive()
        await self.app(scope,replay,send)
