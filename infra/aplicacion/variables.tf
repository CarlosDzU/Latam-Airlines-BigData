variable "aws_region" {
  type        = string
  description = "AWS region for the application API."
  default     = "us-east-1"
}

variable "owner" {
  type        = string
  description = "Resource owner tag."
}

variable "lake_bucket" {
  type        = string
  description = "Existing data lake bucket name."
}

variable "athena_database" {
  type        = string
  description = "Existing Glue/Athena database."
  default     = "latam_bigdata"
}

variable "athena_workgroup" {
  type        = string
  description = "Existing Athena workgroup with its bytes scanned limit."
  default     = "latam-bigdata"
}

variable "allowed_origin" {
  type        = string
  description = "Amplify application origin allowed by CORS, without a trailing slash."
  default     = "*"
}
