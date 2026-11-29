# 模块与边界

领域 AI/ML / 传统ML。海关待放单必须具备双签复核员。模型是Huber 稳健回归。

## 功能模块

| 模块 | 职责 | 子包 | 核心源码 | 独立验证 |
| --- | --- | --- | --- | --- |
| M1 | 单据接收与隔离 | reefer_tickets | `src/berthclock/reefer_tickets/service.py` `src/berthclock/reefer_tickets/contracts.py` | `tests/test_reefer_tickets.py` |
| M2 | 时点修订与回执切片 | release_clock | `src/berthclock/release_clock/service.py` `src/berthclock/release_clock/contracts.py` | `tests/test_release_clock.py` |
| M3 | 信号编码与样本分布 | berth_features | `src/berthclock/berth_features/service.py` `src/berthclock/berth_features/contracts.py` | `tests/test_berth_features.py` |
| M4 | 模型训练和单据估值 | delay_huber | `src/berthclock/delay_huber/service.py` `src/berthclock/delay_huber/contracts.py` | `tests/test_delay_huber.py` |
| M5 | 基线回验与拒识 | demurrage_replay | `src/berthclock/demurrage_replay/service.py` `src/berthclock/demurrage_replay/contracts.py` | `tests/test_demurrage_replay.py` |
| M6 | 工位和容量分派 | dispute_queue | `src/berthclock/dispute_queue/service.py` `src/berthclock/dispute_queue/contracts.py` | `tests/test_dispute_queue.py` |
| M7 | 渠道会计和历史效果回放 | reefer_cases | `src/berthclock/reefer_cases/service.py` `src/berthclock/reefer_cases/contracts.py` | `tests/test_reefer_cases.py` |
| M8 | 签发事务、重试与归档 | berth_ledger | `src/berthclock/berth_ledger/service.py` `src/berthclock/berth_ledger/contracts.py` | `tests/test_berth_ledger.py` |
| M9 | 当班备付额与片区留款对账 | reefer_cases | `src/berthclock/reefer_cases/reserve.py` | `tests/test_shift_reserve.py` |

## 边界复核

| 编号 | 业务或模型后果 | 处理位置 | 验证用例 |
| --- | --- | --- | --- |
| TRAP-31 | 非有限标签会污染拟合 | `src/berthclock/delay_huber/service.py` | `tests/test_delay_huber.py::test_trap_31_nonfinite_training_target_is_rejected` |
| TRAP-32 | 常量读数导致缩放除零 | `src/berthclock/berth_features/service.py` | `tests/test_berth_features.py::test_trap_32_constant_signal_keeps_nonzero_scale` |
| TRAP-37 | 缺失和真实中位数不可混成一类 | `src/berthclock/berth_features/service.py` | `tests/test_berth_features.py::test_trap_37_missing_flag_has_its_own_feature` |
| TRAP-41 | 未来修订污染当时计划 | `src/berthclock/release_clock/service.py` | `tests/test_release_clock.py::test_trap_41_future_revision_is_not_visible` |
| TRAP-42 | 未成熟标签进训练窗 | `src/berthclock/release_clock/service.py` | `tests/test_release_clock.py::test_trap_42_training_label_at_cutoff_is_mature` |
| TRAP-43 | 未知类别静默自动派工 | `src/berthclock/demurrage_replay/service.py` | `tests/test_demurrage_replay.py::test_trap_43_unknown_cohort_cannot_be_automatically_dispatched` |
| TRAP-44 | 空校准桶显示假零 | `src/berthclock/demurrage_replay/service.py` | `tests/test_demurrage_replay.py::test_trap_44_empty_reliability_bins_have_no_fake_zero` |
| TRAP-51 | 相同冻结窗重复拟合漂移 | `src/berthclock/delay_huber/service.py` | `tests/test_delay_huber.py::test_trap_51_retraining_same_frozen_window_is_reproducible` |
| TRAP-54 | 批推理顺序影响个单结果 | `src/berthclock/delay_huber/service.py` | `tests/test_delay_huber.py::test_trap_54_batch_order_does_not_change_a_forecast` |
| TRAP-19 | 裁决顺序随输入排序变化 | `src/berthclock/dispute_queue/service.py` | `tests/test_dispute_queue.py::test_trap_19_priority_is_order_independent` |
| TRAP-23 | 隔离窗边界被重复归档 | `src/berthclock/release_clock/service.py` | `tests/test_release_clock.py::test_trap_23_embargo_membership_is_half_open` |
| TRAP-26 | 旧版本覆盖签发 | `src/berthclock/berth_ledger/service.py` | `tests/test_berth_ledger.py::test_trap_26_stale_version_preserves_signed_document` |
| TRAP-61 | 逐票留足压死周转金 | `src/berthclock/reefer_cases/reserve.py` | `tests/test_shift_reserve.py::test_district_reserve_is_shared_not_one_ledger_per_ticket` |
| TRAP-62 | 全港单一费率漏掉同片区一起低估 | `src/berthclock/reefer_cases/reserve.py` | `tests/test_shift_reserve.py::test_district_rate_uses_worst_shift_not_ticket_average` |
| TRAP-63 | 晚到账单混进费率表 | `src/berthclock/reefer_cases/reserve.py` | `tests/test_shift_reserve.py::test_late_bill_only_checks_the_forecast_and_never_moves_the_reserve` |
| TRAP-64 | 样本不足时片区出现零备付 | `src/berthclock/reefer_cases/reserve.py` | `tests/test_shift_reserve.py::test_sparse_district_borrows_port_rate_and_keeps_a_floor` |
| TRAP-65 | 片区留款与全港总额对不上 | `src/berthclock/reefer_cases/reserve.py` | `tests/test_shift_reserve.py::test_shift_reserve_district_totals_match_the_port_total` |
| TRAP-66 | 账单确认后仍在备付 | `src/berthclock/reefer_cases/reserve.py` | `tests/test_shift_reserve.py::test_settled_tickets_leave_the_reserve` |
