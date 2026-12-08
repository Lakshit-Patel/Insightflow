"""Verify existing CSV loader builds a database usable by retail analytics."""
import tempfile, unittest
from pathlib import Path
from insightflow.load_data import load_all_csvs
from insightflow.retail import dashboard

class IngestionTests(unittest.TestCase):
    def test_csv_to_dashboard(self):
        # Small synthetic fixture, not part of real-data benchmark.
        fixtures={
         'olist_orders_dataset.csv':'order_id,customer_id,order_status,order_purchase_timestamp,order_delivered_customer_date,order_estimated_delivery_date\na,c,delivered,2017-01-01,2017-01-03,2017-01-04\n',
         'olist_customers_dataset.csv':'customer_id,customer_unique_id,customer_state\nc,u,SP\n',
         'olist_order_items_dataset.csv':'order_id,product_id,seller_id,price,freight_value\na,p,s,20,5\n',
         'olist_products_dataset.csv':'product_id,product_category_name\np,x\n',
         'olist_sellers_dataset.csv':'seller_id\ns\n',
         'olist_order_payments_dataset.csv':'order_id,payment_value\na,25\n',
         'olist_order_reviews_dataset.csv':'order_id,review_score\na,5\n',
         'olist_geolocation_dataset.csv':'geolocation_zip_code_prefix\n123\n',
         'product_category_name_translation.csv':'product_category_name,product_category_name_english\nx,example\n'}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);db=root/'test.db'
            for filename,data in fixtures.items(): (root/filename).write_text(data,encoding='utf-8')
            self.assertEqual(len(load_all_csvs(root,db)),9)
            d=dashboard(db)
            self.assertEqual(d['kpis']['gmv'],20)
            self.assertEqual(d['kpis']['orders'],1)
            self.assertEqual(d['categories'][0]['category'],'example')
