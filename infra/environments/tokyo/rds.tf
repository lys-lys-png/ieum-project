resource "aws_db_subnet_group" "postgres" {
  name = "${var.project_name}-${var.environment}-db-subnet-group"

  subnet_ids = [
    aws_subnet.db_a.id,
    aws_subnet.db_c.id,
  ]
}

resource "aws_db_instance" "postgres" {
  identifier          = "${var.project_name}-${var.environment}-postgres"
  instance_class      = "db.t4g.micro"
  replicate_source_db = var.seoul_rds_source_arn

  kms_key_id = var.tokyo_rds_kms_key_arn

  db_subnet_group_name   = aws_db_subnet_group.postgres.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  publicly_accessible    = false
  multi_az               = false

  deletion_protection = true
  skip_final_snapshot = true
}
