# 团队加入申请与审批

Web 入口为“权限管理”中的[团队管理](../../../frontend/app/permissions/TeamManagement.tsx)。移动端入口见[功能范围](../../../mobile/README.md#功能范围)。申请加入由用户发起、目标团队管理员审批。管理员主动邀请成员使用独立的邀请流程。

## 申请与撤销

1. 在“搜索团队”中查找目标团队，点击“申请加入”，按需填写理由。已是有效成员时不能再次申请。
2. 提交后状态为 `PENDING`。重复提交会返回已有待审批记录。提交申请本身不会授予成员权限。
3. 申请人可在“我的团队”或搜索结果中撤销待审批申请。确认后状态变为 `CANCELLED`。撤销或被驳回后可以再次申请，后端复用该用户与团队的申请记录。

## 查看与审批

选择目标团队，在“加入申请”中核对申请人、时间和理由。只有该团队状态为 `ACTIVE`、角色为 `ADMIN` 的成员可以查看与审批。最终权限由后端按当前成员关系检查。

| 操作 | 结果 |
| --- | --- |
| 通过 | 记录变为 `APPROVED`，同时创建或恢复有效成员关系。新成员为 `MEMBER`，恢复已有管理员时保留管理员角色 |
| 驳回 | 记录变为 `REJECTED`，不创建成员关系 |
| 刷新 | 重新读取申请列表及待处理数量。只有 `PENDING` 记录显示审批操作 |

若看不到审批区，先确认选中了正确的团队，并核对自己的有效成员身份和团队角色。若请求超时，先刷新申请及成员列表，确认处理结果。已审批或已撤销的申请无法再次处理。

## HTTP 接口

[共享团队 API](../../../packages/xiehe-api-sdk/src/api/teamApi.ts)使用业务认证。各操作的参数放在 JSON 请求体中，字段类型见[当前契约](../../../apiContract/openapi.json)。

| 操作 | 方法与路径 | 参数 |
| --- | --- | --- |
| 搜索 | `POST /api/v1/permissions/teams/search` | 可选 `keyword` 和 `limit`，默认返回上限为 20 |
| 申请 | `POST /api/v1/permissions/teams/apply` | `team_id`，可选 `message` |
| 撤销 | `POST /api/v1/permissions/teams/join-requests/cancel` | `team_id`、`request_id` |
| 查看 | `POST /api/v1/permissions/teams/join-requests/list` | `team_id`，可按 `status` 筛选。返回 `items`、`total`、`pending_count` |
| 审批 | `POST /api/v1/permissions/teams/join-requests/review` | `team_id`、`request_id`、`decision`，决策取 `approve` 或 `reject` |

[申请仓储](../../../backend/app/contexts/teams/infrastructure/persistence/join_request_repository.py)在同一个事务中提交审批决定和成员变化。重复处理返回 400，无审批权限返回 403。申请与团队不符、申请人尝试撤销他人的记录时返回 404。可用[团队集成测试](../../../backend/tests/integration/test_team_management.py)在独立测试库核查。
