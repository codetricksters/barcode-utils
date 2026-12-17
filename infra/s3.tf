# Bucket único com prefixos (spec 08, BT-6): golden/ (dados reais, só o CI via OIDC),
# input/ (a task lê) e output/ (a task grava; expira em 30 dias).
# O nome vem da conta e da região: nenhum valor literal no repositório público.
locals {
  bucket_nome = "barcode-utils-${data.aws_caller_identity.atual.account_id}-${var.regiao}"
}

resource "aws_s3_bucket" "dados" {
  bucket = local.bucket_nome
}

resource "aws_s3_bucket_public_access_block" "dados" {
  bucket                  = aws_s3_bucket.dados.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "dados" {
  bucket = aws_s3_bucket.dados.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "dados" {
  bucket = aws_s3_bucket.dados.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# Versionamento é do bucket inteiro (o S3 não versiona por prefixo); o lifecycle abaixo
# apaga também as versões antigas de output/.
resource "aws_s3_bucket_versioning" "dados" {
  bucket = aws_s3_bucket.dados.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "dados" {
  bucket     = aws_s3_bucket.dados.id
  depends_on = [aws_s3_bucket_versioning.dados]

  rule {
    id     = "output-ttl-30-dias"
    status = "Enabled"

    filter {
      prefix = "output/"
    }

    expiration {
      days = 30
    }

    noncurrent_version_expiration {
      noncurrent_days = 1
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

data "aws_iam_policy_document" "bucket" {
  statement {
    sid       = "SomenteTLS"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.dados.arn, "${aws_s3_bucket.dados.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "dados" {
  bucket     = aws_s3_bucket.dados.id
  policy     = data.aws_iam_policy_document.bucket.json
  depends_on = [aws_s3_bucket_public_access_block.dados]
}

# Role da task: lê input/ e grava output/. Sem ListBucket e sem nenhum acesso a golden/.
# A leitura de golden/ pelo CI fica na role OIDC do GitHub (AWS_GOLDEN_ROLE_ARN), fora deste módulo.
data "aws_iam_policy_document" "task_s3" {
  statement {
    sid       = "LerInput"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.dados.arn}/input/*"]
  }

  statement {
    # GetObject em output/ é necessário: a URL pré-assinada vale com as permissões de quem assinou.
    sid       = "GravarOutput"
    actions   = ["s3:PutObject", "s3:GetObject"]
    resources = ["${aws_s3_bucket.dados.arn}/output/*"]
  }
}

resource "aws_iam_role_policy" "task_s3" {
  name   = "s3-input-output"
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task_s3.json
}
