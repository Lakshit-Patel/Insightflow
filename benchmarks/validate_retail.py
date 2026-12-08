"""Independent reconciliation of dashboard KPIs against the supplied database."""
import json, sqlite3
from contextlib import closing
from insightflow.retail import DB, dashboard

def validate():
    with closing(sqlite3.connect(DB)) as c:
        c.row_factory=sqlite3.Row
        checks=[]
        def scalar(sql): return c.execute(sql).fetchone()[0]
        for table,key in [('orders','order_id'),('customers','customer_id'),('products','product_id'),('sellers','seller_id'),('product_category_name_translation','product_category_name')]:
            n=scalar(f'SELECT count(*)-count(DISTINCT {key}) FROM {table}')
            checks.append(dict(check=f'{table} duplicate/null primary IDs',observed=n,expected=0,pass_=n==0))
        for name,sql in [
          ('orphan order items','SELECT count(*) FROM order_items i WHERE NOT EXISTS(SELECT 1 FROM orders o WHERE o.order_id=i.order_id)'),
          ('orphan item products','SELECT count(*) FROM order_items i WHERE NOT EXISTS(SELECT 1 FROM products p WHERE p.product_id=i.product_id)'),
          ('negative/null item prices','SELECT count(*) FROM order_items WHERE price<0 OR price IS NULL'),
          ('duplicate item keys','SELECT count(*) FROM (SELECT order_id,order_item_id FROM order_items GROUP BY 1,2 HAVING count(*)>1)')]:
            n=scalar(sql);checks.append(dict(check=name,observed=n,expected=0,pass_=n==0))
        for state in ('','SP','RJ'):
            d=dashboard(DB,state=state)
            condition="o.order_purchase_timestamp >= '2016-01-01' AND o.order_purchase_timestamp < '2019-01-01' AND (?='' OR c.customer_state=?)"
            base=f'FROM orders o JOIN customers c ON c.customer_id=o.customer_id WHERE {condition}'
            params=(state,state)
            expected=dict(orders=c.execute(f'SELECT count(*) {base}',params).fetchone()[0],
                delivered=c.execute(f"SELECT count(*) {base} AND o.order_status='delivered'",params).fetchone()[0],
                canceled=c.execute(f"SELECT count(*) {base} AND o.order_status='canceled'",params).fetchone()[0],
                customers=c.execute(f'SELECT count(DISTINCT c.customer_unique_id) {base}',params).fetchone()[0],
                gmv=c.execute(f"SELECT round(sum(price),2) FROM order_items WHERE order_id IN (SELECT o.order_id {base} AND o.order_status='delivered')",params).fetchone()[0])
            for k,v in expected.items():
                checks.append(dict(check=f'{state or "all"} {k}',observed=d['kpis'][k],expected=v,pass_=d['kpis'][k]==v))
        return {'checks':checks,'passed':sum(x['pass_'] for x in checks),'total':len(checks)}

if __name__=='__main__':
    result=validate(); print(json.dumps(result,indent=2)); raise SystemExit(result['passed']!=result['total'])
