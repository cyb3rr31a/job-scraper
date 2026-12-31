{#
  Classifies every job version: role family, seniority, country, remote flag and eligibility for a Kenyan.
  All the rules are in the seeds (location_aliases, role_patterns, seniority_patterns), not in this SQL.

  Roles and seniority come from the TITLE only. Eligibility comes from the LOCATION text only.
  Eligibility rules, in order:
    mentions Kenya or a Kenyan city            -> eligible
    mentions Africa / East Africa / EMEA       -> eligible
    worldwide wording, no specific region      -> eligible
    worldwide wording AND a specific region    -> unknown  (e.g. "Anywhere in the US": we don't guess)
    only regions that exclude Kenya            -> ineligible
    anything else, or no location              -> unknown
#}
{% set remote_only = var('remote_only_sources') %}

with versions as (

    select version_key, job_key, source, title, location
    from {{ ref('jobs_history') }}

),

prepared as (

    select
        *,
        -- Lower-case and drop dots (U.S.A. -> usa). Glue "south/north/west africa" into one token
        -- so those can never match the plain alias "africa", which means Kenya is included.
        regexp_replace(
            replace(replace(replace(replace(lower(coalesce(location, '')), '.', ''),
                'south africa', 'south_africa'), 'north africa', 'north_africa'), 'west africa', 'west_africa'),
            '\s+', ' ', 'g'
        ) as loc_norm
    from versions

),

loc_matches as (

    -- every alias that appears in the location text as a whole word or phrase
    select p.version_key, a.alias, a.category, a.country_code
    from prepared p
    join {{ ref('location_aliases') }} a
      on p.loc_norm ~ ('(^|[^a-z_])' || a.alias || '([^a-z_]|$)')

),

loc_summary as (

    select
        version_key,
        bool_or(category = 'kenya')         as has_kenya,
        bool_or(category = 'africa_region') as has_africa,
        bool_or(category = 'open')          as has_open,
        bool_or(category = 'other')         as has_other,
        -- a country only when exactly one is named ("USA, Canada" names two, so no single country)
        case when count(distinct country_code) = 1 then min(country_code) end as country,
        string_agg(alias, ', ' order by alias) as matched
    from loc_matches
    group by version_key

),

role as (

    select distinct on (p.version_key) p.version_key, r.role_family
    from prepared p
    join {{ ref('role_patterns') }} r on lower(p.title) ~ r.pattern
    order by p.version_key, r.priority

),

seniority as (

    select distinct on (p.version_key) p.version_key, s.seniority
    from prepared p
    join {{ ref('seniority_patterns') }} s on lower(p.title) ~ s.pattern
    order by p.version_key, s.priority

),

flags as (

    select
        p.version_key, p.job_key, p.source, p.location, p.loc_norm,
        coalesce(l.has_kenya, false)  as has_kenya,
        coalesce(l.has_africa, false) as has_africa,
        coalesce(l.has_open, false)   as has_open,
        coalesce(l.has_other, false)  as has_other,
        l.country,
        l.matched,
        coalesce(r.role_family, 'other')      as role_family,
        coalesce(s.seniority, 'unspecified')  as seniority
    from prepared p
    left join loc_summary l using (version_key)
    left join role r using (version_key)
    left join seniority s using (version_key)

)

select
    version_key,
    job_key,
    source,
    role_family,
    seniority,
    country,
    (
        source in ({% for s in remote_only %}'{{ s }}'{% if not loop.last %}, {% endif %}{% endfor %})
        or loc_norm ~ '(remote|worldwide|anywhere|work from home|wfh)'
    ) as is_remote,
    case
        when has_kenya or has_africa           then 'eligible'
        when has_open and not has_other        then 'eligible'
        when has_open and has_other            then 'unknown'
        when has_other                         then 'ineligible'
        else 'unknown'
    end as eligibility,
    case
        when has_kenya                         then 'mentions Kenya: ' || matched
        when has_africa                        then 'open to Africa or EMEA: ' || matched
        when has_open and not has_other        then 'open worldwide: ' || matched
        when has_open and has_other            then 'mixed worldwide and region wording: ' || matched
        when has_other                         then 'restricted to: ' || matched
        when btrim(coalesce(location, '')) = '' then 'no location given'
        else 'location not recognised'
    end as eligibility_reason
from flags
