mock_provider "aws" {}

run "private_network_only" {
  command = plan

  variables {
    aws_region = "us-east-1"
  }

  assert {
    condition     = aws_vpc.qualification.cidr_block == "10.240.0.0/16"
    error_message = "Unexpected VPC range."
  }

  assert {
    condition     = aws_subnet.private_lab.cidr_block == "10.240.1.0/24"
    error_message = "Unexpected subnet range."
  }

  assert {
    condition     = aws_subnet.private_lab.map_public_ip_on_launch == false
    error_message = "Public address assignment must remain disabled."
  }
}
