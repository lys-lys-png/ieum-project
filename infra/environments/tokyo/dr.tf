variable "dr_snapshot_arn" {
  type        = string
  description = "ARN of a PostgreSQL DB snapshot copied into the Tokyo region. Leave null to create a fresh database."
  default     = null
}

output "documents_bucket_name" {
  description = "Tokyo S3 bucket name to use as the Seoul document replication destination."
  value       = aws_s3_bucket.documents.id
}
