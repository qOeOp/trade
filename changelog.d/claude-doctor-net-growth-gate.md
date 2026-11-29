- product-doctor's change check measures a change's lines with `doctor.py net BASE --tree BRANCH` (product code, tests
  and the rest apart, from where the change left its base). A `fix` or `refactor` whose product code grows is a `shown`
  finding, fixed before the merge by a removal in the mechanism it touches, unless its description names why no smaller
  change holds.
