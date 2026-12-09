# Decision report

## Measurement conditions

| Item | Result |
|---|---|
| Mode and model | mock, offline |
| Threshold rationale | Require at least 4 net improvements, at most 2 regressions, no protected regressions, no critical failures, and at most 20% token growth. |
| Candidate origin | Generated from the dev trace and learner idea; not the example candidate and not manually edited. |

## Evidence

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 5df19192cdb9afc5c844573d8cc151685f430ce08e83a5c50aba694d716597b0 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 15 pp |
| Dự đoán Δtoken | 8 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 15 / 10 / 5 / 10 |
| Hồi quy protected | 0 |
| Δpass | 12,50 pp |
| McNemar exact p | 0,3018 |
| Khoảng tin cậy 90 % | -2,50 đến 27,50 pp |
| Δtoken | 5,02 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Reasoning

The proposed lesson was based on the three dev tasks in the `chunk:edge_empty` cluster:
`dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, and `dev-chunk-f227677edf`.
Their evaluator events showed repeated edge-empty failures after visible tests passed.

The candidate improved 10 tasks and regressed 5. Although the net gain was +5 tasks,
the regression count exceeded the preregistered maximum of 2, so the gate correctly
rejected the release. Token growth was within the 20% limit and no protected task
was regressed in the final paired report.

The validation is limited to 40 paired validation tasks and a mock model. Held-out
performance is CHUA DO. The next step would be to test the locked candidate on the
held-out split without changing the candidate or thresholds.
