# ========================================
# 시연용 HTTPS 프록시 변수
# ========================================

variable "demo_proxy_enabled" {
  type        = bool
  description = "Enable demo HTTPS proxy"
  default     = false
}

variable "demo_proxy_ami_id" {
  type        = string
  description = "Amazon Linux 2023 x86_64 AMI ID"
  default     = null
}

variable "demo_proxy_ssh_cidr" {
  type        = string
  description = "PC1 public IPv4 CIDR"
  default     = null
}

variable "demo_proxy_https_cidrs" {
  type        = set(string)
  description = "Allowed HTTPS client CIDRs"
  default     = []
}

variable "demo_proxy_admin_key_name" {
  type        = string
  description = "Approved EC2 administration key pair"
  default     = null
}

# ========================================
# Security Group
# ========================================

resource "aws_security_group" "demo_proxy" {
  count = var.demo_proxy_enabled ? 1 : 0

  name        = "${var.project_name}-${var.environment}-demo-proxy-sg"
  description = "Security group for demo HTTPS proxy"
  vpc_id      = aws_vpc.main.id

  # PC1에서만 SSH 접속 허용
  ingress {
    description = "SSH from PC1"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.demo_proxy_ssh_cidr]
  }

  # 승인된 시연 대상만 HTTPS 접속 허용
  dynamic "ingress" {
    for_each = var.demo_proxy_https_cidrs

    content {
      description = "Demo HTTPS access"
      from_port   = 443
      to_port     = 443
      protocol    = "tcp"
      cidr_blocks = [ingress.value]
    }
  }

  # 패키지 설치 및 HTTPS 통신
  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  lifecycle {
    precondition {
      condition = (
        can(cidrnetmask(var.demo_proxy_ssh_cidr)) &&
        try(endswith(var.demo_proxy_ssh_cidr, "/32"), false)
      )

      error_message = "PC1 SSH source must be a valid IPv4 /32 CIDR."
    }
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-demo-proxy-sg"
  }
}

# ========================================
# 시연용 EC2
# ========================================

resource "aws_instance" "demo_proxy" {
  count = var.demo_proxy_enabled ? 1 : 0

  ami                         = var.demo_proxy_ami_id
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.pub_a.id
  vpc_security_group_ids      = [aws_security_group.demo_proxy[0].id]
  associate_public_ip_address = true

  key_name = var.demo_proxy_admin_key_name

  user_data = templatefile("${path.module}/demo_proxy_bootstrap.sh.tftpl", {
    tunnel_public_key_b64 = base64encode(var.demo_proxy_tunnel_public_key)
  })

  user_data_replace_on_change = true

  # 추가 CPU 크레딧 과금 방지
  credit_specification {
    cpu_credits = "standard"
  }

  # IMDSv2 사용
  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  # EBS 설정
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 8
    encrypted             = true
    delete_on_termination = true
  }

  depends_on = [
    aws_route_table_association.pub_a
  ]

  tags = {
    Name = "${var.project_name}-${var.environment}-demo-proxy"
  }
}

# ========================================
# Elastic IP
# ========================================

resource "aws_eip" "demo_proxy" {
  count  = var.demo_proxy_enabled ? 1 : 0
  domain = "vpc"

  tags = {
    Name = "${var.project_name}-${var.environment}-demo-proxy-eip"
  }
}

resource "aws_eip_association" "demo_proxy" {
  count = var.demo_proxy_enabled ? 1 : 0

  instance_id   = aws_instance.demo_proxy[0].id
  allocation_id = aws_eip.demo_proxy[0].id
}

# ========================================
# 출력값
# ========================================

output "demo_proxy_public_ip" {
  description = "Demo HTTPS proxy Elastic IP"
  value       = try(aws_eip.demo_proxy[0].public_ip, null)
}

variable "demo_proxy_tunnel_public_key" {
  type        = string
  description = "PC1 reverse SSH tunnel public key"
  default     = ""
}