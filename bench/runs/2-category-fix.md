Model `qwen2.5:7b`, 26 files (20 with one seeded bug, 6 clean), temperature from config.

| | specialists | generalist |
|---|---|---|
| Bugs caught (within ±3 lines) | 55% (11/20) | 40% (8/20) |
| Bugs caught, any line | 60% | 45% |
| Logic bugs caught | 40% | 20% |
| Security bugs caught | 70% | 60% |
| Precision | 79% | 67% |
| False alarms (total) | 3 | 4 |
| Clean files flagged | 1/6 | 2/6 |
| Findings dropped by schema validation | 0 | 0 |
| Unknown categories kept under a fallback | 0 | 1 |
| Model time, all cases | 78.9 s | 73.5 s |
