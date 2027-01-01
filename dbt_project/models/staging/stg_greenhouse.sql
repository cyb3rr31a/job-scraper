{#
  Staging for Greenhouse company boards: one row per job per fetch, for every board source
  named greenhouse_<slug>. source is the board source, so each company has its own runs and lifecycle.
  content=true descriptions arrive HTML-escaped ("&lt;p&gt;"), so they are unescaped here.
  The company name comes from the company_boards seed (Greenhouse jobs may not carry one).
#}
with boards as (

    select {{ board_source_name('platform', 'slug') }} as source, company
    from {{ ref('company_boards') }}
    where platform = 'greenhouse'

),

fetches as (

    select id as fetch_id, fetched_at, source, payload
    from {{ source('raw', 'fetches') }}
    where starts_with(source, 'greenhouse_')

),

jobs as (

    select f.fetch_id, f.fetched_at, f.source, j.value as job
    from fetches f
    cross join lateral jsonb_array_elements(coalesce(f.payload -> 'jobs', '[]'::jsonb)) as j(value)

)

select
    j.fetch_id::text || '-' || (j.job ->> 'id')                      as observation_key,
    j.fetch_id,
    j.fetched_at,
    j.source,
    j.job ->> 'id'                                                   as source_job_id,
    j.job ->> 'title'                                                as title,
    coalesce(b.company, j.job ->> 'company_name')                    as company,
    j.job ->> 'absolute_url'                                         as url,
    {{ html_unescape("j.job ->> 'content'") }}                       as description,
    j.job -> 'location' ->> 'name'                                   as location_raw,
    coalesce(nullif(j.job ->> 'first_published', '')::timestamptz,
             nullif(j.job ->> 'updated_at', '')::timestamptz)        as posted_at,
    null::timestamptz                                                as expires_at,
    null::text                                                       as salary_raw,
    null::numeric                                                    as salary_min,
    null::numeric                                                    as salary_max,
    null::text                                                       as salary_currency,
    null::text                                                       as salary_period,
    null::text                                                       as job_type,
    array(select d ->> 'name' from jsonb_array_elements(coalesce(j.job -> 'departments', '[]'::jsonb)) d
          where d ->> 'name' is not null)                            as tags
from jobs j
left join boards b on b.source = j.source
