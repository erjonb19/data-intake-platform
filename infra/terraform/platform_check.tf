# The platform check (Stage 11, S11.6; PLAN.md section 8.13, design choice 1): a CronJob in
# dip-airflow, outside Airflow (a scheduler that is down cannot run a DAG that notices it).
# Every 2 minutes it reads the scheduler's heartbeat from the Airflow API and the pods and
# events of dip-airflow, opens or closes platform incidents in the warehouse, and records
# what it saw (dip/platform_check.py).
#
# Least privilege:
#   Kubernetes  a namespace-scoped Role: get and list pods and events in dip-airflow, and
#               nothing else (no ClusterRole, no kube-state-metrics). The MCP server's own
#               service account is bound to the same Role, for get_k8s_events
#   warehouse   the dip_platform_check login: ops.incident and ops.platform_check only
#   Airflow     the MCP server's Viewer login (the API's health endpoint is public; task
#               instances need a Viewer)

resource "kubernetes_role_v1" "airflow_pod_reader" {
  metadata {
    name      = "dip-airflow-pod-reader"
    namespace = local.airflow_ns
  }
  rule {
    api_groups = [""]
    resources  = ["pods", "events"]
    verbs      = ["get", "list"]
  }
}

resource "kubernetes_service_account_v1" "platform_check" {
  metadata {
    name      = "platform-check"
    namespace = local.airflow_ns
  }
}

resource "kubernetes_role_binding_v1" "platform_check" {
  metadata {
    name      = "platform-check-pod-reader"
    namespace = local.airflow_ns
  }
  role_ref {
    api_group = "rbac.authorization.k8s.io"
    kind      = "Role"
    name      = kubernetes_role_v1.airflow_pod_reader.metadata[0].name
  }
  subject {
    kind      = "ServiceAccount"
    name      = kubernetes_service_account_v1.platform_check.metadata[0].name
    namespace = local.airflow_ns
  }
}

