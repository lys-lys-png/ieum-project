# 12/21–22 문서 적재와 자동 색인

## 사내 실행

사내 DB와 AWS DB는 서로 다른 인스턴스를 사용한다. 게이트웨이가 업로드 전에 처리 위치를 결정한다.
기밀, 미분류, 외부 승인 없는 일반 문서는 사내 API로만 보낸다. 사내 장애 시 외부로 전환하지 않는다.

기존 MinIO 버킷과 E5 파일(tokenizer.json, model.onnx)을 준비한다. Compose의 internal 프로필은 MinIO 서버를 생성하지 않는다.
다음 환경 변수를 셸이나 로컬 .env에 설정한다. 비밀과 모델 파일은 커밋하지 않는다.

| 설정 | 값 |
|---|---|
| POSTGRES_PASSWORD | 기존 DB 암호 또는 신규 DB용 강한 암호 |
| GATEWAY_SECRET, DEPARTMENTS | 게이트웨이와 공유하는 개발용 HS256 비밀 32자 이상, 부서 목록 HR,Finance 등 |
| MINIO_ENDPOINT, MINIO_BUCKET | 컨테이너에서 접근할 수 있는 HTTPS 주소와 사내 전용 버킷 |
| MINIO_ACCESS_KEY, MINIO_SECRET_KEY | API 전용 쓰기·실패 보상 삭제 계정 |
| MINIO_WORKER_ACCESS_KEY, MINIO_WORKER_SECRET_KEY | Worker 전용 읽기 계정 |
| E5_DIR | 호스트의 E5 폴더 절대 경로 |

격리된 개발망에서 HTTP MinIO가 필요한 경우에만 MINIO_ALLOW_HTTP=1을 설정한다.

```sh
docker compose --profile internal up -d --build
docker compose --profile internal logs -f migrate worker
```

DB 준비 후 마이그레이션을 실행하고 API(8000, GET /health)와 Worker를 시작한다.
Compose 밖에서는 각 프로세스에 DATABASE_URL과 STORAGE_BACKEND=minio를 설정하고 Worker 계정도 MINIO_ACCESS_KEY, MINIO_SECRET_KEY 이름으로 주입한다.
STORAGE_BACKEND 미설정 시 기존 로컬 파일 모드다. 로컬 모드는 API와 Worker가 STORAGE_DIR을 공유해야 한다.

## AWS 배포

세 프로세스 모두 document_backend/Dockerfile 이미지를 사용한다. RDS pgvector DB에서 먼저 python migrate.py를 실행한다.
공통 설정은 DATABASE_URL, STORAGE_BACKEND=s3, AWS_REGION, SQS_QUEUE_URL(표준 큐)이다.
S3 버킷과 큐는 환경별로 분리하고 AWS 인증은 ECS Task Role을 사용한다.

| 프로세스 | 실행 명령 | 추가 설정과 권한 |
|---|---|---|
| Document API | python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 | GATEWAY_SECRET, DEPARTMENTS, S3_BUCKET, PutObject, DeleteObject, SendMessage |
| 미전송 작업 재시도 | python -m worker.main --dispatch | SendMessage, DB 작업 조회·갱신 |
| Worker | python -m worker.main | S3_BUCKET, GetObject, ReceiveMessage, ChangeMessageVisibility, DeleteMessage, bedrock InvokeModel |

버킷 버전 관리 사용 시 GetObjectVersion과 DeleteObjectVersion을 해당 역할에 추가한다.
암호화 설정에 따른 KMS 권한과 SQS DLQ 재수신 한도는 인프라 담당자가 구성한다.
Worker는 BEDROCK_EMBEDDING_MODEL_ID=amazon.titan-embed-text-v2:0 또는 같은 모델의 BEDROCK_EMBEDDING_MODEL_ARN을 읽는다.
BEDROCK_DIMENSIONS 기본값은 1024이며 256, 512도 지원한다. D의 AWS 검색 모델과 차원을 배포 전에 맞춘다.
사내는 intfloat/multilingual-e5-small 384차원과 passage 접두어를 유지한다.

## 처리 및 복구

- AWS API는 서명된 게이트웨이 토큰에서 classification=GENERAL 및 external_approved=true(불리언)를 요구한다. 게이트웨이와 이 필드의 전달을 합의해야 한다.
- 객체 키는 저장소/등급/문서 UUID/v1.pdf 형식이다. SHA-256과 객체 버전을 기록하고 읽을 때 파일 해시를 대조한다.
- 업로드 재시도 시 같은 Idempotency-Key를 사용한다. DB 쓰기 실패 시 재접속하여 커밋 여부를 확인하고 미등록 객체만 삭제한다. DB 재확인 또는 삭제 실패 시 RECONCILE_UPLOAD와 문서 UUID로 버킷 및 DB를 대조한다. 프로세스 강제 종료나 버전 관리 버킷의 응답 유실로 남은 객체 버전은 별도 점검한다.
- API가 DB 커밋 후 직접 SQS에 job_id, document_id, version만 보낸다. S3 이벤트는 사용하지 않는다. 전송 실패 시 작업은 PENDING이며 별도 재시도 프로세스가 필요하다. 사내 작업은 바로 QUEUED다.
- 문서는 PENDING → PROCESSING → READY 또는 FAILED, 작업은 QUEUED → PROCESSING → SUCCEEDED 또는 FAILED 순으로 변경된다. 사내 큐는 SKIP LOCKED로 선점하고 2분이 지난 PROCESSING 작업을 회수한다. 색인 중에는 행 잠금으로 중복 선점을 방지한다.
- SQS 가시성은 120초이며 40초마다 연장한다. 성공 커밋 후에만 메시지를 삭제한다. 중복 성공 건은 재색인 없이 삭제한다. 실패 시 재수신과 DLQ 정책을 따른다. 사내 FAILED는 자동 반복하지 않으며 원인 해결 후 새 키로 재등록할 수 있다.

## 검증

전용 테스트 PostgreSQL에 vector 확장을 준비하고 TEST_DATABASE_URL을 설정한다. E5_DIR에 모델 경로를 지정하면 실제 E5 추론을 포함한다.
D 저장소 테스트는 D 모듈이 PYTHONPATH에 있을 때 IEUM_RAG_TEST=1로 활성화한다.

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
```

tests/test_pipeline.py는 Moto의 S3 호환 API와 SQS, 모의 Bedrock 응답을 사용한다. 실제 MinIO, AWS 권한, 네트워크 및 배포 환경은 별도 검증 대상이다.
