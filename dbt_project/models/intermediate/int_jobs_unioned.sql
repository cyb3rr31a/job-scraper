{#
  Every job source's staging model, reduced to the common column set (macros/helpers.sql) and stacked.
  Adding a source = add its stg model name to job_staging_models(). Nothing downstream changes.
  The ref() calls are written out by the loop, so dbt still sees each dependency.
#}
{% set cols = staging_columns() %}

{% for model in job_staging_models() %}
select {{ cols | join(', ') }}
from {{ ref(model) }}
{% if not loop.last %}union all{% endif %}
{% endfor %}
