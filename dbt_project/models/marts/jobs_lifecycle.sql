{#
  One row per job: is it still listed at its source?

  missed_runs   number of fetches of the job's own source made after the job was last seen.
                Counted from raw.fetches, so a failed run (which stores no fetch) counts as nothing,
                and a fetch that returned zero jobs counts as a miss for every job of that source.
  status        'closed' once missed_runs reaches closed_after_runs, otherwise 'active'.
                A job that reappears is seen again, so missed_runs resets and it is active.
  closed_at     time of the fetch that tipped the job over the threshold.
  visible       false for jobs closed longer ago than hide_closed_after_days (hidden from the dashboard).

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
        count(*)        as times_seen
    from {{ ref('int_jobs_normalised') }}
    group by job_key, source

),

fetches as (

    select source, fetched_at from {{ source('raw', 'fetches') }}

),

missed as (

    -- every fetch of the job's source that happened after the job was last seen, numbered in order
    select
        j.job_key,
        f.fetched_at,
        row_number() over (partition by j.job_key order by f.fetched_at) as nth_missed
    from jobs j
    join fetches f
      on f.source = j.source
     and f.fetched_at > j.last_seen_at

),

missed_summary as (

    select
        job_key,
        count(*)         as missed_runs,
        min(fetched_at)  as first_missed_at,
        min(fetched_at) filter (where nth_missed = {{ closed_after }}) as closed_at
    from missed
    group by job_key

)

select
    j.job_key,
    j.source,
    j.first_seen_at,
    j.last_seen_at,
    j.times_seen,
    coalesce(m.missed_runs, 0) as missed_runs,
    m.first_missed_at,
    case when coalesce(m.missed_runs, 0) >= {{ closed_after }} then 'closed' else 'active' end as status,
    m.closed_at,
    (m.closed_at is null or m.closed_at >= {{ now_sql }} - interval '{{ hide_days }} days') as visible
from jobs j
left join missed_summary m using (job_key)
