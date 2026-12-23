resource "aws_sqs_queue" "document_dlq" {
  name                      = "${var.project_name}-${var.environment}-document-dlq"
  message_retention_seconds = 1209600

  tags = {
    Name = "${var.project_name}-${var.environment}-document-dlq"
  }
}

resource "aws_sqs_queue" "document" {
  name = "${var.project_name}-${var.environment}-document"

  message_retention_seconds  = 345600
  visibility_timeout_seconds = 120

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.document_dlq.arn
    maxReceiveCount     = 3
  })

  tags = {
    Name = "${var.project_name}-${var.environment}-document"
  }
}