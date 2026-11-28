# 模拟业务单据

`reefer_tickets.csv` 保存港区冷藏箱滞期复核的历史和当前单。`release_clock_receipts.csv` 保存历史回执，当前单刻意没有真值。

样例含重复传输、同修订冲突、空读数、未来补录、迟到回执和新分类。`phase` 确定分区，`locked` 和 `clearance` 是受理状态。退回原因可由 `/api/inbox` 或 `inbox` 命令复查。
