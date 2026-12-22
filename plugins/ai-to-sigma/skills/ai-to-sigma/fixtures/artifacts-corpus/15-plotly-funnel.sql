-- dataset stages (the sample table has no order status or quote stage: PRODUCT_TYPE stands in for stage)
SELECT PRODUCT_TYPE AS stage, COUNT(DISTINCT ORDER_NUMBER) AS count
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
GROUP BY 1;
