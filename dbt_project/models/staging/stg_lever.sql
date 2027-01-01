{#
  Staging for Lever company boards (a JSON array of postings): one row per job per fetch, for every
  board source named lever_<slug>. Field names follow Lever's postings API documentation.
  description = opening + lists (requirements, benefits...) + closing, so skills in any section are found later.
  createdAt is in milliseconds. A remote workplaceType adds "Remote" to the location.
#}
with boards as (

    select {{ board_source_name('platform', 'slug') }} as source, company
    from {{ ref('company_boards') }}
    where platform = 'lever'

),

fetches as (

    select id as fetch_id, fetched_at, source, payload
    from {{ source('raw', 'fetches') }}
    where starts_with(source, 'lever_')

),

jobs as (

    select f.fetch_id, f.fetched_at, f.source, j.value as job
    from fetches f
    cross join lateral jsonb_array_elements(
        case when jsonb_typeof(f.payload) = 'array' then f.payload else '[]'::jsonb end
    ) as j(value)

)

select
    j.fetch_id::text || '-' || (j.job ->> 'id')                      as observation_key,
    j.fetch_id,
    j.fetched_at,
    j.source,
    j.job ->> 'id'                                                   as source_job_id,
    j.job ->> 'text'                                                 as title,
    b.company,
    j.job ->> 'hostedUrl'                                            as url,
    nullif(concat_ws(' ',
        j.job ->> 'description',
        (select string_agg(concat_ws(' ', l ->> 'text', l ->> 'content'), ' ')
         from jsonb_array_elements(coalesce(j.job -> 'lists', '[]'::jsonb)) l),
        j.job ->> 'additional'
    ), '')                                                           as description,
    nullif(concat_ws(', ',
        coalesce(
            nullif(array_to_string(array(select jsonb_array_elements_text(
                coalesce(j.job -> 'categories' -> 'allLocations', '[]'::jsonb))), ', '), ''),
            j.job -> 'categories' ->> 'location'),
        case when lower(j.job ->> 'workplaceType') = 'remote' then 'Remote' end
    ), '')                                                           as location_raw,
    to_timestamp({{ to_numeric("j.job ->> 'createdAt'") }} / 1000)   as posted_at,
    null::timestamptz                                                as expires_at,
    null::text                                                       as salary_raw,
    {{ to_numeric("j.job -> 'salaryRange' ->> 'min'") }}             as salary_min,
    {{ to_numeric("j.job -> 'salaryRange' ->> 'max'") }}             as salary_max,
    nullif(upper(j.job -> 'salaryRange' ->> 'currency'), '')         as salary_currency,
    case
        when j.job -> 'salaryRange' ->> 'interval' ilike '%year%'  then 'year'
        when j.job -> 'salaryRange' ->> 'interval' ilike '%month%' then 'month'
        when j.job -> 'salaryRange' ->> 'interval' ilike '%week%'  then 'week'
        when j.job -> 'salaryRange' ->> 'interval' ilike '%hour%'  then 'hour'
    end                                                              as salary_period,
    j.job -> 'categories' ->> 'commitment'                           as job_type,
    array_remove(array[j.job -> 'categories' ->> 'team', j.job -> 'categories' ->> 'department'], null) as tags
from jobs j
left join boards b on b.source = j.source
