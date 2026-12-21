-- dataset revenueByBrand
SELECT BRAND AS brand, SUM(REVENUE) AS revenue
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
GROUP BY 1 ORDER BY 2 DESC LIMIT 4;
-- dataset unitsByBrand (same four brands)
SELECT BRAND AS brand, SUM(QUANTITY) AS units
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
WHERE BRAND IN ('Samsung','Apple','LG','Sony')
GROUP BY 1 ORDER BY 1;
-- the artifact joins the two on brand client side; the Sigma rebuild joins them in one table element
