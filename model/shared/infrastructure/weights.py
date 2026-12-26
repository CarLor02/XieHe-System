"""镜像构建和模型启动时都要检查权重，避免缺少文件时触发自动下载。"""

from pathlib import Path


def require_weights(*paths: Path) -> None:
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(f"缺少模型权重 {path}")
        if path.stat().st_size == 0:
            raise ValueError(f"模型权重为空 {path}")
