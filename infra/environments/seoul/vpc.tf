 resource "aws_vpc" "main" {
   cidr_block           = var.vpc_cidr
   enable_dns_support   = true
   enable_dns_hostnames = true

   tags =  {
     Name = "${var.project_name}-${var.environment}-vpc"
   }
 }

 resource "aws_subnet" "pub_a" {
   vpc_id               = aws_vpc.main.id
   cidr_block           = "10.10.1.0/24"
   availability_zone    = var.az_a
 
   tags = {
     Name = "${var.project_name}-${var.environment}-pub-a"
   }
 }

 resource "aws_subnet" "pub_c" {
   vpc_id               = aws_vpc.main.id
   cidr_block           = "10.10.2.0/24"
   availability_zone    = var.az_c
 
   tags = {
     Name = "${var.project_name}-${var.environment}-pub-c"
   }
 }

 resource "aws_subnet" "app_a" {
   vpc_id               = aws_vpc.main.id
   cidr_block           = "10.10.11.0/24"
   availability_zone    = var.az_a
 
   tags = {
     Name = "${var.project_name}-${var.environment}-app-a"
   }
 }

 resource "aws_subnet" "app_c" {
   vpc_id               = aws_vpc.main.id
   cidr_block           = "10.10.12.0/24"
   availability_zone    = var.az_c
 
   tags = {
     Name = "${var.project_name}-${var.environment}-app-c"
   }
 }

 resource "aws_subnet" "db_a" {
   vpc_id               = aws_vpc.main.id
   cidr_block           = "10.10.21.0/24"
   availability_zone    = var.az_a
 
   tags = {
     Name = "${var.project_name}-${var.environment}-db-a"
   }
 }

 resource "aws_subnet" "db_c" {
   vpc_id               = aws_vpc.main.id
   cidr_block           = "10.10.22.0/24"
   availability_zone    = var.az_c
 
   tags = {
     Name = "${var.project_name}-${var.environment}-db-c"
   }
 }