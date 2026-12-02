# 旧衣捐赠点时段推荐变更回执

`sample_data/request.json` 是完整查询实例。`sample_data/field_catalog.json` 包含初始目录和演练变更。选择任一已记录的行更正，会在后续回执里看到该行的新版本。

运维需要对比 `textile_intake` 数据时，先查看 `release`、`live_release` 和记录的 `row_version`，再检查观察证据的 `rules_revision`。目录回滚可以恢复正常旧索引，永久撤回保持生效。

`sample_data/diversion_amendment.json` 给同一批站点补充 `accepted_textile_fractions` 并调整 `remaining_bag_slots`，配合 `sample_data/diversion_batch.json` 演练傍晚分流。分流回执 `POST /api/textiles/diversions` 以 `batch_id` 为幂等键：同单重放返回相同 `receipt` 且只占一次位，跨批次的占用累计在数据目录的批次台账中。
