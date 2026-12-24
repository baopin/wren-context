from server import storage as S,projects as P,runtime as R
import json
S.init()
p=next(p for p in S.objects('project') if p['name']=='销售演示（合成数据）')
r=R.query(P.path_for(p['id'],p['active_release_id']),p['data_source'],S.secret('conn:'+p['id']),'SELECT region,SUM(valid_sales) AS sales FROM Orders GROUP BY region ORDER BY region')
assert r['rows']==[['华东','90'],['华南','200']] or r['rows']==[['华东','90.00'],['华南','200.00']]
print(json.dumps({'status':'passed','rows':r['rows']},ensure_ascii=False))
