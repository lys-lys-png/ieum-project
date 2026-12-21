variable "cognito_domain_prefix" {
  description = "Available prefix for the Cognito managed login domain"
  type        = string
}

variable "cognito_callback_urls" {
  description = "Exact Streamlit OAuth callback URLs provided by the authentication owner"
  type        = list(string)
}

variable "cognito_logout_urls" {
  description = "Exact Streamlit post-logout URLs provided by the authentication owner"
  type        = list(string)
}

locals {
  cognito_groups = {
    employee               = "Employee"
    admin                  = "Administrator"
    dept_it                = "IT department"
    dept_hr                = "HR department"
    dept_finance           = "Finance department"
    clearance_general      = "General document access"
    clearance_confidential = "General and confidential document access"
  }

  cognito_test_users = {
    "EMP-001" = { name = "김사원", position = "사원", role = "employee", department = "it", clearance = "general" }
    "EMP-002" = { name = "이대리", position = "대리", role = "employee", department = "it", clearance = "confidential" }
    "ADM-001" = { name = "박과장", position = "과장", role = "admin", department = "it", clearance = "general" }
    "ADM-002" = { name = "최팀장", position = "팀장", role = "admin", department = "it", clearance = "confidential" }
    "EMP-003" = { name = "정사원", position = "사원", role = "employee", department = "hr", clearance = "general" }
    "EMP-004" = { name = "강대리", position = "대리", role = "employee", department = "hr", clearance = "confidential" }
    "ADM-003" = { name = "윤과장", position = "과장", role = "admin", department = "hr", clearance = "general" }
    "ADM-004" = { name = "장팀장", position = "팀장", role = "admin", department = "hr", clearance = "confidential" }
    "EMP-005" = { name = "한사원", position = "사원", role = "employee", department = "finance", clearance = "general" }
    "EMP-006" = { name = "오대리", position = "대리", role = "employee", department = "finance", clearance = "confidential" }
    "ADM-005" = { name = "서과장", position = "과장", role = "admin", department = "finance", clearance = "general" }
    "ADM-006" = { name = "신팀장", position = "팀장", role = "admin", department = "finance", clearance = "confidential" }
  }

  cognito_memberships = flatten([
    for username, user in local.cognito_test_users : [
      for group in [user.role, "dept_${user.department}", "clearance_${user.clearance}"] : {
        username = username
        group    = group
      }
    ]
  ])
}

resource "aws_cognito_user_pool" "ieum" {
  name = "${var.project_name}-${var.environment}-users"

  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "admin_only"
      priority = 1
    }
  }

  schema {
    name                = "position"
    attribute_data_type = "String"
    mutable             = true
    required            = false

    string_attribute_constraints {
      min_length = "1"
      max_length = "64"
    }
  }
}

resource "aws_cognito_user_pool_domain" "ieum" {
  domain       = var.cognito_domain_prefix
  user_pool_id = aws_cognito_user_pool.ieum.id
}

resource "aws_cognito_user_pool_client" "streamlit" {
  name         = "${var.project_name}-${var.environment}-streamlit"
  user_pool_id = aws_cognito_user_pool.ieum.id

  generate_secret               = true
  prevent_user_existence_errors = "ENABLED"

  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "profile", "email"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = var.cognito_callback_urls
  logout_urls                          = var.cognito_logout_urls

  read_attributes  = ["name", "custom:position", "email", "email_verified"]
  write_attributes = ["name"]
}

resource "aws_cognito_user_group" "ieum" {
  for_each = local.cognito_groups

  name         = each.key
  description  = each.value
  user_pool_id = aws_cognito_user_pool.ieum.id
}

# Test accounts only. Set distinct initial passwords through Cognito after deployment.
resource "aws_cognito_user" "test" {
  for_each = local.cognito_test_users

  user_pool_id   = aws_cognito_user_pool.ieum.id
  username       = each.key
  message_action = "SUPPRESS"

  attributes = {
    name              = each.value.name
    "custom:position" = each.value.position
  }
}

resource "aws_cognito_user_in_group" "test" {
  for_each = {
    for membership in local.cognito_memberships :
    "${membership.username}:${membership.group}" => membership
  }

  user_pool_id = aws_cognito_user_pool.ieum.id
  username     = aws_cognito_user.test[each.value.username].username
  group_name   = aws_cognito_user_group.ieum[each.value.group].name
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.ieum.id
}

output "cognito_streamlit_client_id" {
  value = aws_cognito_user_pool_client.streamlit.id
}

output "cognito_issuer_url" {
  value = "https://${aws_cognito_user_pool.ieum.endpoint}"
}

output "cognito_login_base_url" {
  value = "https://${aws_cognito_user_pool_domain.ieum.domain}.auth.${var.aws_region}.amazoncognito.com"
}

output "cognito_jwks_url" {
  value = "https://${aws_cognito_user_pool.ieum.endpoint}/.well-known/jwks.json"
}

output "cognito_server_metadata_url" {
  value = "https://${aws_cognito_user_pool.ieum.endpoint}/.well-known/openid-configuration"
}