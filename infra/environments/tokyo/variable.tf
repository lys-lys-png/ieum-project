variable "aws_region" {
  type        = string
  description = "AWS Region for the Tokyo environment."
  default     = "ap-northeast-1"
}

variable "project_name" {
  type        = string
  description = "Project name used in resource names and tags."
  default     = "ieum"
}

variable "environment" {
  type        = string
  description = "Environment name used in resource names and tags."
  default     = "tokyo"
}

variable "vpc_cidr" {
  type        = string
  description = "Tokyo VPC IPv4 CIDR, disjoint from the Seoul and on-premises networks."
}

variable "subnet_cidrs" {
  description = "Non-overlapping IPv4 CIDRs for the six subnets within the Tokyo VPC."
  type = object({
    public_a = string
    public_c = string
    app_a    = string
    app_c    = string
    db_a     = string
    db_c     = string
  })
}

variable "az_a" {
  type        = string
  description = "First Tokyo availability zone for the public, application, and database subnets."
}

variable "az_c" {
  type        = string
  description = "Second Tokyo availability zone for the public, application, and database subnets."
}

variable "office_cidr" {
  type        = string
  description = "Trusted client IPv4 CIDR allowed to reach the internal ALB over HTTPS."
}

variable "certificate_arn" {
  type        = string
  description = "ARN of the ACM certificate issued in Tokyo for the internal ALB HTTPS listener."
}

variable "rag_image_uri" {
  type = string
}

variable "document_image_uri" {
  type = string
}

variable "worker_image_uri" {
  type = string
}

variable "bedrock_model_arns" {
  type = list(string)
}

variable "bedrock_embedding_model_arn" {
  type = string
}

variable "rag_gateway_jwks_url" {
  type = string
}

variable "rag_database_secret_arn" {
  type = string
}

variable "document_database_secret_arn" {
  type = string
}