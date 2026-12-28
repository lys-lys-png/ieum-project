variable "aws_region" {
  type        = string
  description = "AWS Region"
}

variable "project_name" {
  type        = string
  description = "Project Name"
}

variable "environment" {
  type        = string
  description = "Deployment Environment"
}

variable "vpc_cidr" {
  type        = string
  description = "VPC CIDR Block"
}

variable "az_a" {
  type        = string
  description = "Availability Zone A"
}

variable "az_c" {
  type        = string
  description = "Availability Zone C"
}

variable "office_cidr" {
  type        = string
  description = "Office Network CIDR"
}

variable "certificate_arn" {
  type        = string
  description = "ACM Certificate ARN"
}

variable "bedrock_model_arns" {
  type        = list(string)
  description = "Allowed Bedrock model ARNs"
}

variable "bedrock_embedding_model_arn" {
  type        = string
  description = "Bedrock embedding model ARN for Worker"
}

variable "rag_image_uri" {
  type        = string
  description = "RAG API ECR image URI including its tag or digest"
}

variable "document_image_uri" {
  type        = string
  description = "Document API ECR image URI including its tag or digest"
}

variable "worker_image_uri" {
  type        = string
  description = "Document Worker ECR image URI including its tag or digest"
}

variable "github_oidc_subject" {
  type        = string
  description = "Allowed GitHub OIDC subject"
}

variable "rag_gateway_jwks_url" {
  type = string
}

variable "rag_database_secret_arn" {
  type = string
}

variable "document_database_secret_arn" {
  type        = string
  description = "Database secret ARN for Document API and Worker"
}

variable "rds_master_password" {
  type        = string
  description = "Master password for Seoul RDS."
  sensitive   = true
  ephemeral   = true
}
