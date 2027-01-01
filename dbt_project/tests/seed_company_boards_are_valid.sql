-- Every company board row needs a known platform and a slug, and no two rows may map to the same source name
-- (extract/boards.py builds source names the same way). Returns offending rows. Passes when empty.
with boards as (
    select platform, slug, {{ board_source_name('platform', 'slug') }} as source
    from {{ ref('company_boards') }}
)
select platform, slug, source, 'unknown platform or empty slug' as problem
from boards
where platform not in ('greenhouse', 'lever', 'ashby') or coalesce(btrim(slug), '') = ''
union all
select min(platform), min(slug), source, 'duplicate source name'
from boards
group by source
having count(*) > 1
