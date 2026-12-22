-- dataset rows (region filter is applied client side, so the dataset is the unfiltered grain)
SELECT STORE_REGION AS region, BRAND AS brand, SUM(PRICE * QUANTITY) AS revenue
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
WHERE STORE_REGION IN ('West','East') AND BRAND IN ('Samsung','Apple','LG')
GROUP BY 1, 2 ORDER BY 1 DESC, 3 DESC;
