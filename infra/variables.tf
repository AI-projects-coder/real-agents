variable "project_id" {
  type        = string
  description = "GCP project ID"
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "worker_image" {
  type        = string
  description = "Initial image for the worker. CI updates it afterwards (Terraform ignores image changes)."
}

variable "mcp_image" {
  type        = string
  description = "Initial image for the MCP server (must already contain shoppilot.mcp_server). CI updates it afterwards."
}

variable "returns_image" {
  type        = string
  description = "Initial image for the returns agent (built from returns_agent/). CI updates it afterwards."
}


