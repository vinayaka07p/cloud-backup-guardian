# Cloud Backup Guardian – System Architecture

## End-to-End Flow
`User → Amazon S3 (Source Bucket) → AWS Lambda (Backup Function) → Backup Bucket → DynamoDB → CloudWatch → Amazon SNS`

```mermaid
flowchart LR
    U[User] -->|Uploads File| S3Src[(Amazon S3\nvinayaka-cloud-backup-source-2026)]
    S3Src -->|s3:ObjectCreated:* Event| L1[AWS Lambda\nCloudBackupGuardianFunction]
    L1 -->|Copies & Verifies Object| S3Bkp[(Amazon S3\nvinayaka-cloud-backup-storage-2026)]
    L1 -->|Checks Duplicates & Logs Metadata| DDB[(Amazon DynamoDB\nBackupMetadata)]
    L1 -->|Execution & Audit Logs| CW[Amazon CloudWatch Logs]
    L1 -->|Backup / Duplicate / Failure Alerts| SNS[Amazon SNS\nCloudBackupGuardianNotifications]
    SNS -->|Email Notification| U

    U -->|Triggers Recovery| L2[AWS Lambda\nCloudBackupRestoreFunction]
    S3Bkp -->|Reads Backup Copy| L2
    L2 -->|Restores & Verifies File| S3Src
    L2 -->|Updates RecoveryStatus to RESTORED| DDB
    L2 -->|Restore Logs| CW
    L2 -->|Restore Alerts| SNS
```

## Core Components & Responsibilities
- **Amazon S3 (`vinayaka-cloud-backup-source-2026` & `vinayaka-cloud-backup-storage-2026`):** Versioned object storage buckets for incoming files and versioned backup copies under `backups/`.
- **AWS Lambda (`CloudBackupGuardianFunction`):** Triggered automatically on S3 object creation; checks DynamoDB metadata for identical `ETag` and `FileSize` (`DUPLICATE_SKIPPED`), copies new/changed files to the backup bucket, verifies byte size (`head_object`), writes metadata, logs events to CloudWatch, and publishes SNS alerts.
- **AWS Lambda (`CloudBackupRestoreFunction`):** Restores deleted or overwritten files from `vinayaka-cloud-backup-storage-2026/backups/` back to `vinayaka-cloud-backup-source-2026`, verifies restored byte size, updates `RecoveryStatus` to `RESTORED` in DynamoDB, and sends SNS notifications.
- **Amazon DynamoDB (`BackupMetadata`):** Stores `FileName` (partition key), `UploadTime` (sort key), `BackupStatus`, `FileSize`, `RecoveryStatus`, `ETag`, and `RestoredAt`.
- **Amazon CloudWatch:** Captures structured execution and audit logs (`[BACKUP_STARTED]`, `[DUPLICATE_DETECTED]`, `[BACKUP_VERIFIED]`, `[RESTORE_STARTED]`, `[RESTORE_VERIFIED]`, and failure traces).
- **Amazon SNS (`CloudBackupGuardianNotifications`):** Delivers real-time email alerts containing `File Name`, `Timestamp`, `Backup Status`, and `Recovery Status`.
- **AWS IAM (`CloudBackupGuardianLambdaRole`):** Enforces least-privilege access across S3, DynamoDB, SNS, and CloudWatch Logs.
