# 도쿄 DR Terraform

서울과 도쿄는 각각의 디렉터리에서 별도 Terraform state를 사용합니다. 사내 CIDR과 도쿄 인증서 ARN은 환경 확인 후 채웁니다.

## RDS 복원

## RDS Read Replica

1. 서울 RDS 자동 백업을 활성화합니다.
2. 서울 RDS ARN과 도쿄 KMS Key ARN을 확인합니다.
3. 도쿄 terraform.tfvars에 seoul_rds_source_arn과 tokyo_rds_kms_key_arn을 입력합니다.
4. terraform plan 확인 및 팀 승인 후 Read Replica를 생성합니다.
5. 복제 상태, Replica Lag 및 테스트 데이터 정합성을 확인합니다.
5. 복제 상태와 Replica Lag를 확인합니다.


[RDS Read Replica](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ReadRepl.XRgn.html)