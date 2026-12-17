output "ecr_repositorio" {
  value = aws_ecr_repository.app.repository_url
}

output "segredo_api_keys_arn" {
  value = aws_secretsmanager_secret.api_keys.arn
}

output "host_publico" {
  value = var.host_publico
}

output "bucket_dados" {
  value = aws_s3_bucket.dados.bucket
}
