"""Which Jobicy jobs need a status check?

Jobicy's feed only lists jobs published in the last 7 days, so a job dropping out of it may
still be open. Instead of treating absence as closure, we ask Jobicy's status endpoint.

Checked: every Jobicy job we have seen, except
  * jobs seen in the feed in the last 24 hours (they are obviously still listed), and
  * jobs whose latest status check already said 'closed'.
Reads only the raw layer, so it works before dbt has ever run.
"""
import psycopg

CANDIDATES_SQL = """
with seen as (
    select j.value ->> 'id' as job_id, max(f.fetched_at) as last_seen_at
    from raw.fetches f
    cross join lateral jsonb_array_elements(coalesce(f.payload -> 'jobs', '[]'::jsonb)) as j(value)
    where f.source = 'jobicy'
    group by 1
),
latest_status as (
    select distinct on (s.value ->> 'id') s.value ->> 'id' as job_id, s.value ->> 'status' as status
    from raw.fetches f
    cross join lateral jsonb_array_elements(coalesce(f.payload -> 'jobs', '[]'::jsonb)) as s(value)
    where f.source = 'jobicy_status'
    order by s.value ->> 'id', f.fetched_at desc
)
select seen.job_id
from seen
left join latest_status ls using (job_id)
where seen.last_seen_at < %(now)s - interval '24 hours'
  and coalesce(ls.status, '') <> 'closed'
  and seen.job_id ~ '^[0-9]+$'
order by seen.job_id::bigint
"""


def candidate_ids(conn: psycopg.Connection, now) -> list[str]:
    return [row[0] for row in conn.execute(CANDIDATES_SQL, {"now": now})]
