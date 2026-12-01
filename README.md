# 净缸 · 社区制皂模具脱模时段签发

青蕨里社区手作站的模拟课程由 5 名值班人员轮换。练习板用合成批次模拟模具占架，值班员以前抄写哪批何时进架、何时观察。观察结束仍在模的批次经常被漏掉，第一次复核未通过时纸表停在原时间，后班看到复核通过就可能提前占用冷却架。这个后端以带右删失的时间模型给出排程窗，再按两次观察和独立签审管理实际模拟占架。本仓库只处理合成数据和工位排程。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:18389/health
curl -fsS http://127.0.0.1:18389/openapi.json
```

网关、FastAPI 和 PostgreSQL 使用 18389、19389、17889，绑定回环地址。启动时迁移并初始化三个演示架、三个账号和 72 条历史。seed 按键幂等。改代码后重建 API 和 Worker。若直接在宿主开发，从 `backend/` 安装 `requirements.txt`，设置 `DATABASE_URL`、`REDIS_URL`、`PROJECT_ID` 与 `JWT_SECRET`，分别运行 `uvicorn main:app --reload` 和 `python -m core.queue_worker`。Compose 密码、JWT、端口和 `SEED_DEMO` 可在环境文件配置。

| 目录或服务 | 职责 |
|---|---|
| `gateway/` | Nginx HTTP API 反代和登录限流 |
| `backend/core/` | 身份、审计、巡检和作业状态 |
| `backend/domain/` | 架位、进架、删失似然、预约观察和签审 |
| `backend/migrations/` | PostgreSQL 16 领域记录、外键和占架唯一索引 |
| `backend/scripts/` | 幂等演示数据与账号 |
| Worker 和 Redis | 调度独立拟合，Redis 保存心跳 |

## 账号

| 角色 | 演示密码 | 主要操作 |
|---|---|---|
| admin | `admin-hexin-demo` | 新建架位、补录合成历史、签发架位释放单、查审计 |
| operator | `operator-hexin-demo` | 创建占架批次、启动拟合、预约和录入模拟观察 |
| viewer | `viewer-hexin-demo` | 读取架位、预测、观察及签发单 |

访问 `POST /auth/login` 取得 Bearer token。角色依赖位于 `core/access.py` 和迁移 001。形状分类和占架阶段在 `domain/loads.py`、`domain/windows.py` 和迁移 010。模拟观察类型在 `domain/observations.py` 和迁移 030。签发阶段在 `domain/signs.py` 和迁移 040。

## 值班剧本

1. 08:00，从 `GET /racks/RACK-N01` 查询空位。操作员用 `POST /loads` 提交 `load_ref`、`rack_code`、`mold_form`、`units` 与 `loaded_at`。RACK-N01 可放 8 个模拟件，登记 7 个后完全占用该架。RACK-N02 容量只有 4，放同批模拟件会被拒绝。
2. 08:04，操作员 `POST /loads/{ref}/forecast` 排队。72 条合成记录含 53 次已见清架和 19 条右删失。查 `GET /jobs/{id}` 与 `GET /loads/{ref}/forecast`，得到该批次的建议复核时间窗。
3. 待窗口起点，用 `POST /loads/{ref}/book-window` 携带 `booked_for`。第一看须落在建议时段内，观察时刻早于已预约时间会被拦截。
4. 第一看用 `POST /loads/{ref}/observations` 登记 `check_ref`、`sensed_at`、`outcome` 和 `note`，模拟结果为 still_binding。批次保留在架上，同时禁止签发和立刻重约。
5. 31 分钟后进行第二轮模拟检查。结果 clear_mock，进入待签；下一批此时依然不能占架，上一笔未通过的观察也不可用于签发。
6. 班长用 `POST /loads/{ref}/release` 携带本批最新通过的 `check_ref` 签发。签发单和释放状态同事务落库，`GET /loads/{ref}/release` 可查回执。操作者签发会被拒绝。
7. 后班在 `GET /racks/RACK-N01` 查到可用，并创建下一批。新增一组合成的长截尾观察只影响后来批次的拟合，原签发单、原始窗口及两次观察继续可查。

## 拟合口径

在模型中，`log(η) = β₀ + β₁ × (units − 6)/3 + β₂ × I(详细型)`，形状参数 `k = exp(s)`。对已观察到清架的时长 `t`，纳入 Weibull 密度的对数。观察结束时仍在架的记录在 `t` 右删失，纳入 `log S(t) = −(t/η)^k`，表示该批至少持续了 `t` 且未见清架。使用 SciPy L-BFGS-B 最小化合计负对数似然，提供解析梯度；若有效事件不足八条、右删失不足四条、协变量缺少变化或优化未收敛，则任务失败。每批保存历史摘要、样本数、形状、回归系数及似然值。模型以 65% 和 85% 分位生成模拟观察时段，复核、暂缓间隔和签发全部为内部排程演练规则。

软件许可见 LICENSE。
