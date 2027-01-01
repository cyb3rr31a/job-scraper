{# Small helpers used across models. #}

{# A Jinja list as a Postgres text array literal. An empty list gives an empty array, so
   "x = any(...)" is simply false instead of being a syntax error like "x in ()". #}
{% macro text_array(values) -%}
array[{% for v in values %}'{{ v }}'{% if not loop.last %}, {% endif %}{% endfor %}]::text[]
{%- endmacro %}

{# JSON text to a number, or NULL if it isn't a plain number. Zero counts as "not given",
   because several sources send 0 when there is no salary. #}
{% macro to_numeric(expr) -%}
(case when ({{ expr }}) ~ '^\s*[0-9]+(\.[0-9]+)?\s*$' then nullif(btrim({{ expr }})::numeric, 0) end)
{%- endmacro %}

{# A source's salary period words mapped to ours: hour, week, month, year. #}
{% macro normalise_salary_period(expr) -%}
(case lower(btrim({{ expr }}))
    when 'hourly' then 'hour' when 'hour' then 'hour'
    when 'weekly' then 'week' when 'week' then 'week'
    when 'fortnightly' then 'fortnight'
    when 'monthly' then 'month' when 'month' then 'month'
    when 'yearly' then 'year' when 'annual' then 'year' when 'annually' then 'year' when 'year' then 'year'
end)
{%- endmacro %}

{# The text of the first <path> child of an XML element, unescaped.
   An element taken out with xpath() is its own small document, so the path starts at its root: /*/<path>.
   Postgres returns xpath() text nodes still XML-escaped (&lt;p&gt;) and may keep a CDATA wrapper,
   so both are undone here (&amp; last, so "&amp;lt;" becomes "&lt;" and not "<"). #}
{% macro xml_text(node, path) -%}
{{ html_unescape("regexp_replace((xpath('/*/" ~ path ~ "/text()', " ~ node ~ "))[1]::text, '^\s*<!\[CDATA\[(.*)\]\]>\s*$', '\\1', 's')") }}
{%- endmacro %}

{# Undo one level of HTML/XML escaping: "&lt;p&gt;" -> "<p>". &amp; goes last, so "&amp;lt;" becomes "&lt;"
   (still text) and not "<". Greenhouse sends its job descriptions escaped like this. #}
{% macro html_unescape(expr) -%}
nullif(replace(replace(replace(replace(replace(replace({{ expr }},
'&lt;', '<'), '&gt;', '>'), '&quot;', '"'), '&#39;', ''''), '&apos;', ''''), '&amp;', '&'), '')
{%- endmacro %}

{# The source name of a company board, exactly as extract/boards.py builds it: greenhouse + "My Co" -> greenhouse_my-co #}
{% macro board_source_name(platform, slug) -%}
({{ platform }} || '_' || btrim(regexp_replace(lower({{ slug }}), '[^a-z0-9]+', '-', 'g'), '-'))
{%- endmacro %}

{# The columns every stg_<source> job model must produce, in this order. int_jobs_unioned selects exactly these. #}
{% macro staging_columns() -%}
{{ return(['observation_key', 'fetch_id', 'fetched_at', 'source', 'source_job_id', 'title', 'company', 'url',
           'description', 'location_raw', 'posted_at', 'expires_at', 'salary_raw', 'salary_min', 'salary_max',
           'salary_currency', 'salary_period', 'job_type', 'tags']) }}
{%- endmacro %}

{# The job sources that have a staging model. Adding a source = add its stg model and its name here. #}
{% macro job_staging_models() -%}
{{ return(['stg_remotive', 'stg_jobicy', 'stg_himalayas', 'stg_remoteok', 'stg_weworkremotely', 'stg_reliefweb', 'stg_jooble',
           'stg_greenhouse', 'stg_lever', 'stg_ashby']) }}
{%- endmacro %}
