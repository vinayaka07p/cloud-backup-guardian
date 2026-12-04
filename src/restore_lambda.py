import logging
import os
from datetime import datetime, timezone
import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)

s3 = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")
sns = boto3.client("sns")

SOURCE_BUCKET = os.environ["SOURCE_BUCKET"]
BACKUP_BUCKET = os.environ["BACKUP_BUCKET"]
TABLE_NAME = os.environ["TABLE_NAME"]
SNS_TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]


def lambda_handler(event, context):
    file_name = event.get("FileName")
    if not file_name:
        raise ValueError("Missing required 'FileName' in event payload.")

    table = dynamodb.Table(TABLE_NAME)
    backup_key = f"backups/{file_name}"
    restore_time = datetime.now(timezone.utc).isoformat()
    backup_status = "SUCCESS"

    logger.info(
        f"[RESTORE_STARTED] File={file_name}, From=s3://{BACKUP_BUCKET}/{backup_key}"
    )

    try:
        # 1. Verify the backup exists and get its expected size
        backup_head = s3.head_object(Bucket=BACKUP_BUCKET, Key=backup_key)
        expected_size = backup_head["ContentLength"]

        # 2. Copy the backed-up file back into the source bucket
        s3.copy_object(
            Bucket=SOURCE_BUCKET,
            Key=file_name,
            CopySource={"Bucket": BACKUP_BUCKET, "Key": backup_key},
        )

        # 3. Verify the restored file in the source bucket
        restored_head = s3.head_object(Bucket=SOURCE_BUCKET, Key=file_name)
        if restored_head["ContentLength"] != expected_size:
            raise RuntimeError(
                f"Restore verification failed: expected {expected_size} bytes, got {restored_head['ContentLength']} bytes"
            )

        logger.info(
            f"[RESTORE_VERIFIED] File={file_name} restored to s3://{SOURCE_BUCKET}/{file_name}"
        )

        # 4. Find the latest backup record in DynamoDB and mark it RESTORED
        query_resp = table.query(
            KeyConditionExpression=Key("FileName").eq(file_name),
            ScanIndexForward=False,
            Limit=1,
        )
        items = query_resp.get("Items", [])
        if items:
            latest_upload_time = items[0]["UploadTime"]
            backup_status = items[0].get("BackupStatus", "SUCCESS")
            table.update_item(
                Key={"FileName": file_name, "UploadTime": latest_upload_time},
                UpdateExpression="SET RecoveryStatus = :status, RestoredAt = :time",
                ExpressionAttributeValues={
                    ":status": "RESTORED",
                    ":time": restore_time,
                },
            )

        # 5. Send SNS confirmation email with all required fields
        sns.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject=f"Restore SUCCESS: {file_name}",
            Message=(
                f"File Name: {file_name}\n"
                f"Timestamp: {restore_time}\n"
                f"Backup Status: {backup_status}\n"
                f"Recovery Status: RESTORED\n"
                f"Restored From: s3://{BACKUP_BUCKET}/{backup_key}\n"
                f"Restored To: s3://{SOURCE_BUCKET}/{file_name}"
            ),
        )

        return {
            "statusCode": 200,
            "body": f"Successfully restored '{file_name}' to {SOURCE_BUCKET}",
        }

    except Exception as e:
        logger.error(f"[RESTORE_FAILED] File={file_name}, Error={str(e)}")
        sns.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject=f"Restore FAILED: {file_name}",
            Message=(
                f"File Name: {file_name}\n"
                f"Timestamp: {restore_time}\n"
                f"Backup Status: {backup_status}\n"
                f"Recovery Status: RESTORE_FAILED ({str(e)})"
            ),
        )
        raise
