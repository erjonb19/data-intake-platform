# The MCP server (Stage 3, S3.4; PLAN.md section 7), in the cluster: Streamable HTTP at
# /mcp, ClusterIP only (a port-forward for local use). Two agents are configured here:
# `reader` (agents/policies/reader.yaml: read tools only) and, from Stage 4 (S4.5),
# `triage` (agents/policies/triage.yaml: its read tools, propose_operation, which writes a
# pending ops.approvals row, and from Stage 6 execute_approved_operation for an approval a
# person approved; its database login can complete only request_resend, which changes no
# data). Every call is audited.
#
# Least privilege for each thing the server touches:
#   warehouse  the dip_mcp login: reads the ops tables its tools name, inserts into
#              ops.audit_log and (proposals) ops.approvals, nothing in bronze, silver,
#              gold or the research tiers
#   MinIO      a user that may only read raw/ and quarantine/ (samples, file profiles)
#   Airflow    a Viewer login (DAG runs, task logs)
#   Marquez, Prometheus (observability profile)  read-only HTTP APIs
# The agents' keys are generated here; only their SHA-256 is in the server's Secret, the
# keys themselves are the sensitive outputs `mcp_reader_key` and `mcp_triage_key`.

locals {
  mcp_minio_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = ["arn:aws:s3:::raw/*", "arn:aws:s3:::quarantine/*"] },
      # Listing is not used by any tool; it makes a missing key NoSuchKey, not AccessDenied.
      { Effect = "Allow", Action = ["s3:ListBucket"], Resource = ["arn:aws:s3:::raw", "arn:aws:s3:::quarantine"] },
    ]
  })
  # The policy and the password: a new password re-runs the user Job. (24.13: the password
  # reaches mc's arguments from a Secret, $(NEW_USER_PASSWORD), not from the Job's spec.)
  mcp_minio_suffix = substr(sha256("24.13:${local.mcp_minio_policy}${local.pw["minio_mcp"]}"), 0, 8)
  mcp_minio_user   = "mcp-read-${local.mcp_minio_suffix}"
  mcp_airflow_user = "mcp-viewer"
}

# 24.30: every MCP key below, and the run token key, is replaced when var.mcp_key_generation
# changes. The new keys reach the MCP server's Secret (it rolls: dip/config-sha) and the
# runners' Secrets (dip-agent-chain, dip-intake-team) in the same apply, so no client is left
# holding an old key. The schedule and the steps are in docs/keys.md.
# 24.10: signs chain run ids (dip/agents/run_token.py). The MCP server checks them; the
# scheduled runners (dip-agent-chain) sign the chains they start. No agent or model sees it.
resource "random_password" "run_token_key" {
  keepers = { generation = var.mcp_key_generation } # 24.30: rotation
  length  = 48
  special = false
}

resource "random_password" "mcp_reader_key" {
  keepers = { generation = var.mcp_key_generation } # 24.30: rotation
  length  = 40
  special = false
}

resource "random_password" "mcp_triage_key" {
  keepers = { generation = var.mcp_key_generation } # 24.30: rotation
  length  = 40
  special = false
}

# Stage 9 (S9.1): the incident agent's key, used by the agent_chain DAG's pods.
resource "random_password" "mcp_incident_key" {
  keepers = { generation = var.mcp_key_generation } # 24.30: rotation
  length  = 40
  special = false
}

# Stage 10 (S10.6): the intake team's keys (dags/agent_chain.py, the intake_jobs task).
resource "random_password" "mcp_team_key" {
  for_each = toset(["profile", "contract_author", "validator", "reviewer", "intake_orchestrator"])
  keepers  = { generation = var.mcp_key_generation } # 24.30: rotation
  length   = 40
  special  = false
}

