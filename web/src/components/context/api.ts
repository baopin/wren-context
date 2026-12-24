let csrf = '';

export function setCSRF(value:string) {
  csrf = value;
}

export async function api(path:string,method='GET',body?:unknown,signal?:AbortSignal) {
  let response:Response;
  const file=typeof Blob!=='undefined'&&body instanceof Blob;
  try {
    response = await fetch('/api'+path,{
      method, headers:{'Content-Type':file?'application/zip':'application/json','X-CSRF-Token':csrf},
      body:file ? body : body===undefined ? undefined : JSON.stringify(body),
      signal:signal ?? (method === 'GET' ? AbortSignal.timeout(12000) : undefined),
    });
  } catch (err) {
    if (err instanceof Error && (err.name === 'TimeoutError' || err.name === 'AbortError')) {
      throw new Error('服务器未在 12 秒内响应，请重新打开当前页面。');
    }
    throw new Error(method === 'GET' ? '无法连接服务器，请检查服务入口。' :
      '请求连接中断。请检查当前页面的状态，确认提交结果后再操作。');
  }
  const data = await response.json().catch(() => undefined);
  if (!response.ok) {
    const detail = data?.error?.message || data?.detail;
    const fallback = response.status >= 500 ? '应用服务暂不可用（HTTP '+response.status+'）' : '请求失败（HTTP '+response.status+'）';
    throw Object.assign(new Error(typeof detail === 'string' ? detail : fallback),{code:data?.error?.code,status:response.status});
  }
  if (data === undefined) throw new Error('服务器返回了无效响应。');
  return data;
}
