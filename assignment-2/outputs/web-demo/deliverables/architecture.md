# 架构设计文档（architecture.md）

## 模块划分

系统遵循单一职责与松耦合原则，划分为以下四个核心模块：

- **API Gateway 模块**  
  负责统一入口、身份鉴权（JWT校验）、请求路由与限流。不处理业务逻辑，仅转发标准化请求至下游服务。

- **Core Business 模块**  
  实现 REQ-2 所述核心业务逻辑：支持多源数据融合分析、动态策略生成与实时决策输出。包含 `DataFusionService`、`PolicyEngine` 和 `DecisionOrchestrator` 三个子组件，均通过接口契约交互，无跨模块直接依赖。

- **Persistence 模块**  
  封装所有数据持久化操作，对外仅暴露 `DataRepository` 接口。内部按数据特征分库：
  - `analysis_result` 表（PostgreSQL）：存储结构化分析结果，主键 `id: UUID`，字段含 `timestamp: TIMESTAMPTZ`, `strategy_id: TEXT`, `outcome: JSONB`；
  - `raw_source_snapshot` 表（TimescaleDB）：时序快照，含 `source_id: TEXT`, `ingest_time: TIMESTAMPTZ`, `payload: BYTEA`；
  - 元数据缓存使用 Redis（TTL=300s），键格式为 `meta:<entity_type>:<id>`，值为序列化 JSON。

- **Integration 模块**  
  提供外部系统对接能力，含 Webhook 发送器、MQTT 客户端及 REST Adapter。所有出站调用经 `ExternalClient` 抽象，支持熔断与重试策略。

模块间通信采用同步 HTTP（Gateway ↔ Core）与异步事件总线（Core → Integration），事件格式遵循 CloudEvents 1.0 规范。

## 数据格式约定

### 输入数据（REQ-2 约束）
```json
{
  "source_id": "src-7a2f",
  "timestamp": "2024-06-15T08:23:41.123Z",
  "payload": {
    "metrics": { "cpu_usage_pct": 82.4, "memory_mb": 4520 },
    "tags": ["prod", "us-east-1"]
  }
}
```
- `source_id`: 非空字符串（正则 `^src-[a-z0-9]{4}$`）
- `timestamp`: ISO 8601 UTC 时间戳，精度毫秒
- `payload`: 任意嵌套 JSON 对象，最大深度 8，总大小 ≤ 2MB

### 输出数据（决策结果）
```json
{
  "decision_id": "dec-9b4e8c1f",
  "generated_at": "2024-06-15T08:23:45.789Z",
  "strategy_applied": "auto-scale-v2",
  "actions": [
    {
      "type": "scale_up",
      "target": "service-api",
      "delta": 2,
      "valid_until": "2024-06-15T08:38:45.789Z"
    }
  ],
  "confidence_score": 0.93
}
```
- `decision_id`: UUID v4 格式
- `actions`: 非空数组，每项 `type` 必须为预定义枚举值（`scale_up`, `scale_down`, `notify`, `throttle`）
- `confidence_score`: 浮点数 ∈ [0.0, 1.0]，保留两位小数

## 接口约定

### Core Business 模块对外接口（REST）

| 方法 | 路径 | 功能 | 请求体格式 | 响应状态 |
|------|------|------|-------------|-----------|
| POST | `/v1/decide` | 触发决策流程 | `InputData`（见上文） | `201 Created` + `DecisionResult`（见上文） |
| GET  | `/v1/health` | 模块健康检查 | — | `200 OK` + `{"status":"healthy","uptime_sec":1247}` |

所有接口响应头包含 `X-Request-ID: UUID` 与 `Content-Type: application/json; charset=utf-8`。错误响应统一返回 `4xx/5xx` + RFC 7807 兼容 Problem Details JSON。

### Persistence 模块内部契约

`DataRepository` 接口定义（伪代码）：
```java
interface DataRepository {
  CompletableFuture<Void> storeAnalysisResult(AnalysisResult result);
  CompletableFuture<List<AnalysisResult>> queryByTimeRange(Instant from, Instant to);
  CompletableFuture<Optional<RawSnapshot>> fetchLatestSnapshot(String sourceId);
}
```
其中 `AnalysisResult` 与 `RawSnapshot` 为不可变 DTO，字段与数据库表严格一一映射，无业务逻辑。