{#
  Staging for We Work Remotely (RSS XML, stored as text): one row per <item> per fetch.
  Element names confirmed against the real feed (Task 8): title, region, country, skills, category,
  type, description, pubDate, expires_at, guid, link.
  The title is "Company: Job title", so it is split on the first colon.
#}
with fetches as (

    select id as fetch_id, fetched_at, payload_text::xml as doc
    from {{ source('raw', 'fetches') }}
    where source = 'weworkremotely'

),

items as (

    select f.fetch_id, f.fetched_at, i.item
    from fetches f
    cross join lateral unnest(xpath('/rss/channel/item', f.doc)) as i(item)

),

fields as (

    select
        fetch_id,
        fetched_at,
        {{ xml_text('item', 'guid') }}         as guid,
        {{ xml_text('item', 'link') }}         as link,
        {{ xml_text('item', 'title') }}        as full_title,
        {{ xml_text('item', 'region') }}       as region,
        {{ xml_text('item', 'country') }}      as country,
        {{ xml_text('item', 'skills') }}       as skills,
        {{ xml_text('item', 'category') }}     as category,
        {{ xml_text('item', 'type') }}         as job_type,
        {{ xml_text('item', 'description') }}  as description,   -- HTML, cleaned later
        {{ xml_text('item', 'pubDate') }}      as pub_date,
        {{ xml_text('item', 'expires_at') }}   as expires
    from items

)

select
    fetch_id::text || '-' || guid                                    as observation_key,
    fetch_id,
    fetched_at,
    'weworkremotely'                                                 as source,
    guid                                                             as source_job_id,
    case when position(':' in full_title) > 0
         then btrim(substr(full_title, position(':' in full_title) + 1)) else full_title end as title,
    case when position(':' in full_title) > 0
         then btrim(split_part(full_title, ':', 1)) end              as company,
    link                                                             as url,
    description,
    nullif(concat_ws(', ', nullif(btrim(region), ''), nullif(btrim(country), '')), '') as location_raw,
    nullif(btrim(pub_date), '')::timestamptz                         as posted_at,   -- RFC 822, e.g. "Wed, 30 Dec 2026 19:11:10 +0000"
    nullif(btrim(expires), '')::timestamptz                          as expires_at,
    null::text                                                       as salary_raw,
    null::numeric                                                    as salary_min,
    null::numeric                                                    as salary_max,
    null::text                                                       as salary_currency,
    null::text                                                       as salary_period,
    job_type,
    -- "A, B, and C" -> {A, B, C}, plus the category
    array_remove(array_remove(
        regexp_split_to_array(coalesce(skills, ''), '\s*,\s*(and\s+)?|\s+and\s+') || array[category],
        ''), null)                                                   as tags
from fields
