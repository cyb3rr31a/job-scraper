{#
  The current version of every job that is in scope, with its lifecycle and classification.
  This is the base for the ranking mart and the dashboard.

  Kept:     role_family is a Data or AI family (jobs classified 'other' are dropped here),
            and the job is visible (not closed longer than hide_closed_after_days ago).
  Included: closed jobs that are still visible, so the dashboard can show or hide them via status.
  Not filtered by eligibility on purpose: the dashboard filters on it, and 'unknown' jobs are worth a look.
#}
select
    h.job_key,
    h.version_key,
    h.source,
    h.source_job_id,
    h.title,
    h.company,
    h.url,
    h.description,
    h.location,
    h.posted_at,
    h.salary_raw,
    h.salary_min,
    h.salary_max,
    h.salary_currency,
    h.salary_period,
    h.job_type,
    h.tags,
    h.valid_from  as version_started_at,
    c.role_family,
    c.seniority,
    c.country,
    c.is_remote,
    c.eligibility,
    c.eligibility_reason,
    l.status,
    l.close_reason,
    l.expires_at,
    l.first_seen_at,
    l.last_seen_at,
    l.missed_runs,
    l.closed_at
from {{ ref('jobs_history') }} h
join {{ ref('int_versions_classified') }} c on c.version_key = h.version_key
join {{ ref('jobs_lifecycle') }} l on l.job_key = h.job_key
where h.is_current
  and c.role_family <> 'other'
  and l.visible
