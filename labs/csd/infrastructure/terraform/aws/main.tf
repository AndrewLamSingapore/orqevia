terraform {
  required_version = ">= 1.6, < 2.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "aws_region" {
  type        = string
  description = "Explicitly approved AWS region for the isolated coursework lab."
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = {
      Project     = "ORQEVIA"
      Environment = "csd-lab"
      ManagedBy   = "Terraform"
    }
  }
}

# Plan-only baseline. No compute, public IP, NAT, public gateway or database.
resource "aws_vpc" "qualification" {
  cidr_block           = "10.240.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = false

  tags = { Name = "orqevia-csd-lab" }
}

resource "aws_subnet" "private_lab" {
  vpc_id                  = aws_vpc.qualification.id
  cidr_block              = "10.240.1.0/24"
  map_public_ip_on_launch = false

  tags = { Name = "orqevia-csd-private-lab" }
}

output "lab_vpc_id" {
  value = aws_vpc.qualification.id
}

output "lab_subnet_id" {
  value = aws_subnet.private_lab.id
}
