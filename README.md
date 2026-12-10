# dbt-reconcile

[![demo](https://github.com/Kevin-yyuan/dbt-reconcile/actions/workflows/ci.yml/badge.svg)](https://github.com/Kevin-yyuan/dbt-reconcile/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-teal.svg)](LICENSE)

**Catch the fact-table bugs that pass every test.** Four small dbt tests that reconcile a model to the table it's built from, or to the books (row counts, totals, totals per month, and grain), plus runnable demos of the bugs they exist to catch.

Runs locally on DuckDB with synthetic data. No warehouse account needed.

## The bug

Most fact tables end with a dedup like this:

```sql
qualify row_number() over (partition by <key> order by updated_at desc) = 1
```

Partition by the wrong key and the table quietly becomes a different table. In the demo, `fct_order_lines_buggy` partitions by `order_id` instead of `order_line_id`, and every multi-line order collapses to one line:

| model | rows | amount | % of spine rows | % of spine amount |
|---|---:|---:|---:|---:|
| `stg_order_lines` (spine) | 5,391 | 723,134 | 100.0 | 100 |
| `fct_order_lines` (fixed) | 5,391 | 723,134 | 100.0 | 100 |
| `fct_order_lines_buggy` | 2,000 | 267,278 | **37.1** | **37** |

<p align="center"><img src="docs/dedup-rows.gif" alt="Row count of the buggy model falling from 100% to 37.1% of the source" width="360"></p>

And nothing complains:

- It runs.
- The `unique` test on `order_id` **passes**, because the dedup made it true.
- Every order and every customer is still there.
- The diff is one word.

Even a uniqueness test on the right grain (`unique_grain` on `order_line_id`) passes: there are fewer rows, not duplicate ones. **Uniqueness tests catch duplicates. Only reconciliation catches missing rows.**

## The second bug: a join that fans out

`fct_orders_net` is one row per order: gross, refunds, net. An order can have several partial refunds. `fct_orders_net_buggy` joins orders straight to refunds, so an order with three refunds matches three times and its gross is counted three times:

```sql
left join {{ ref('stg_refunds') }} as r      -- one row per refund, not per order
    on r.order_id = o.order_id
```

| model | rows | gross | refunds | net | % of true net |
|---|---:|---:|---:|---:|---:|
| `stg_order_totals` (spine) | 2,000 | 723,134 | | | |
| `fct_orders_net` (fixed) | 2,000 | 723,134 | 22,437.50 | 700,696.50 | 100.0 |
| `fct_orders_net_buggy` | 2,276 | 823,719 | 22,437.50 | 801,281.50 | **114.4** |

Net revenue goes *up* when refunds are added. The refund total still reconciles, because every refund appears exactly once; it's the orders that got counted again. `reconcile_row_count` and `reconcile_sum` on gross catch it, and so does `unique_grain` on `order_id`, if someone wrote the grain down. The fix: add refunds up per order first, then join one to one.

## The third bug: two truths

From [Episode 5 of Grain of Truth](https://youtu.be/llgdgwnKiwU). Sales says November revenue was **4.82M**. Finance says **4.10M**. Same orders, two numbers, and neither query has an error in it:

| model | November | definition |
|---|---:|---|
| `rpt_revenue_dashboard_buggy` | 4,820,000.00 | calendar month, amounts summed as typed (USD and CAD mixed) |
| `fct_revenue_monthly` (fixed) | 4,100,000.00 | fiscal month (4-5-4), CAD converted at the month's average rate |
| `gl_revenue` (the books) | 4,100,000.00 | closed fiscal months |

(The episode converts at the rate on each order date. This demo uses one rate per fiscal month.)

Don't pick a winner. Walk from one definition to the other (`dbt show --select revenue_gap`):

| step | revenue | change |
|---|---:|---:|
| Dashboard: calendar November, amounts as typed | 4,820,000 | |
| Fiscal November ends Nov 28: Nov 29-30 (Cyber weekend) move to fiscal December | 4,210,000 | -610,000 |
| Convert CAD to USD at the fiscal month's rate | 4,100,000 | -110,000 |

Every test you'd normally write passes on the dashboard model: `unique` and `not_null` on the month, `not_null` on revenue. The one that fails is the check that should always be zero: **model minus the general ledger, per closed month** (`reconcile_sum_by`). The fix is one revenue model with its definition and owner written down (see `meta` in `models/marts/_marts.yml`), which every report reads.

## Quickstart

```bash
git clone https://github.com/Kevin-yyuan/dbt-reconcile.git
cd dbt-reconcile
python -m venv .venv && source .venv/bin/activate    # or: uv venv && source .venv/bin/activate
pip install -r requirements.txt                       # or: uv pip install -r requirements.txt

dbt build --exclude tag:broken_on_purpose   # the fixed model: all tests pass
dbt build --select fct_order_lines_buggy    # the buggy model: reconciliation tests fail
dbt build --select fct_orders_net_buggy     # the fan-out: rows and gross fail, refunds still pass
dbt build --select rpt_revenue_dashboard_buggy  # two truths: the zero check against the ledger fails
dbt show --select revenue_gap               # the 4.82M -> 4.10M walk
dbt show --select reconcile_report          # side-by-side counts and totals
```

`make demo` runs all of them. The seed data is committed. To regenerate it, run `python scripts/generate_data.py` (fixed seed, same numbers every time).

## The tests

Copy `macros/tests/` into your project (a dbt package is on the roadmap).

| Test | Fails when | Catches |
|---|---|---|
| `reconcile_row_count` | the model's row count ≠ the source's | dropped or duplicated rows |
| `reconcile_sum` | a column's total ≠ the source's total (with optional tolerance) | dropped rows that mattered, join fan-out |
| `reconcile_sum_by` | a total doesn't match per group (e.g. per month); `compare_groups_only` checks just the groups the other side has, like closed months in a ledger | two definitions of the same number; months that cancel out in the overall total |
| `unique_grain` | more than one row per grain key (null-safe) | duplicates at the grain the spec says |

```yaml
models:
  - name: fct_order_lines
    data_tests:
      - reconcile_row_count:
          arguments:
            compare_model: ref('stg_order_lines')
            # compare_filter: "status <> 'void'"   # if the spec filters rows
      - unique_grain:
          arguments:
            columns: [order_line_id]
    columns:
      - name: amount
        data_tests:
          - reconcile_sum:
              arguments:
                compare_model: ref('stg_order_lines')
                # tolerance: 0.01
```

## Already using dbt_utils or dbt-expectations?

Then you may not need these macros. The checks matter more than whose macro runs them:

| This repo | Closest existing test | Difference |
|---|---|---|
| `reconcile_row_count` | `dbt_utils.equal_rowcount` · `dbt_expectations.expect_table_row_count_to_equal_other_table` | `equal_rowcount` has no filter on the compare side. The dbt-expectations test does (`compare_row_condition`). |
| `reconcile_sum` | `dbt_expectations.expect_table_aggregation_to_equal_other_table` | dbt_utils has no cross-table total check. dbt-expectations does, with tolerance and group-by. |
| `unique_grain` | `dbt_utils.unique_combination_of_columns` | No real difference. Both group by the key, so null keys count as one group. |
| (none) | `dbt_utils.equality` | Compares every row and column. That's stronger, but it needs matching columns and costs more on big tables. Use it when a refactor should change nothing. |
| (none) | `audit_helper.compare_relations` and friends | Analyses, not tests. Good for a one-off diff during a migration. |

So why does this repo have its own?

- **No dependencies.** Each macro is about 20 lines of SQL you can read in one go and copy into a project that can't add packages.
- **The demo is the point.** The bug passes every uniqueness test, and only a reconciliation check against the source catches it. Run it once and the habit sticks.
- **The agent skill doesn't care whose tests you use.** `reconcile-review` reads dbt_utils and dbt-expectations tests as well as these, flags settings that weaken them (a filter, a tolerance, `severity: warn`), runs the row and total comparison itself, and suggests missing tests in the package you already use.

If your project already has dbt_utils or dbt-expectations, wire those tests up the same way: put them on the fact table, compare against the table it's built from, and test the grain the spec says, not the dedup key.

## How to use them well

1. **Write the grain down before the SQL.** "One row per order line" in the description, `unique_grain` on the line key, and the incremental key to match. If the three disagree, something's wrong.
2. **Never let the dedup and the test share the same mistake.** A uniqueness test on the key you deduplicated on can't fail. Test the grain the spec says, and reconcile to the source.
3. **Reconcile before you approve.** Rows and totals against the table it's built from: the cheapest review step there is.
4. **Put the numbers in the review.** "Matches the source on rows and totals" is evidence. "LGTM" isn't.

## Project layout

```
macros/tests/        reconcile_row_count, reconcile_sum, reconcile_sum_by, unique_grain
models/staging/      stg_orders (re-synced duplicates left in), stg_order_lines (the line spine),
                     stg_order_totals (the order spine), stg_refunds (partial refunds),
                     stg_sales_orders (Episode 5: USD and CAD sales)
models/marts/        fct_order_lines, fct_orders_net, fct_revenue_monthly (fixed), *_buggy (broken on purpose)
seeds/               raw data, plus fiscal_calendar (4-5-4), fx_rates and gl_revenue (the books) for Episode 5
analyses/            reconcile_report (the first table above), revenue_gap (4.82M -> 4.10M)
.claude/skills/      reconcile-review: the agent skill
examples/            a review the skill produced
scripts/             generate_data.py: synthetic data with a realistic long tail, partial refunds and two currencies
```

## Agent skill: reconcile-review

The repo ships an [Agent Skill](.claude/skills/reconcile-review/SKILL.md) that does this review for you. It reads the declared grain from every place it's stated, finds the table the model is built from, checks each dedup and join against that grain, builds in dev, reconciles rows and totals, and drafts a review comment with the numbers.

<p align="center"><img src="docs/skill-review.gif" alt="The agent reads the guardrails, then the steps, then drafts a review: rows at 37% of the source, totals short by the same share" width="360"></p>

- **Claude Code:** open this repo and ask *"review fct_order_lines_buggy, the spec says one row per order line"*. The skill loads automatically. To use it in your own dbt project, copy `.claude/skills/reconcile-review/` into that project (or into `~/.claude/skills/`).
- **Other agents:** `SKILL.md` is plain Markdown with the checks and SQL spelled out, so it works as instructions for any coding agent.
- **Guardrails built in:** dev target only, always `--select`, counts and totals only in the comment, and it drafts but never posts.

Example output on the buggy model: [examples/review_fct_order_lines_buggy.md](examples/review_fct_order_lines_buggy.md). Besides the dropped lines, it flags that the dedup's sort key ties within each order, so *which* line survives is arbitrary between builds.

A companion skill, [`dbt-document`](https://github.com/Kevin-yyuan/dbt-grain-skills), writes the grain into each model's YAML description, so this review has a stated grain to check against.

## Roadmap

- [x] An agent skill that reviews a fact table this way (`reconcile-review`)
- [ ] Run the skill in CI on changed models and post the comment as a PR check
- [x] Let the skill read dbt_utils and dbt-expectations tests too, not only these three
- [ ] Grain checks for incremental models

## Background

Written alongside two LinkedIn articles: [*The one-line dedup that quietly dropped most of the rows*](https://www.linkedin.com/pulse/one-line-dedup-quietly-dropped-most-rows-kevin-y--qbwkc/) (the bug and the tests) and [*Skills are runbooks your agent can read*](https://www.linkedin.com/pulse/skills-runbooks-your-agent-can-read-kevin-y--quvjc/) (the review skill). More projects at [kevinyy.com](https://www.kevinyy.com/).

All data is synthetic. MIT licensed.
