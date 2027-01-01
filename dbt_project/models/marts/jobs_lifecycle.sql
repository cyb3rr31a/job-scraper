{#
  One row per job: is it still open?

  A job closes for the first of these reasons to happen:
    missed_runs             its source finished closed_after_runs complete runs without it.
                            Only complete runs count (raw.runs where complete): a failed run writes no
                            manifest, and a run that hit max_pages didn't see everything.
                            Not used for status_check_sources (Jobicy), whose feed drops open jobs after 7 days.
    source_reported_closed  a status_check_sources source said 'closed' after we last saw the job.
    expired                 the expiry date the source gave us has passed.
  A job seen again after closing (missed runs or reported closed) is active again.

  visible  false for jobs closed longer ago than hide_closed_after_days (hidden from the dashboard).
  "now" is the run time. Tests override it with the as_of variable.
#}
{% set closed_after = var('closed_after_runs') %}
{% set hide_days = var('hide_closed_after_days') %}
{% set as_of = var('as_of', none) %}
{% set now_sql = "'" ~ as_of ~ "'::timestamptz" if as_of else "now()" %}

with jobs as (

    select
        job_key,
        source,
        min(fetched_at) as first_seen_at,
        max(fetched_at) as last_seen_at,
        count(*)        as times_seen,
        (array_agg(expires_at order by fetched_at desc))[1] as expires_at   -- from the latest observation
    from {{ ref('int_jobs_normalised') }}
    group by job_key, source

),

complete_runs as (

    select source, started_at from {{ source('raw', 'runs') }} where complete

),

missed as (

    -- every complete run of the job's source that started after the job was last seen, numbered in order
    select
        j.job_key,
        r.started_at,
        row_number() over (partition by j.job_key order by r.started_at) as nth_missed
    from jobs j
    join complete_runs r
      on r.source = j.source
     and r.started_at > j.last_seen_at

),

missed_summary as (

    select
        job_key,
        count(*)        as missed_runs,
        min(started_at) as first_missed_at,
        min(started_at) filter (where nth_missed = {{ closed_after }}) as closed_by_missed_at
    from missed
    group by job_key

),

latest_check as (

    select distinct on (job_key) job_key, checked_at, status
    from {{ ref('int_status_checks') }}
    order by job_key, checked_at desc

),

reasons as (

    select
        j.*,
        coalesce(m.missed_runs, 0) as missed_runs,
        m.first_missed_at,
        case when not (j.source = any({{ text_array(var('status_check_sources')) }}))
             then m.closed_by_missed_at end                                  as closed_by_missed_at,
        case when c.status = 'closed' and c.checked_at > j.last_seen_at
             then c.checked_at end                                           as reported_closed_at,
        case when j.expires_at <= {{ now_sql }} then j.expires_at end        as expired_at
    from jobs j
    left join missed_summary m using (job_key)
    left join latest_check c using (job_key)

),

final as (

    select
        *,
        least(closed_by_missed_at, reported_closed_at, expired_at) as closed_at   -- least() ignores NULLs
    from reasons

)

select
    job_key,
    source,
    first_seen_at,
    last_seen_at,
    times_seen,
    missed_runs,
    first_missed_at,
    expires_at,
    case when closed_at is null then 'active' else 'closed' end as status,
    closed_at,
    case
        when closed_at is null                 then null
        when closed_at = expired_at            then 'expired'
        when closed_at = reported_closed_at    then 'source_reported_closed'
        else 'missed_runs'
    end                                                         as close_reason,
    (closed_at is null or closed_at >= {{ now_sql }} - interval '{{ hide_days }} days') as visible
from final
