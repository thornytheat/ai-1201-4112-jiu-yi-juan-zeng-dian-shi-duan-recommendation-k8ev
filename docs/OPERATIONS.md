# 旧衣捐赠点时段推荐运行演练

当旧衣循环运营调度员验证一次变更时，先用命令行运行 `PYTHONPATH=src python3 -m textile_drop demo`，核对初始回执和异常回执的 `release` 与 `state`。正常请求为 `textile drop district:station`。损坏或过期的现场样本采用显式兜底，展示保守到访预估。

随后启动容器并调用 `/api/textiles/dropoffs`。用样例请求确认当前版本和 `donation_station`，再用管理员凭据发布 `sample_data/amendment.json`。正常场景返回 `collection-advised`。样例事故后预期状态为 `collection-advised`，恢复请求预期为 `collection-advised`。

完成时，检查正常与事故状态的原因和观测版本都能对账。重新启动同一数据目录，确认服务继续读取最后版本。遇到 409 时先读取 `/healthz`，审查操作的版本与标识再决定重试。
