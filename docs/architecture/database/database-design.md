# 业务数据与持久化

MySQL 保存业务记录和对象引用，MinIO 保存文件内容。[状态 Redis](../../deployment/database.md#状态-redis) 保存认证状态和任务锁。表结构由 [Alembic 版本链](../../../backend/alembic/versions/) 管理，具体列、索引和约束见各上下文的 SQLAlchemy 模型。

## 模型归属

| 上下文 | 主要数据 |
| --- | --- |
| [身份与权限](../../../backend/app/contexts/access_control/infrastructure/persistence/) | `users`、`departments`、`roles`、`permissions`、`user_roles`、`role_permissions`、`avatar_upload_sessions`、`avatar_content_history` |
| [团队](../../../backend/app/contexts/teams/infrastructure/persistence/) | `teams`、`team_memberships`、`team_join_requests`、`team_invitations` |
| [患者](../../../backend/app/contexts/patients/infrastructure/persistence/) | `patients`、`patient_visits`、`patient_allergies`、`patient_medical_history` |
| [影像](../../../backend/app/contexts/imaging/infrastructure/persistence/) | 影像、团队可见性、上传会话、导入批次、AI 任务、派生对象和标注历史，见下图 |
| [报告](../../../backend/app/contexts/reports/infrastructure/persistence/) | `diagnostic_reports`、`report_templates`、`report_findings`、`report_revisions` |
| [系统管理](../../../backend/app/contexts/system_management/infrastructure/persistence/) | `system_configs` |

## 影像数据关系

```mermaid
erDiagram
    patients |o--o{ image_files : "关联患者"
    users ||--o{ image_files : "上传"
    teams ||--o{ image_file_team_visibility : "授权团队"
    image_files ||--o{ image_file_team_visibility : "可见范围"
    image_import_batches ||--o{ image_import_items : "包含"
    image_import_items |o--o{ image_upload_sessions : "申请会话"
    image_upload_sessions |o--o| image_files : "完成并登记"
    image_files ||--o{ image_file_content_history : "保留原图版本"
    image_files ||--o{ image_file_derivatives : "派生缩略图"
    image_files |o--o{ ai_tasks : "测量"
    image_files ||--o{ image_annotation_revisions : "标注快照"
    image_annotation_revisions ||--o{ image_annotation_item_events : "逐项变更"
```

- 单张上传与[批量导入](../backend/image-batch-import/image-batch-import-pipeline.md)共用[上传会话](../backend/image-upload-sessions.md)。对象通过校验后才创建正式影像。团队可见范围由影像和团队的关联记录明确指定，不能根据上传者当前加入的团队推断。
- 影像中心按 `image_files.status` 筛选处理状态。缩略图有[独立任务状态](../backend/image-thumbnails.md)，生成失败不改变原图或标注。
- 当前标注读取 `image_files.annotation`。从未标注的记录为 SQL `NULL` 且 `annotation_version` 为 0。清空后保留空快照，版本递增，`has_annotation` 为假。
- 人工保存、批量 AI 写回和内容替换都要核对版本。每次成功变更追加完整快照和逐项变更事件，`(image_file_id, version)` 唯一。历史基线只代表该时点可确认的内容。
- [替换原图或头像](../backend/immutable-object-storage.md)会写入新对象键，数据库保留旧引用。恢复时要核对当前和历史引用，详见[在线备份架构](../backend/online-backup.md)与[恢复手册](../../deployment/online-backup.md)。

## ORM 与 Alembic

领域层只定义业务规则。应用层通过 DTO 和端口访问记录。SQLAlchemy 查询和跨上下文联表位于基础设施层，接口层在依赖装配处注入仓储。影像上下文的 [persistence 入口](../../../backend/app/contexts/imaging/infrastructure/persistence/__init__.py)只注册模型，避免加载仓储时形成循环依赖。

新增模型时检查 [Alembic 环境](../../../backend/alembic/env.py)是否将其注册到共享的 `Base.metadata`，提交前人工审阅生成的变更。以下数据仍需保留。

- `image_annotations` 仅保留冻结映射。业务读取当前标注和修订表，禁止双写或将已删除的测量项重新合并到快照。
- `notifications`、`system_alerts`、`system_logs`、`system_monitors` 由 Alembic 的 `include_object` 排除，防止自动生成删表操作。
- 删除冻结表前先验证备份、记录行数及更新时间、核对未转存数据和外部依赖，再单独提交可审阅的 Alembic 变更。不要改写已发布的版本。
