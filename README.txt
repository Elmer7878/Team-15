# Canteen Smart Ordering & Meal-Pickup Scheduling System

Team 15 · Software Engineering course project · Macau University of Science and Technology

Something gone wrong on oct.22 when we tried to submit to Github that we didn't submit it successfully. A week later we still have the same problem and can't find a solving method.

## 运行

需要 Python 3.8 或更高版本。在本目录执行：

```bash
python run.py
```

首次运行会自动创建并填充 `data/canteen.db`。其他命令：

```bash
python run.py --reset       # 重建演示数据库（会清除手工订单）
python run.py --port 8766   # 更换端口
```

| 地址 | 页面 |
|---|---|
| http://127.0.0.1:8765/ | 学生端 |
| http://127.0.0.1:8765/staff | 食堂窗口端 |
| http://127.0.0.1:8765/admin | 管理端看板 |
| http://127.0.0.1:8765/api/meta | JSON 服务信息 |

## 完整流程

1. 学生端查看窗口排队区间，在 Menu 中选择同一品类的菜品。
2. Checkout 选择取餐时段，下单并通过沙箱支付（不发生真实扣款）。
3. 窗口端选择对应窗口，点击 Mark ready，再点击 Picked up。
4. 管理端查看订单、营收、窗口利用率、负载、热销菜品与备餐建议。

## 工程结构

```text
run.py
canteen/
  config.py          全局业务参数
  db.py              SQLite 数据层
  seed.py            10 个窗口、50 条菜品记录与演示历史
  queue_service.py   排队估计与取餐时段
  dispatcher.py      最早完成与负载均衡派单
  order_service.py   订单状态机
  analytics.py       经营分析
  api.py             JSON API 路由
  http_server.py     HTTP 服务与后台任务
web/
  index.html         学生端
  staff.html         窗口端
  admin.html         管理端
  assets/            样式与前端逻辑
tests/
  test_system.py     数据、业务与 HTTP 全生命周期测试
```

## 验证

```bash
python -m unittest discover -s tests -v
```

测试使用临时数据库和随机空闲端口，不会改动 `data/canteen.db`。

## 演示边界

- 微信登录与微信支付为本地沙箱；生产环境需接入官方接口。
- 窗口心跳由后台线程模拟；超过 120 秒未上报会显示数据不可用。
- 等待时间以区间展示，不构成精确承诺。
- 本地使用 HTTP；生产部署应启用 HTTPS、身份认证与访问控制。
