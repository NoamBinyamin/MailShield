# ==============================
# VPC: our private network in AWS
# ==============================
#
#   10.0.0.0/16 (VPC)
#   ├── public  10.0.1.0/24  (AZ a)  load balancer + server 1
#   ├── public  10.0.2.0/24  (AZ b)  load balancer + server 2
#   ├── private 10.0.11.0/24 (AZ a)  database
#   └── private 10.0.12.0/24 (AZ b)  unused (RDS requires subnets in 2 AZs)
#
# Two availability zones (separate data centers): if one fails, the
# other keeps the site running.

# The first two availability zones of the region
data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  azs = slice(data.aws_availability_zones.available.names, 0, 2)
}

resource "aws_vpc" "main" {
  cidr_block = "10.0.0.0/16"

  # Needed so the servers can resolve the database's DNS name
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = "${var.project}-vpc" }
}


# ==============================
# Public subnets: reachable from the internet
# ==============================

resource "aws_subnet" "public" {
  count = 2

  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.0.${count.index + 1}.0/24"
  availability_zone = local.azs[count.index]

  # Servers get a public IP, so they can download code and packages
  # without a NAT gateway (which would cost ~$32/month). They stay
  # unreachable from outside: their security group only admits the ALB.
  map_public_ip_on_launch = true

  tags = { Name = "${var.project}-public-${local.azs[count.index]}" }
}

# The VPC's door to the internet
resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${var.project}-igw" }
}

# Public subnets send internet traffic through the gateway
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = { Name = "${var.project}-public" }
}

resource "aws_route_table_association" "public" {
  count = 2

  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}


# ==============================
# Private subnets: no route to or from the internet
# ==============================

# No route table of their own: they use the VPC's default one, which
# only reaches addresses inside the VPC
resource "aws_subnet" "private" {
  count = 2

  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.0.${count.index + 11}.0/24"
  availability_zone = local.azs[count.index]

  tags = { Name = "${var.project}-private-${local.azs[count.index]}" }
}
