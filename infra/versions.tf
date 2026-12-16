terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # State em S3 versionado e criptografado, com lock nativo (sem DynamoDB).
  # O nome do bucket vem de fora do git: terraform init -backend-config="bucket=..."
  backend "s3" {
    key          = "barcode-utils/terraform.tfstate"
    region       = "us-east-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.regiao

  default_tags {
    tags = {
      Projeto       = "barcode-utils"
      GerenciadoPor = "terraform"
    }
  }
}
