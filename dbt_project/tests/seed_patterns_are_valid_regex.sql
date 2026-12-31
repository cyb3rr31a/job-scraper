-- Every pattern in the role and seniority seeds must be a valid regular expression.
-- An invalid pattern makes this query error, which fails the test. The IS NULL comparison never returns rows by itself.
select pattern from {{ ref('role_patterns') }} where ('' ~ pattern) is null
union all
select pattern from {{ ref('seniority_patterns') }} where ('' ~ pattern) is null
