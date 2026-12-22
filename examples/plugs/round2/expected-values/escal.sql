-- --cols: K,A,N
with t as (select *, PRICE*QUANTITY R, (PRICE-COST)*QUANTITY P, to_date(DATE) DT from RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA),
m as (select max(DT) D from t)
select 'maxdate' K, to_varchar(max(DT)) A, 0::float N from t
union all select 'low_margin', A, N from (select STORE_NAME A, (sum(P)/sum(R)*100)::float N from t where DT between dateadd(day,-90,(select D from m)) and dateadd(day,-1,(select D from m)) group by 1 order by 2 limit 5)
union all select 'top_orders', A, N from (select STORE_NAME A, count(distinct ORDER_NUMBER)::float N from t where DT between dateadd(day,-7,(select D from m)) and dateadd(day,-1,(select D from m)) group by 1 order by 2 desc limit 15)
