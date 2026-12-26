# 正位与侧位 AI 测量

正位（AP）和侧位（LAT）各运行一个 FastAPI 服务，共用 Python 3.12、uv 0.12.10 和 [model/uv.lock](uv.lock)。[依赖配置](pyproject.toml)面向 Linux x86_64 CPU。容器部署、跨机器网络、对象存储权限及验收见[部署手册](../docs/deployment/deploy_ai_service.md)。以下命令从仓库根目录运行。

## 权重与推理约定

| 模型 | 权重目录 | 文件 | 服务端口 |
| --- | --- | --- | --- |
| [AP](ap/config.py) | `model/ap/weights/` | `pose.pt`、`pose_corner.pt` | 8001 |
| [LAT](lat/config.py) | `model/lat/weights/` | `corner_model.pt`、`cfh_model.pt` | 8002 |

权重不随 Git 分发。构建和启动时均检查所需文件是否存在且非空。启动时任一权重加载失败会让服务退出。只有两份模型都加载完成，`GET /health` 才会返回 200。主系统使用[单机 Compose](../docs/deployment/deploy_ai_service.md#单机部署)，表中端口只在容器网络内可用。

### AP

- 六点模型按画面左侧 `CL/IL/SL`、右侧 `CR/IR/SR` 训练和部署。检查 `GET /health` 中的 `pose_lr_mode` 为 `normalized`。服务不会交换左右标签。
- 两个模型都对完整原图进行单阶段推理，`imgsz=800`，候选阈值为 0.25，最终检测框接受阈值为 0.5。六点结果未通过置信度或点跨度检查时，跳过相关测量，不从角点估算六点。
- 椎体按模型原始类别编号，每类保留最高置信度候选。标准接口只使用 0–17 类，对应 C7、T1–T12、L1–L5。缺失的类别留空，不按纵向位置重排或用其他类别填补。

### LAT

- `corner_model.pt` 按 C2、C7、T1–T13、L1–L5 的顺序返回 20 类椎体，每个椎体有 4 个角点。
- `cfh_model.pt` 使用单类 `pelvis`，关键点顺序为 `CFH`、`S1_left`、`S1_right`。检测层将后两点转换为 `S1-1`、`S1-2`。
- 服务启动时校验任务类型、类别顺序和关键点形状，推理尺寸为 1280。

## 测量接口

客户端调用业务后端的 `POST /api/v1/image-files/{file_id}/ai/predict`。后端或 AI Worker 调用模型的 `POST /api/measurement`，传入 `image_id` 和有效期 120 秒的 `image_url`。签名只允许读取指定原图，有效期内可重复使用，禁止写入日志或任务表。

[取图实现](shared/infrastructure/object_storage.py)只连接配置的 `STORAGE_AI_ENDPOINT`，校验签名地址和 `IMAGE_FILE_BUCKET`，拒绝跟随跳转。模型无需对象存储密钥。一次响应包含测量结果和可用的关键点，字段见 [AP 协议](ap/interfaces/http/schemas.py)与 [LAT 协议](lat/interfaces/http/schemas.py)。

两个服务的 `interfaces/http/` 负责请求与响应，`application/` 编排测量，`domain/` 负责测量派生和导出列，`infrastructure/` 负责模型加载和推理后处理。本地批量脚本与 HTTP 服务复用相同的测量流程。

## 宿主机启动

在主系统 `dotenv/.env.runtime` 设置 `COMPOSE_PROFILES=`，关闭本地模型容器。宿主机安装 uv 0.12.10，放好权重。将示例地址换成模型可访问的主系统入口，后端和 AI Worker 的 `STORAGE_AI_ENDPOINT` 必须与此处完全一致。

```bash
export STORAGE_AI_ENDPOINT=http://192.168.1.10:3030
export IMAGE_FILE_BUCKET=medical-image-files
uv sync --project model --locked --no-dev
./model/ap/start_host.sh
./model/lat/start_host.sh
curl -fsS http://localhost:8001/health
curl -fsS http://localhost:8002/health
```

两个脚本都支持 `--status`、`--logs` 和 `--stop`。变更地址后先停止原进程，再用新环境启动。前台调试时可进入 `model/`，分别在两个终端使用相同的取图环境变量运行以下命令。

```bash
uv run --locked --no-dev uvicorn ap.interfaces.http.app:app --host 0.0.0.0 --port 8001
uv run --locked --no-dev uvicorn lat.interfaces.http.app:app --host 0.0.0.0 --port 8002
```

在主系统 `dotenv/.env.backend` 中将 `AI_AP_MEASUREMENT_OBJECT_URL` 和 `AI_LAT_MEASUREMENT_OBJECT_URL` 分别指向模型主机的 `:8001/api/measurement` 和 `:8002/api/measurement`。重新创建后端及 AI Worker，再从 Web [验证上传和测量](../docs/deployment/deploy_ai_service.md#验收与排错)。

## 本地批量测量

准备好上述权重和环境后，按检查类型分别存放本地图片。脚本直接加载模型，无需启动 HTTP 服务或上传图片。支持 JPG、JPEG、PNG、TIF、TIFF 和 BMP。

```bash
uv run --project model --locked --no-dev python model/ap/scripts/export_ai_measurements.py \
  --input-dir /data/ai-batch/ap --output /data/ai-batch/ap.xlsx
uv run --project model --locked --no-dev python model/lat/scripts/export_ai_measurements.py \
  --input-dir /data/ai-batch/lat --output /data/ai-batch/lat.xlsx
```

默认导出全部指标。用 `--metrics` 传入逗号分隔的名称，例如 `--metrics cobb1,t1-tilt`。

| 类型 | 可选指标 |
| --- | --- |
| [正位](ap/domain/measurement_pipeline.py) | `cobb1,cobb2,cobb3,t1-tilt,ca,pelvic,sacral,ts` |
| [侧位](lat/domain/measurement_pipeline.py) | `t1-slope,cl,tk-t2-t5,tk-t5-t12,t10-l2,ll-l1-s1,ll-l1-l4,ll-l4-s1,sva,tpa,pi,pt,ss` |

- `--recursive` 扫描子目录。`--raw-output-dir` 按不含扩展名的文件名输出 JSON，同名结果会覆盖，递归处理前要检查重名。
- `--lr_flip` 在推理前左右翻转，JSON 中的关键点对应翻转后的坐标。
- Excel 的 `measurements` 工作表以文件名去掉扩展名作为 `id`，缺失指标留空。单张失败时检查 `errors` 工作表。若要提取已保存的人工标注，请用 [LabelMe 导出工具](../docs/internal-scripts/export_labelme_dataset_by_filenames.md)。

## 依赖与镜像

修改依赖后运行 `uv lock --project model`，同时提交 `pyproject.toml` 和 `uv.lock`。PyTorch 和 torchvision 单独使用 CPU 索引。两个镜像共用依赖层，各自复制对应服务、权重和 `shared/`。

```bash
./scripts/compose.sh build ai-ap ai-lat
./scripts/compose.sh up -d --wait ai-ap ai-lat
```
