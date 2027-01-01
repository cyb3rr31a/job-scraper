{#
  Jobicy status checks: one row per job id per check.
  status is 'active', 'closed' or 'unknown'. Only 'closed' closes a job; Jobicy says 'unknown'
  must not be treated as confirmed closed.
#}
select
    'jobicy:' || (s.value ->> 'id')     as job_key,
    f.fetched_at                        as checked_at,
    lower(s.value ->> 'status')         as status
from {{ source('raw', 'fetches') }} f
cross join lateral jsonb_array_elements(coalesce(f.payload -> 'jobs', '[]'::jsonb)) as s(value)
where f.source = 'jobicy_status'
