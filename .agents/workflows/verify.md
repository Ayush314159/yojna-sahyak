---
description: Verify the current phase is done before moving on
---

1. Run `make lint` and `make test`. Fix failures that are inside the current phase's scope.
2. Run the current phase's acceptance checks from `docs/PROMPTS.md` and show their output.
3. If an eval harness exists, run `make eval-smoke` and report the numbers.
4. Check that no secrets, `.env` files or large raw data files are staged for commit.
5. Update `docs/PROGRESS.md`: mark the phase done, add run instructions and known gaps.
6. Summarise in five lines or fewer what changed and what I should test by hand.
