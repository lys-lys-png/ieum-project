resource "aws_ecs_cluster" "main" {
  name = "${var.project_name}-${var.environment}-ecs-cluster"
}

resource "aws_cloudwatch_log_group" "ecs" {
  for_each = toset(["rag-api", "document-api", "document-worker"])

  name              = "/ecs/${var.project_name}-${var.environment}/${each.key}"
  retention_in_days = 7
}

resource "aws_ecs_task_definition" "rag" {
  family                   = "${var.project_name}-${var.environment}-rag"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "512"
  memory                   = "1024"

  execution_role_arn = aws_iam_role.ecs_execution.arn
  task_role_arn      = aws_iam_role.rag_task.arn

  container_definitions = jsonencode([
    {
      name      = "rag-api"
      image     = var.rag_image_uri
      essential = true

      portMappings = [
        {
          containerPort = 8000
          protocol      = "tcp"
        }
      ]
      environment = [
        for name, value in {
          APP_NAME                 = "IEUM AI"
          ROUTE_MODE               = "general"
          AUTH_MODE                = "jwt"
          INTERNAL_JWT_ALGORITHM   = "RS256"
          INTERNAL_JWT_ISSUER      = "urn:ieum:gateway"
          INTERNAL_JWT_AUDIENCE    = "D"
          INTERNAL_JWT_JWKS_URL    = var.rag_gateway_jwks_url
          STARTUP_VERIFY_EMBEDDING = "true"

          EMBEDDING_MODE            = "bedrock"
          EMBEDDING_MODEL_ID        = "amazon.titan-embed-text-v2:0"
          EMBEDDING_DIM             = "1024"
          EMBEDDING_QUERY_PREFIX    = "none"
          EMBEDDING_DISTANCE_METRIC = "cosine"

          LLM_MODE             = "bedrock"
          BEDROCK_MODEL_ID     = "global.anthropic.claude-haiku-5-5"
          LLM_MAX_TOKENS       = "512"
          LLM_TIMEOUT_SEC      = "15.0"
          MAX_PROMPT_CHARS     = "3200"
          AWS_TOOLS_MODE       = "live"
          AWS_ALLOWED_REGION   = var.aws_region
          MIN_SIMILARITY_SCORE = "0.86"
          TOP_K                = "5"
        } : { name = name, value = value }
      ]

      secrets = [
        {
          name      = "DATABASE_URL"
          valueFrom = var.rag_database_secret_arn
        }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.ecs["rag-api"].name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ecs"
        }
      }
    }
  ])

}

resource "aws_ecs_service" "rag" {
  name            = "${var.project_name}-${var.environment}-rag-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.rag.arn
  desired_count   = 2

  launch_type = "FARGATE"

  network_configuration {
    subnets          = [aws_subnet.app_a.id, aws_subnet.app_c.id]
    security_groups  = [aws_security_group.rag.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.rag.arn
    container_name   = "rag-api"
    container_port   = 8000
  }

  depends_on = [
    aws_lb_listener_rule.rag,
    aws_iam_role_policy.ecs_execution_rag_secret,
  ]
}

resource "aws_ecs_task_definition" "document_api" {
  family                   = "${var.project_name}-${var.environment}-document-api"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "512"
  memory                   = "1024"

  execution_role_arn = aws_iam_role.ecs_execution.arn
  task_role_arn      = aws_iam_role.document_task.arn

  container_definitions = jsonencode([
    {
      name      = "document-api"
      image     = var.document_image_uri
      essential = true

      portMappings = [
        {
          containerPort = 8000
          protocol      = "tcp"
        }
      ]
      environment = [
        for name, value in {
          STORAGE_BACKEND = "s3"
          AWS_REGION      = var.aws_region
          S3_BUCKET       = aws_s3_bucket.documents.id
          SQS_QUEUE_URL   = aws_sqs_queue.document.url
        } : { name = name, value = value }
      ]
      secrets = [
        {
          name      = "DATABASE_URL"
          valueFrom = var.document_database_secret_arn
        }
      ]

      logConfiguration = {
        logDriver = "awslogs"

        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.ecs["document-api"].name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ecs"
        }
      }
    }
  ])
}

resource "aws_ecs_service" "document_api" {
  name            = "${var.project_name}-${var.environment}-document-api-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.document_api.arn
  desired_count   = 1

  launch_type = "FARGATE"

  network_configuration {
    subnets          = [aws_subnet.app_a.id, aws_subnet.app_c.id]
    security_groups  = [aws_security_group.document.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.document.arn
    container_name   = "document-api"
    container_port   = 8000
  }

  depends_on = [
    aws_lb_listener_rule.document,
    aws_lb_listener_rule.jobs,
    aws_iam_role_policy.ecs_execution_document_secret,
  ]
}

resource "aws_ecs_task_definition" "document_worker" {
  family                   = "${var.project_name}-${var.environment}-document-worker"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "512"
  memory                   = "1024"

  execution_role_arn = aws_iam_role.ecs_execution.arn
  task_role_arn      = aws_iam_role.worker_task.arn

  container_definitions = jsonencode([
    {
      name      = "document-worker"
      image     = var.worker_image_uri
      essential = true


      environment = [
        for name, value in {
          STORAGE_BACKEND             = "s3"
          AWS_REGION                  = var.aws_region
          S3_BUCKET                   = aws_s3_bucket.documents.id
          SQS_QUEUE_URL               = aws_sqs_queue.document.url
          BEDROCK_EMBEDDING_MODEL_ARN = var.bedrock_embedding_model_arn
          BEDROCK_DIMENSIONS          = "1024"
        } : { name = name, value = value }
      ]

      secrets = [
        {
          name      = "DATABASE_URL"
          valueFrom = var.document_database_secret_arn
        }
      ]

      logConfiguration = {
        logDriver = "awslogs"


        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.ecs["document-worker"].name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ecs"
        }
      }
    }
  ])
}

resource "aws_ecs_service" "document_worker" {
  name            = "${var.project_name}-${var.environment}-document-worker-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.document_worker.arn
  desired_count   = 1

  launch_type = "FARGATE"

  network_configuration {
    subnets          = [aws_subnet.app_a.id, aws_subnet.app_c.id]
    security_groups  = [aws_security_group.worker.id]
    assign_public_ip = false
  }

  depends_on = [
    aws_iam_role_policy.ecs_execution_document_secret,
  ]
}