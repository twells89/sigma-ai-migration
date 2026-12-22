-- --cols: K,A,N
with t as (select *, PRICE*QUANTITY R, (PRICE-COST)*QUANTITY P, to_date(DATE) DT from RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA),
m as (select max(DT) D from t)
select 'maxdate' K, to_varchar(max(DT)) A, 0::float N from t
union all select 'cur', 'x', (sum(R))::float from t where DT between dateadd(day,-28,(select D from m)) and dateadd(day,-1,(select D from m))
union all select 'prev', 'x', (sum(R))::float from t where DT between dateadd(day,-56,(select D from m)) and dateadd(day,-29,(select D from m))
union all select 'cur_region', STORE_REGION, (sum(R))::float from t where DT between dateadd(day,-28,(select D from m)) and dateadd(day,-1,(select D from m)) group by 2
union all select 'prev_region', STORE_REGION, (sum(R))::float from t where DT between dateadd(day,-56,(select D from m)) and dateadd(day,-29,(select D from m)) group by 2
