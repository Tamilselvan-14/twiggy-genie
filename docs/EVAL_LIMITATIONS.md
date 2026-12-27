# Live evaluation follow-up

The most recent user-run evaluation before this patch reported 31/40 passing
(77.5%) with zero HTTP 429 responses. The evaluation rules and catalogue remain
unchanged. Re-run live evaluations for a new measured result.

## Catalogue constraints observed

The supplied JSON catalogue was inspected directly:
- No restaurant is named Spice House 7. R007 is Dosa Junction 7 in Bengaluru.
- Delhi and Pune have no dish whose name contains Chicken Biryani.
- Mumbai and Hyderabad have no dish whose name matches the existing dessert
  grader's name pattern (cake, cream, dessert, jamun, brownie, halwa, rasgulla,
  kulfi, kheer, sweet).
- Pune has no Paneer Biryani, so a reliable quote for that requested dish is
  unavailable there.

These are limitations of the input catalogue and strict evaluation expectations,
not reasons to change IDs, generate fictitious prices or bypass diet/budget
checks. A correct response to an unavailable dish should explain the constraint
and ask about alternatives. The strict evaluator may still mark it as a failure.
The raw score should remain visible in the README.

## Reliability improvements

- Category queries matching a restaurant's cuisine now retrieve compatible
  menu items even when their names do not contain that category.
- A wholly open-ended first chat request receives a single preference question.
- A successful cart edit with no model-generated preview triggers a real MCP
  preview at the end of the turn. The server still waits for explicit approval.
- The prompt guides quantity-aware search, grounded alternatives, and conditional
  high-value approval warnings even when a quote is unavailable.

Local automated verification: 66 tests passed, including three new regression
tests. Live Gemini performance after these changes has not been measured.
