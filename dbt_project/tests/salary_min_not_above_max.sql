-- A parsed salary range can't have its minimum above its maximum. Returns offending rows (passes when empty).
select observation_key, salary_raw, salary_min, salary_max
from {{ ref('int_jobs_normalised') }}
where salary_min > salary_max
