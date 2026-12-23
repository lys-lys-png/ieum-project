resource "aws_db_subnet_group" "postgres" {
  name = "${var.project_name}-${var.environment}-db-subnet-group"

  subnet_ids = [
    aws_subnet.db_a.id,
    aws_subnet.db_c.id,
  ]
}

resource "aws_db_instance" "postgres" {
  identifier          = "${var.project_name}-${var.environment}-postgres"
  engine              = "postgres"
  instance_class      = "db.t4g.micro"
  snapshot_identifier = var.dr_snapshot_arn

  allocated_storage = var.dr_snapshot_arn == null ? 20 : null
  storage_type      = var.dr_snapshot_arn == null ? "gp3" : null
  storage_encrypted = var.dr_snapshot_arn == null ? true : null

  db_name                     = var.dr_snapshot_arn == null ? "ieum" : null
  username                    = var.dr_snapshot_arn == null ? "ieum_admin" : null
  manage_master_user_password = true

  db_subnet_group_name   = aws_db_subnet_group.postgres.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  publicly_accessible    = false
  multi_az               = false

  deletion_protection       = var.dr_snapshot_arn != null
  skip_final_snapshot       = var.dr_snapshot_arn == null
  final_snapshot_identifier = var.dr_snapshot_arn == null ? null : "${var.project_name}-${var.environment}-postgres-final"

  lifecycle {
    precondition {
      condition     = var.dr_snapshot_arn == null || can(regex("^arn:aws:rds:${var.aws_region}:[0-9]{12}:snapshot:[a-z][a-z0-9-]*$", var.dr_snapshot_arn))
      error_message = "Use the ARN of an RDS DB snapshot already copied into the Tokyo provider region."
    }
  }
}
