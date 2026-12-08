"""Read-only, deterministic Olist retail analytics. Grain: orders or order items."""
import sqlite3
from pathlib import Path
from datetime import date
import os
from contextlib import closing

DB = Path(__file__).resolve().parents[1] / os.getenv("DATABASE_PATH", "insightflow.db")

def dashboard(db=DB, start="2016-01-01", end="2019-01-01", state=""):
    date.fromisoformat(start); date.fromisoformat(end)
    if start >= end: raise ValueError("Start must precede end")
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro", uri=True)) as c:
        c.row_factory = sqlite3.Row
        c.execute("""CREATE TEMP TABLE scoped AS
          SELECT o.*, c.customer_state, c.customer_unique_id
          FROM orders o LEFT JOIN customers c ON c.customer_id=o.customer_id
          WHERE o.order_purchase_timestamp>=? AND o.order_purchase_timestamp<?
          AND (?='' OR c.customer_state=?)""", (start,end,state,state))
        c.execute("CREATE INDEX temp.scoped_order ON scoped(order_id)")
        c.execute("""CREATE TEMP TABLE items AS
          SELECT i.*, s.order_purchase_timestamp, s.customer_state
          FROM order_items i JOIN scoped s USING(order_id)
          WHERE s.order_status='delivered'""")
        def q(sql): return [dict(r) for r in c.execute(sql)]
        k = q("""SELECT count(*) orders,
          count(DISTINCT customer_unique_id) customers,
          coalesce(sum(order_status='delivered'),0) delivered,
          coalesce(sum(order_status='canceled'),0) canceled,
          sum(order_status='delivered' AND order_delivered_customer_date>order_estimated_delivery_date) late,
          sum(order_status='delivered' AND order_delivered_customer_date IS NOT NULL AND order_estimated_delivery_date IS NOT NULL) delivery_observed
          FROM scoped""")[0]
        k.update(q("""SELECT coalesce(round(sum(price),2),0) gmv,
             count(*) items, count(DISTINCT product_id) products, count(DISTINCT seller_id) sellers,
             coalesce(round(sum(freight_value),2),0) freight,
             round(sum(price)/nullif(count(DISTINCT order_id),0),2) aov
             FROM items""")[0])
        k["late_rate"] = round(100*(k["late"] or 0)/k["delivery_observed"],2) if k["delivery_observed"] else None
        k["cancel_rate"] = round(100*(k["canceled"] or 0)/k["orders"],2) if k["orders"] else None
        monthly=q("""SELECT substr(order_purchase_timestamp,1,7) month, round(sum(price),2) gmv,
                 count(DISTINCT order_id) orders FROM items GROUP BY month ORDER BY month""")
        categories=q("""SELECT coalesce(t.product_category_name_english,p.product_category_name,'unknown') category,
              round(sum(i.price),2) gmv,count(*) items FROM items i LEFT JOIN products p USING(product_id)
              LEFT JOIN product_category_name_translation t USING(product_category_name)
              GROUP BY category ORDER BY gmv DESC LIMIT 10""")
        states=q("""SELECT customer_state state, count(*) orders,
              coalesce(sum(order_status='delivered'),0) delivered, coalesce(sum(order_status='canceled'),0) canceled
              FROM scoped GROUP BY state ORDER BY orders DESC""")
        quality=q("""SELECT count(*) orders, count(*)-count(DISTINCT order_id) duplicate_order_ids,
               sum(customer_unique_id IS NULL) missing_customer,
               sum(order_status='delivered' AND order_delivered_customer_date IS NULL) missing_delivery,
               sum(order_status='delivered' AND order_estimated_delivery_date IS NULL) missing_estimate
               FROM scoped""")[0]
        insights=[]
        if categories and k['gmv']:
            x=categories[0]; insights.append(f"Top category: {x['category']} contributes {100*x['gmv']/k['gmv']:.1f}% of delivered merchandise value. Investigate assortment concentration.")
        if k['late_rate'] is not None: insights.append(f"{k['late_rate']:.2f}% of delivered orders with both timestamps arrived late ({k['late']} orders). Investigate fulfilment bottlenecks.")
        if k['cancel_rate'] is not None: insights.append(f"{k['cancel_rate']:.2f}% of scoped orders were canceled. Review cancellation reasons before taking action.")
        return dict(kpis=k,monthly=monthly,categories=categories,states=states,quality=quality,insights=insights,filters=dict(start=start,end_exclusive=end,state=state),source="Olist Brazilian e-commerce; BRL; historical transaction data")
