# 도쿄 DR Terraform

서울과 도쿄는 각각의 디렉터리에서 별도 Terraform state를 사용합니다. 사내 CIDR과 도쿄 인증서 ARN은 환경 확인 후 채웁니다.

## RDS 복원

1. 서울 RDS에서 테스트 데이터를 넣고 스냅샷을 하나 생성합니다. 자동 백업을 사용할 경우 서울의 `rds_backup_retention_days`에 합의한 보존 기간을 넣습니다.
2. 스냅샷을 도쿄(`ap-northeast-1`)로 복사합니다. 암호화된 서울 스냅샷을 복사할 때는 도쿄 KMS 키를 지정합니다.
3. 도쿄 `terraform.tfvars`의 `dr_snapshot_arn`에 **도쿄 복사본 ARN**을 넣고 `terraform plan`을 확인합니다. 이 입력을 비우면 기존 초안과 같이 새 DB를 생성합니다.
4. 복원 뒤 도쿄 DB에서 테스트 레코드를 조회합니다. 테스트 데이터의 스냅샷 시점과 정상 조회까지 걸린 시간을 기록합니다. 복원 DB는 삭제 방지를 켜므로 다른 스냅샷을 시험할 때는 교체 계획을 별도로 검토합니다.

## S3·ECR 복제

- 도쿄 문서 버킷의 버전 관리를 활성화한 뒤, 도쿄의 `terraform output -raw documents_bucket_name` 값을 서울의 `tokyo_documents_bucket_name`에 넣습니다. 같은 AWS 계정의 승인된 일반 문서 버킷만 대상으로 삼습니다. 새 테스트 객체가 도쿄에 생성되는지 확인합니다. 기존 객체를 옮길 때는 S3 Batch Replication이 필요합니다.
- 서울의 `enable_tokyo_ecr_replication = true`는 서울 레지스트리의 IEUM 서비스 저장소에 도쿄 복제를 구성합니다. ECR 복제 설정은 레지스트리당 하나이므로 기존 규칙이 생기면 함께 관리해야 합니다. 신규 테스트 이미지를 푸시하고 도쿄에서 같은 이미지 digest를 확인합니다. 기존 이미지는 ECR 복제 백필이 필요합니다.
- 온프레미스에서 도쿄에 접근하는 경로와 사내 CIDR은 환경 개방 후 B와 확인합니다. 로그인·검색을 포함한 전체 서비스 전환은 별도 통합 검증으로 진행합니다.

[RDS 스냅샷 복사](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_CopySnapshot.html) · [S3 복제 요건](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-requirements.html) · [ECR 이미지 복제](https://docs.aws.amazon.com/AmazonECR/latest/userguide/replication.html)
