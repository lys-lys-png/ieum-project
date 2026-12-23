# 서울 리전 Terraform

- 2026-12-23 A 담당 작업본을 반영했습니다. VPC, 내부 ALB, RDS, S3, SQS, Cognito, ECR, ECS 및 IAM 구성을 포함합니다.
- 12/22 서울 기본 인프라 39개를 생성해 확인하고 검증용 리소스를 철거했습니다. ECS 서비스 기동과 앱 연동은 후속 검증 범위입니다.
- `terraform fmt -check`와 `terraform validate`를 통과했습니다. 실제 배포에는 서비스 이미지 URI, Gateway JWKS URL, RAG DB Secret ARN, Bedrock 모델 ARN을 포함한 환경별 입력값이 필요합니다.
- 실제 `terraform.tfvars`, Terraform 상태 파일, 키·토큰·비밀번호는 커밋하지 않습니다.
