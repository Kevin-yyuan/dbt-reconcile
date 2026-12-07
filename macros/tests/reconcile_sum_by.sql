{#
    Like reconcile_sum, but per group: fails for every group (a month, a
    region) whose total doesn't match the same group in the other table.
    A total that matches overall can still hide two months that cancel out.

    Returns one row per group that differs (group_key, model_total,
    compare_total, diff). Groups missing on either side count as 0.

    Args:
        compare_model:    the table to reconcile to, e.g. the general ledger
        group_by:         the grouping column in the model
        compare_group_by: the grouping column in compare_model (defaults to group_by)
        compare_column:   column to sum on the compare side (defaults to the same name)
        compare_filter:   optional where-clause for the compare side
        compare_groups_only: true to check only the groups the compare side has,
                          e.g. closed months in a ledger (default false)
        tolerance:        absolute difference allowed per group (default 0)
#}
{% test reconcile_sum_by(model, column_name, compare_model, group_by, compare_group_by=none, compare_column=none, compare_filter=none, compare_groups_only=false, tolerance=0) %}

{%- set compare_column = compare_column or column_name -%}
{%- set compare_group_by = compare_group_by or group_by -%}

with model_side as (
    select {{ group_by }} as group_key, coalesce(sum({{ column_name }}), 0) as total
    from {{ model }}
    group by 1
),

compare_side as (
    select {{ compare_group_by }} as group_key, coalesce(sum({{ compare_column }}), 0) as total
    from {{ compare_model }}
    {% if compare_filter %}where {{ compare_filter }}{% endif %}
    group by 1
)

select
    coalesce(m.group_key, c.group_key)        as group_key,
    coalesce(m.total, 0)                      as model_total,
    coalesce(c.total, 0)                      as compare_total,
    coalesce(m.total, 0) - coalesce(c.total, 0) as diff
from model_side as m
{{ 'right join' if compare_groups_only else 'full outer join' }} compare_side as c
    on m.group_key = c.group_key
where abs(coalesce(m.total, 0) - coalesce(c.total, 0)) > {{ tolerance }}

{% endtest %}
