create table if not exists oil_prices (
    id          bigserial primary key,
    date        date not null,
    brent_usd   numeric,
    wti_usd     numeric,
    _source     text,
    _fetched_at timestamptz,
    _run_id     text,
    inserted_at timestamptz default now(),
    unique (date)
);

create index if not exists idx_oil_prices_date on oil_prices (date desc);


create table if not exists natgas_prices (
    id               bigserial primary key,
    date             date not null,
    natgas_usd_mmbtu numeric,
    _source          text,
    _fetched_at      timestamptz,
    _run_id          text,
    inserted_at      timestamptz default now(),
    unique (date)
);


create table if not exists gulf_imports (
    id          bigserial primary key,
    date        date not null,
    country     text not null,
    imports_mb  numeric,
    _source     text,
    _fetched_at timestamptz,
    _run_id     text,
    inserted_at timestamptz default now(),
    unique (date, country)
);

create index if not exists idx_gulf_imports_country on gulf_imports (country);


create table if not exists gdelt_risk_timeline (
    id            bigserial primary key,
    date          date not null,
    article_count integer,
    avg_tone      numeric,
    risk_signal   numeric,
    _source       text,
    _fetched_at   timestamptz,
    _run_id       text,
    inserted_at   timestamptz default now(),
    unique (date)
);

create index if not exists idx_gdelt_date on gdelt_risk_timeline (date desc);


create table if not exists gdelt_news (
    id          bigserial primary key,
    date        timestamptz,
    title       text,
    url         text,
    domain      text,
    tone        numeric,
    language    text,
    _source     text,
    _fetched_at timestamptz,
    _run_id     text,
    inserted_at timestamptz default now(),
    unique (url)
);

create index if not exists idx_gdelt_news_date on gdelt_news (date desc);


create table if not exists country_indicators (
    id                       bigserial primary key,
    country_code             text not null,
    country_name             text not null,
    year                     integer not null,
    gdp_usd                  numeric,
    gdp_growth_pct           numeric,
    inflation_pct            numeric,
    energy_imports_pct       numeric,
    current_account_pct      numeric,
    oil_rents_pct_gdp        numeric,
    fuel_imports_pct         numeric,
    fuel_exports_pct         numeric,
    hormuz_dependency_score  numeric,
    _source                  text,
    _fetched_at              timestamptz,
    _run_id                  text,
    inserted_at              timestamptz default now(),
    unique (country_code, year)
);

create index if not exists idx_country_indicators_year on country_indicators (year desc);
create index if not exists idx_country_indicators_country on country_indicators (country_code);


create table if not exists fred_indicators (
    id                  bigserial primary key,
    date                date not null,
    brent_price_usd     numeric,
    wti_price_usd       numeric,
    natgas_henry_hub    numeric,
    ppi_crude_petroleum numeric,
    epu_global          numeric,
    epu_us_daily        numeric,
    us_cpi              numeric,
    ppi_all_commodities numeric,
    _source             text,
    _fetched_at         timestamptz,
    _run_id             text,
    inserted_at         timestamptz default now(),
    unique (date)
);

create index if not exists idx_fred_date on fred_indicators (date desc);


create table if not exists hormuz_risk_index (
    id                     bigserial primary key,
    date                   date not null,
    news_component         numeric,
    tone_component          numeric,
    volatility_component    numeric,
    price_dev_component     numeric,
    hri_score                numeric,
    risk_level               text,
    brent_usd                numeric,
    inserted_at              timestamptz default now(),
    unique (date)
);

create index if not exists idx_hri_date on hormuz_risk_index (date desc);


create table if not exists price_model_results (
    id           bigserial primary key,
    run_date     date not null default current_date,
    lag_order    integer,
    n_observations integer,
    results_json jsonb,
    inserted_at  timestamptz default now()
);

create index if not exists idx_price_model_run_date on price_model_results (run_date desc);


create table if not exists newsapi_articles (
    id          bigserial primary key,
    date        timestamptz,
    title       text,
    description text,
    url         text,
    domain      text,
    author      text,
    _source     text,
    _fetched_at timestamptz,
    _run_id     text,
    inserted_at timestamptz default now(),
    unique (url)
);

create index if not exists idx_newsapi_articles_date on newsapi_articles (date desc);


create table if not exists alphavantage_commodities (
    id             bigserial primary key,
    date           date not null,
    wti_usd_av     numeric,
    brent_usd_av   numeric,
    natgas_usd_av  numeric,
    _source        text,
    _fetched_at    timestamptz,
    _run_id        text,
    inserted_at    timestamptz default now(),
    unique (date)
);

create index if not exists idx_av_commodities_date on alphavantage_commodities (date desc);


create table if not exists alphavantage_fx (
    id          bigserial primary key,
    date        date not null,
    usd_jpy     numeric,
    usd_cny     numeric,
    _source     text,
    _fetched_at timestamptz,
    _run_id     text,
    inserted_at timestamptz default now(),
    unique (date)
);

