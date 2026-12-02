> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 旧衣捐赠点时段推荐

旧衣循环运营调度员维护旧衣捐赠点近期排队观测，生成可追溯特征兜底的接收点推荐。旧衣运营按容量、距离和排队预测给出捐赠点建议。站点响应应在步行及排队后仍处于开放状态。

## 快速运行

在工程根目录执行以下命令。Python 使用 3.11，运行只需要标准库。

```sh
PYTHONPATH=src python3 -m textile_drop demo
PYTHONPATH=src python3 -m textile_drop seed
PYTHONPATH=src python3 -m textile_drop request sample_data/request.json
PYTHONPATH=src python3 -m textile_drop publish sample_data/diversion_amendment.json
PYTHONPATH=src python3 -m textile_drop divert sample_data/diversion_batch.json
PYTHONPATH=src python3 -m unittest
```

`demo` 单次输出正常请求、增量变更、异常结果和回滚结果，使用临时目录。演示查询为 `textile drop district:station`。损坏或过期的现场样本采用显式兜底，展示保守到访预估。

傍晚多户集中捐衣时，先发布 `sample_data/diversion_amendment.json` 登记各站点可收衣类和袋位（图书亭是唯一开放的厚被点），再用 `divert` 提交 `sample_data/diversion_batch.json`。分流单按稀缺优先给厚被留位，普通衣物户绕行更远站点，不收的衣类（如布艺软装）列入 `unscheduled`；同一 `batch_id` 重试返回相同回执，不重复占位。

容器启动后可查看服务状态及当前发布版。

```sh
docker compose up -d --build
curl -sf http://127.0.0.1:18211/healthz
curl -sf http://127.0.0.1:18211/routes
curl -sf http://127.0.0.1:18211/api/textiles/dropoffs \
  -H 'Content-Type: application/json' --data-binary @sample_data/request.json
```

`seed`、`request`、`publish`、`rollback`、`health`、`routes`、`serve` 可通过 `python3 -m textile_drop --help` 查看。`--db` 指定持久化位置，默认 `var/catalog.json`。Compose 数据存放在命名卷中，重建服务容器后仍有效。支持具备 pytest 的环境直接执行 `pytest -q`。

## 使用说明

- [接口、数据和发布约定](docs/SPEC.md)
- [业务模块与边界操作](docs/DEPTH.md)
- [实际演练步骤](docs/OPERATIONS.md)
- [维护时的隐私与权限约定](docs/ACCESS.md)
