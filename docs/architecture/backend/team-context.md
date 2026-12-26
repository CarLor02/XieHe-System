# 团队 Context

## 目标

团队管理从全局同步 `team_service` 迁移到 `app/contexts/teams/`，由 Context 自己持有领域错误、应用流程、异步持久化和 FastAPI 接口。现有 `/api/v1/permissions/teams...` 与 `/api/v1/permissions/invitations...` 路径和响应结构保持不变。

## 目录职责

```text
app/contexts/teams/
├── domain/
│   ├── errors.py       # 团队领域错误
│   ├── models.py       # 查询值对象和 JSON 安全快照
│   └── rules.py        # 用户 ID、团队名和角色规范化规则
├── application/
│   ├── ports/          # 查询、管理、申请、成员、邀请和访问事实端口
│   └── *_service.py    # 按业务流程拆分的应用服务
├── infrastructure/
│   └── persistence/
│       ├── models.py             # 团队 ORM 模型
│       ├── *_repository.py       # 按端口拆分的 SQLAlchemy 适配器
│       ├── base.py               # 共享加载与鉴权辅助
│       └── mappers.py            # ORM 到领域快照转换
└── interface/
    └── http/v1/
        ├── schemas/      # FastAPI/Pydantic 请求响应模型
        ├── routes/       # 按团队、申请、成员和邀请拆分的路由
        ├── dependencies.py
        ├── errors.py
        └── router.py
```

`backend/app/api/v1/api.py` 直接挂载 Context 路由。旧 `app/services/team_service.py` 和 `app/schemas/team.py` 已移除，不提供转发导入，避免新代码继续依赖历史边界。

## 查询与访问控制

团队搜索、我的团队、成员列表、加入申请和邀请都通过请求级仓储读取 MySQL。查询成员列表时，仓储会检查查看者的当前成员资格。移除成员的事务提交后，该成员再次请求列表会收到 HTTP 403。

## 事务边界

各命令仓储使用同一个请求级 `AsyncSession`，在仓储内部完成校验、写入和提交。HTTP 接口将领域错误映射为 HTTP 400、403 或 404，记录未预期的异常并返回 500。

影像上下文通过 `TeamAccessService` 读取可管理团队和可分配团队事实，不再直接依赖团队 ORM。同步访问适配器复用影像请求的 SQLAlchemy `Session`，因此不会引入额外事务或改变现有查询结果。
