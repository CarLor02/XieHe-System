#!/bin/sh
# 初始化命令与服务端共用镜像，凭据和策略文件仅写入容器内的 tmpfs。
set -eu

# 示例值即使满足 MinIO 的长度要求，也不能成为实际可用的应用密码。
case "$STORAGE_SECRET_KEY" in
    ''|'<replace-with-random-app-secret>') echo "请为对象存储应用账号设置独立的随机密钥" >&2; exit 1 ;;
esac
if [ "$STORAGE_ACCESS_KEY" = "$MINIO_ROOT_USER" ]; then
    echo "应用账号不得使用 MinIO 管理员身份" >&2
    exit 1
fi
mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"
for bucket in "$IMAGE_FILE_BUCKET" "$USER_AVATAR_BUCKET"; do
    case "$bucket" in
        ''|*[!a-z0-9.-]*) echo "无效的业务桶名" >&2; exit 1 ;;
    esac
    mc mb --ignore-existing "local/$bucket"
    mc anonymous set none "local/$bucket"
done

# 缺失对象的 HEAD 需要 ListBucket 权限才能返回 404，上传重试依赖该语义。
cat > /root/.mc/app-policy.json <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:GetBucketLocation", "s3:ListBucket"],
      "Resource": ["arn:aws:s3:::$IMAGE_FILE_BUCKET", "arn:aws:s3:::$USER_AVATAR_BUCKET"]
    },
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload", "s3:DeleteObject"],
      "Resource": ["arn:aws:s3:::$IMAGE_FILE_BUCKET/*", "arn:aws:s3:::$USER_AVATAR_BUCKET/*"]
    }
  ]
}
EOF
mc admin policy create local xiehe-objects /root/.mc/app-policy.json
if ! mc admin user info local "$STORAGE_ACCESS_KEY" >/dev/null 2>&1; then
    mc admin user add local "$STORAGE_ACCESS_KEY" "$STORAGE_SECRET_KEY"
fi
# 复用已有账号时先校验凭据，避免重复部署隐式修改密码。
mc alias set app http://minio:9000 "$STORAGE_ACCESS_KEY" "$STORAGE_SECRET_KEY"
mc admin policy attach local xiehe-objects --user "$STORAGE_ACCESS_KEY"
mc stat "app/$IMAGE_FILE_BUCKET" >/dev/null
mc stat "app/$USER_AVATAR_BUCKET" >/dev/null
