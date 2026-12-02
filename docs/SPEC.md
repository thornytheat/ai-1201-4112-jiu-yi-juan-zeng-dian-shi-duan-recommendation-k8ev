# 旧衣捐赠点时段推荐接口与数据

地理距离与排队上界共同排序，保留样本模式、特征版本和估计区间。

## 请求与回复

`POST /api/textiles/dropoffs` 传入 `query`、整数 Unix 秒 `at`、可选 `request_id`、`limit`、`revision`、`previous` 和 `options`。`district` 选择查询区，示例用 `station`。`options.donation_drop_need` 可加边界条件。`donation_stream_filter` 只能选择发布配置登记的来源。完整可运行请求在 `sample_data/request.json`。

输出结果包含判定时刻、发布版、当前生效版、状态、候选脱落原因与结果凭据。每个 `donation_station` 都指向明确的行版本。业务测量字段可随记录携带 `remaining_bag_slots`、`intake_kilos`、`opening_length_minutes`、`dropoff_queue_minutes`。额外计算值 `mean_bag_allowance_kg` 的单位是 `kg/bag`，并注明规则版本和参与计算的观察批次。

搜索尽量使用发布版与请求时刻确定的输入。相同请求标识携带不同内容或跨当前版本重放时返回 409。分页游标随目录版本失效。问答引用以 Unicode 字符位置切取原文。

## 批量分流清单

`POST /api/textiles/diversions` 面向社区傍晚集中捐衣，一次接收一批住户订单，输出每户去向和未排上名单，需要操作员令牌。请求包含 `batch_id`、整数 Unix 秒 `at`、`district`、可选 `pickup_mode` 与 `orders`；每个订单含 `order_id`、`household`、`fraction`、整数 `bags` 和住户坐标 `origin`。登记的衣类为 `thick-bedding`、`everyday-clothing`、`outerwear`、`footwear`、`bags`、`soft-furnishings`。

站点行可用 `accepted_textile_fractions` 声明可收衣类；未声明时按普通旧衣点兜底，只收普通衣物、外套、鞋和箱包，厚被与软装默认不派。派单沿用既有开放状态、有效窗口、`stop_sale`、取件方式和安全窗口筛选，站点不收的衣类不会出现在去向里。每站本批复核后的占用不得超过发布的 `remaining_bag_slots`，多组（多次调用）共享同一空位池：台账汇总此前批次的占用再计算本次空位。

分流按可选站点宽度做稀缺优先排序（如厚被只有图书亭收，最先留位），同宽度再按袋数和 `order_id` 确定性打破并列，因此输入顺序变化不改变结果。回复的 `assignments` 给出站点、步行米和派单后剩余袋位，`unscheduled` 区分 `fraction-not-accepted`（没有站点收这一衣类）与 `no-capacity-left`（能收的站点空位已占满），并附 `station_loads` 对账。同一 `batch_id` 重试携带相同订单时返回同一份回执（含相同 `receipt`），不会重复占位；携带不同订单或换调用方返回 409。

## 发布与查询状态

持久化采用加锁、写入临时文件并同步后原子替换的 JSON。`base` 控制预期版本，`operation_id` 使写入可重试。`upsert` 写入完整行，`remove` 从目录中撤下，`ban` 是不可由回滚恢复的撤销。`settings` 是合并进版本配置的完整顶层字段集合。普通有效窗口统一使用左闭右开区间。`POST /api/rollbacks` 需要 `base`、`to` 与 `operation_id`，回滚生成新版本。

`GET /healthz` 返回就绪状态和版本。`GET /routes` 返回已启用接口。读取请求须用 `application/json`，变更通过环境变量配置的操作员凭据授权。成功为 200，校验错误包含 `error` 与 `message`，过期游标和状态冲突为 409。
