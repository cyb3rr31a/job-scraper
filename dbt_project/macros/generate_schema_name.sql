{#
  By default dbt names a custom schema "<target schema>_<custom schema>", e.g. staging_staging.
  This override uses the custom schema name as given, so +schema: staging builds into "staging".
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
