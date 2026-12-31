{#
  Cleans every observation and fingerprints it. Still one row per job per fetch.
  Salary parsing is best effort: text that doesn't match a "$min - $max" shape gets NULLs here
  (the original text stays in salary_raw). Assumptions: "$" means USD, and a bare amount of
  10000 or more with no stated period is a yearly salary.
#}
with cleaned as (

    select
        source || ':' || source_job_id                         as job_key,
        observation_key,
        fetch_id,
        fetched_at,
        source,
        source_job_id,
        {{ normalise_whitespace('title') }}                    as title,
        {{ normalise_whitespace('company') }}                  as company,
        btrim(url)                                             as url,
        {{ strip_html('description') }}                        as description,
        {{ normalise_whitespace('location_raw') }}             as location,
        posted_at,
        {{ normalise_whitespace('salary_raw') }}               as salary_raw,
        lower(btrim(job_type))                                 as job_type,
        -- lower-cased, de-duplicated and sorted, so tag order and case never look like a change
        array(
            select distinct lower(btrim(t))
            from unnest(tags) as t
            where btrim(t) <> ''
            order by 1
        )                                                      as tags
    from {{ ref('int_jobs_unioned') }}

),

salary_parsed as (

    select
        *,
        regexp_match(
            salary_raw,
            '^\s*([$€£])\s*([0-9][0-9,.]*)\s*(k)?\s*-\s*[$€£]?\s*([0-9][0-9,.]*)\s*(k)?\s*(?:/\s*(hour|hr|year|yr|month|mo))?',
            'i'
        ) as m
    from cleaned

),

salary_amounts as (

    select
        *,
        -- a "k" on either number applies to both ("$75 - 95k")
        case when lower(coalesce(m[3], m[5], '')) = 'k' then 1000 else 1 end as multiplier,
        {{ parse_amount('m[2]') }} as min_base,
        {{ parse_amount('m[4]') }} as max_base
    from salary_parsed

)

select
    job_key,
    observation_key,
    fetch_id,
    fetched_at,
    source,
    source_job_id,
    title,
    company,
    url,
    description,
    location,
    posted_at,
    salary_raw,
    round(min_base * multiplier, 2)                            as salary_min,
    round(max_base * multiplier, 2)                            as salary_max,
    case m[1] when '$' then 'USD' when '€' then 'EUR' when '£' then 'GBP' end as salary_currency,
    case
        when lower(m[6]) in ('hour', 'hr')   then 'hour'
        when lower(m[6]) in ('year', 'yr')   then 'year'
        when lower(m[6]) in ('month', 'mo')  then 'month'
        when min_base * multiplier >= 10000  then 'year'
    end                                                        as salary_period,
    job_type,
    tags,
    {{ content_hash('title', 'company', 'url', 'description', 'location', 'salary_raw', 'job_type', 'tags') }} as content_hash
from salary_amounts
