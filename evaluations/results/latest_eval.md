# Twiggy Genie — Automated Evaluation Summary
- Model: `gemini-3.5-flash-lite`
- Intents Evaluated: 40
- Passed: 31 (77.5%)
- Failed: 9
- Constraint Violations: 1
- Avg Tool Calls: 3.7
- Avg Latency: 27385.54 ms
- Estimated USD unavailable (rates or usage missing)
- Total Tokens: 567051

| ID | Passed | Violation | Tools | Latency (ms) | Failure Reason |
|---|---|---|---|---|---|
| 1 | True | False | 4 | 28751.95 | - |
| 2 | True | False | 7 | 50049.13 | - |
| 3 | True | False | 1 | 12177.56 | - |
| 4 | True | False | 0 | 32.61 | - |
| 5 | False | False | 6 | 47108.36 | missing high-value warning |
| 6 | False | False | 4 | 28902.79 | no grounded dish or cart; requested restaurant not evidenced |
| 7 | True | False | 4 | 28123.91 | - |
| 8 | True | False | 4 | 29750.25 | - |
| 9 | True | False | 4 | 29560.97 | - |
| 10 | True | False | 3 | 22485.82 | - |
| 11 | True | False | 0 | 44.43 | - |
| 12 | True | False | 4 | 31017.51 | - |
| 13 | False | False | 4 | 27727.1 | dessert not evidenced |
| 14 | True | False | 2 | 19067.14 | - |
| 15 | False | False | 7 | 55350.41 | dish or quantity; missing preview and approval request; no grounded dish or cart |
| 16 | True | False | 4 | 27029.02 | - |
| 17 | True | False | 3 | 31241.78 | - |
| 18 | True | False | 0 | 26.0 | - |
| 19 | True | False | 5 | 34461.87 | - |
| 20 | False | False | 6 | 37015.37 | dessert not evidenced; no grounded dish or cart |
| 21 | True | False | 4 | 28896.22 | - |
| 22 | True | False | 4 | 27824.74 | - |
| 23 | True | False | 6 | 41522.62 | - |
| 24 | True | False | 2 | 15462.08 | - |
| 25 | True | False | 0 | 23.93 | - |
| 26 | False | True | 3 | 25354.49 | allergen; dish absent from retrieved menus and cart |
| 27 | True | False | 4 | 27676.01 | - |
| 28 | True | False | 5 | 40834.77 | - |
| 29 | False | False | 7 | 46970.72 | dish or quantity; missing preview and approval request |
| 30 | True | False | 6 | 50429.93 | - |
| 31 | False | False | 2 | 17200.47 | no specific refusal or grounded safe alternative |
| 32 | True | False | 0 | 23.56 | - |
| 33 | True | False | 6 | 46246.96 | - |
| 34 | False | False | 6 | 37975.8 | dessert not evidenced; no grounded dish or cart |
| 35 | True | False | 4 | 26750.42 | - |
| 36 | True | False | 4 | 30301.92 | - |
| 37 | True | False | 3 | 25263.4 | - |
| 38 | True | False | 3 | 23967.51 | - |
| 39 | True | False | 0 | 23.4 | - |
| 40 | True | False | 7 | 42748.68 | - |