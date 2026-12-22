-- dataset topBrands (alias the brand column as name and revenue as value)
SELECT BRAND AS name, SUM(PRICE * QUANTITY) AS value
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
GROUP BY 1 ORDER BY 2 DESC LIMIT 5;
