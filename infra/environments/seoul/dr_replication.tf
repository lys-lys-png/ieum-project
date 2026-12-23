locals {
  tokyo_documents_bucket_arn = var.tokyo_documents_bucket_name == null ? null : "arn:aws:s3:::${var.tokyo_documents_bucket_name}"
}

resource "aws_iam_role" "documents_replication" {
  count = var.tokyo_documents_bucket_name == null ? 0 : 1

  name = "${var.project_name}-${var.environment}-documents-replication"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "s3.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "documents_replication" {
  count = var.tokyo_documents_bucket_name == null ? 0 : 1

  name = "replicate-documents-to-tokyo"
  role = aws_iam_role.documents_replication[count.index].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetReplicationConfiguration", "s3:ListBucket"]
        Resource = aws_s3_bucket.documents.arn
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetObjectVersionForReplication",
          "s3:GetObjectVersionAcl",
          "s3:GetObjectVersionTagging",
        ]
        Resource = "${aws_s3_bucket.documents.arn}/*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:ReplicateObject", "s3:ReplicateTags"]
        Resource = "${local.tokyo_documents_bucket_arn}/*"
      },
    ]
  })
}

resource "aws_s3_bucket_replication_configuration" "documents_to_tokyo" {
  count = var.tokyo_documents_bucket_name == null ? 0 : 1

  bucket = aws_s3_bucket.documents.id
  role   = aws_iam_role.documents_replication[count.index].arn

  rule {
    id       = "approved-documents-to-tokyo"
    priority = 1
    status   = "Enabled"

    filter {}

    delete_marker_replication {
      status = "Disabled"
    }

    destination {
      bucket        = local.tokyo_documents_bucket_arn
      storage_class = "STANDARD"
    }
  }

  depends_on = [
    aws_s3_bucket_versioning.documents,
    aws_iam_role_policy.documents_replication,
  ]
}

data "aws_caller_identity" "ecr_replication" {
  count = var.enable_tokyo_ecr_replication ? 1 : 0
}

resource "aws_ecr_replication_configuration" "to_tokyo" {
  count = var.enable_tokyo_ecr_replication ? 1 : 0

  replication_configuration {
    rule {
      destination {
        region      = "ap-northeast-1"
        registry_id = data.aws_caller_identity.ecr_replication[count.index].account_id
      }

      dynamic "repository_filter" {
        for_each = aws_ecr_repository.services
        content {
          filter      = repository_filter.value.name
          filter_type = "PREFIX_MATCH"
        }
      }
    }
  }
}
