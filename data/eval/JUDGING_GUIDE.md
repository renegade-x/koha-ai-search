# Judging guide (template for the two human judges)

This guide is a template. **No labels have been decided.** The judges decide every label.

## 1. Before judging: review the queries
- `queries.csv` was drafted by a script from catalog content (`drafted_by = script template`), so it is not real patron queries.
- **Edit or delete** any query that is unnatural, ambiguous, or copied too directly from a record.
- Keep at least 50 usable queries.
- Never change the `split` column: the dev/test split was fixed before any tuning.
- Write what you changed and why in the `notes` column.
- If you edit queries, rebuild the pool with `python scripts/make_judging_pool.py`.
- Do **not** open `query_origin.csv` or `pool_provenance.csv` while judging. They show where a query came from and which method found each record, so they would break blindness.

## 2. What to judge
- `judging_pool.csv` has one row per (query, record). The rows are the union of the top 10 records from methods A, B, C and D, shuffled so the method is hidden.
- Each judge works on **their own copy**: `judging_pool_judge1.csv` and `judging_pool_judge2.csv`.
- Fill in:
  - `relevant`: `1` or `0`
  - `judge`: your initials
  - `notes`: optional

## 3. Definition of relevant (binary)
A record is **relevant (1)** if a patron who typed this query would reasonably want to look at it: its topic (title, subjects or summary) matches the information need the query expresses.

For a `known_item` or `short_title` query, the specific record meant is relevant. Other editions or very close works also count.

Otherwise mark **0**.

## 4. Borderline cases
- **Broader or narrower topic:** relevant only if the main subject of the record is the query topic, not a side mention.
- **Same author but a different topic:** not relevant (unless the query is about the author).
- **Too little information to decide** (sparse record): judge from the title and subjects only. If it is still unclear, mark 0 and write `unclear` in notes.
- **Misspelt query:** judge the intended words.
- **Do not judge availability.** Branches and items are synthetic.

## 5. Independence
- Judge alone. Do not discuss labels until both files are complete.
- Do not run the search system while judging.

## 6. Agreement and disagreement
1. Compute raw agreement and **Cohen's kappa** over all rows judged by both judges:
   - kappa = (p_o - p_e) / (1 - p_e)
   - p_o is observed agreement.
   - p_e = p1(1)·p2(1) + p1(0)·p2(0), where p1(1) and p2(1) are each judge's share of 1s (and likewise for 0s).
2. Record kappa, the number of rows and the number of disagreements in the report.
3. Resolve each disagreement by discussion, or by a third reader if the two cannot agree. Record the final label and a one-line reason.
4. Write the final labels to `data/eval/qrels.csv` with columns `query_id,biblionumber,relevance` (1 or 0).
   - Until this file exists, `scripts/run_eval.py` refuses to compute Recall@10 and nDCG@10.
5. Thresholds (`sim_threshold_high/low`) may be tuned on **dev** queries only, after labels exist. Record the change with its date in `docs/DECISIONS.md`.
