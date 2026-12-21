resource "aws_ecr_repository" "services" {
  for_each = toset(["rag-api", "document-api", "document-worker"])

  name     = "${var.project_name}-${var.environment}-${each.key}"


  tags     = {
    Name  = "${var.project_name}-${var.environment}-${each.key}"
  }
}

resource "aws_ecr_lifecycle_policy" "services" {
  for_each = aws_ecr_repository.services

  repository = each.value.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep the 5 newest untagged images"

        selection = {
          tagStatus  = "untagged"
          countType   = "imageCountMoreThan"
          countNumber = 5
        }

        action = {
          type = "expire"
        }
      }
    ]
  })
}