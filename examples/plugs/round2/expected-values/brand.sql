-- --cols: K,A,N
with t as (select *, PRICE*QUANTITY R, (PRICE-COST)*QUANTITY P, to_date(DATE) DT from RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA),
m as (select max(DT) D from t)
select 'maxdate' K, to_varchar(max(DT)) A, 0::float N from t
union all select 'brand_rev', BRAND, (sum(R))::float from t where true group by 2
