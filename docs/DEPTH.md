# 旧衣捐赠点时段推荐业务模块和回归

- 领域为 AI/ML - 搜索与推荐。
- 旧衣循环运营调度员由旧衣捐赠点近期排队观测生成可追溯特征兜底的接收点推荐。
- 状态路径为 接收点版 → 可接收类别 → 排队特征及兼容转换 → 步行与等待推荐。

## 功能模块

| 模块 | 工作内容 | 入口 | 核心文件 | 测试 |
| --- | --- | --- | --- | --- |
| M1 捐赠点版本簿 | 捐赠点版本簿 | `/api/textiles/dropoffs` | `src/textile_drop/dropoff_revisions/contracts.py` `src/textile_drop/dropoff_revisions/index_storage.py` `src/textile_drop/dropoff_revisions/service.py` | `tests/test_dropoff_revisions.py` |
| M2 旧衣类别筛选 | 旧衣类别筛选 | `/api/textiles/dropoffs` | `src/textile_drop/textile_fractions/contracts.py` `src/textile_drop/textile_fractions/formulation.py` `src/textile_drop/textile_fractions/service.py` | `tests/test_textile_fractions.py` |
| M3 接收点召回 | 接收点召回 | `/api/textiles/dropoffs` | `src/textile_drop/donation_point_reach/contracts.py` `src/textile_drop/donation_point_reach/matching.py` `src/textile_drop/donation_point_reach/service.py` | `tests/test_donation_point_reach.py` |
| M4 可接收容量 | 可接收容量 | `/api/textiles/dropoffs` | `src/textile_drop/collection_capacity/contracts.py` `src/textile_drop/collection_capacity/conditions.py` `src/textile_drop/collection_capacity/service.py` | `tests/test_collection_capacity.py` |
| M5 现场排队特征 | 现场排队特征 | `/api/textiles/dropoffs` | `src/textile_drop/visit_observations/contracts.py` `src/textile_drop/visit_observations/observations.py` `src/textile_drop/visit_observations/service.py` | `tests/test_visit_observations.py` |
| M6 步行与等待顺序 | 步行与等待顺序 | `/api/textiles/dropoffs` | `src/textile_drop/detour_order/contracts.py` `src/textile_drop/detour_order/selection.py` `src/textile_drop/detour_order/service.py` | `tests/test_detour_order.py` |
| M7 捐赠点建议 | 捐赠点建议 | `/api/textiles/dropoffs` | `src/textile_drop/donation_advice/contracts.py` `src/textile_drop/donation_advice/receipt.py` `src/textile_drop/donation_advice/service.py` | `tests/test_donation_advice.py` |
| M8 傍晚批量分流 | 多户捐衣的批量分流清单 | `/api/textiles/diversions` | `src/textile_drop/diversion_plan/contracts.py` `src/textile_drop/diversion_plan/planning.py` `src/textile_drop/diversion_plan/service.py` | `tests/test_diversion_plan.py` |

## 边界条件与证据

| 类型 | 触发 | 影响 | 处理 | 处理位置 | 测试 |
| --- | --- | --- | --- | --- | --- |
| TRAP-54 | 发布版本与倒排错配 | 变更后历史版误用新倒排 | 按历史版本读取索引并验证回滚 | `src/textile_drop/dropoff_revisions/index_storage.py` | `tests/test_dropoff_revisions.py::TestReleaseLedger::test_release_restores_previous_postings` |
| TRAP-45 | Unicode 展开偏移 | 用归一化字符位置切原文 | 保留原始字符区间 | `src/textile_drop/textile_fractions/formulation.py` | `tests/test_textile_fractions.py::TestQueryIntake::test_offsets_point_back_to_original_input` |
| TRAP-53 | 批次内输入顺序变化 | 同一个检索被同批其他记录影响 | 按独立查询评分并确定性打破并列 | `src/textile_drop/donation_point_reach/matching.py` | `tests/test_donation_point_reach.py::TestRetrieval::test_permuting_visible_records_keeps_same_order` |
| TRAP-44 | 异常行污染候选 | 无效时钟越过资格筛选 | 逐条掩码和记录原因 | `src/textile_drop/collection_capacity/conditions.py` | `tests/test_collection_capacity.py::TestEligibility::test_malformed_dates_are_masked_independently` |
| TRAP-42 | 观察数据发生在请求以后 | 未来记录抬高线上值 | 观测和接收时间同时对齐 | `src/textile_drop/visit_observations/observations.py` | `tests/test_visit_observations.py::TestOperationalSignals::test_invalid_source_clock_is_excluded` |
| TRAP-32 | 无效排序数值 | NaN 破坏顺序和 JSON | 在排序前拦截非有限值 | `src/textile_drop/detour_order/selection.py` | `tests/test_detour_order.py::TestLiveSelection::test_irrelevant_numeric_outlier_does_not_propagate` |
| TRAP-19 | 异常发布中的业务前置条件 | 按正常流程继续下发项目 | 输出领域兜底或对应经核验的备用估算 | `src/textile_drop/donation_advice/receipt.py` | `tests/test_donation_advice.py::TestIssuedResult::test_malformed_input_yields_an_auditable_fallback` |
| TRAP-61 | 朴素就近贪心把稀缺衣类（厚被）的唯一站点占满 | 拎普通衣物的几户都离图书亭最近，先到先得会让厚被户当天无站可交 | 按可选站点宽度做稀缺优先排序，先给厚被留位，普通衣物户绕行西站/集市 | `src/textile_drop/diversion_plan/planning.py` | `tests/test_diversion_plan.py::TestDiversionPlanning::test_nearest_first_stranding_thick_bedding_is_avoided_by_shipped_planner` |
| TRAP-62 | 同一张分流单重试或多组并发提交重复占位 | 站点袋位被重复扣减，超出 `remaining_bag_slots` | 批次台账按 `batch_id` 幂等去重，跨批汇总已占袋位，写操作在文件锁内串行 | `src/textile_drop/diversion_plan/service.py` | `tests/test_diversion_plan.py::TestDiversionDesk::test_concurrent_distinct_batches_never_over_reserve_a_station` |
