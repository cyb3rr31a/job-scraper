{#
  Every "is this job still open?" answer a source has given us, stacked: job_key, checked_at, status.
  Only Jobicy offers a status endpoint today. A source added here must also be listed in the
  status_check_sources variable, so its lifecycle uses these answers instead of missed runs.
#}
select job_key, checked_at, status
from {{ ref('stg_jobicy_status') }}
