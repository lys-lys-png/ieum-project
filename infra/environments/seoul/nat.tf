resource "aws_eip" "nat_eip" {
  domain   = "vpc"

  tags = {
    Name = ${var.project_name}-${var.environment}-nat-eip
  }
}

resource "aws_nat_gateway" "nat" {
  allocation_id     = aws_eip.nat_eip.id
  subnet_id         = aws_subnet.pub_a.id
  
  depends_on        = [aws_internet_gateway.igw]
  
  tags = {
    Name = "${var.project_name}-${var.environment}-nat"
  }
}