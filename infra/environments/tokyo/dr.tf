variable "seoul_rds_source_arn" {
  type        = string
  description = "ARN of the Seoul RDS primary instance"
}


variable "tokyo_rds_kms_key_arn" {
  type        = string
  description = "KMS key ARN for the encrypted Tokyo RDS replica"
}

output "documents_bucket_name" {
  description = "Tokyo S3 bucket name to use as the Seoul document replication destination."
  value       = aws_s3_bucket.documents.id
}
