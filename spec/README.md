# spec

The target specification and its decision records. Both are `Status: proposed`
until ratified, and neither is ratified yet.

- [`target-spec.md`](target-spec.md) is the README's target table, with a test
  condition and the file or CI step that scores it for every row.
- [`decision-records/DR-0001-target-spec.md`](decision-records/DR-0001-target-spec.md)
  records the decisions already taken in the tree that the target rows rest on.

They were drafted in issue #20. The README's table is a summary of
`target-spec.md`, and `tests/test_target_spec.py` fails when the two diverge.

A record becomes ratified only as the README's "Target specification" section
describes: through the reviews of the pull request that carries it and the
operator's ratification. Until then nothing in this directory is a ratified
requirement.
