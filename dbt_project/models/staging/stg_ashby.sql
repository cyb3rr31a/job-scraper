{#
  Staging for Ashby company boards: one row per job per fetch, for every board source named ashby_<slug>.
  Field names follow Ashby's posting API documentation. Unlisted jobs (isListed = false) are skipped.
  The id falls back to jobUrl in case a response has no id.
  Salary comes from the compensation summary component of type "Salary" (includeCompensation=true).
#}
with boards as (

    select {{ board_source_name('platform', 'slug') }} as source, company
    from {{ ref('company_boards') }}
    where platform = 'ashby'

),

fetches as (

    select id as fetch_id, fetched_at, source, payload
    from {{ source('raw', 'fetches') }}
    where starts_with(source, 'ashby_')

),

jobs as (

    select f.fetch_id, f.fetched_at, f.source, j.value as job,
           coalesce(j.value ->> 'id', j.value ->> 'jobUrl') as job_id
    from fetches f
    cross join lateral jsonb_array_elements(coalesce(f.payload -> 'jobs', '[]'::jsonb)) as j(value)
    where coalesce((j.value ->> 'isListed')::boolean, true)

),

with_salary as (

    select
        j.*,
        (select c from jsonb_array_elements(coalesce(j.job -> 'compensation' -> 'summaryComponents', '[]'::jsonb)) c
         where c ->> 'compensationType' = 'Salary' limit 1) as salary
    from jobs j

)

select
    j.fetch_id::text || '-' || j.job_id                              as observation_key,
    j.fetch_id,
    j.fetched_at,
    j.source,
    j.job_id                                                         as source_job_id,
    j.job ->> 'title'                                                as title,
    b.company,
    j.job ->> 'jobUrl'                                               as url,
    j.job ->> 'descriptionHtml'                                      as description,
    nullif(concat_ws(', ',
        nullif(j.job ->> 'location', ''),
        (select string_agg(s ->> 'location', ', ')
         from jsonb_array_elements(coalesce(j.job -> 'secondaryLocations', '[]'::jsonb)) s),
        nullif(j.job -> 'address' -> 'postalAddress' ->> 'addressCountry', ''),
        case when j.job ->> 'workplaceType' = 'Remote' then 'Remote' end
    ), '')                                                           as location_raw,
    nullif(j.job ->> 'publishedAt', '')::timestamptz                 as posted_at,
    null::timestamptz                                                as expires_at,
    null::text                                                       as salary_raw,
    {{ to_numeric("j.salary ->> 'minValue'") }}                      as salary_min,
    {{ to_numeric("j.salary ->> 'maxValue'") }}                      as salary_max,
    nullif(upper(j.salary ->> 'currencyCode'), '')                   as salary_currency,
    case
        when j.salary ->> 'interval' ilike '%year%'  then 'year'
        when j.salary ->> 'interval' ilike '%month%' then 'month'
        when j.salary ->> 'interval' ilike '%week%'  then 'week'
        when j.salary ->> 'interval' ilike '%hour%'  then 'hour'
    end                                                              as salary_period,
    j.job ->> 'employmentType'                                       as job_type,
    array_remove(array[j.job ->> 'department', j.job ->> 'team'], null) as tags
from with_salary j
left join boards b on b.source = j.source
