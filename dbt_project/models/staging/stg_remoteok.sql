{#
  Staging for Remote OK (one JSON array): one row per job per fetch.
  Fields confirmed against a real response (Task 8). The first array element is a legal notice,
  not a job: only elements with an id are jobs. Salaries of 0 mean "not given"; amounts are USD per year.
#}
with fetches as (

    select id as fetch_id, fetched_at, payload
    from {{ source('raw', 'fetches') }}
    where source = 'remoteok'

),

jobs as (

    select f.fetch_id, f.fetched_at, j.value as job
    from fetches f
    cross join lateral jsonb_array_elements(
        case when jsonb_typeof(f.payload) = 'array' then f.payload else '[]'::jsonb end
    ) as j(value)
    where j.value ? 'id'

)

select
    fetch_id::text || '-' || (job ->> 'id')                          as observation_key,
    fetch_id,
    fetched_at,
    'remoteok'                                                       as source,
    job ->> 'id'                                                     as source_job_id,
    job ->> 'position'                                               as title,
    job ->> 'company'                                                as company,
    job ->> 'url'                                                    as url,
    job ->> 'description'                                            as description,
    nullif(job ->> 'location', '')                                   as location_raw,
    nullif(job ->> 'date', '')::timestamptz                          as posted_at,
    null::timestamptz                                                as expires_at,
    null::text                                                       as salary_raw,
    {{ to_numeric("job ->> 'salary_min'") }}                         as salary_min,
    {{ to_numeric("job ->> 'salary_max'") }}                         as salary_max,
    case when {{ to_numeric("job ->> 'salary_min'") }} is not null
           or {{ to_numeric("job ->> 'salary_max'") }} is not null then 'USD' end as salary_currency,
    case when {{ to_numeric("job ->> 'salary_min'") }} is not null
           or {{ to_numeric("job ->> 'salary_max'") }} is not null then 'year' end as salary_period,
    null::text                                                       as job_type,
    array(select jsonb_array_elements_text(coalesce(job -> 'tags', '[]'::jsonb))) as tags
from jobs
