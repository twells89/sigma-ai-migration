-- --cols: K,A,N
with t as (select *, PRICE*QUANTITY R, (PRICE-COST)*QUANTITY P, to_date(DATE) DT from RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA),
m as (select max(DT) D from t)
select 'maxdate' K, to_varchar(max(DT)) A, 0::float N from t
union all select 'south_store', A, N from (select STORE_NAME A, sum(R)::float N from t where STORE_REGION='South' group by 1 order by 2 desc limit 5)
union all select 'top_store', A, N from (select STORE_NAME A, sum(R)::float N from t group by 1 order by 2 desc limit 3)
union all select 'midwest_orders', 'x', (count(distinct ORDER_NUMBER))::float from t where STORE_REGION='Midwest'
union all select 'region_rev', STORE_REGION, (sum(R))::float from t where true group by 2
union all select 'sp_margin', 'x', (sum(P)/sum(R)*100)::float from t where PRODUCT_FAMILY='Smart Phones'
union all select 'family_margin', PRODUCT_FAMILY, (sum(P)/sum(R)*100)::float from t where true group by 2
