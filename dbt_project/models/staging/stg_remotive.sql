{#
  Staging for Remotive: one row per job per fetch.
  Only renames, casts and unnests here. Cleaning, hashing and dedup come in later models.
  The same job appears once for every fetch that contained it, which is what later lets us
  detect changes and when a job disappears.
#}
with fetches as (

    select id as fetch_id, fetched_at, payload
    from {{ source('raw', 'fetches') }}
    where source = 'remotive'

),

jobs as (

    -- one output row per element of the payload's "jobs" array
    select f.fetch_id, f.fetched_at, j.value as job
    from fetches f
    cross join lateral jsonb_array_elements(f.payload -> 'jobs') as j(value)

)

select
    fetch_id::text || '-' || (job ->> 'id')                 as observation_key,
    fetch_id,
    fetched_at,
    'remotive'                                              as source,
    job ->> 'id'                                            as source_job_id,
    job ->> 'title'                                         as title,
    job ->> 'company_name'                                  as company,
    job ->> 'url'                                           as url,
    job ->> 'description'                                   as description,    -- still HTML
    job ->> 'candidate_required_location'                   as location_raw,
    -- Remotive sends no timezone; we assume UTC
    ((job ->> 'publication_date')::timestamp at time zone 'UTC') as posted_at,
    null::timestamptz                                       as expires_at,     -- Remotive sends no expiry
    nullif(job ->> 'salary', '')                            as salary_raw,     -- free text, parsed later
    null::numeric                                           as salary_min,
    null::numeric                                           as salary_max,
    null::text                                              as salary_currency,
    null::text                                              as salary_period,
    job ->> 'job_type'                                      as job_type,
    job ->> 'category'                                      as category,
    array(select jsonb_array_elements_text(coalesce(job -> 'tags', '[]'::jsonb))) as tags
from jobs
