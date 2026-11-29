# 签发和排查

1. `GET /api/inbox` 确认隔离原因，`GET /api/model/backcheck` 检查历史表现。
2. `GET /api/plan` 获取待签发计划。在候补和留置中抽查单据去向，核对 `opening = used + remaining + reserved`。预览中的 `reserve` 是当班备付额，按片区列出留款、费率与依据，`reconciliation.balanced` 必须为真；`alternatives` 给出逐票全额与全港单一费率的对照。账单确认后 `POST /api/settlements` 提交票号，或 `cli reserve` 复核。
3. 按预览内容原样提交 `budget` 和 `document`，把读到的登记 `version` 填入 `expected_version`。`operator` 填当班签发人。重新提交同一份计划返回原版本和 `replay=true`，使用旧台账请求签发另一份计划返回 409。
4. `GET /api/releases/版本号` 读取实际落库结果。生成 CSV 可用 `docker compose exec -T app python -m berthclock.cli plan --export /tmp/plan.csv`。导出包含签发范围外的候补和留置行。
5. `docker compose down` 停止服务。卷 `register` 保留签发版本，本地服务监听环回地址，适合演练和评测。
