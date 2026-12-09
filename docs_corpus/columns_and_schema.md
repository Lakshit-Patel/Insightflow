# Columns and Schema

## Customers
customer_id identifies the transaction-specific customer.
customer_unique_id identifies the same customer across orders.

## Orders
order_purchase_timestamp: purchase time.
order_approved_at: payment approval time.
order_delivered_carrier_date: shipment handed to carrier.
order_delivered_customer_date: actual customer delivery.
order_estimated_delivery_date: estimated delivery date
communicated at purchase.

## Order items
price represents the merchandise price.
freight_value represents the item shipping charge.
Total item amount equals price plus freight_value.

## Reviews
review_score uses an integer scale from 1 to 5,
where 1 means lowest and 5 means highest satisfaction.
