import logging
import os
import urllib.parse
from datetime import datetime, timezone
import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")
sns = boto3.client("sns")

BACKUP_BUCKET = os.environ["BACKUP_BUCKET"]
TABLE_NAME = os.environ["TABLE_NAME"]
SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]


def lambda_handler(event, context):
    table = dynamodb.Table(TABLE_NAME)

    for record in event.get("Records", []):
        source_bucket = record["s3"]["bucket"]["name"]
        file_key = urllib.parse.unquote_plus(record["s3"]["object"]["key"])
        file_size = record["s3"]["object"].get("size", 0)
        source_etag = record["s3"]["object"].get("eTag", "").strip('"')
        upload_time = record.get("eventTime") or datetime.now(timezone.utc).isoformat()
        backup_key = f"backups/{file_key}"

        logger.info(
            f"[BACKUP_STARTED] File={file_key}, Size={file_size}, ETag={source_etag}"
        )

        try:
            # 1. Duplicate Upload Detection via DynamoDB metadata
            existing = table.query(
                KeyConditionExpression=Key("FileName").eq(file_key),
                ScanIndexForward=False,
                Limit=1,
            ).get("Items", [])

            if (
                existing
                and existing[0].get("BackupStatus") == "SUCCESS"
                and existing[0].get("ETag") == source_etag
                and int(existing[0].get("FileSize", -1)) == int(file_size)
            ):
                logger.info(
                    f"[DUPLICATE_DETECTED] Skipping copy for identical file: {file_key}"
                )
                table.put_item(
                    Item={
                        "FileName": file_key,
                        "UploadTime": upload_time,
                        "BackupStatus": "DUPLICATE_SKIPPED",
                        "FileSize": file_size,
                        "RecoveryStatus": existing[0].get(
                            "RecoveryStatus", "NOT_RESTORED"
                        ),
                        "BackupBucket": BACKUP_BUCKET,
                        "BackupKey": backup_key,
                        "ETag": source_etag,
                    }
                )
                sns.publish(
                    TopicArn=SNS_TOPIC_ARN,
                    Subject=f"Backup DUPLICATE_SKIPPED: {file_key}",
                    Message=(
                        f"File Name: {file_key}\n"
                        f"Timestamp: {upload_time}\n"
                        f"Backup Status: DUPLICATE_SKIPPED (Identical file already backed up)\n"
                        f"Recovery Status: {existing[0].get('RecoveryStatus', 'NOT_RESTORED')}"
                    ),
                )
                continue

            # 2. Copy file to Backup Bucket
            copy_response = s3.copy_object(
                Bucket=BACKUP_BUCKET,
                Key=backup_key,
                CopySource={"Bucket": source_bucket, "Key": file_key},
            )
            copied_etag = (
                copy_response.get("CopyObjectResult", {}).get("ETag", "").strip('"')
            )

            # 3. Verify backup integrity in Backup Bucket
            head = s3.head_object(Bucket=BACKUP_BUCKET, Key=backup_key)
            if head["ContentLength"] != file_size:
                raise RuntimeError(
                    f"Verification failed: expected {file_size} bytes, got {head['ContentLength']} bytes"
                )

            logger.info(
                f"[BACKUP_VERIFIED] File={file_key} verified at s3://{BACKUP_BUCKET}/{backup_key}"
            )

            table.put_item(
                Item={
                    "FileName": file_key,
                    "UploadTime": upload_time,
                    "BackupStatus": "SUCCESS",
                    "FileSize": file_size,
                    "RecoveryStatus": "NOT_RESTORED",
                    "BackupBucket": BACKUP_BUCKET,
                    "BackupKey": backup_key,
                    "ETag": copied_etag or source_etag,
                }
            )

            sns.publish(
                TopicArn=SNS_TOPIC_ARN,
                Subject=f"Backup SUCCESS: {file_key}",
                Message=(
                    f"File Name: {file_key}\n"
                    f"Timestamp: {upload_time}\n"
                    f"Backup Status: SUCCESS (Verified {file_size} bytes)\n"
                    f"Recovery Status: NOT_RESTORED"
                ),
            )

        except Exception as e:
            logger.error(f"[BACKUP_FAILED] File={file_key}, Error={str(e)}")
            table.put_item(
                Item={
                    "FileName": file_key,
                    "UploadTime": upload_time,
                    "BackupStatus": "FAILED",
                    "FileSize": file_size,
                    "RecoveryStatus": "NOT_RESTORED",
                    "ErrorMessage": str(e),
                }
            )
            sns.publish(
                TopicArn=SNS_TOPIC_ARN,
                Subject=f"Backup FAILED: {file_key}",
                Message=(
                    f"File Name: {file_key}\n"
                    f"Timestamp: {upload_time}\n"
                    f"Backup Status: FAILED ({str(e)})\n"
                    f"Recovery Status: NOT_RESTORED"
                ),
            )
            raise

    return {"statusCode": 200, "body": "Backup processing complete"}
