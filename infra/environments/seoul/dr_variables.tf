variable "rds_backup_retention_days" {
  type        = number
  description = "Days to retain automated backups of the Seoul RDS instance. Zero disables automatic backups."
  default     = 0
  nullable    = false

  validation {
    condition = (
      var.rds_backup_retention_days >= 0 &&
      var.rds_backup_retention_days <= 35 &&
      floor(var.rds_backup_retention_days) == var.rds_backup_retention_days
    )
    error_message = "Set rds_backup_retention_days to a whole number between 0 and 35."
  }
}

variable "tokyo_documents_bucket_name" {
  type        = string
  description = "Name of the versioned Tokyo documents bucket in the same AWS account. Leave null to disable S3 replication."
  default     = null

  validation {
    condition = var.tokyo_documents_bucket_name == null ? true : can(regex(
      "^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$",
      var.tokyo_documents_bucket_name
    ))
    error_message = "Use the Tokyo documents bucket name, without an ARN or s3:// prefix."
  }
}

variable "enable_tokyo_ecr_replication" {
  type        = bool
  description = "Replicate the Seoul IEUM service repositories to Tokyo in the same AWS account."
  default     = false
  nullable    = false
}
