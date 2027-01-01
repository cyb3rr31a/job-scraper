{#
  Staging for Himalayas (JSON search pages): one row per job per page fetched.
  Fields confirmed against a real response (Task 8).

  location_raw is built from the restrictions, since Himalayas has no free-text location:
    timezoneRestrictions given and UTC+3 (Kenya) not among them -> 'Timezones exclude UTC+3'
        (matches no location alias, so eligibility becomes 'unknown': check it yourself)
    no locationRestrictions                                     -> 'Worldwide'
    otherwise                                                   -> the listed countries
  Their terms require applicationLink, unchanged, as the apply link: that is our url.
  Search results can shift between pages, so a job can appear twice in one page set: keep one per page.
#}
with fetches as (

    select id as fetch_id, fetched_at, payload
    from {{ source('raw', 'fetches') }}
    where source = 'himalayas'

),

jobs as (

    select distinct on (f.fetch_id, j.value ->> 'guid') f.fetch_id, f.fetched_at, j.value as job
    from fetches f
    cross join lateral jsonb_array_elements(coalesce(f.payload -> 'jobs', '[]'::jsonb)) as j(value)
    order by f.fetch_id, j.value ->> 'guid'

)

select
    fetch_id::text || '-' || (job ->> 'guid')                        as observation_key,
    fetch_id,
    fetched_at,
    'himalayas'                                                      as source,
    job ->> 'guid'                                                   as source_job_id,
    job ->> 'title'                                                  as title,
    job ->> 'companyName'                                            as company,
    job ->> 'applicationLink'                                        as url,
    job ->> 'description'                                            as description,
    case
        when jsonb_array_length(coalesce(job -> 'timezoneRestrictions', '[]'::jsonb)) > 0
         and not (job -> 'timezoneRestrictions' @> '[3]'::jsonb)
            then 'Timezones exclude UTC+3'
        when jsonb_array_length(coalesce(job -> 'locationRestrictions', '[]'::jsonb)) = 0
            then 'Worldwide'
        else (
            select string_agg(case jsonb_typeof(r) when 'string' then r #>> '{}' else r ->> 'name' end, ', ')
            from jsonb_array_elements(job -> 'locationRestrictions') as r
        )
    end                                                              as location_raw,
    to_timestamp({{ to_numeric("job ->> 'pubDate'") }})              as posted_at,
    to_timestamp({{ to_numeric("job ->> 'expiryDate'") }})           as expires_at,
    null::text                                                       as salary_raw,
    {{ to_numeric("job ->> 'minSalary'") }}                          as salary_min,
    {{ to_numeric("job ->> 'maxSalary'") }}                          as salary_max,
    nullif(upper(job ->> 'currency'), '')                            as salary_currency,
    -- Himalayas: annual is the default when no period is given
    case when {{ to_numeric("job ->> 'minSalary'") }} is not null or {{ to_numeric("job ->> 'maxSalary'") }} is not null
         then coalesce({{ normalise_salary_period("job ->> 'salaryPeriod'") }}, 'year') end as salary_period,
    job ->> 'employmentType'                                         as job_type,
    array(select jsonb_array_elements_text(coalesce(job -> 'categories', '[]'::jsonb))) as tags
from jobs
