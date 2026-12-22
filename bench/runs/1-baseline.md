Model `qwen2.5:7b`, 26 files (20 with one seeded bug, 6 clean), temperature from config.

| | specialists | generalist |
|---|---|---|
| Bugs caught (within ±3 lines) | 50% (10/20) | 40% (8/20) |
| Bugs caught, any line | 55% | 45% |
| Logic bugs caught | 40% | 30% |
| Security bugs caught | 60% | 50% |
| Precision | 67% | 62% |
| False alarms (total) | 5 | 5 |
| Clean files flagged | 2/6 | 2/6 |
| Findings dropped by schema validation | 2 | 2 |
| Model time, all cases | 96.2 s | 82.9 s |

specialists: rejected categories `command-injection` ×1, `resource-leak` ×1

generalist: rejected categories `command-injection` ×1, `logic-error` ×1
