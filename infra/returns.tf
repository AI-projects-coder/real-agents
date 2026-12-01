# Module 9C: the returns agent (ADK, A2A server) on Cloud Run. Another team's agent, same security pattern:
# private service, own identity, ID tokens at every hop.
#
#   support agent ──(ID token: shoppilot-agent)──► shoppilot-returns ──(ID token: shoppilot-returns)──► shoppilot-mcp

locals {
  returns_url = "https://shoppilot-returns-${data.google_project.this.number}.${var.region}.run.app"
}

resource "google_service_account" "returns" {
  account_id   = "shoppilot-returns"
  display_name = "ShopPilot returns agent (ADK)"
}

# The returns agent only needs Gemini. Orders/policies come through MCP -> NO Firestore access at all.
resource "google_project_iam_member" "returns_vertex" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = google_service_account.returns.member
}

resource "google_cloud_run_v2_service" "returns" {
  name                = "shoppilot-returns"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = false
  labels              = local.common_labels

  template {
    service_account                  = google_service_account.returns.email
    max_instance_request_concurrency = 10
    timeout                          = "120s" # a delegated task = several model + tool calls
    scaling {
      min_instance_count = 0
      # ONE instance on purpose: ADK sessions + A2A tasks live in memory. With 2 instances, turn 2 of a
      # conversation could land on an instance that never saw turn 1. (Shared session store: Module 16.)
      max_instance_count = 1
    }
    containers {
      image = var.returns_image # CMD comes from returns_agent/Dockerfile
      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI" # Vertex AI + service account, never an API key
        value = "TRUE"
      }
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = "global"
      }
      env {
        name  = "MCP_URL"
        value = "${local.mcp_url}/mcp"
      }
      env {
        name  = "RETURNS_PUBLIC_URL" # what the agent card advertises
        value = local.returns_url
      }
      env {
        name  = "RETURNS_AUDIENCE" # auth ON (fail-closed without it)
        value = local.returns_url
      }
      env {
        name  = "RETURNS_DELEGATES" # only the support agent may hand tasks (and customers) to us
        value = google_service_account.agent.email
      }
      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }
      startup_probe {
        http_get {
          path = "/.well-known/agent-card.json"
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [template[0].containers[0].image, client, client_version] # CI owns the image
  }
  depends_on = [google_project_iam_member.returns_vertex]
}

resource "google_cloud_run_v2_service_iam_member" "returns_invokers" {
  for_each = {
    agent = google_service_account.agent.member # the support agent delegates
    build = google_service_account.build.member # CI smoke test
  }
  name     = google_cloud_run_v2_service.returns.name
  location = google_cloud_run_v2_service.returns.location
  role     = "roles/run.invoker"
  member   = each.value
}

resource "google_service_account_iam_member" "build_acts_as_returns" {
  service_account_id = google_service_account.returns.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.build.member
}

output "returns_url" {
  value = local.returns_url
}
