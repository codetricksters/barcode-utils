# Valores específicos da conta ficam fora do git (terraform.tfvars ignorado ou TF_VAR_*).

variable "regiao" {
  type    = string
  default = "us-east-1"
}

variable "vpc_id" {
  description = "ID da VPC ecs-lb-vpc-vpc."
  type        = string
}

variable "subnets_privadas" {
  description = "Subnets privadas onde rodam as tasks."
  type        = list(string)
}

variable "alb_nome" {
  description = "ALB compartilhado (apenas referenciado, nunca gerenciado)."
  type        = string
  default     = "ecs-node-alb"
}

variable "zona_dns" {
  description = "Zona do Route 53 onde o host público é criado."
  type        = string
}

variable "host_publico" {
  description = "Host atendido pela regra do listener 443 (FQDN)."
  type        = string
}

variable "prioridade_regra" {
  description = "Prioridade da regra no listener 443. Conferir as já usadas antes do plan."
  type        = number
}

variable "imagem_tag" {
  type    = string
  default = "latest"
}

variable "arquitetura" {
  description = "X86_64 ou ARM64 (deve casar com a imagem publicada)."
  type        = string
  default     = "X86_64"
}

variable "tasks_min" {
  type    = number
  default = 2
}

variable "tasks_max" {
  type    = number
  default = 6
}

variable "ui_habilitada" {
  description = "BD_UI_ENABLED. A UI só deve ir ao ar atrás de Cognito (fase 6, T4)."
  type        = bool
  default     = false
}

variable "liberar_egress_no_sg_do_alb" {
  description = "Cria regra de saída no SG do ALB compartilhado para as tasks. Altera recurso compartilhado: revisar no plan."
  type        = bool
  default     = false
}
