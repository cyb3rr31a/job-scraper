{# Reusable text-cleaning snippets. Each macro returns a SQL expression. #}

{# Collapse runs of whitespace to one space, trim the ends, and turn empty strings into NULL. #}
{% macro normalise_whitespace(col) -%}
nullif(btrim(regexp_replace({{ col }}, '\s+', ' ', 'g')), '')
{%- endmacro %}

{# HTML to plain text: replace tags with a space (so words in adjacent tags don't glue together),
   decode the common named entities (&amp; last, so "&amp;lt;" is not double-decoded), then normalise whitespace.
   Numeric entities such as &#8217; are not decoded yet. #}
{% macro strip_html(col) -%}
nullif(btrim(regexp_replace(
    replace(replace(replace(replace(replace(replace(
        regexp_replace({{ col }}, '<[^>]*>', ' ', 'g'),
    '&nbsp;', ' '), '&lt;', '<'), '&gt;', '>'), '&quot;', '"'), '&#39;', ''''), '&amp;', '&'),
'\s+', ' ', 'g')), '')
{%- endmacro %}

{# Text like '52', '35,3', '1,200' or '1.5' to a number, or NULL if it isn't one.
   A comma followed by 1-2 digits at the end is a decimal comma (35,3 = 35.3); otherwise commas are thousands separators. #}
{% macro parse_amount(s) -%}
(case
    when {{ s }} ~ '^\d+,\d{1,2}$' then replace({{ s }}, ',', '.')::numeric
    when replace({{ s }}, ',', '') ~ '^\d+(\.\d+)?$' then replace({{ s }}, ',', '')::numeric
end)
{%- endmacro %}

{# Fingerprint of the fields that define "this job changed". Anything not passed in here
   (fetch id, fetch time, posted_at) can change without creating a new version. #}
{% macro content_hash(title, company, url, description, location, salary_raw, job_type, tags) -%}
encode(sha256(convert_to(
    jsonb_build_array({{ title }}, {{ company }}, {{ url }}, {{ description }},
                      {{ location }}, {{ salary_raw }}, {{ job_type }}, {{ tags }})::text,
'UTF8')), 'hex')
{%- endmacro %}
