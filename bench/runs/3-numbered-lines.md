Model `qwen2.5:7b`, 26 files (20 with one seeded bug, 6 clean), temperature from config.

| | specialists | generalist |
|---|---|---|
| Bugs caught (within ±3 lines) | 75% (15/20) | 60% (12/20) |
| Bugs caught, any line | 75% | 60% |
| Logic bugs caught | 70% | 40% |
| Security bugs caught | 80% | 80% |
| Precision | 65% | 92% |
| False alarms (total) | 8 | 1 |
| Clean files flagged | 1/6 | 1/6 |
| Findings dropped by schema validation | 0 | 0 |
| Unknown categories kept under a fallback | 0 | 1 |
| Model time, all cases | 122.9 s | 70.0 s |
