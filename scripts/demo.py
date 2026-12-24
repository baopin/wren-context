"""Create a small independent synthetic demo. Does not read any other project."""
from server import storage as S,projects as P
import duckdb
S.init()
if any(p['name']=='销售演示（合成数据）' for p in S.objects('project')):raise SystemExit('Demo already exists')
p=P.create('销售演示（合成数据）','duckdb','bootstrap');pid=p['id'];P.configure(pid,{})
d=S.DATA/'projects'/pid/'database';d.mkdir(parents=True,exist_ok=True)
with duckdb.connect(str(d/'fixture.duckdb')) as db:
 db.execute('CREATE TABLE raw_customers(customer_id INTEGER,customer_name VARCHAR,region VARCHAR)')
 db.execute("INSERT INTO raw_customers VALUES (1,'甲客户','华东'),(2,'乙客户','华南')")
 db.execute('CREATE TABLE raw_orders(order_id INTEGER,customer_id INTEGER,amount DECIMAL(18,2),refund_amount DECIMAL(18,2),status VARCHAR)')
 db.execute("INSERT INTO raw_orders VALUES (1,1,100,10,'paid'),(2,2,200,0,'paid'),(3,1,50,0,'cancelled')")
root=P.path_for(pid)
P.save_yaml(root/'models/Customers/metadata.yml',{'name':'Customers','primary_key':'customer_id','table_reference':{'catalog':'fixture','schema':'main','table':'raw_customers'},'columns':[{'name':'customer_id','type':'integer'},{'name':'customer_name','type':'varchar'},{'name':'region','type':'varchar'}]})
P.save_yaml(root/'models/Orders/metadata.yml',{'name':'Orders','primary_key':'order_id','table_reference':{'catalog':'fixture','schema':'main','table':'raw_orders'},'columns':[{'name':'order_id','type':'integer'},{'name':'customer_id','type':'integer'},{'name':'amount','type':'decimal'},{'name':'refund_amount','type':'decimal'},{'name':'status','type':'varchar'},{'name':'customer','type':'Customers','relationship':'OrderCustomer'},{'name':'valid_sales','type':'decimal','is_calculated':True,'expression':"CASE WHEN status = 'paid' THEN amount-refund_amount ELSE 0 END"},{'name':'region','type':'varchar','is_calculated':True,'expression':'customer.region'}]})
P.save_yaml(root/'relationships.yml',{'relationships':[{'name':'OrderCustomer','models':['Orders','Customers'],'join_type':'MANY_TO_ONE','condition':'Orders.customer_id = Customers.customer_id'}]})
S.atomic(root/'knowledge/rules/sales.md','# 有效销售额\n仅统计已支付订单，扣除退款金额。')
P.publish(pid,P.revision(pid),'bootstrap');print('Demo ready:',pid)
