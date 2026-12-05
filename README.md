# Cloud Backup Guardian – Automated Secure Backup & Recovery System

An event-driven, serverless backup and disaster-recovery system built on AWS (`ap-southeast-2`) using Python and `boto3`.

## Architecture Flow

`User -> Amazon S3 (Source Bucket) -> AWS Lambda (Backup Function) -> Backup Bucket -> DynamoDB -> CloudWatch -> Amazon SNS`

For full details and the visual diagram, see [docs/architecture.md](docs/architecture.md).

## AWS Services & Resources
- **Amazon S3:** `vinayaka-cloud-backup-source-2026` (source uploads) and `vinayaka-cloud-backup-storage-2026` (versioned backups under `backups/`).
- **AWS Lambda (`src/backup_lambda.py`):** Triggered on `s3:ObjectCreated:*` events; checks DynamoDB metadata for duplicate `ETag` and `FileSize` (`DUPLICATE_SKIPPED`), copies new/changed files to the backup bucket, verifies byte size with `head_object`, records metadata, writes CloudWatch logs, and publishes SNS alerts.
- **AWS Lambda (`src/restore_lambda.py`):** Restores deleted or overwritten objects from `vinayaka-cloud-backup-storage-2026/backups/` back to `vinayaka-cloud-backup-source-2026`, verifies object size, updates `RecoveryStatus` to `RESTORED` in DynamoDB, and sends SNS notifications.
- **Amazon DynamoDB:** `BackupMetadata` table (`FileName` partition key, `UploadTime` sort key) tracking `BackupStatus`, `FileSize`, `RecoveryStatus`, `ETag`, and `RestoredAt`.
- **Amazon CloudWatch:** Stores structured execution logs (`[BACKUP_STARTED]`, `[DUPLICATE_DETECTED]`, `[BACKUP_VERIFIED]`, `[RESTORE_STARTED]`, `[RESTORE_VERIFIED]`, and failure logs).
- **Amazon SNS:** `CloudBackupGuardianNotifications` topic sending email alerts with `File Name`, `Timestamp`, `Backup Status`, and `Recovery Status`.
- **AWS IAM (`iam/least_privilege_policy.json`):** Scoped permissions for S3, DynamoDB, SNS, and CloudWatch Logs.

## Repository Structure

```text
cloud-backup-guardian/
├── src/
│   ├── backup_lambda.py
│   └── restore_lambda.py
├── iam/
│   └── least_privilege_policy.json
├── docs/
│   ├── architecture.md
│   └── backup_report.csv
└── README.md
