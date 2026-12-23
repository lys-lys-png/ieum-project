resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${var.project_name}-${var.environment}-vpc"
  }
}

resource "aws_subnet" "pub_a" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = var.subnet_cidrs.public_a
  availability_zone = var.az_a

  tags = {
    Name = "${var.project_name}-${var.environment}-pub-a"
  }
}

resource "aws_subnet" "pub_c" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = var.subnet_cidrs.public_c
  availability_zone = var.az_c

  tags = {
    Name = "${var.project_name}-${var.environment}-pub-c"
  }
}

resource "aws_subnet" "app_a" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = var.subnet_cidrs.app_a
  availability_zone = var.az_a

  tags = {
    Name = "${var.project_name}-${var.environment}-app-a"
  }
}

resource "aws_subnet" "app_c" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = var.subnet_cidrs.app_c
  availability_zone = var.az_c

  tags = {
    Name = "${var.project_name}-${var.environment}-app-c"
  }
}

resource "aws_subnet" "db_a" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = var.subnet_cidrs.db_a
  availability_zone = var.az_a

  tags = {
    Name = "${var.project_name}-${var.environment}-db-a"
  }
}

resource "aws_subnet" "db_c" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = var.subnet_cidrs.db_c
  availability_zone = var.az_c

  tags = {
    Name = "${var.project_name}-${var.environment}-db-c"
  }
}