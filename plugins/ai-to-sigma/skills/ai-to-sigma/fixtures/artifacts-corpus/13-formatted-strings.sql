-- dataset regionMargins (the artifact stores display strings; compare against the raw numbers)
SELECT REGION AS region, SUM(REVENUE) AS revenue, SUM(PROFIT) / SUM(REVENUE) * 100 AS margin
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
GROUP BY 1 ORDER BY 2 DESC;
