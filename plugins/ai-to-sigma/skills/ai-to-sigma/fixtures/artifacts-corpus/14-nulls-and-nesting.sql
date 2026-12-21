-- dataset storeScores (nulls where a store has no value; stores are synthetic placeholders)
SELECT STORE_NAME AS store, SUM(PROFIT) AS profit, COUNT_IF(IS_RETURN) AS returns, AVG(RATING) AS rating
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
GROUP BY 1 ORDER BY 1;
-- datasets West and East (object keyed by region name)
SELECT REGION, 'Q' || QUARTER(ORDER_DATE) AS quarter, SUM(REVENUE) AS revenue
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
WHERE REGION IN ('West','East') GROUP BY 1, 2 ORDER BY 1, 2;
