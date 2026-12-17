data "aws_caller_identity" "atual" {}

data "aws_lb" "alb" {
  name = var.alb_nome
}

data "aws_lb_listener" "https" {
  load_balancer_arn = data.aws_lb.alb.arn
  port              = 443
}

data "aws_route53_zone" "zona" {
  name         = var.zona_dns
  private_zone = false
}

# ---------- ECR ----------
resource "aws_ecr_repository" "app" {
  name                 = "barcode-utils"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Mantém as 30 imagens mais recentes"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 30 }
      action       = { type = "expire" }
    }]
  })
}

# ---------- Segredo (valor definido fora do Terraform) ----------
resource "aws_secretsmanager_secret" "api_keys" {
  name        = "barcode-utils/api-keys"
  description = "BD_API_KEYS (CSV). O valor é definido fora do Terraform."
}

# ---------- Logs ----------
resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/barcode-utils"
  retention_in_days = 30
}

# ---------- IAM ----------
data "aws_iam_policy_document" "assume_ecs" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execucao" {
  name               = "barcode-utils-execucao"
  assume_role_policy = data.aws_iam_policy_document.assume_ecs.json
}

resource "aws_iam_role_policy_attachment" "execucao" {
  role       = aws_iam_role.execucao.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "ler_segredo" {
  statement {
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.api_keys.arn]
  }
}

resource "aws_iam_role_policy" "ler_segredo" {
  name   = "ler-api-keys"
  role   = aws_iam_role.execucao.id
  policy = data.aws_iam_policy_document.ler_segredo.json
}

# Permissões da task: só S3 em input/ e output/ (infra/s3.tf; spec 08, BT-6).
resource "aws_iam_role" "task" {
  name               = "barcode-utils-task"
  assume_role_policy = data.aws_iam_policy_document.assume_ecs.json
}

# ---------- Rede ----------
resource "aws_security_group" "tasks" {
  name        = "barcode-utils-tasks"
  description = "Tasks do barcode-utils"
  vpc_id      = var.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "do_alb" {
  for_each                     = toset(data.aws_lb.alb.security_groups)
  security_group_id            = aws_security_group.tasks.id
  referenced_security_group_id = each.value
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_egress_rule" "saida" {
  security_group_id = aws_security_group.tasks.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# Altera o SG compartilhado do ALB: desligado por padrão.
resource "aws_vpc_security_group_egress_rule" "alb_para_tasks" {
  for_each                     = var.liberar_egress_no_sg_do_alb ? toset(data.aws_lb.alb.security_groups) : toset([])
  security_group_id            = each.value
  referenced_security_group_id = aws_security_group.tasks.id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

# ---------- ECS ----------
resource "aws_ecs_cluster" "app" {
  name = "barcode-utils"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_ecs_task_definition" "app" {
  family                   = "barcode-utils"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 2048
  memory                   = 4096
  execution_role_arn       = aws_iam_role.execucao.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = var.arquitetura
  }

  # Raiz somente leitura (D-2); /tmp em volume efêmero.
  volume {
    name = "tmp"
  }

  container_definitions = jsonencode([{
    name                   = "app"
    image                  = "${aws_ecr_repository.app.repository_url}:${var.imagem_tag}"
    essential              = true
    readonlyRootFilesystem = true
    portMappings           = [{ containerPort = 8000, protocol = "tcp" }]
    mountPoints            = [{ sourceVolume = "tmp", containerPath = "/tmp", readOnly = false }]
    environment = [
      { name = "BD_POOL_WORKERS", value = "2" },
      { name = "BD_UI_ENABLED", value = tostring(var.ui_habilitada) },
      { name = "BD_S3_BUCKET", value = aws_s3_bucket.dados.bucket },
    ]
    secrets = [
      { name = "BD_API_KEYS", valueFrom = aws_secretsmanager_secret.api_keys.arn },
    ]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app.name
        awslogs-region        = var.regiao
        awslogs-stream-prefix = "app"
      }
    }
  }])
}

resource "aws_lb_target_group" "app" {
  name        = "barcode-utils"
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  deregistration_delay = 30

  health_check {
    path                = "/healthz"
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener_rule" "app" {
  listener_arn = data.aws_lb_listener.https.arn
  priority     = var.prioridade_regra

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }

  condition {
    host_header {
      values = [var.host_publico]
    }
  }
}

resource "aws_route53_record" "host" {
  zone_id = data.aws_route53_zone.zona.zone_id
  name    = var.host_publico
  type    = "A"

  alias {
    name                   = data.aws_lb.alb.dns_name
    zone_id                = data.aws_lb.alb.zone_id
    evaluate_target_health = true
  }
}

resource "aws_ecs_service" "app" {
  name            = "barcode-utils"
  cluster         = aws_ecs_cluster.app.id
  task_definition = aws_ecs_task_definition.app.arn
  desired_count   = var.tasks_min
  launch_type     = "FARGATE"

  health_check_grace_period_seconds = 30

  network_configuration {
    subnets          = var.subnets_privadas
    security_groups  = [aws_security_group.tasks.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.app.arn
    container_name   = "app"
    container_port   = 8000
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  lifecycle {
    ignore_changes = [desired_count]
  }

  depends_on = [aws_lb_listener_rule.app]
}

resource "aws_appautoscaling_target" "app" {
  service_namespace  = "ecs"
  resource_id        = "service/${aws_ecs_cluster.app.name}/${aws_ecs_service.app.name}"
  scalable_dimension = "ecs:service:DesiredCount"
  min_capacity       = var.tasks_min
  max_capacity       = var.tasks_max
}

resource "aws_appautoscaling_policy" "cpu" {
  name               = "barcode-utils-cpu"
  service_namespace  = aws_appautoscaling_target.app.service_namespace
  resource_id        = aws_appautoscaling_target.app.resource_id
  scalable_dimension = aws_appautoscaling_target.app.scalable_dimension
  policy_type        = "TargetTrackingScaling"

  target_tracking_scaling_policy_configuration {
    target_value = 60
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
  }
}
