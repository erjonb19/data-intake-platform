variable "cluster_name" {
  description = "Name of the kind cluster."
  type        = string
  default     = "dip"
}

variable "node_image" {
  description = "kind node image, pinned by digest. v1.35 stays within kubectl's +/-1 minor version skew."
  type        = string
  default     = "kindest/node:v1.35.8@sha256:07b2536e30b803ed61d1677a79df6115f798ce64c80f9e22f6ed45afd09323c0"
}

variable "profiles" {
  description = "Stack profiles to deploy. 'core' is always required; 'observability' adds Prometheus, Grafana and the metrics exporter (observability.tf)."
  type        = list(string)
  default     = ["core"]

  validation {
    condition     = contains(var.profiles, "core") && alltrue([for p in var.profiles : contains(["core", "observability"], p)])
    error_message = "profiles must include \"core\" and may only contain \"core\" and \"observability\"."
  }
}

variable "host_ports" {
  description = "Host ports (bound to 127.0.0.1 only) mapped to cluster NodePorts."
  type = object({
    airflow       = number
    minio_api     = number
    minio_console = number
    postgres      = number
  })
  default = {
    airflow       = 8080
    minio_api     = 9000
    minio_console = 9001
    postgres      = 15432
  }
}

variable "airflow_chart_version" {
  description = "Official Apache Airflow Helm chart version: the file infra/helm-charts/airflow-<version>.tgz (see its README to change it)."
  type        = string
  default     = "1.22.0"
}

variable "airflow_image_repository" {
  description = "Platform Airflow image (built from images/airflow and loaded into kind)."
  type        = string
  default     = "dip-airflow"
}

variable "airflow_image_tag" {
  description = "Content-addressed tag written by scripts/up.sh into image.auto.tfvars.json."
  type        = string
  default     = "dev"
}

variable "ocr_image_tag" {
  description = "OCR task image (images/ocr) tag, written by scripts/up.sh; empty: none built."
  type        = string
  default     = ""
}

variable "intake_api_image_repository" {
  description = "Intake API image (built from images/intake-api and loaded into kind)."
  type        = string
  default     = "dip-intake-api"
}

variable "intake_api_image_tag" {
  description = "Content-addressed tag written by scripts/up.sh into image.auto.tfvars.json."
  type        = string
  default     = "dev"
}

variable "sftp_image" {
  description = "SFTP server for the vendor channel (atmoz/sftp, OpenSSH on Debian), pinned by digest."
  type        = string
  default     = "atmoz/sftp:debian@sha256:f308cffe27242286d1e93a548dc5a581223b963e9b044d9e452594ef30dd05bd"
}

variable "postgres_image" {
  description = "Postgres image shared by Airflow metadata, the warehouse, and Marquez."
  type        = string
  default     = "postgres:17.6-alpine@sha256:ef257d85f76e48da1c64832459b59fcaba1a4dac97bf5d7450c77753542eee94"
}

# Official MinIO images are no longer published to Docker Hub or quay.io.
# Chainguard builds MinIO from upstream source (AGPLv3); pinned by digest.
variable "minio_image" {
  description = "MinIO server image, pinned by digest."
  type        = string
  default     = "cgr.dev/chainguard/minio@sha256:709099319add48dfb44aa596a7070d3ddd8dd04d7ae881765719aec29df9e510"
}

variable "minio_client_image" {
  description = "MinIO client (mc) image, pinned by digest."
  type        = string
  default     = "cgr.dev/chainguard/minio-client@sha256:197566c04c427de33199b236cd4a0712df1dfc0e609f685432163eaff17b62f7"
}

variable "minio_buckets" {
  description = "Buckets created at deploy time."
  type        = list(string)
  default     = ["landing", "raw", "quarantine", "airflow-logs", "backups"]
}

variable "prometheus_chart_version" {
  description = "prometheus-community/prometheus chart (the plain chart, not kube-prometheus-stack); app v3.15.0."
  type        = string
  default     = "29.35.0"
}

variable "metrics_server_enabled" {
  description = "13.4: install metrics-server and the HPAs of the intake API and the MCP server (autoscaling.tf). false removes both; a Deployment the HPA had scaled up keeps its count (replicas is ignored) until scaled back by hand: kubectl -n dip-data scale deploy/intake-api deploy/mcp --replicas=1."
  type        = bool
  default     = true
}

variable "metrics_server_chart_version" {
  description = "kubernetes-sigs/metrics-server chart; app 0.9.0 (its image pinned by digest in helm-values/metrics-server.yaml)."
  type        = string
  default     = "3.14.0"
}

variable "grafana_chart_version" {
  description = "grafana-community/grafana chart; app 13.2.3."
  type        = string
  default     = "13.3.1"
}

variable "marquez_image" {
  description = "Marquez API (OpenLineage), observability profile."
  type        = string
  default     = "marquezproject/marquez:0.51.1@sha256:0721c976cff17d8b14f7949d85d6dac9c7ea37cb9fe857caa19833730fcb1a50"
}

