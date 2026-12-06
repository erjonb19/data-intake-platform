# 24.38 (part 1): TLS for Postgres inside the cluster. One self-signed CA, made here, signs
# the server's certificate. Postgres turns ssl on and its pg_hba.conf takes TCP logins only
# over TLS, so no password or row crosses the pod network in the clear.
#
# 24.38 (part 2): every client checks the certificate. The CA's certificate (public; never
# its key) is in a ConfigMap, dip-ca, in each namespace with a Postgres client, mounted at
# /etc/dip-ca in every pod that connects. libpq's clients (psycopg, psycopg2, SQLAlchemy,
# dbt, psql, pg_dump) and asyncpg read PGSSLMODE=verify-full and PGSSLROOTCERT from the
# environment (local.pg_verify_env), so no DSN changes; Marquez's JDBC URL names both
# (marquez.tf). The certificate's names cover every name a client uses: the Service's FQDN,
# its short names, and localhost for the NodePort and port-forwards.

locals {
  ca_dir = "/etc/dip-ca"
  pg_verify_env = {
    PGSSLMODE     = "verify-full"
    PGSSLROOTCERT = "/etc/dip-ca/ca.crt"
  }
  # The namespaces with a Postgres client (Marquez's only with the observability profile).
  ca_namespaces = merge({
    data    = kubernetes_namespace_v1.data.metadata[0].name
    airflow = kubernetes_namespace_v1.airflow.metadata[0].name
  }, local.observability ? { obs = kubernetes_namespace_v1.obs[0].metadata[0].name } : {})
}

# The CA's certificate for the clients (public: a client needs it to check the server).
resource "kubernetes_config_map_v1" "ca" {
  for_each = local.ca_namespaces
  metadata {
    name      = "dip-ca"
    namespace = each.value
  }
  data = {
    "ca.crt" = tls_self_signed_cert.ca.cert_pem
  }
}

resource "tls_private_key" "ca" {
  algorithm   = "ECDSA"
  ecdsa_curve = "P256"
}

resource "tls_self_signed_cert" "ca" {
  private_key_pem       = tls_private_key.ca.private_key_pem
  is_ca_certificate     = true
  validity_period_hours = 24 * 365
  early_renewal_hours   = 24 * 30
  allowed_uses          = ["cert_signing", "crl_signing"]
  subject {
    common_name  = "dip local CA"
    organization = "data-intake-platform (local cluster)"
  }
}

resource "tls_private_key" "postgres" {
  algorithm   = "ECDSA"
  ecdsa_curve = "P256"
}

resource "tls_cert_request" "postgres" {
  private_key_pem = tls_private_key.postgres.private_key_pem
  subject {
    common_name = local.postgres_host
  }
  dns_names = [
    local.postgres_host,
    "postgres.${kubernetes_namespace_v1.data.metadata[0].name}",
    "postgres",
    "localhost", # the NodePort and port-forwards, from the host
  ]
  ip_addresses = ["127.0.0.1"]
}

resource "tls_locally_signed_cert" "postgres" {
  cert_request_pem      = tls_cert_request.postgres.cert_request_pem
  ca_private_key_pem    = tls_private_key.ca.private_key_pem
  ca_cert_pem           = tls_self_signed_cert.ca.cert_pem
  validity_period_hours = 24 * 90
  early_renewal_hours   = 24 * 14
  allowed_uses          = ["digital_signature", "key_encipherment", "server_auth"]
}

resource "kubernetes_secret_v1" "postgres_tls" {
  metadata {
    name      = "postgres-tls"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  data = {
    "tls.crt" = tls_locally_signed_cert.postgres.cert_pem
    "tls.key" = tls_private_key.postgres.private_key_pem
  }
}

# Every TCP login over TLS, with a password; the socket inside the pod (the image's init
# scripts, pg_isready) as before. A login without TLS matches no line and is refused.
resource "kubernetes_config_map_v1" "postgres_hba" {
  metadata {
    name      = "postgres-hba"
    namespace = kubernetes_namespace_v1.data.metadata[0].name
  }
  data = {
    "pg_hba.conf" = <<-EOT
      # TYPE    DATABASE  USER  ADDRESS  METHOD
      local     all       all            trust
      hostssl   all       all   all      scram-sha-256
    EOT
  }
}
