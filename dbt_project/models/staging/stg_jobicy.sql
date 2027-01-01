{#
  Staging for Jobicy (JSON, cursor-paged): one row per job per page fetched.
  Fields confirmed against a real response (Task 8). Salary comes structured, so salary_raw is NULL.
  Jobicy's url is the Jobicy listing page, which their terms require as the apply link.
#}
with fetches as (

    select id as fetch_id, fetched_at, payload
    from {{ source('raw', 'fetches') }}
    where source = 'jobicy'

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
    'jobicy'                                                         as source,
    job ->> 'id'                                                     as source_job_id,
    job ->> 'jobTitle'                                               as title,
    job ->> 'companyName'                                            as company,
    job ->> 'url'                                                    as url,
    job ->> 'jobDescription'                                         as description,
    job ->> 'jobGeo'                                                 as location_raw,
    nullif(job ->> 'pubDate', '')::timestamptz                       as posted_at,
    nullif(job ->> 'expiryDate', '')::timestamptz                    as expires_at,
    null::text                                                       as salary_raw,
    {{ to_numeric("job ->> 'salaryMin'") }}                          as salary_min,
    {{ to_numeric("job ->> 'salaryMax'") }}                          as salary_max,
    nullif(upper(job ->> 'salaryCurrency'), '')                      as salary_currency,
    {{ normalise_salary_period("job ->> 'salaryPeriod'") }}          as salary_period,
    nullif(array_to_string(array(
        select jsonb_array_elements_text(coalesce(job -> 'jobType', '[]'::jsonb))), ', '), '') as job_type,
    array(select jsonb_array_elements_text(coalesce(job -> 'jobIndustry', '[]'::jsonb))) as tags
from jobs