resource "kubernetes_config_map_v1" "mcp_minio_policy" {
  metadata {
    name      = "mcp-minio-policy"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  data = { "policy.json" = local.mcp_minio_policy }
}

# The Chainguard mc image has no shell: one mc command per container, run in order.
resource "kubernetes_job_v1" "mcp_minio_user" {
  metadata {
    name      = "minio-mcp-${local.mcp_minio_suffix}"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  spec {
    backoff_limit = 10
    template {
      metadata {}
      spec {
        restart_policy = "OnFailure"
        dynamic "init_container" {
          for_each = {
            "1-policy" = ["admin", "policy", "create", "local", "mcp-read-${local.mcp_minio_suffix}", "/policy/policy.json"]
            "2-user"   = ["admin", "user", "add", "local", local.mcp_minio_user, "$(NEW_USER_PASSWORD)"]
          }
          content {
            name  = "mc-${init_container.key}"
            image = var.minio_client_image
            security_context {
              run_as_non_root            = true
              run_as_user                = 65532
              allow_privilege_escalation = false
              read_only_root_filesystem  = true
              capabilities {
                drop = ["ALL"]
              }
              seccomp_profile {
                type = "RuntimeDefault"
              }
            }
            args = init_container.value
            env {
              name = "NEW_USER_PASSWORD"
              value_from {
                secret_key_ref {
                  name = kubernetes_secret_v1.minio_user_passwords.metadata[0].name
                  key  = "mcp"
                }
              }
            }
            env {
              name = "MC_HOST_local"
              value_from {
                secret_key_ref {
                  name = kubernetes_secret_v1.minio_admin.metadata[0].name
                  key  = "MC_HOST_local"
                }
              }
            }
            env {
              name  = "MC_CONFIG_DIR"
              value = "/tmp/mc"
            }
            volume_mount {
              name       = "tmp"
              mount_path = "/tmp"
            }
            volume_mount {
              name       = "policy"
              mount_path = "/policy"
              read_only  = true
            }
          }
        }
        container {
          name  = "mc-3-attach"
          image = var.minio_client_image
          security_context {
            run_as_non_root            = true
            run_as_user                = 65532
            allow_privilege_escalation = false
            read_only_root_filesystem  = true
            capabilities {
              drop = ["ALL"]
            }
            seccomp_profile {
              type = "RuntimeDefault"
            }
          }
          args = ["admin", "policy", "attach", "local", "mcp-read-${local.mcp_minio_suffix}",
          "--user", local.mcp_minio_user]
          env {
            name = "MC_HOST_local"
            value_from {
              secret_key_ref {
                name = kubernetes_secret_v1.minio_admin.metadata[0].name
                key  = "MC_HOST_local"
              }
            }
          }
          env {
            name  = "MC_CONFIG_DIR"
            value = "/tmp/mc"
          }
          volume_mount {
            name       = "tmp"
            mount_path = "/tmp"
          }
        }
        volume {
          name = "tmp"
          empty_dir {}
        }
        volume {
          name = "policy"
          config_map {
            name = kubernetes_config_map_v1.mcp_minio_policy.metadata[0].name
          }
        }
      }
    }
  }
  wait_for_completion = true
  timeouts {
    create = "5m"
  }
  depends_on = [kubernetes_job_v1.minio_buckets, kubernetes_job_v1.minio_encryption] # 24.38: no user writes before SSE is on
}

# A Viewer login in Airflow for get_dag_run and get_task_log. `users create` prints a
# warning and exits 0 when the user exists, so an existing one is found first and gets its
# password reset to the current one instead (the Job is renamed when the password changes).
resource "kubernetes_job_v1" "mcp_airflow_viewer" {
  metadata {
    name      = "airflow-mcp-viewer-${substr(sha256(local.pw["airflow_mcp_viewer"]), 0, 8)}"
    namespace = local.airflow_ns
  }
  spec {
    backoff_limit = 5
    template {
      metadata {}
      spec {
        restart_policy = "OnFailure"
        container {
          name  = "create-viewer"
          image = "${var.airflow_image_repository}:${var.airflow_image_tag}"
          security_context {
            run_as_non_root            = true
            run_as_user                = 50000
            allow_privilege_escalation = false
            read_only_root_filesystem  = false
            capabilities {
              drop = ["ALL"]
            }
            seccomp_profile {
              type = "RuntimeDefault"
            }
          }
          command = ["bash", "-c"]
          args = [<<-EOT
            set -euo pipefail
            if airflow users list --output plain | awk '{print $2}' | grep -qx "$VIEWER"; then
              airflow users reset-password --username "$VIEWER" --password "$VIEWER_PASSWORD"
            else
              airflow users create --role Viewer --username "$VIEWER" --password "$VIEWER_PASSWORD" \
                --email mcp-viewer@example.com --firstname MCP --lastname Viewer
            fi
          EOT
          ]
          env {
            name  = "VIEWER"
            value = local.mcp_airflow_user
          }
          env {
            name = "VIEWER_PASSWORD"
            value_from {
              secret_key_ref {
                name = kubernetes_secret_v1.mcp_viewer.metadata[0].name
                key  = "password"
              }
            }
          }
          env {
            name = "AIRFLOW__DATABASE__SQL_ALCHEMY_CONN"
            value_from {
              secret_key_ref {
                name = "airflow-metadata"
                key  = "connection"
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
            name       = "config"
            mount_path = "/opt/airflow/airflow.cfg"
            sub_path   = "airflow.cfg"
            read_only  = true
          }
          volume_mount {
            name       = "dip-ca"
            mount_path = local.ca_dir
            read_only  = true
          }
        }
        volume {
          name = "config"
          config_map {
            name = "airflow-config"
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
  depends_on = [helm_release.airflow]
}

resource "kubernetes_secret_v1" "mcp_viewer" {
  metadata {
    name      = "mcp-airflow-viewer"
    namespace = local.airflow_ns
  }
  data = { password = local.pw["airflow_mcp_viewer"] }
}

resource "kubernetes_secret_v1" "mcp" {
  metadata {
    name      = "dip-mcp"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  # 24.38: with PGSSLMODE=verify-full and PGSSLROOTCERT (the CA is mounted in its pod).
  data = merge(local.pg_verify_env, {
    DIP_AGENT_KEYS = jsonencode(merge({
      reader   = sha256(random_password.mcp_reader_key.result)
      triage   = sha256(random_password.mcp_triage_key.result)
      incident = sha256(random_password.mcp_incident_key.result)
    }, { for a, k in random_password.mcp_team_key : a => sha256(k.result) }))
    DIP_WAREHOUSE_DSN    = "postgresql://dip_mcp:${local.pw["pg_mcp"]}@${local.postgres_host}:5432/warehouse"
    DIP_S3_ENDPOINT      = "http://${local.minio_host}:9000"
    DIP_S3_ACCESS_KEY    = local.mcp_minio_user
    DIP_S3_SECRET_KEY    = local.pw["minio_mcp"]
    DIP_AIRFLOW_URL      = "http://airflow-api-server.${local.airflow_ns}.svc.cluster.local:8080"
    DIP_AIRFLOW_USER     = local.mcp_airflow_user
    DIP_AIRFLOW_PASSWORD = local.pw["airflow_mcp_viewer"]
    DIP_MARQUEZ_URL      = local.observability ? local.marquez_url : ""
    DIP_PROMETHEUS_URL   = local.observability ? "http://prometheus-server.${local.obs_ns}.svc.cluster.local" : ""
    DIP_K8S_NAMESPACE    = local.airflow_ns                     # S11.6: get_k8s_events reads this namespace
    DIP_RUN_TOKEN_KEY    = random_password.run_token_key.result # 24.10
    # 24.8: the kill switch for the agents' propose and act tools (docs/agents/kill-switch.md).
    DIP_AGENTS_WRITE_DISABLED = var.agents_write_disabled ? "1" : ""
  })
}

resource "kubernetes_deployment_v1" "mcp" {
  metadata {
    name      = "mcp"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
    labels    = { app = "mcp" }
  }
  spec {
    replicas = 1
    # 13.2: roll without downtime: the new pod must be Ready before the old one
    # goes, so a release that never gets Ready stalls with the old pod serving.
    strategy {
      type = "RollingUpdate"
      rolling_update {
        max_unavailable = "0"
        max_surge       = "1"
      }
    }
    # 13.3: a rollout whose new pod is not Ready in 3 minutes is marked stalled
    # (Progressing False), which the platform check turns into an incident.
    progress_deadline_seconds = 180
    selector {
      match_labels = { app = "mcp" }
    }
    template {
      metadata {
        labels = { app = "mcp" }
        annotations = {
          "dip/config-sha" = sha256(jsonencode(kubernetes_secret_v1.mcp.data))
        }
      }
      spec {
        # Stage 11 (S11.6): its own account, bound to a read-only Role on dip-airflow's pods
        # and events (platform_check.tf), for get_k8s_events.
        service_account_name = kubernetes_service_account_v1.mcp.metadata[0].name
        container {
          name  = "mcp"
          image = "${var.mcp_image_repository}:${var.mcp_image_tag}"
          # The Host header a port-forward or an in-cluster client sends (DNS-rebinding
          # protection refuses any other).
          args = ["python", "-m", "dip", "mcp-serve", "--host", "0.0.0.0", "--port", "8765",
            "--allowed-host", "127.0.0.1:*", "--allowed-host", "localhost:*", "--allowed-host", "[::1]:*",
            "--allowed-host", "mcp:*", "--allowed-host", "mcp.${kubernetes_namespace_v1.data.metadata[0].name}.svc:*",
          "--allowed-host", "mcp.${kubernetes_namespace_v1.data.metadata[0].name}.svc.cluster.local:*"]
          port {
            name           = "mcp"
            container_port = 8765
          }
          env_from {
            secret_ref {
              name = kubernetes_secret_v1.mcp.metadata[0].name
            }
          }
          readiness_probe {
            tcp_socket {
              port = 8765
            }
            period_seconds = 5
          }
          # 13.1: restart a server that stops accepting connections. TCP, like readiness: the
          # MCP endpoint itself needs an agent key.
          liveness_probe {
            tcp_socket {
              port = 8765
            }
            initial_delay_seconds = 10
            period_seconds        = 20
            timeout_seconds       = 5
            failure_threshold     = 3
          }
          security_context {
            run_as_non_root            = true
            run_as_user                = 10001
            allow_privilege_escalation = false
            read_only_root_filesystem  = true
            capabilities {
              drop = ["ALL"]
            }
            seccomp_profile {
              type = "RuntimeDefault"
            }
          }
          resources {
            requests = { cpu = "20m", memory = "96Mi" }
            # 768Mi (Stage 10, S10.6): check_dbt_models runs `dbt parse` in the pod.
            limits = { memory = "768Mi" }
          }
          # The root filesystem is read-only; `dbt parse` works on a copy of the project
          # in a temporary directory (Stage 10, S10.6).
          volume_mount {
            name       = "tmp"
            mount_path = "/tmp"
          }
          volume_mount {
            name       = "dip-ca"
            mount_path = local.ca_dir
            read_only  = true
          }
        }
        volume {
          name = "tmp"
          empty_dir {
            size_limit = "256Mi"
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
  wait_for_rollout = true
  # 13.4: the HPA owns the replica count (autoscaling.tf); an apply must not reset it.
  lifecycle {
    ignore_changes = [spec[0].replicas]
  }
  depends_on = [
    kubernetes_job_v1.mcp_minio_user,
    kubernetes_job_v1.mcp_airflow_viewer,
    kubernetes_job_v1.postgres_roles,
  ]
}

resource "kubernetes_service_v1" "mcp" {
  metadata {
    name      = "mcp"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  spec {
    selector = { app = "mcp" }
    port {
      name        = "mcp"
      port        = 8765
      target_port = 8765
    }
  }
}
