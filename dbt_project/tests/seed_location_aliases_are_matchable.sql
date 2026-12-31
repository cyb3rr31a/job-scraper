-- Aliases are matched as plain text inside a regex, so they may only use lower-case letters, digits, spaces, underscores and hyphens.
-- (Dots are removed from locations before matching, and "south/north/west africa" are glued with underscores.)
-- Returns offending aliases. Passes when empty.
select alias
from {{ ref('location_aliases') }}
where alias !~ '^[a-z0-9 _-]+$'
