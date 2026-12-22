-- --cols: K,A,N
with t as (select *, PRICE*QUANTITY R, (PRICE-COST)*QUANTITY P, to_date(DATE) DT from RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA),
m as (select max(DT) D from t)
select 'maxdate' K, to_varchar(max(DT)) A, 0::float N from t
union all select 'cust30', 'x', (count(distinct CUST_KEY))::float from t where DT between dateadd(day,-30,(select D from m)) and dateadd(day,-1,(select D from m))
union all select 'mw_aov', 'x', (sum(R)/count(distinct ORDER_NUMBER))::float from t where STORE_REGION='Midwest'
