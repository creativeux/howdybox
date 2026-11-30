# Contributing to HowdyBox

> **DRAFT: pending owner and legal review.** This policy is not final. No
> contributor license agreement (CLA) text has been adopted yet, so there is
> nothing to sign today. Please hold back contributions of non-trivial size
> (anything beyond typo fixes, small doc corrections, or a few lines of code)
> until the CLA is published and this notice is removed. Bug reports, issues,
> and discussion are welcome now.

## License of the project

HowdyBox is licensed under the GNU Affero General Public License v3.0
(AGPL-3.0); see [LICENSE](LICENSE). The hosted HowdyBox service is built on
this code and also includes proprietary extensions that are not in this
repository.

## Why a CLA will be required

Every contribution will require a signed CLA: either an assignment of
copyright or a broad license grant to the project owner, so that the owner
can relicense the whole codebase.

The reason is the project's structure. This repository is AGPL-3.0, and the
hosted service combines it with closed extensions. That arrangement is only
sustainable while the owner holds the right to license the entire codebase
under terms other than the AGPL. Code contributed under the AGPL alone (or
with only a Developer Certificate of Origin, which certifies where code came
from but grants no extra rights) would remove that ability for the
contributed parts.

What the CLA will cover, who signs it (individuals or employers), and how it
is collected (for example, an automated check on pull requests) are still to
be decided. Until then, this section describes intent only and is not a
legal agreement.

## How to contribute (once the CLA is in place)

1. Open an issue first for anything larger than a small fix, so the approach
   can be agreed before you write code.
2. Follow the architecture and conventions in the root
   [README](README.md#development) and `product-knowledge/standards/`.
3. Make sure lint, formatting, type checks, and tests pass for every part
   you touched (see "Useful commands" in the README). Pre-commit hooks run
   the same checks.
4. Never commit secrets, real phone numbers, or real provider account
   details.
