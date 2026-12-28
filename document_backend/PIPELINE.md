# 12/21–25 문서 적재와 자동 색인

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

document_backend에서 API는 Dockerfile.api, Worker와 재전송 프로세스는 Dockerfile.worker로 빌드한다. 재전송은 기본 명령을 아래와 같이 교체한다. RDS pgvector DB에서 먼저 python migrate.py를 실행한다.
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
- SQS 가시성은 120초이며 40초마다 연장한다. 성공 커밋 후에만 메시지를 삭제한다. 중복 성공 건은 재색인 없이 삭제한다. 실패 시 재수신과 DLQ 정책을 따른다. 사내 FAILED는 원인 해결 후 아래 명령으로 재색인할 수 있다.

## 검증

전용 테스트 PostgreSQL에 vector 확장을 준비하고 TEST_DATABASE_URL을 설정한다. E5_DIR에 모델 경로를 지정하면 실제 E5 추론을 포함한다.
D 저장소 테스트는 D 모듈이 PYTHONPATH에 있을 때 IEUM_RAG_TEST=1로 활성화한다.

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
```

tests/test_pipeline.py는 Moto의 S3 호환 API와 SQS, 모의 Bedrock 응답을 사용한다. 실제 MinIO, AWS 권한, 네트워크 및 배포 환경은 별도 검증 대상이다.

## 12/23–24 C·D 연동 규격

- C는 POST /documents에 PDF를 file 필드로 전송한다. 같은 요청은 같은 Idempotency-Key로 재시도한다. 반환된 job_id로 GET /jobs/{job_id}를 조회한다. attempts는 실제 처리 시도 횟수, last_error는 최근 오류 코드이며 초기 응답에서는 생략될 수 있다. 재시도 후 성공한 작업은 SUCCEEDED로 판단한다.
- GET /documents/{document_id}로 version과 상태를 확인한다. DELETE /documents/{document_id}는 등록자와 부서·등급이 일치하는 관리자에게 허용한다. 삭제 후 조회는 404, 같은 업로드 키 재사용은 409다. 같은 권한으로 삭제를 반복해도 안전하다.
- D는 documents.id = chunks.document_id 및 version, model_id, dimensions가 일치하는 READY 문서만 검색한다. ACL을 먼저 적용하고 UNCLASSIFIED를 제외한다. 출처는 doc_id, version, page, chunk_id를 유지하고 재색인 후 구버전 캐시를 사용하지 않는다.
- 삭제 시 DELETED 기록과 청크 제거를 함께 커밋한다. 기본은 원본 보존이며 보존 정책 승인 후 PURGE_ORIGINAL=1로 설정하면 원본도 삭제한다. 503 DELETED_PURGE_PENDING이면 동일 DELETE로 원본 정리를 재시도한다.

## 복구 및 재색인

먼저 python migrate.py로 003까지 반영한다. Worker와 같은 네트워크에서 같은 DB와 STORAGE_BACKEND를 사용한다.

```sh
python -m scripts.reindex DOCUMENT_UUID --version 1
```

현재 버전이 1이고 READY 또는 FAILED인 경우에만 새 작업을 만든다. 원본과 문서 UUID는 유지한다. 기존 청크를 제거하고 버전을 2로 올리므로 새 색인 완료 전에는 검색되지 않는다. Worker에 설정한 모델로 재색인한다. AWS는 --dispatch 프로세스가 필요하다.

- 전송 실패는 PENDING으로 남겨 5초 후부터 재전송한다. dispatch_failures는 전송 실패 횟수다.
- 일시 장애는 WORKER_MAX_ATTEMPTS(기본 3회, 최초 포함)까지 재시도한다. 사내는 2초, 4초 후 다시 선점하며 AWS는 SQS 재수신 시 처리한다. OCR_REQUIRED 등 영구 오류는 즉시 FAILED다.
- AWS에서는 실패한 메시지를 삭제하지 않는다. SQS 원본 큐에 DLQ와 redrive 정책을 별도로 연결해야 한다. maxReceiveCount는 작업 시도 한도보다 여유 있게 설정한다. 삭제·구버전 메시지도 색인은 차단되며 DLQ에 도달할 수 있다.
- 로컬 검증은 실제 PostgreSQL과 pgvector, 사내 E5 모델을 사용한다. 양쪽 삭제·재색인 시나리오는 모의 저장소, 모의 SQS 및 고정 벡터로 확인하며 실제 C UI, AWS, MinIO 및 컨테이너 배포는 별도 검증한다.

## 12/28 배포 전 확인

- 서울 RDS와 사내 PostgreSQL을 각각 백업하고 담당자 승인 후 대상 DB별로 python migrate.py를 실행한다. 기존 테이블이 있는데 schema_migrations가 비어 있으면 적용 전 기존 스키마와 비교한다.
- API와 Worker 환경에서 각각 python -m scripts.preflight api 및 python -m scripts.preflight worker를 실행한다. DB 변경 없이 마이그레이션, vector, 버킷 조회 및 AWS 큐 DLQ 정책을 확인한다. HeadBucket 및 GetQueueAttributes 권한이 없는 경우 인프라 담당자가 별도로 확인한다. 이 점검은 업로드나 메시지 전송 권한을 보증하지 않는다.
- B 기본 매니페스트의 http://embedding.app.svc:8000/health 는 클러스터 내부 확인용이다. E는 같은 revision의 intfloat/multilingual-e5-small을 Worker CPU에서 직접 실행한다. Worker의 E5_DIR에 tokenizer.json과 model.onnx를 읽기 전용으로 마운트한다.
- python -m scripts.reindex DOCUMENT_UUID --version 1 --dry-run 으로 현재 모델과 차원, 영향받는 청크 수를 조회한다. 실제 재색인은 기존 벡터를 제거하므로 별도 합의 후 실행한다.
- 합성 PDF만 사용해 사내와 서울에서 각각 POST /documents → GET /jobs/{job_id} → READY 및 D 검색을 확인한다. AWS는 외부 처리 승인이 있는 일반 문서만 사용한다.
