# 架构设计文档（architecture.md）

## 模块划分

系统遵循单一职责与松耦合原则，划分为以下四个核心模块：

- **API Gateway 模块**  
  负责统一入口、身份鉴权（JWT校验）、请求路由与限流。不处理业务逻辑，仅转发标准化请求至下游服务。

- **Core Business 模块**  
  实现 REQ-2 所述核心业务逻辑：支持多源异构数据的结构化注册、元数据提取、一致性校验及版本快照生成。该模块无状态，依赖外部存储与事件总线。

- **Persistence 模块**  
  封装数据持久化能力，提供统一仓储接口（`DataAssetRepository`），内部实现分离：
  - `PostgreSQL`：持久化结构化元数据（资产ID、schema、owner、created_at、version_hash）；
  - `MinIO`（S3兼容）：存储原始数据文件与版本快照二进制包，按 `asset_id/version_hash/` 路径组织；
  - `Redis`：缓存高频访问的元数据摘要（TTL=15min）及分布式锁。

- **Event Bus 模块**  
  基于 Kafka 实现异步解耦，发布关键领域事件（如 `AssetRegistered`, `VersionSnapshotCommitted`），供审计、通知等下游系统消费。

模块间通过明确的进程内接口（Go interface）或 REST/gRPC 协议通信，禁止跨模块直接数据库访问。

## 数据持久化设计

### 核心实体与存储映射

| 实体           | 字段（关键子集）                                                                 | 存储位置       | 格式约束                     |
|----------------|----------------------------------------------------------------------------------|----------------|----------------------------|
| `DataAsset`    | `id` (UUID), `name` (string, ≤128), `schema` (JSON Schema v7), `owner` (email), `created_at` (RFC3339) | PostgreSQL     | `schema` 字段为 JSONB 类型，强制校验有效性 |
| `AssetVersion` | `asset_id`, `version_hash` (SHA-256), `file_size_bytes` (int64), `committed_at` (RFC3339) | PostgreSQL + MinIO | `version_hash` 作为 MinIO 对象 key 后缀；`file_size_bytes` ≥ 0 |
| `MetadataCache`| `asset_id`, `summary` (JSON), `updated_at` (RFC3339)                            | Redis          | TTL 固定为 900 秒；value 为 UTF-8 编码 JSON |

### 数据一致性保障
- 所有写操作采用“先写主库（PostgreSQL），后发事件”模式；
- MinIO 文件上传与 PostgreSQL 记录插入通过 Saga 模式协调（`CreateVersionSaga`），失败时自动回滚已提交记录并清理 MinIO 临时对象；
- Redis 缓存通过事件驱动更新（监听 `AssetRegistered` 事件触发预热）。

## 接口约定

### 外部 API（REST over HTTPS，v1）

- **POST `/v1/assets`**  
  - Request Body（JSON）：
    ```json
    {
      "name": "sales_q3_2024",
      "schema": { "type": "object", "properties": { "order_id": { "type": "string" } } },
      "owner": "data-eng@company.com",
      "file": "base64-encoded-bytes"
    }
    ```
  - Response（201 Created）：
    ```json
    {
      "asset_id": "a1b2c3d4-...",
      "version_hash": "sha256:5f8...e2a",
      "committed_at": "2024-09-01T12:34:56Z"
    }
    ```

- **GET `/v1/assets/{asset_id}/versions/{version_hash}`**  
  - Response（200 OK）：
    ```json
    {
      "asset_id": "a1b2c3d4-...",
      "version_hash": "sha256:5f8...e2a",
      "file_size_bytes": 1048576,
      "schema": { "...": "..." },
      "owner": "data-eng@company.com",
      "committed_at": "2024-09-01T12:34:56Z"
    }
    ```

### 内部模块接口（Go interface）

```go
type DataAssetRepository interface {
    Create(ctx context.Context, asset DataAsset) error
    GetVersion(ctx context.Context, assetID, versionHash string) (*AssetVersion, error)
    ListVersions(ctx context.Context, assetID string) ([]AssetVersion, error)
}

type EventPublisher interface {
    Publish(ctx context.Context, event DomainEvent) error
}
```

所有接口输入输出均使用值对象（Value Object）封装，禁止暴露底层存储细节（如 SQL 错误、MinIO bucket 名）。