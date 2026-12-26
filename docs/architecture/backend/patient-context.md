# Patient Context 结构

患者链路是后端向 context-first DDD 迁移的第一个上下文，当前不划分 bounded context，也不使用 `presentation` 层。

```text
app/contexts/patients/
├── domain/
│   ├── models.py          # 查询值对象与患者只读快照
│   ├── rules.py           # 年龄、性别等纯业务规则
│   └── errors.py          # 与 FastAPI 无关的领域异常
├── application/
│   ├── ports/             # 按读取职责拆分的仓储端口
│   ├── patient_service.py # 患者管理用例
│   └── archive_service.py # 未挂载的档案读取用例
├── infrastructure/
│   └── persistence/
│       ├── models.py
│       ├── patient_repository.py
│       └── patient_archive_repository.py
└── interface/
    └── http/v1/
        ├── schemas/       # FastAPI/Pydantic 输入输出协议
        ├── routes/        # 薄 HTTP handler
        ├── dependencies.py
        └── router.py      # 当前公开路由
```

`app/api/v1/api.py` 只通过 `contexts.patients.interface` 的稳定出口挂载路由。旧的 `api/v1/endpoints/patients`、同步 `PatientService`、`PatientDAO` 以及迁移前的扁平模块均已移除，不提供兼容 re-export。

公开 API 保持在 `/api/v1/patients` 下。列表和详情通过请求级 `AsyncSession` 直接查询 MySQL，影像筛选也使用同一条查询路径。档案摘要、完整档案和导出通过档案仓储读取，未挂载公开 HTTP 路由。