# 13.3: the stalled-rollout check reads the Deployments of dip-data: get and list on
# deployments there, nothing else (not their pods, secrets or config).
resource "kubernetes_role_v1" "data_deployment_reader" {
  metadata {
    name      = "dip-data-deployment-reader"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  rule {
    api_groups = ["apps"]
    resources  = ["deployments"]
    verbs      = ["get", "list"]
  }
}

resource "kubernetes_role_binding_v1" "platform_check_deployments" {
  metadata {
    name      = "platform-check-deployment-reader"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  role_ref {
    api_group = "rbac.authorization.k8s.io"
    kind      = "Role"
    name      = kubernetes_role_v1.data_deployment_reader.metadata[0].name
  }
  subject {
    kind      = "ServiceAccount"
    name      = kubernetes_service_account_v1.platform_check.metadata[0].name
    namespace = local.airflow_ns
  }
}

# The MCP server's service account (it had none: the default one, with no Role), bound in
# dip-airflow to the same read-only Role.
resource "kubernetes_service_account_v1" "mcp" {
  metadata {
    name      = "mcp"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
}

resource "kubernetes_role_binding_v1" "mcp" {
  metadata {
    name      = "mcp-pod-reader"
    namespace = local.airflow_ns
  }
  role_ref {
    api_group = "rbac.authorization.k8s.io"
    kind      = "Role"
    name      = kubernetes_role_v1.airflow_pod_reader.metadata[0].name
  }
  subject {
    kind      = "ServiceAccount"
    name      = kubernetes_service_account_v1.mcp.metadata[0].name
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
}

resource "kubernetes_secret_v1" "platform_check" {
  metadata {
    name      = "dip-platform-check"
    namespace = local.airflow_ns
  }
  # 24.38: with PGSSLMODE and PGSSLROOTCERT (the CA is mounted in the CronJob's pod).
  data = merge(local.pg_verify_env, {
    DIP_WAREHOUSE_DSN    = "postgresql://dip_platform_check:${local.pw["pg_platform_check"]}@${local.postgres_host}:5432/warehouse"
    DIP_AIRFLOW_URL      = "http://airflow-api-server.${local.airflow_ns}.svc.cluster.local:8080"
    DIP_AIRFLOW_USER     = local.mcp_airflow_user
    DIP_AIRFLOW_PASSWORD = local.pw["airflow_mcp_viewer"]
    DIP_K8S_NAMESPACE    = local.airflow_ns
  })
}

# S11.10: the warehouse schema and every login's grants, applied at deploy (Warehouse.init,
# the warehouse owner's DSN from airflow-connections), not first on an intake or
# agent_chain run: until then the platform check has no ops.platform_check to write and
# no grants, so a scheduler that never starts could not be recorded as down (the S11.10
# proof's drills found it). Renamed, so re-run, when a migration or the image changes.
# 14.3: it applies the pending versioned migrations (dip/migrations.py) before the services
# start; tasks then find the warehouse current and apply nothing.
locals {
  migrations_dir = "${path.module}/../../dip/sql/migrations"
  migrations_sha = sha256(join(",", [for f in sort(fileset(local.migrations_dir, "*.sql")) : "${f}=${filesha256("${local.migrations_dir}/${f}")}"]))
}

resource "kubernetes_job_v1" "warehouse_init" {
  metadata {
    name      = "warehouse-init-${substr(sha256("${var.airflow_image_tag}:${local.migrations_sha}"), 0, 8)}"
    namespace = local.airflow_ns
  }
  spec {
    backoff_limit = 5
    template {
      metadata {}
      spec {
        restart_policy = "OnFailure"
        container {
          # As the DAGs run it (Airflow's own environment has psycopg2; dip is installed
          # there without its dependencies, so not `python -m dip db-init`).
          name  = "db-init"
          image = "${var.airflow_image_repository}:${var.airflow_image_tag}"
          security_context {
            run_as_non_root            = true
            run_as_user                = 50000
            allow_privilege_escalation = false
            read_only_root_filesystem  = true
            capabilities {
              drop = ["ALL"]
            }
            seccomp_profile {
              type = "RuntimeDefault"
            }
          }
          command = ["python", "-c", "import os, psycopg2; from dip.migrations import migrate, reapply_grants; c = psycopg2.connect(os.environ['DIP_WAREHOUSE_DSN']); n = migrate(c); g = reapply_grants(c); print('applied: ' + (', '.join(n) or 'none, the warehouse is current') + '; grants: ' + ', '.join(g))"]
          env {
            name = "DIP_WAREHOUSE_DSN"
            value_from {
              secret_key_ref {
                name = kubernetes_secret_v1.airflow["airflow-connections"].metadata[0].name
                key  = "warehouse"
              }
            }
          }
          # 24.38: check the server's certificate against the cluster's CA (tls.tf).
          dynamic "env" {
            for_each = local.pg_verify_env
            content {
              name  = env.key
              value = env.value
            }
          }
          volume_mount {
            name       = "dip-ca"
            mount_path = local.ca_dir
            read_only  = true
          }
          resources {
            requests = { cpu = "50m", memory = "128Mi" }
            limits   = { memory = "384Mi" }
          }
        }
        volume {
          name = "dip-ca"
          config_map {
            name = kubernetes_config_map_v1.ca["airflow"].metadata[0].name
          }
        }
      }
    }
  }
  wait_for_completion = true
  timeouts {
    create = "5m"
  }
  depends_on = [kubernetes_job_v1.postgres_roles]
}

# 24.14: the append-only logs (ops.audit_log, ops.model_call) and the ops schema move to
# dip_audit_owner, a role nobody logs in as, and `warehouse` keeps only SELECT and INSERT
# on them (infra/terraform/files/postgres-audit-owner.sql). As the superuser, so in
# dip-data beside Postgres and its secret, never in an Airflow pod. It must run after
# warehouse-init, because the migrations create the tables. It reruns on every apply, like
# the roles Job, so a table a restore or a migration recreated is moved back.
resource "kubernetes_job_v1" "postgres_audit_owner" {
  metadata {
    name      = "postgres-audit-owner"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  spec {
    backoff_limit = 5
    template {
      metadata {}
      spec {
        restart_policy = "Never"
        container {
          name  = "psql"
          image = var.postgres_image
          security_context {
            run_as_non_root            = true
            run_as_user                = 70
            allow_privilege_escalation = false
            read_only_root_filesystem  = true
            capabilities {
              drop = ["ALL"]
            }
            seccomp_profile {
              type = "RuntimeDefault"
            }
          }
          command = ["psql", "-v", "ON_ERROR_STOP=1", "-1", "-f", "/sql/audit-owner.sql"]
          env {
            name  = "PGHOST"
            value = kubernetes_service_v1.postgres.metadata[0].name
          }
          env {
            name  = "PGUSER"
            value = "postgres"
          }
          env {
            name  = "PGDATABASE"
            value = "warehouse"
          }
          env {
            name = "PGPASSWORD"
            value_from {
              secret_key_ref {
                name = kubernetes_secret_v1.postgres.metadata[0].name
                key  = "POSTGRES_PASSWORD"
              }
            }
          }
          # 24.38: check the server's certificate against the cluster's CA (tls.tf).
          dynamic "env" {
            for_each = local.pg_verify_env
            content {
              name  = env.key
              value = env.value
            }
          }
          volume_mount {
            name       = "sql"
            mount_path = "/sql"
            read_only  = true
          }
          volume_mount {
            name       = "dip-ca"
            mount_path = local.ca_dir
            read_only  = true
          }
        }
        volume {
          name = "sql"
          config_map {
            name = kubernetes_config_map_v1.postgres_roles.metadata[0].name
          }
        }
        volume {
          name = "dip-ca"
          config_map {
            name = kubernetes_config_map_v1.ca["data"].metadata[0].name
          }
        }
      }
    }
  }
  wait_for_completion = true
  timeouts {
    create = "5m"
  }
  depends_on = [kubernetes_job_v1.warehouse_init]
  lifecycle {
    replace_triggered_by = [terraform_data.every_apply, kubernetes_config_map_v1.postgres_roles]
  }
}

resource "kubernetes_cron_job_v1" "platform_check" {
  metadata {
    name      = "platform-check"
    namespace = local.airflow_ns
  }
  spec {
    schedule                      = "*/2 * * * *"
    concurrency_policy            = "Forbid"
    starting_deadline_seconds     = 60
    successful_jobs_history_limit = 1
    failed_jobs_history_limit     = 2
    job_template {
      metadata {}
      spec {
        backoff_limit           = 0
        active_deadline_seconds = 90
        template {
          metadata {
            labels = { app = "platform-check" }
          }
          spec {
            service_account_name = kubernetes_service_account_v1.platform_check.metadata[0].name
            restart_policy       = "Never"
            container {
              name    = "check"
              image   = "${var.airflow_image_repository}:${var.airflow_image_tag}"
              command = ["python", "-m", "dip.platform_check"]
              env_from {
                secret_ref {
                  name = kubernetes_secret_v1.platform_check.metadata[0].name
                }
              }
              env {
                name  = "DIP_SCHEDULER_STALE_SECONDS"
                value = "90"
              }
              # S11.9: a task scheduled or queued longer opens TASK.STUCK_QUEUED, before
              # Airflow's task_queued_timeout (600 s) fails it. The stuck_queued drill lowers
              # it to 120 on the CronJob and restores this value on --undo.
              env {
                name  = "DIP_QUEUED_STALE_SECONDS"
                value = "300"
              }
              # 24.38: the CA its Secret's PGSSLROOTCERT names.
              volume_mount {
                name       = "dip-ca"
                mount_path = local.ca_dir
                read_only  = true
              }
              resources {
                requests = { cpu = "50m", memory = "96Mi" }
                limits   = { memory = "256Mi" }
              }
              security_context {
                run_as_non_root            = true
                run_as_user                = 50000 # airflow in the Airflow image
                allow_privilege_escalation = false
                capabilities {
                  drop = ["ALL"]
                }
                seccomp_profile {
                  type = "RuntimeDefault"
                }
              }
            }
            volume {
              name = "dip-ca"
              config_map {
                name = kubernetes_config_map_v1.ca["airflow"].metadata[0].name
              }
            }
          }
        }
      }
    }
  }
  depends_on = [
    kubernetes_job_v1.postgres_roles,
    kubernetes_job_v1.mcp_airflow_viewer,
    kubernetes_job_v1.warehouse_init,
  ]
}
