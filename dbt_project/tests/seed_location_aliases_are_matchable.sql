-- Aliases are matched as plain text inside a regex, so they may only use lower-case letters (including
-- accented ones such as the u-umlaut in tuerkiye), digits, spaces, underscores and hyphens.
-- (Dots are removed from locations before matching, and "south/north/west africa" are glued with underscores.)
-- Returns offending aliases. Passes when empty.
select alias
from {{ ref('location_aliases') }}
where alias !~ '^[[:alpha:][:digit:] _-]+$'
   or alias <> lower(alias)
