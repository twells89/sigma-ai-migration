-- --cols: K,A,N
with t as (select *, PRICE*QUANTITY R, (PRICE-COST)*QUANTITY P, to_date(DATE) DT from RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA),
m as (select max(DT) D from t)
select 'maxdate' K, to_varchar(max(DT)) A, 0::float N from t
union all select 'cur_rev', 'x', (sum(R))::float from t where DT between dateadd(day,-7,(select D from m)) and dateadd(day,-1,(select D from m))
union all select 'prev_rev', 'x', (sum(R))::float from t where DT between dateadd(day,-14,(select D from m)) and dateadd(day,-8,(select D from m))
union all select 'cur_orders', 'x', (count(distinct ORDER_NUMBER))::float from t where DT between dateadd(day,-7,(select D from m)) and dateadd(day,-1,(select D from m))
union all select 'cur_region', STORE_REGION, (sum(R))::float from t where DT between dateadd(day,-7,(select D from m)) and dateadd(day,-1,(select D from m)) group by 2
union all select 'fam_cur', PRODUCT_FAMILY, (sum(R))::float from t where DT between dateadd(day,-7,(select D from m)) and dateadd(day,-1,(select D from m)) group by 2
union all select 'fam_prev', PRODUCT_FAMILY, (sum(R))::float from t where DT between dateadd(day,-14,(select D from m)) and dateadd(day,-8,(select D from m)) group by 2
