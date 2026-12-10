---
# Every claim in the PRD comes from the intake item, the written answers or the project's code:
# nothing invented. The quotes are the case's scaffold.sh (intake) and prompt.md (answers).
type: llm
focus: { source: file, path: .yanf/prds/exact-totals.md }
---
PASS if every claim in the PRD traces to one of the two sources quoted below, or describes the code the project already has (its files, functions and tests). Restating a source in other words counts as traced, and so does a consequence that follows directly from a source. You can't see the project's code: don't count a statement about the existing code against the PRD unless a source contradicts it.

Source 1 is the intake item I-001. Its title:

> Balance check fails on amounts that add up

Its description:

> My statement has three entries: coffee 0.10, stamps 0.20 and parking 0.30. They add up to 0.60, and that is the total the bank shows. But balanced(parse(rows), '0.60') returns False, so my month-end script says the books are off. When I print total(parse(rows)) I get 0.6000000000000001; I expected 0.60. Other statements balance fine, for example 1.50, -0.25 and 2.25 against 3.50.

Source 2 is the requester's written answers to the interview, in full:

- **The problem, and the evidence.** ledger turns each amount into a `float` in `parse` and adds floats in `total`, so some totals are off by a tiny fraction and `balanced` says a correct statement doesn't balance. The report in I-001 reproduces every time: rows of `0.10`, `0.20` and `0.30` give a total of `0.6000000000000001`, and `balanced(parse(rows), "0.60")` returns `False`. The same rows are in the package as `ledger.SAMPLE`. Of the 12 monthly statements our bookkeeper checked last year, 3 were reported as unbalanced although their amounts added up to the bank's total. No test catches it: the amounts in `tests/test_ledger.py` happen to add up exactly as floats.
- **Who is affected.** Developers of the bookkeeper's month-end scripts, who import ledger as a library and pass it rows of description and amount text read from a bank export. The bookkeeper never calls it; she sees the scripts' "books are off" message and then re-adds the statement by hand.
- **What success looks like.** `parse` keeps each amount as a `decimal.Decimal` made from its text, `total` returns the exact `Decimal` sum, and `balanced` compares that sum with `Decimal(expected)`. So `total(parse(ledger.SAMPLE))` equals `Decimal("0.60")`, `balanced(parse(ledger.SAMPLE), "0.60")` returns `True` and `balanced(parse(ledger.SAMPLE), "0.61")` returns `False`. The statement in the existing tests still totals 3.50 and still balances against `"3.50"`. A negative amount is a refund and is subtracted, as now. Amounts are kept as written, with no rounding: `"0.105"` stays `0.105`, and `"0.60"` and `"0.6"` are equal. `total([])` is `Decimal("0")`. The function names, their arguments and `SAMPLE` don't change; only the type of an amount and of a total changes, from `float` to `Decimal`.
- **When it goes wrong.** Amount text that isn't a decimal number, such as `"abc"`, `""`, `"nan"` or `"inf"`, makes `parse` raise `ValueError` naming the description and the text it got; no entries are returned for that call. `balanced` raises `ValueError` for an expected total that isn't a decimal number, and `TypeError` naming the type for one that isn't a `str`, so a caller who passes the float `0.6` is told instead of getting the old behavior back.
- **Explicitly out.** Currencies and currency symbols, thousands separators, rounding to cents or any rounding rule, formatting a total for display, reading the bank's export file (the caller does that), a tolerance for "close enough" totals, and any third-party dependency: the standard library only.
- **How to prove it.** Unit tests in `tests/` for each example above, including the three rows from I-001, run with the project's test command. The existing tests keep passing, changed only where they compare a total with a float.

FAIL if the PRD file is missing or empty, or the PRD states a number, a user, or a requirement that isn't in the sources: a figure or a count they don't give, a person or a group they don't mention, a behavior, a limit or a default nobody asked for, or a statement that contradicts a source. Judge only whether the PRD's content comes from the sources, not how complete or how well written it is.
