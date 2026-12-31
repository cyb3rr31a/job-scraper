{#
  Every source's staging model, reduced to one common set of columns and stacked.
  Adding a source later = add one more select below. Nothing downstream changes.
#}
select
    observation_key,
    fetch_id,
    fetched_at,
    source,
    source_job_id,
    title,
    company,
    url,
    description,
    location_raw,
    posted_at,
    salary_raw,
    job_type,
    tags
from {{ ref('stg_remotive') }}
