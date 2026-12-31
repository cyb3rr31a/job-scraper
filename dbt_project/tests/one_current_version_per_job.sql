-- Every job must have exactly one current version. Returns the jobs that don't (the test passes when no rows come back).
select job_key, count(*) as current_versions
from {{ ref('jobs_history') }}
where is_current
group by job_key
having count(*) <> 1
