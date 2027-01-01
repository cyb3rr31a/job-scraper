{#
  Staging for Jooble (JSON, POST search): one row per job per page fetched.
  Shape follows Jooble's REST API documentation example (Task 8). NOT YET VERIFIED against
  a real Kenya response: we have no key yet.
  salary is free text such as "17,600 UAH"; the shared parser only reads $, € and £ ranges,
  so most Jooble salaries stay in salary_raw only.
  updated has no timezone; we assume UTC.
#}
with fetches as (

    select id as fetch_id, fetched_at, payload
    from {{ source('raw', 'fetches') }}
    where source = 'jooble'

),

jobs as (

    select f.fetch_id, f.fetched_at, j.value as job
    from fetches f
    cross join lateral jsonb_array_elements(coalesce(f.payload -> 'jobs', '[]'::jsonb)) as j(value)

)

select
    fetch_id::text || '-' || (job ->> 'id')                          as observation_key,
    fetch_id,
    fetched_at,
    'jooble'                                                         as source,
    job ->> 'id'                                                     as source_job_id,
    job ->> 'title'                                                  as title,
    job ->> 'company'                                                as company,
    job ->> 'link'                                                   as url,
    job ->> 'snippet'                                                as description,
    nullif(job ->> 'location', '')                                   as location_raw,
    (nullif(job ->> 'updated', '')::timestamp at time zone 'UTC')    as posted_at,
    null::timestamptz                                                as expires_at,
    nullif(job ->> 'salary', '')                                     as salary_raw,
    null::numeric                                                    as salary_min,
    null::numeric                                                    as salary_max,
    null::text                                                       as salary_currency,
    null::text                                                       as salary_period,
    nullif(job ->> 'type', '')                                       as job_type,
    array[]::text[]                                                  as tags
from jobs
