-- dataset brandEconomics (all brands in the artifact; margin and the top-5 cut are computed client side)
SELECT BRAND AS brand, SUM(PRICE * QUANTITY) AS revenue, SUM(COST * QUANTITY) AS cost
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
WHERE BRAND IN ('Samsung','Apple','Percussion','LG','Sony','Bose®','JBL')
GROUP BY 1 ORDER BY 2 DESC;
-- derived in the artifact: margin = (revenue - cost) / revenue; topFive = 5 largest by revenue
