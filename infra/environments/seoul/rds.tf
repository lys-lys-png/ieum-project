resource "aws_db_subnet_group" "postgres" {
  name       = "${var.project_name}-${var.environment}-db-subnet-group"
 
  subnet_ids = [
    
    aws_subnet.db_a.id,
    aws_subnet.db_c.id,

  ]
}

resource "aws_db_instance" "postgres" {
  identifier              = "${var.project_name}-${var.environment}-postgres"
  engine                  = "postgres"
  instance_class          = "db.t4g.micro"


  allocated_storage       = 20
  storage_type             = "gp3"
  storage_encrypted         = true

  db_name                 = "ieum"
  username                 = "ieum_admin"
  manage_master_user_password  = true


  db_subnet_group_name    = aws_db_subnet_group.postgres.name
  vpc_security_group_ids    = [aws_security_group.rds.id]
  publicly_accessible       = false
  multi_az                  = false

  skip_final_snapshot     = true
}