-- dataset stages (placeholder: the sample table has no quote stage; re-map before the live check)
SELECT ORDER_STATUS AS stage, COUNT(DISTINCT ORDER_NUMBER) AS count
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
GROUP BY 1;
