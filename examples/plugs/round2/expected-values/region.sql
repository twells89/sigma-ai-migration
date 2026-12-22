-- --cols: K,A,N
with t as (select *, PRICE*QUANTITY R, (PRICE-COST)*QUANTITY P, to_date(DATE) DT from RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA),
m as (select max(DT) D from t)
select 'maxdate' K, to_varchar(max(DT)) A, 0::float N from t
union all select 'rps', STORE_REGION, (sum(R)/count(distinct STORE_KEY))::float from t where true group by 2
union all select 'east_brand', BRAND, (sum(R))::float from t where DT between dateadd(day,-90,(select D from m)) and dateadd(day,-1,(select D from m)) and STORE_REGION='East' group by 2
