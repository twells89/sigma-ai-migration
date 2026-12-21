-- dataset rows (region filter is applied client side, so the dataset is the unfiltered grain)
SELECT REGION AS region, BRAND AS brand, SUM(REVENUE) AS revenue
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
WHERE REGION IN ('West','East') AND BRAND IN ('Samsung','Apple','LG')
GROUP BY 1, 2 ORDER BY 1 DESC, 3 DESC;
