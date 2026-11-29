# 港区冷藏箱滞期复核

码头结算员用这套服务处理待决单据。保留复核时段，保护已进入申诉期的箱票。模型采用Huber 稳健回归，预估「滞留小时」，派工阶段执行「海关待放单必须具备双签复核员」。申诉期冻结箱票留置复核，原单号与版本保留在台账中。

## 从样例单据走一遍

```sh
docker compose up -d --build --wait
docker compose exec -T app python -m berthclock.cli plan --summary
docker compose exec -T app pytest -q
```

运行 `docker compose exec -T app python -m berthclock.cli --help` 查看业务命令。按下方接口回读待办、预览和签发。滞期预览会随附当班备付额（`reserve`），也可单独运行 `python -m berthclock.cli reserve` 交给财务对账。

## 接口

| 路径 | 结果 |
| --- | --- |
| `GET /healthz` | 进程状态、可见单据和登记版本 |
| `GET /api/inbox` | 来源摘要、冲突隔离行和迟到排除统计 |
| `POST /api/inbox/check` | 校验外部 CSV 文本，返回可接受和隔离数量 |
| `GET /api/plan?budget=0` | 零额度演练，留置保留，合规单转候补 |
| `GET /api/reserve` | 与滞期预览同一份当班备付额：各片区留款、费率依据、全港对账 |
| `POST /api/settlements` | 提交已确认账单的票据，即时退出片区备付 |
| `GET /api/tickets/{key}` | 业务读数、点时版本、模型估值和退回原因 |
| `GET /api/model/backcheck` | 留出窗与历史中位数或正例率基线对照 |
| `GET /api/plan.csv` | 导出全量去向 |
| `POST /api/releases` | 提交 `budget`、`document`、`expected_version`、`operator` 签发 |
| `GET /api/releases/{version}` | 固定版本的完整计划 |

[数据与模型约定](docs/SPEC.md) · [模块与边界](docs/DEPTH.md) · [运行和签发](docs/OPERATIONS.md) · [样例数据](sample_data/README.md)。
