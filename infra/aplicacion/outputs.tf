output "api_url" {
  description = "Set this URL as APP_API_BASE in Amplify."
  value       = trimsuffix(aws_lambda_function_url.api.function_url, "/")
}
