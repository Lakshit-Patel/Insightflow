import json, platform, statistics, time, sqlite3
from pathlib import Path
from insightflow.retail import dashboard, DB
def main():
    times=[]
    for _ in range(5):
        t=time.perf_counter(); d=dashboard(); times.append(round((time.perf_counter()-t)*1000,2))
    with sqlite3.connect(DB) as c:
        counts={t:c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ['orders','order_items','customers','products','sellers','order_payments','order_reviews','geolocation','product_category_name_translation']}
        reference=c.execute("SELECT round(sum(price),2) FROM order_items WHERE order_id IN (SELECT order_id FROM orders WHERE order_status='delivered' AND order_purchase_timestamp >= '2016-01-01' AND order_purchase_timestamp < '2019-01-01')").fetchone()[0]
    assert reference==d['kpis']['gmv']
    print(json.dumps(dict(python=platform.python_version(),platform=platform.platform(),samples_ms=times,median_ms=statistics.median(times),row_counts=counts,reference_gmv=reference,metrics=d),indent=2))
if __name__=='__main__': main()
