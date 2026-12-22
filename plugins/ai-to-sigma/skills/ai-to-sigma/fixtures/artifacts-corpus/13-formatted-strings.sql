-- dataset regionMargins (the artifact stores display strings; compare against the raw numbers)
SELECT STORE_REGION AS region, SUM(PRICE * QUANTITY) AS revenue, SUM((PRICE - COST) * QUANTITY) / SUM(PRICE * QUANTITY) * 100 AS margin
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
GROUP BY 1 ORDER BY 2 DESC;
