# Expo 移动端架构

[移动端](../../../mobile/README.md)按业务模块组织代码。四个 Tab 是导航入口。工作台组合患者、影像和任务数据，具体业务规则归属各模块和公共包。

## 现有能力的归属

| 能力                                   | 所属位置                                   | 移动端负责什么                               |
| -------------------------------------- | ------------------------------------------ | -------------------------------------------- |
| HTTP DTO、状态枚举、请求/响应协议      | `@xiehe/api-contracts`                     | 映射成页面需要的显示数据                     |
| Endpoint、HTTP、鉴权刷新协议           | `@xiehe/api-sdk`、`@xiehe/api-client`      | 创建客户端、注入会话与错误处理               |
| 认证校验、团队权限、患者规则           | `auth-core`、`access-core`、`patient-core` | 表单状态、导航、系统权限和安全存储           |
| 影像、测量、关键点、标注文档、工具目录 | `imaging-core`、`imaging-catalog`          | 原生画布、手势、选中状态、编辑工作流         |
| 分片上传协调、上传状态、任务规则       | `upload-core`、`dashboard-core`            | 读取设备文件、字节传输、前后台生命周期和展示 |

公共包保持纯 TypeScript 的平台边界；不要把 React、Expo、SecureStore、Canvas 或
`Linking` 放进去。只通过包公开入口依赖公共能力，不导入 Web 页面或其 feature 内部实现。

## 目录与依赖

[路由](../../../mobile/src/app/)负责参数、登录保护和导航。[业务模块](../../../mobile/src/features/)平级组织，影像列表和上传属于 `imaging`，标注和草稿属于 `image-editor`。应用入口装配服务，平台实现放在 `infrastructure/`，通用 UI 与主题放在 `shared/`。

- 路由入口依赖模块公开出口；模块组件依赖本模块应用状态和通用 UI。
- 应用编排复用共享核心和 SDK。简单列表查询可直接在查询 hook 使用 SDK，不机械地
  给每个 endpoint 套一层 Repository；认证、上传、保存标注等跨副作用流程使用明确端口。
- 复杂用例只依赖所需端口，例如会话 API + 令牌存储、文件分片读取 + 上传传输；不要让
  用例接收整个 Expo 基础设施容器或整个 SDK。
- 平台实现由应用启动位置注入。业务规则不知道设备文件 URI、SecureStore 或系统浏览器。
  React hook 负责订阅、焦点、加载状态和错误到 UI 的映射；可共享的纯流程仍留在 core。
- 跨模块通过 `index.ts` 或有意设计的公开子入口协作。例如患者选择器现有的
  `patients/selection.ts` 可以保留；不能深层导入其他模块的组件、状态或领域内部文件。
- 患者选择、影像查看、测量计算有业务归属，不因为被两个页面使用就搬到 `shared/`。

## 接口与装配

Web 与 Expo 共享生成的 DTO 和 Stellarmesh SDK。生成入口、存储请求及会话规则见[共享 API 说明](../../../apiContract/README.md)。

- `features/auth/application/ports.ts` 定义认证网关和令牌存储，登录/退出用例只依赖这些
  端口，不再接收 `ExpoApiInfrastructure`。退出先结束本机会话，再通知服务端。
- 上传用例只接收 `ImageUploadGateway` 和需要的字节传输方法，不再接收整个 SDK；
  文件读取、分片边界校验、ETag 和服务端完成确认仍由原有流程保护。
- 患者查询、筛选、分页状态在 `patients/application/usePatientList.ts`；个人统计与退出
  状态在 `profile/application/useProfile.ts`。组件保留导航、弹层和呈现。
- 服务装配移入 `application/createMobileServices.ts`，HTTP 基础设施只创建传输、会话
  和 SDK。新增能力应按模块提供所需端口，
  不继续扩大全局容器或把整份 SDK 下发给复杂用例。

## 原生影像标注

`images/[id]` 直接装配 [image-editor](../../../mobile/src/features/image-editor/)，打开时加载影像和已有标注。工作台任务、影像卡片、患者影像及上传完成后的入口复用该路由。没有返回栈时回到影像列表。

- `application/ImageEditorSession.ts` 是不依赖 React/Expo 的编辑会话，负责服务器读取、
  草稿、完整动作的撤销/重做、保存锁与乐观版本冲突；`useImageEditor` 仅适配订阅和卸载。
- `application/drawingSession.ts` 接入 core 的落点、继承点、AVT、骨盆及 Cobb 放置规则。
  应用辅助函数适配关键点/手动绑定传播及计算端口，不重写医学公式或工具目录，
  因此没有另建移动端领域规则层。
- `components/` 负责原生 SVG、触控命中、手势和面板。布局参考 HTML 原型，视觉采用 Web
  阅片器的深灰面板、蓝色选中态、工具色和既有医学矢量图标。缩小屏幕时快捷工具可滚动。
- 模块只接收 `ImageEditorGateway`（影像读取、预览、AI、报告生成、版本化保存），基础设施适配共享 SDK；
  `MobileServices` 只装配这个模块端口，不逐个暴露编辑器操作或向用例传入整份 SDK。

已有标注通过 `prepareStudyEditorState` 原子水合，保存通过 `runAnnotationSave` 生成
同一文档协议，并调用现有 `saveAnnotation(fileId, expectedVersion, annotation)`。
单点修改同步关键点及已有手动绑定，重算相关测量，保留无关项的历史数值。保存同时保留
标尺、检测层、股骨头和报告；失败保留草稿，409 停止继续写入，显式重新读取后才能编辑。
未完成的绘图不允许保存；右上角只保留保存按钮，保存成功后留在画布，离开有草稿的
页面仍需确认。正常工具面板不提供服务器重读和性能统计；加载失败及保存冲突的恢复
入口保留，重新读取前确认丢弃未保存修改。

坐标属于原始标注文档，缩放和平移不进入保存快照。PNG/JPEG 在没有文档尺寸时使用
实际加载的原图尺寸。TIFF 使用现有服务端预览图，沿用文档记录的原图尺寸；若旧
标注缺少原图尺寸则先限制手工编辑；AI 返回有效原图尺寸后可建立首次坐标系，或经 Web
保存后重新读取。缩略图尺寸永不作为原图尺寸保存。当前不提供原始 TIFF 解码、窗宽窗位、自动保存或进程被系统
终止后的草稿恢复。手动绑定可在原生面板中选择点位建立、合并或解除，进入相同的撤销与保存流程。

## 业务接口与草稿

团队从个人资料中分离为平级 `features/teams/`，负责团队、成员、申请和邀请；报告使用
`features/reports/application/` 组织列表查询、草稿和 CRUD。全局装配持有模块能力端口，
不暴露新的全局按钮状态或逐个操作。后续模块增长仍沿业务归属拆分，不嵌套 features。

AI 通过 `runAiMeasurement` 归一化模型返回值、关键点与检测层，原子替换草稿并记录一次
撤销动作。报告通过 `runMeasurementReport` 只提交当前测量。两者均持有工作锁和加载代次，
阻止重复请求、并发保存或旧响应覆盖新影像。AI 不直接调用保存接口，生成失败保留旧报告。

报告表单显式区分 list/detail DTO，清空文字发送空串；不伪造审核状态，不将 imageId 当作
studyId。团队 UI 用 access-core 判断管理/成员操作，后端承担最终权限判断。个人资料回写
检查请求所属会话，头像完成接口成功后才重新读取用户资料。

移动端支持的操作和限制见[功能范围](../../../mobile/README.md#功能范围)。