create index if not exists idx_av_fx_date on alphavantage_fx (date desc);


create table if not exists app_users (
    id          uuid primary key default gen_random_uuid(),
    email       text unique not null,
    tier        text not null default 'free',
    api_key     text unique,
    created_at  timestamptz default now()
);


alter table oil_prices              add column if not exists _source text;
alter table oil_prices              add column if not exists _fetched_at timestamptz;
alter table oil_prices              add column if not exists _run_id text;
alter table natgas_prices           add column if not exists _source text;
alter table natgas_prices           add column if not exists _fetched_at timestamptz;
alter table natgas_prices           add column if not exists _run_id text;
alter table gulf_imports            add column if not exists _source text;
alter table gulf_imports            add column if not exists _fetched_at timestamptz;
alter table gulf_imports            add column if not exists _run_id text;
alter table gdelt_risk_timeline     add column if not exists _source text;
alter table gdelt_risk_timeline     add column if not exists _fetched_at timestamptz;
alter table gdelt_risk_timeline     add column if not exists _run_id text;
alter table gdelt_news              add column if not exists _source text;
alter table gdelt_news              add column if not exists _fetched_at timestamptz;
alter table gdelt_news              add column if not exists _run_id text;
alter table country_indicators      add column if not exists _source text;
alter table country_indicators      add column if not exists _fetched_at timestamptz;
alter table country_indicators      add column if not exists _run_id text;
alter table fred_indicators         add column if not exists _source text;
alter table fred_indicators         add column if not exists _fetched_at timestamptz;
alter table fred_indicators         add column if not exists _run_id text;
alter table newsapi_articles        add column if not exists _source text;
alter table newsapi_articles        add column if not exists _fetched_at timestamptz;
alter table newsapi_articles        add column if not exists _run_id text;
alter table alphavantage_commodities add column if not exists _source text;
alter table alphavantage_commodities add column if not exists _fetched_at timestamptz;
alter table alphavantage_commodities add column if not exists _run_id text;
alter table alphavantage_fx         add column if not exists _source text;
alter table alphavantage_fx         add column if not exists _fetched_at timestamptz;
alter table alphavantage_fx         add column if not exists _run_id text;


create or replace view data_lineage_log as
  select 'oil_prices' as table_name, _source, _run_id, max(_fetched_at) as last_fetched_at,
         count(*) as rows_in_latest_run
    from oil_prices where _run_id = (select _run_id from oil_prices order by _fetched_at desc limit 1)
    group by _source, _run_id
  union all
  select 'gdelt_risk_timeline', _source, _run_id, max(_fetched_at), count(*)
    from gdelt_risk_timeline where _run_id = (select _run_id from gdelt_risk_timeline order by _fetched_at desc limit 1)
    group by _source, _run_id
  union all
  select 'country_indicators', _source, _run_id, max(_fetched_at), count(*)
    from country_indicators where _run_id = (select _run_id from country_indicators order by _fetched_at desc limit 1)
    group by _source, _run_id
  union all
  select 'fred_indicators', _source, _run_id, max(_fetched_at), count(*)
    from fred_indicators where _run_id = (select _run_id from fred_indicators order by _fetched_at desc limit 1)
    group by _source, _run_id
  union all
  select 'newsapi_articles', _source, _run_id, max(_fetched_at), count(*)
    from newsapi_articles where _run_id = (select _run_id from newsapi_articles order by _fetched_at desc limit 1)
    group by _source, _run_id
  union all
  select 'alphavantage_commodities', _source, _run_id, max(_fetched_at), count(*)
    from alphavantage_commodities where _run_id = (select _run_id from alphavantage_commodities order by _fetched_at desc limit 1)
    group by _source, _run_id
  union all
  select 'alphavantage_fx', _source, _run_id, max(_fetched_at), count(*)
    from alphavantage_fx where _run_id = (select _run_id from alphavantage_fx order by _fetched_at desc limit 1)
    group by _source, _run_id;


do $$
declare
  t text;
begin
  for t in
    select unnest(array[
      'oil_prices', 'natgas_prices', 'gulf_imports', 'gdelt_risk_timeline', 'gdelt_news',
      'country_indicators', 'fred_indicators', 'newsapi_articles', 'alphavantage_commodities',
      'alphavantage_fx', 'hormuz_risk_index', 'price_model_results'
    ])
  loop
    execute format('alter table %I enable row level security', t);
    execute format('drop policy if exists "Public read access" on %I', t);
    execute format(
      'create policy "Public read access" on %I for select using (true)', t
    );
  end loop;
end $$;

alter table app_users enable row level security;
drop policy if exists "Users read own row" on app_users;
create policy "Users read own row" on app_users
  for select using (auth.uid() = id);
