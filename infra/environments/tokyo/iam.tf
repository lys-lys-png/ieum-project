resource "aws_iam_role" "ecs_execution" {
  name = "${var.project_name}-${var.environment}-ecs-execution-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"

        Principal = {
          Service = "ecs-tasks.amazonaws.com"
        }

        Action = "sts:AssumeRole"
      }
    ]
  })

  tags = {
    Name = "${var.project_name}-${var.environment}-ecs-execution-role"
  }
}

resource "aws_iam_role_policy_attachment" "ecs_execution" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"

}
resource "aws_iam_role_policy" "ecs_execution_rag_secret" {
  name = "${var.project_name}-${var.environment}-ecs-rag-secret"
  role = aws_iam_role.ecs_execution.name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "secretsmanager:GetSecretValue"
      Resource = var.rag_database_secret_arn
    }]
  })
}

resource "aws_iam_role" "rag_task" {
  name = "${var.project_name}-${var.environment}-rag-task-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"

        Principal = {
          Service = "ecs-tasks.amazonaws.com"
        }

        Action = "sts:AssumeRole"
      }
    ]
  })

  tags = {
    Name = "${var.project_name}-${var.environment}-rag-task-role"
  }
}


resource "aws_iam_role_policy" "rag" {
  name = "${var.project_name}-${var.environment}-rag-policy"
  role = aws_iam_role.rag_task.name

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "BedrockAccess"
        Effect = "Allow"

        Action = [
          "bedrock:InvokeModel"
        ]

        Resource = var.bedrock_model_arns
      },
      {
        Sid      = "BedrockEmbeddingAccess"
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel"]
        Resource = var.bedrock_embedding_model_arn
      },
      {
        Sid    = "AWSReadOnlyAccess"
        Effect = "Allow"

        Action = [
          "ec2:DescribeInstances",
          "ecs:DescribeServices",
          "ecs:DescribeTasks",
          "ecs:ListClusters",
          "cloudwatch:DescribeAlarms",
          "rds:DescribeDBInstances",
          "cloudwatch:GetMetricData"
        ]

        Resource = "*"

        Condition = {
          StringEquals = {
            "aws:RequestedRegion" = var.aws_region
          }
        }
      }
    ]
  })
}


resource "aws_iam_role" "document_task" {
  name = "${var.project_name}-${var.environment}-document-task-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"

        Principal = {
          Service = "ecs-tasks.amazonaws.com"
        }

        Action = "sts:AssumeRole"
      }
    ]
  })

  tags = {
    Name = "${var.project_name}-${var.environment}-document-task-role"
  }
}

resource "aws_iam_role_policy" "document" {
  name = "${var.project_name}-${var.environment}-document-policy"
  role = aws_iam_role.document_task.name


  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "S3UploadAccess"
        Effect = "Allow"

        Action = [
          "s3:PutObject",
          "s3:DeleteObject",
          "s3:DeleteObjectVersion"
        ]

        Resource = "${aws_s3_bucket.documents.arn}/*"
      },
      {
        Sid    = "SQSSendMessage"
        Effect = "Allow"

        Action = [
          "sqs:SendMessage"
        ]

        Resource = aws_sqs_queue.document.arn
      }
    ]
  })
}

resource "aws_iam_role" "worker_task" {
  name = "${var.project_name}-${var.environment}-worker-task-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Effect = "Allow"

        Principal = {
          Service = "ecs-tasks.amazonaws.com"
        }

        Action = "sts:AssumeRole"
      }
    ]
  })

  tags = {
    Name = "${var.project_name}-${var.environment}-worker-task-role"
  }
}

resource "aws_iam_role_policy" "worker" {
  name = "${var.project_name}-${var.environment}-worker-policy"
  role = aws_iam_role.worker_task.name


  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "S3ReadAccess"
        Effect = "Allow"

        Action = [
          "s3:GetObject",
          "s3:GetObjectVersion"
        ]

        Resource = "${aws_s3_bucket.documents.arn}/*"
      },
      {
        Sid    = "SQSWorkerAccess"
        Effect = "Allow"

        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:ChangeMessageVisibility"
        ]

        Resource = aws_sqs_queue.document.arn
      },
      {
        Sid    = "BedrockEmbeddingAccess"
        Effect = "Allow"

        Action = [
          "bedrock:InvokeModel"
        ]

        Resource = var.bedrock_embedding_model_arn
      }
    ]
  })
}
resource "aws_iam_role_policy" "ecs_execution_document_secret" {
  name = "${var.project_name}-${var.environment}-ecs-document-secret"
  role = aws_iam_role.ecs_execution.name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "secretsmanager:GetSecretValue"
      Resource = var.document_database_secret_arn
    }]
  })
}