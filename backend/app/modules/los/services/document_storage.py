"""Private document storage adapter with an optional S3-compatible backend."""
import os
from pathlib import Path


def put_private_object(key: str, content: bytes, content_type: str) -> str:
    bucket = os.getenv("LOS_S3_BUCKET")
    if bucket:
        import boto3
        client = boto3.client(
            "s3",
            endpoint_url=os.getenv("LOS_S3_ENDPOINT_URL"),
            region_name=os.getenv("LOS_S3_REGION", "us-east-1"),
            aws_access_key_id=os.getenv("LOS_S3_ACCESS_KEY"),
            aws_secret_access_key=os.getenv("LOS_S3_SECRET_KEY"),
        )
        client.put_object(Bucket=bucket, Key=key, Body=content,
                          ContentType=content_type, ACL="private")
        return f"s3://{bucket}/{key}"
    root = Path(os.getenv("LOS_PRIVATE_DOCUMENT_ROOT", "private-documents")).resolve()
    target = (root / key).resolve()
    if root not in target.parents:
        raise ValueError("Invalid private object key")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return str(target)
