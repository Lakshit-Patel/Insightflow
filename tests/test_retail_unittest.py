import sqlite3, tempfile, unittest
from pathlib import Path
from insightflow.retail import dashboard
class RetailTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Path(self.tmp.name)/"db.sqlite"
        with sqlite3.connect(self.db) as c:
            c.executescript("""
            CREATE TABLE orders(order_id,customer_id,order_status,order_purchase_timestamp,order_delivered_customer_date,order_estimated_delivery_date);
            CREATE TABLE customers(customer_id,customer_unique_id,customer_state);
            CREATE TABLE order_items(order_id,product_id,seller_id,price REAL,freight_value REAL);
            CREATE TABLE products(product_id,product_category_name);
            CREATE TABLE product_category_name_translation(product_category_name,product_category_name_english);
            INSERT INTO customers VALUES ('c1','u1','SP'),('c2','u2','RJ');
            INSERT INTO orders VALUES ('a','c1','delivered','2017-01-01','2017-01-05','2017-01-04'),('b','c2','canceled','2017-01-02',NULL,NULL);
            INSERT INTO order_items VALUES ('a','p1','s1',100,10),('a','p2','s1',50,5),('b','p1','s1',900,20);
            INSERT INTO products VALUES ('p1','x'),('p2','x');
            INSERT INTO product_category_name_translation VALUES ('x','category');
            """)
    def tearDown(self): self.tmp.cleanup()
    def test_grain(self):
        d=dashboard(self.db); self.assertEqual(d['kpis']['orders'],2); self.assertEqual(d['kpis']['gmv'],150); self.assertEqual(d['kpis']['aov'],150)
    def test_rates(self):
        k=dashboard(self.db)['kpis']; self.assertEqual(k['late_rate'],100); self.assertEqual(k['cancel_rate'],50)
    def test_filter(self): self.assertEqual(dashboard(self.db,state='RJ')['kpis']['gmv'],0)
    def test_exclusive(self): self.assertEqual(dashboard(self.db,end='2017-01-02')['kpis']['orders'],1)
    def test_invalid(self):
        with self.assertRaises(ValueError): dashboard(self.db,start='2020-01-01')
    def test_empty(self): self.assertIsNone(dashboard(self.db,state="NONE")['kpis']['late_rate'])
    def test_parameterization(self): self.assertEqual(dashboard(self.db,state="' OR 1=1 --")['kpis']['orders'],0)
    def test_month_category_reconcile(self):
        d=dashboard(self.db); self.assertEqual(sum(x['gmv'] for x in d['monthly']),d['kpis']['gmv']);self.assertEqual(d['categories'][0]['gmv'],150)
