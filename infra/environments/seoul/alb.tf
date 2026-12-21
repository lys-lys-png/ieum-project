resource "aws_lb" "main" {
  name               = "${var.project_name}-${var.environment}-alb"
  internal           = true
  load_balancer_type = "application"

  security_groups    = [aws_security_group.alb.id]

  subnets            = [
    aws_subnet.app_a.id,
    aws_subnet.app_c.id
  ]

  tags = {
    Name = "${var.project_name}-${var.environment}-alb"
  }
}


resource "aws_lb_target_group" "rag" {
  name                = "${var.project_name}-${var.environment}-rag-tg"
  port                = 8000
  protocol            = "HTTP"
  target_type         = "ip"
  vpc_id              = aws_vpc.main.id

  health_check {
    enabled              = true
    path                 = "/health"
    protocol             = "HTTP"
    matcher              = "200"
    interval             = 30
    timeout              = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-rag-tg"
  }
}

resource "aws_lb_target_group" "document" {
  name                = "${var.project_name}-${var.environment}-document-tg"
  port                = 8000
  protocol            = "HTTP"
  target_type         = "ip"
  vpc_id              = aws_vpc.main.id

  health_check {
    enabled              = true
    path                 = "/health"
    protocol             = "HTTP"
    matcher              = "200"
    interval             = 30
    timeout              = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-document-tg"
  }
}


resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  certificate_arn   = var.certificate_arn

  default_action {
    type  = "fixed-response"
    
    fixed_response {
      content_type  = "text/plain"
      message_body  = "Not Found"
      status_code   = "404"
    }
  }
}

resource "aws_lb_listener_rule" "rag" {
  listener_arn  = aws_lb_listener.https.arn 
  priority      = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.rag.arn
  }

  condition {
    path_pattern {
      values = ["/chat"]
    }
  }
}

resource "aws_lb_listener_rule" "document" {
  listener_arn  = aws_lb_listener.https.arn 
  priority      = 20

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.document.arn
  }

  condition {
    path_pattern {
      values = ["/documents", "/documents/*"]
    }
  }
}

resource "aws_lb_listener_rule" "jobs" {
  listener_arn  = aws_lb_listener.https.arn 
  priority      = 30

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.document.arn
  }

  condition {
    path_pattern {
      values = ["/jobs/*"]
    }
  }
}