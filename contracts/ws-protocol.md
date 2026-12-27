# WebSocket 协议（v1）

- 地址：`/api/v1/ws`（与 REST 同源同端口）
- 鉴权：握手请求头 `Authorization: Bearer un_xxx`；调试兼容 query `?token=un_xxx`。失败：握手成功后立即 `close(code=4401, reason="unauthorized")`；来源停用等 `close(4403)`。
- Query：`since_seq=<int>`（可选，客户端已收到的最大 `seq`；首次为 0 或省略）。
- 所有文本帧为 UTF-8 JSON。时间同 REST（ISO-8601 UTC）。`Message` 结构同 `docs/02` §3.5。

## 1. 服务端 → 客户端

### hello（连接建立后第一帧）
```json
{"type":"hello","server_version":"1.0.0","latest_seq":123,"ping_interval":25}
```

### message（新消息；含 since_seq 回放，按 seq 升序）
```json
{"type":"message","data":{ /* Message */ }}
```

### message_update（dedup_key 命中原消息的更新）
```json
{"type":"message_update","data":{ /* Message */ }}
```

### message_delete（控制台/App 删除消息时广播）
```json
{"type":"message_delete","data":{"id":"01JCX...","seq":42}}
```

### sync_complete（回放结束；之后是实时流）
```json
{"type":"sync_complete","data":{"latest_seq":123}}
```
> 若 `since_seq` 小于服务端保留的最小 seq（消息已被清理），回放从可用的最早一条开始，客户端应在 `sync_complete` 后调用一次 `GET /messages?limit=30` 校准本地列表。

### pong（回应客户端 ping）
```json
{"type":"pong","data":{"t":1798284000123}}
```

### ping（服务端每 `ping_interval` 秒发一次的应用层心跳；客户端可忽略，但需保证自己每 20–25s 发过 ping）
```json
{"type":"ping","data":{"t":1798284000000}}
```

### error
```json
{"type":"error","data":{"code":"bad_request","message":"invalid frame"}}
```

## 2. 客户端 → 服务端

### ping（每 20–25 秒，或收到服务端 WS Ping 帧时）
```json
{"type":"ping","t":1798284000123}
```

### ack（可选，客户端确认已落库的最大 seq）
```json
{"type":"ack","seq":42}
```

## 3. 连接保活与重连（Android 端约定）

1. 建立连接：`wss://host/api/v1/ws?since_seq=<last_seq>` + `Authorization` 头。
2. 收到 `hello` → 若 `latest_seq > last_seq`，后台调 `GET /api/v1/messages?after_seq=<last_seq>` 补拉（与回放按 `seq` 去重）。
3. 客户端每 20–25s 发 `{"type":"ping","t":<ms>}`；**60s 内收不到任何帧**（含服务端 `ping`/`pong`）视为死链，主动重连。
4. 断线重连退避：1,2,4,8,16,30,60 秒，±20% 随机抖动；收到任意帧即重置。
5. `ConnectivityManager.NetworkCallback.onAvailable` → 立即取消退避并重连。
6. 服务端每 `ping_interval` 秒发应用层 `{"type":"ping","data":{"t":...}}`（Starlette 不便发协议层 Ping 帧，用应用层帧代替）；服务端 `3 × ping_interval` 秒内没收到客户端任何帧则 `close(1001)`。
7. 单用户可同时存在多条连接（手机 + 网页调试），服务端用集合维护，广播给所有连接；单连接发送队列超过 100 条或发送超时（10s）则丢弃该连接。

## 4. 服务端实现要点

- FastAPI `@app.websocket("/api/v1/ws")`；从 `app.state.ws_hub` 取连接管理器。
- `notify` 成功落库后 `await hub.broadcast({"type":"message","data": msg})`。
- `PATCH`/dedup 更新后广播 `message_update`；`DELETE /messages/{id}` 广播 `message_delete`。
- `hello` → 回放（按 `seq ASC`，每次最多 200 条）→ `sync_complete`。
- 并发写入 SQLite 时使用单连接 + `asyncio.Lock`（或 `aiosqlite` + 队列），避免 `database is locked`。