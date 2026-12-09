# 24.38 (part 2): encryption at rest. MinIO's built-in KMS with one static 256-bit key,
# made here (random_bytes, like the Fernet key; it lives in Terraform's local state and this
# Secret, never in git), and every bucket's default encryption set to SSE-S3
# (minio_encryption below), so each object written from then on is stored encrypted, by
# whatever client writes it, with no client change. Objects already stored stay as they
# were until rewritten (bucket encryption applies to new writes only). Losing the key loses
# the objects: it goes with the cluster (a new cluster makes a new key and a new volume).
locals {
  minio_kms_key_version = "dip-minio-key-1" # not secret: names the key, not its bytes
}

# No keepers: a new key would make every object stored under the old one unreadable.
resource "random_bytes" "minio_kms" {
  length = 32
}

resource "kubernetes_secret_v1" "minio" {
  metadata {
    name      = "minio-credentials"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  data = {
    MINIO_ROOT_USER      = local.minio_user
    MINIO_ROOT_PASSWORD  = local.pw["minio_root"]
    MINIO_KMS_SECRET_KEY = "dip-minio-key:${random_bytes.minio_kms.base64}"
  }
}

resource "kubernetes_persistent_volume_claim_v1" "minio" {
  metadata {
    name      = "minio-data"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  spec {
    access_modes = ["ReadWriteOnce"]
    resources {
      requests = { storage = "5Gi" }
    }
  }
  # kind's local-path provisioner binds on first consumer.
  wait_until_bound = false
}

resource "kubernetes_deployment_v1" "minio" {
  metadata {
    name      = "minio"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
    labels    = { app = "minio" }
  }

  spec {
    replicas = 1
    strategy {
      type = "Recreate" # RWO volume
    }

    selector {
      match_labels = { app = "minio" }
    }

    template {
      metadata {
        labels = { app = "minio" }
        # 24.38: MinIO reads its KMS key only at start, so the key's version is on the pod
        # template: an existing cluster restarts MinIO when the key is added (if the key is
        # ever replaced by hand, bump local.minio_kms_key_version). Known at plan on purpose:
        # a hash of the Secret's data is unknown while random_bytes is being created, and the
        # kubernetes provider (legacy SDK) planned no change at all for the Deployment then,
        # so the old pod kept running without the key (PR #215's upgrade run).
        annotations = {
          "dip/minio-kms-key" = local.minio_kms_key_version
        }
      }

      spec {
        container {
          name  = "minio"
          image = var.minio_image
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
          args = ["server", "/data", "--address", ":9000", "--console-address", ":9001", "--certs-dir", "/tmp/certs"]

          env_from {
            secret_ref {
              name = kubernetes_secret_v1.minio.metadata[0].name
            }
          }

          port {
            name           = "api"
            container_port = 9000
          }
          port {
            name           = "console"
            container_port = 9001
          }

          volume_mount {
            name       = "data"
            mount_path = "/data"
          }
          # 24.15: the root filesystem is read-only; MinIO keeps its (empty) certs directory here.
          volume_mount {
            name       = "tmp"
            mount_path = "/tmp"
          }

          readiness_probe {
            http_get {
              path = "/minio/health/ready"
              port = 9000
            }
            period_seconds = 5
          }
          liveness_probe {
            http_get {
              path = "/minio/health/live"
              port = 9000
            }
            initial_delay_seconds = 10
            period_seconds        = 20
          }

          resources {
            requests = { cpu = "50m", memory = "128Mi" }
            limits   = { memory = "512Mi" }
          }
        }

        volume {
          name = "tmp"
          empty_dir {}
        }
        volume {
          name = "data"
          persistent_volume_claim {
            claim_name = kubernetes_persistent_volume_claim_v1.minio.metadata[0].name
          }
        }
      }
    }
  }

  wait_for_rollout = true

  timeouts {
    create = "5m"
    update = "5m"
  }
}

resource "kubernetes_service_v1" "minio" {
  metadata {
    name      = "minio"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  spec {
    selector = { app = "minio" }
    port {
      name        = "api"
      port        = 9000
      target_port = 9000
    }
    port {
      name        = "console"
      port        = 9001
      target_port = 9001
    }
  }
}

resource "kubernetes_service_v1" "minio_nodeport" {
  metadata {
    name      = "minio-nodeport"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  spec {
    type     = "NodePort"
    selector = { app = "minio" }
    port {
      name        = "api"
      port        = 9000
      target_port = 9000
      node_port   = local.node_ports.minio_api
    }
    port {
      name        = "console"
      port        = 9001
      target_port = 9001
      node_port   = local.node_ports.minio_console
    }
  }
}

# Idempotent bucket creation. The Chainguard image has no shell, so the alias is
# supplied through MC_HOST_<alias> and a single `mc mb` call creates every bucket.
resource "kubernetes_job_v1" "minio_buckets" {
  metadata {
    name      = "minio-buckets-${substr(sha256(join(",", var.minio_buckets)), 0, 8)}"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }

  spec {
    backoff_limit = 10

    template {
      metadata {}
      spec {
        restart_policy = "OnFailure"

        container {
          name  = "mc"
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
          args = concat(["mb", "--ignore-existing"], [for b in var.minio_buckets : "local/${b}"])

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
      }
    }
  }

  wait_for_completion = true

  timeouts {
    create = "5m"
  }

  depends_on = [kubernetes_deployment_v1.minio, kubernetes_service_v1.minio]
}

# 24.38: every bucket's default encryption is SSE-S3 (MinIO's KMS key above). `mc encrypt
# set` takes one bucket and the image has no shell, so one container per bucket, in order.
# Idempotent; renamed (so rerun) when the buckets change. A bucket's encryption setting is
# kept in its metadata, not tied to the key. Every MinIO user Job waits for this one, so no
# service writes an object before its bucket encrypts.
locals {
  minio_sse_buckets = { for i, b in var.minio_buckets : format("%02d", i) => b }
}

resource "kubernetes_job_v1" "minio_encryption" {
  metadata {
    name      = "minio-sse-${substr(sha256(join(",", var.minio_buckets)), 0, 8)}"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }

  spec {
    backoff_limit = 10

    template {
      metadata {}
      spec {
        restart_policy = "OnFailure"

        dynamic "init_container" {
          for_each = local.minio_sse_buckets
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
            args = ["encrypt", "set", "sse-s3", "local/${init_container.value}"]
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
        }

        # What the buckets now say (in the Job's log).
        container {
          name  = "mc-info"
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
          args = ["encrypt", "info", "local/${var.minio_buckets[0]}"]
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
      }
    }
  }

  wait_for_completion = true

  timeouts {
    create = "5m"
  }

  # After MinIO has restarted with the key: the Deployment (wait_for_rollout) is updated
  # after the Secret it reads, and this Job is created after both.
  depends_on = [kubernetes_job_v1.minio_buckets, kubernetes_deployment_v1.minio, kubernetes_secret_v1.minio]
}

# 24.13: MinIO root's credentials for the mc Jobs, and the passwords those Jobs give the
# users they create, in Secrets the Jobs read (secret_key_ref, and $(VAR) in args, which
# the kubelet expands), so neither is in a Job's spec, which anyone who can read Jobs in
# dip-data could see.
resource "kubernetes_secret_v1" "minio_admin" {
  metadata {
    name      = "minio-admin"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  data = {
    MC_HOST_local = "http://${local.minio_user}:${local.pw["minio_root"]}@${local.minio_host}:9000"
  }
}

resource "kubernetes_secret_v1" "minio_user_passwords" {
  metadata {
    name      = "minio-user-passwords"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  data = {
    intake_api = local.pw["minio_intake_api"]
    mcp        = local.pw["minio_mcp"]
    backup     = local.pw["minio_backup"]
    airflow    = local.pw["minio_airflow"]
  }
}

# 24.41 (owner, 2026-12-03): Airflow's task logs expire after var.airflow_log_retention_days
# (30), in the bucket airflow-logs only. No other bucket gets a lifecycle rule: landing, raw,
# quarantine and backups keep what they hold (backups are pruned by the backup job itself).
# The Job runs once per rule (its name carries the rule); a fresh cluster gets it too.
resource "kubernetes_job_v1" "minio_log_retention" {
  metadata {
    name      = "minio-log-retention-${var.airflow_log_retention_days}d"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }

  spec {
    backoff_limit = 10

    template {
      metadata {}
      spec {
        restart_policy = "OnFailure"

        container {
          name  = "mc"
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
          args = ["ilm", "rule", "add", "--expire-days", tostring(var.airflow_log_retention_days),
          "local/airflow-logs"]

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
      }
    }
  }

  wait_for_completion = true

  timeouts {
    create = "5m"
  }

  depends_on = [kubernetes_job_v1.minio_buckets]
}
