# Module 8B: the central MCP tool server. PRIVATE: callers need roles/run.invoker, a valid ID token
# minted for this URL, and (to act for a customer) to be on the delegate list.

# data.google_project.this is declared in pubsub.tf
data "google_client_openid_userinfo" "me" {} # whoever runs terraform (you)

locals {
  # Cloud Run's deterministic URL. Computed instead of read from the service, because the service
  # needs its own URL in its env (expected token audience) -> reading it would be a dependency cycle.
  mcp_url = "https://shoppilot-mcp-${data.google_project.this.number}.${var.region}.run.app"
}

# --- identities -------------------------------------------------------------------------------
resource "google_service_account" "mcp" {
  account_id   = "shoppilot-mcp"
  display_name = "ShopPilot MCP server"
}

resource "google_service_account" "agent" {
  account_id   = "shoppilot-agent"
  display_name = "ShopPilot support agent (MCP client, MAY act for customers)"
}

resource "google_service_account" "ops" {
  account_id   = "shoppilot-ops"
  display_name = "Internal ops tool (MCP client, may NOT act for customers)"
}

# --- what the SERVER may touch (least privilege) ------------------------------------------------
resource "google_project_iam_member" "mcp_roles" {
  for_each = toset([
    "roles/datastore.user",                    # orders/refunds/chunks in Firestore
    "roles/aiplatform.user",                   # query embeddings
    "roles/discoveryengine.viewer",            # reranking (Ranking API)
    "roles/serviceusage.serviceUsageConsumer", # the rerank call bills quota to our project
  ])
  project = var.project_id
  role    = each.value
  member  = google_service_account.mcp.member
}

# --- the service ----------------------------------------------------------------------------------
resource "google_cloud_run_v2_service" "mcp" {
  name                = "shoppilot-mcp"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL" # reachable, but NOT public: no allUsers invoker below
  deletion_protection = false
  labels              = local.common_labels

  template {
    service_account                  = google_service_account.mcp.email
    max_instance_request_concurrency = 20
    timeout                          = "60s"
    scaling {
      min_instance_count = 0
      max_instance_count = 3 # cost cap
    }
    containers {
      image   = var.mcp_image
      command = ["uvicorn"]
      args    = ["shoppilot.mcp_server.server:app", "--host", "0.0.0.0", "--port", "8080"]
      env {
        name  = "PROJECT_ID"
        value = var.project_id
      }
      env {
        name  = "MCP_AUDIENCE" # turns token verification ON (fail-closed without it)
        value = local.mcp_url
      }
      env {
        name  = "MCP_DELEGATES" # ONLY these agents may say "I act for customer X"
        value = join(",", [google_service_account.agent.email, google_service_account.returns.email])
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }
      startup_probe {
        http_get {
          path = "/health"
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].containers[0].image, client, client_version] # CI owns the image
  }
  depends_on = [google_project_iam_member.mcp_roles]
}

# --- who may CALL it (layer 1: Cloud Run IAM) ------------------------------------------------------
resource "google_cloud_run_v2_service_iam_member" "mcp_invokers" {
  for_each = {
    agent   = google_service_account.agent.member
    returns = google_service_account.returns.member # 9C: the returns agent calls the same tools
    ops     = google_service_account.ops.member
    build   = google_service_account.build.member # CI smoke test
  }
  name     = google_cloud_run_v2_service.mcp.name
  location = google_cloud_run_v2_service.mcp.location
  role     = "roles/run.invoker"
  member   = each.value
}

# CI deploys revisions that run AS the mcp SA
resource "google_service_account_iam_member" "build_acts_as_mcp" {
  service_account_id = google_service_account.mcp.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.build.member
}

# You (on your laptop) may mint SHORT-LIVED tokens as agent/ops to test. No key files, ever.
resource "google_service_account_iam_member" "me_impersonates" {
  for_each = {
    agent = google_service_account.agent.name
    ops   = google_service_account.ops.name
  }
  service_account_id = each.value
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "user:${data.google_client_openid_userinfo.me.email}"
}

output "mcp_url" {
  value = "${local.mcp_url}/mcp"
}
output "agent_sa" {
  value = google_service_account.agent.email
}
output "ops_sa" {
  value = google_service_account.ops.email
}

# Cloud Build can't get ID tokens from its metadata server -> it mints one via the IAM Credentials API,
# which requires Token Creator on ITSELF
resource "google_service_account_iam_member" "build_mints_own_id_token" {
  service_account_id = google_service_account.build.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = google_service_account.build.member
}
