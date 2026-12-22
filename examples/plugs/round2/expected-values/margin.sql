-- --cols: K,A,N
with t as (select *, PRICE*QUANTITY R, (PRICE-COST)*QUANTITY P, to_date(DATE) DT from RETAIL.PLUGS_ELECTRONICS.PLUGS_ELECTRONICS_HANDS_ON_LAB_DATA),
m as (select max(DT) D from t)
select 'maxdate' K, to_varchar(max(DT)) A, 0::float N from t
union all select 'apple_margin', 'x', (sum(P)/sum(R)*100)::float from t where BRAND='Apple'
union all select 'apple_rev', 'x', (sum(R))::float from t where BRAND='Apple'
union all select 'apple_profit', 'x', (sum(P))::float from t where BRAND='Apple'
union all select 'm1_margin', 'x', (sum(P)/sum(R)*100)::float from t where date_trunc(month,DT)=dateadd(month,-1,date_trunc(month,(select D from m)))
union all select 'm1_rev', 'x', (sum(R))::float from t where date_trunc(month,DT)=dateadd(month,-1,date_trunc(month,(select D from m)))
union all select 'm1_profit', 'x', (sum(P))::float from t where date_trunc(month,DT)=dateadd(month,-1,date_trunc(month,(select D from m)))
union all select 'm2_margin', 'x', (sum(P)/sum(R)*100)::float from t where date_trunc(month,DT)=dateadd(month,-2,date_trunc(month,(select D from m)))
union all select 'm2_rev', 'x', (sum(R))::float from t where date_trunc(month,DT)=dateadd(month,-2,date_trunc(month,(select D from m)))
union all select 'm2_profit', 'x', (sum(P))::float from t where date_trunc(month,DT)=dateadd(month,-2,date_trunc(month,(select D from m)))
