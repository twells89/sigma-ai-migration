-- dataset storeScores (nulls where a store has no value)
-- the table has no return flag or rating: returns = units of one rare family, rating = average price
-- of another family in December 2026; both are null for stores with no such sale
SELECT STORE_NAME AS store, SUM((PRICE - COST) * QUANTITY) AS profit,
       SUM(IFF(PRODUCT_FAMILY = 'Party & Celebration', QUANTITY, NULL)) AS returns,
       AVG(IFF(PRODUCT_FAMILY = 'Refurbished MP3' AND "DATE" >= '2026-12-01', PRICE, NULL)) AS rating
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
GROUP BY 1 ORDER BY 1;
-- datasets West and East (object keyed by region name)
SELECT STORE_REGION AS region, 'Q' || QUARTER("DATE") AS quarter, SUM(PRICE * QUANTITY) AS revenue
FROM RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA
WHERE STORE_REGION IN ('West','East') GROUP BY 1, 2 ORDER BY 1, 2;
