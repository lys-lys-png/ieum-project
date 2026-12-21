resource "aws_route_table" "public" {
  vpc_id       = aws_vpc.main.id
  
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.igw.id
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-public-rt"
  }
}

resource "aws_route_table_association" "pub_a" {
  subnet_id       = aws_subnet.pub_a.id
  route_table_id  = aws_route_table.public.id
}

resource "aws_route_table_association" "pub_c" {
  subnet_id       = aws_subnet.pub_c.id
  route_table_id  = aws_route_table.public.id
}

resource "aws_route_table" "private" {
  vpc_id       = aws_vpc.main.id
  
  route {
    cidr_block = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.nat.id
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-private-rt"
  }
}

resource "aws_route_table_association" "app_a" {
  subnet_id        = aws_subnet.app_a.id
  route_table_id   = aws_route_table.private.id
}

resource "aws_route_table_association" "app_c" {
  subnet_id        = aws_subnet.app_c.id
  route_table_id   = aws_route_table.private.id
}

resource "aws_route_table" "db" {
  vpc_id       = aws_vpc.main.id
  
  tags = {
    Name = "${var.project_name}-${var.environment}-db-rt"
  }
}

resource "aws_route_table_association" "db_a" {
  subnet_id       = aws_subnet.db_a.id
  route_table_id  = aws_route_table.db.id
}

resource "aws_route_table_association" "db_c" {
  subnet_id       = aws_subnet.db_c.id
  route_table_id  = aws_route_table.db.id
}