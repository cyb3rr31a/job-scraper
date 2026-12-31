{#
  SCD type 2 history: one row per job version.
  A new version starts whenever a job's content_hash differs from its previous observation.
  Recomputed from every observation, so it is deterministic and safe to rebuild.
  Caveat: it depends on raw.fetches keeping its rows (see the pruning design in Task 6).

  valid_from    first fetch where this version was seen
  valid_to      first fetch of the next version (NULL for the current version)
  last_seen_at  last fetch where this version was seen
#}
with observations as (

    select * from {{ ref('int_jobs_normalised') }}

),

flagged as (

    select
        *,
        case
            when lag(content_hash) over (partition by job_key order by fetched_at) is distinct from content_hash
            then 1 else 0
        end as is_change   -- 1 on the first observation, and whenever the hash differs from the previous one
    from observations

),

numbered as (

    select
        *,
        sum(is_change) over (partition by job_key order by fetched_at) as version_no
    from flagged

),

versioned as (

    select
        *,
        min(fetched_at) over (partition by job_key, version_no) as valid_from,
        max(fetched_at) over (partition by job_key, version_no) as last_seen_at,
        count(*)        over (partition by job_key, version_no) as observations,
        row_number()    over (partition by job_key, version_no order by fetched_at) as rn
    from numbered

),

first_per_version as (

    select * from versioned where rn = 1

)

select
    job_key || '#' || version_no                                as version_key,
    job_key,
    version_no,
    content_hash,
    valid_from,
    lead(valid_from) over (partition by job_key order by version_no) as valid_to,
    lead(valid_from) over (partition by job_key order by version_no) is null as is_current,
    last_seen_at,
    observations,
    source,
    source_job_id,
    title,
    company,
    url,
    description,
    location,
    posted_at,
    salary_raw,
    salary_min,
    salary_max,
    salary_currency,
    salary_period,
    job_type,
    tags
from first_per_version
