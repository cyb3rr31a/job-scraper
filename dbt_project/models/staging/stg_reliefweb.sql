{#
  Staging for ReliefWeb (JSON, offset-paged): one row per job per page fetched.
  NOT YET VERIFIED against a real response: we have no approved appname yet. The shape below
  follows ReliefWeb's documented list format, {"data": [{"id", "fields": {...}}]}.
  Check it against the first real fetch before relying on it (see docs/sources.md).
#}
with fetches as (

    select id as fetch_id, fetched_at, payload
    from {{ source('raw', 'fetches') }}
    where source = 'reliefweb'

),

jobs as (

    select f.fetch_id, f.fetched_at, d.value ->> 'id' as job_id, d.value -> 'fields' as job
    from fetches f
    cross join lateral jsonb_array_elements(coalesce(f.payload -> 'data', '[]'::jsonb)) as d(value)

)

select
    fetch_id::text || '-' || job_id                                  as observation_key,
    fetch_id,
    fetched_at,
    'reliefweb'                                                      as source,
    job_id                                                           as source_job_id,
    job ->> 'title'                                                  as title,
    (select string_agg(s ->> 'name', ', ') from jsonb_array_elements(coalesce(job -> 'source', '[]'::jsonb)) s) as company,
    job ->> 'url'                                                    as url,
    coalesce(job ->> 'body-html', job ->> 'body')                    as description,
    nullif(concat_ws(', ',
        (select string_agg(c ->> 'name', ', ') from jsonb_array_elements(coalesce(job -> 'city', '[]'::jsonb)) c),
        (select string_agg(c ->> 'name', ', ') from jsonb_array_elements(coalesce(job -> 'country', '[]'::jsonb)) c)
    ), '')                                                           as location_raw,
    nullif(job -> 'date' ->> 'created', '')::timestamptz             as posted_at,
    nullif(job -> 'date' ->> 'closing', '')::timestamptz             as expires_at,
    null::text                                                       as salary_raw,
    null::numeric                                                    as salary_min,
    null::numeric                                                    as salary_max,
    null::text                                                       as salary_currency,
    null::text                                                       as salary_period,
    (select string_agg(t ->> 'name', ', ') from jsonb_array_elements(coalesce(job -> 'type', '[]'::jsonb)) t) as job_type,
    array(select c ->> 'name' from jsonb_array_elements(coalesce(job -> 'career_categories', '[]'::jsonb)) c) as tags
from jobs