variable "marquez_web_image" {
  description = "Marquez web UI, observability profile."
  type        = string
  default     = "marquezproject/marquez-web:0.51.1@sha256:7312112ca0e611b0a37b00d3da6a677485ae4a97622b23d3ae24d849a927868b"
}

variable "mcp_image_repository" {
  description = "MCP server image (images/mcp), loaded into kind by scripts/up.sh."
  type        = string
  default     = "dip-mcp"
}

variable "mcp_image_tag" {
  description = "MCP server image tag, written by scripts/up.sh."
  type        = string
  default     = "build"
}

# 24.39: the model keys no longer pass through Terraform, whose state would keep them in
# plain text. scripts/up.sh writes ANTHROPIC_API_KEY and GEMINI_API_KEY from its own
# environment into the dip-model-keys Secret. These two variables stay only to stop an old
# habit: a value here fails the plan with what to do instead.
variable "anthropic_api_key" {
  description = "Not used (24.39): set ANTHROPIC_API_KEY in the environment of scripts/up.sh."
  type        = string
  default     = ""
  sensitive   = true
  validation {
    condition     = var.anthropic_api_key == ""
    error_message = "24.39: model keys no longer go through Terraform (its state would keep them). Unset TF_VAR_anthropic_api_key and set ANTHROPIC_API_KEY for scripts/up.sh instead."
  }
}

# 24.3: the scheduled agents' spend caps, in the dip-agent-chain Secret. Per process (one
# chain_job or intake_runner run) and per calendar month, counted from ops.model_call's live
# rows (dip/agents/llm.py). With a paid key and either unset, the runners claim nothing.
variable "agent_spend_cap_usd" {
  description = "DIP_SPEND_CAP_USD for each scheduled agent run."
  type        = string
  default     = "0.25"
}

variable "agent_monthly_cap_usd" {
  description = "DIP_MONTHLY_CAP_USD: live model spend per calendar month (UTC), the owner's $5."
  type        = string
  default     = "5"
}
variable "gemini_api_key" {
  description = "Not used (24.39): set GEMINI_API_KEY in the environment of scripts/up.sh."
  type        = string
  default     = ""
  sensitive   = true
  validation {
    condition     = var.gemini_api_key == ""
    error_message = "24.39: model keys no longer go through Terraform (its state would keep them). Unset TF_VAR_gemini_api_key and set GEMINI_API_KEY for scripts/up.sh instead."
  }
}

# Stage 14 (14.1): the nightly warehouse backup (backups.tf).
variable "backups_enabled" {
  description = "The warehouse backup CronJob (pg_dump into the MinIO bucket backups), its secrets and the BackupMissing alert; false removes them. The MinIO user it created stays in MinIO (docs/backups.md)."
  type        = bool
  default     = true
}

variable "backup_schedule" {
  description = "When the warehouse backup runs (cron, UTC). BackupMissing fires 26 h after the newest good one."
  type        = string
  default     = "15 2 * * *"
}

variable "backup_keep" {
  description = "How many warehouse dumps the backups bucket keeps; older ones are deleted after each good backup."
  type        = number
  default     = 7

  validation {
    condition     = var.backup_keep >= 1
    error_message = "backup_keep must be at least 1."
  }
}

# 24.11: the people who may decide on the approvals page, one token each.
variable "approvers" {
  description = "Approvals page reviewers (letters, digits, . _ -); each gets its own token."
  type        = list(string)
  default     = ["owner"]
  validation {
    condition     = length(var.approvers) > 0 && alltrue([for a in var.approvers : can(regex("^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$", a))])
    error_message = "approvers: at least one name, each letters, digits, '.', '_' or '-'."
  }
}

# 24.8: the kill switch. true refuses every propose and act call by an agent on the MCP server
# and stops the scheduled agent runners from claiming work (docs/agents/kill-switch.md).
variable "agents_write_disabled" {
  description = "Switch off the agents' write tools (DIP_AGENTS_WRITE_DISABLED)."
  type        = bool
  default     = false
}

# 24.30: change it to rotate every MCP key and the run token key (docs/keys.md). Any new
# value works; the date of the rotation reads best, e.g. "2026-12".
variable "mcp_key_generation" {
  description = "Rotation generation for the MCP agents' keys and the run token key; a new value replaces them all."
  type        = string
  default     = "1"
}

# 16.1: how many feed dbt builds run at once (the dip_dbt Airflow pool, airflow.tf).
variable "dbt_pool_slots" {
  description = "Slots of the dip_dbt Airflow pool: feed dbt builds that run at once."
  type        = number
  default     = 2
  validation {
    condition     = var.dbt_pool_slots >= 1
    error_message = "dbt_pool_slots must be at least 1, or no feed's dbt build ever runs."
  }
}

# 24.41 (owner, 2026-12-03): how long Airflow's task logs stay in MinIO (minio.tf).
variable "airflow_log_retention_days" {
  description = "Days before an object in the airflow-logs bucket expires."
  type        = number
  default     = 30
  validation {
    condition     = var.airflow_log_retention_days >= 1
    error_message = "airflow_log_retention_days must be at least 1."
  }
}
