# SafeDesk 문서 백엔드

[12/21–22 저장소·큐·Worker 실행 가이드](PIPELINE.md)

## 로컬 개발판

Python 3.12와 Docker Compose를 준비하고 document_backend에서 PowerShell로 실행한다.
처음 생성한 DB 암호는 이후 실행에도 같은 값이 필요하다. 아래 예제는 최초 실행용이며 비밀은 로컬 비밀 관리 도구에 보관한다.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
$env:POSTGRES_PASSWORD = & $py -c "import secrets;print(secrets.token_hex(24))"
$env:GATEWAY_SECRET = & $py -c "import secrets;print(secrets.token_hex(32))"
$env:DEPARTMENTS = "HR,IT"
$env:DATABASE_URL = "postgresql://ieum:$($env:POSTGRES_PASSWORD)@127.0.0.1:55432/ieum"
docker compose up -d --wait
& $py migrate.py
$env:TEST_DATABASE_URL = $env:DATABASE_URL
& $py -m pytest -q
& $py -m uvicorn app.main:app --host 127.0.0.1
```

GET /health 및 http://127.0.0.1:8000/docs 에서 확인한다. 테스트는 로컬 개발 DB에서만 실행한다. 각 테스트는 임시 스키마를 생성하고 제거한다. 마이그레이션 계정에는 vector 확장 생성 권한이 필요하다.

## 게이트웨이 연동 초안

- 내부 Bearer JWT는 개발용 HS256으로 서명한다. GATEWAY_SECRET은 임의의 32자 이상으로 설정한다. iss=ieum-gateway, aud=document-api, sub, iat, exp, role=admin, department(DEPARTMENTS에 포함), classification(GENERAL, CONFIDENTIAL, UNCLASSIFIED)이 필요하다. Gateway는 문서별 분류를 검증한 후 짧은 수명의 내부 토큰을 발급해야 한다.
- POST /documents 요청에 multipart file(application/pdf)과 선택 헤더 Idempotency-Key를 전달한다. 같은 사용자와 키로 요청하면 기존 작업을 반환한다. 파일이나 권한 범위가 달라지면 409로 거부한다.
- 기본 MAX_PDF_BYTES는 10485760이다. 암호화 PDF를 거부하고 STORAGE_DIR(기본 storage_data)에 UUID.pdf로 저장한다. 응답은 HTTP 202와 document_id, job_id, status(PENDING)이다.
- GET /jobs/{job_id}는 동일 사용자·부서·등급에서만 조회할 수 있다. 오류 본문 예시는 {"detail":"PDF_REQUIRED"}이다.
- migrations/001.sql에 documents, jobs, chunks 관계를 정의한다. RAG는 READY 버전과 부서·등급 ACL, model_id 및 dimensions를 먼저 제한해야 한다. 모델·정규화·거리 함수는 팀 합의 전이다.
- 로컬 합성 데이터 전용이다. 게이트웨이의 요청 크기 제한, 분류와 파일의 결합 검증, 운영 키 관리 및 DB 최소 권한, 장애 후 파일 대조, Worker와 외부 저장 연동은 배포 전 별도 작업이다. 기밀·미분류 데이터는 외부로 보내지 않는다.

## 12/16 · PDF 처리

설치 시 requirements.txt를 다시 적용한다. 다음 함수는 저장된 PDF bytes와 DB에서 검증한 메타데이터를 받는다.

```python
from worker.chunker import chunk_pdf

chunks = chunk_pdf(data, document_id=row["id"], version=row["version"],
                   department=row["department"], classification=row["classification"],
                   size=800, overlap=100)
sources = [chunk.as_source() for chunk in chunks]
```

문자 수 기준이며 0 ≤ overlap < size를 지킨다. 페이지를 넘겨 겹치지 않는다.
빈 쪽은 건너뛰고 원본 page는 1부터, 문서 전체 chunk_index는 0부터 센다.
RAG의 chunk_id는 문서UUID:v버전:순번이다. 권한 정보는 DB의 documents에 유지한다.
텍스트 없이 이미지가 있는 페이지가 한 장이라도 있으면 OCR_REQUIRED로 전체 처리를 중단한다.
이미지만 있는 표지도 이에 해당한다. 전체 공백은 EMPTY_PDF, 암호화는 ENCRYPTED_PDF,
손상은 DAMAGED_PDF로 처리한다. 등록 API에서 먼저 거부되는 파일은 Worker에 전달되지 않는다.

테스트는 D 브랜치 6a38d16 검색 SQL과 합성 4차원 벡터를 사용한다.
실제 임베딩, 지속 실행 Worker, Gateway 외부 전송 분기는 이 모듈의 검증 범위에 포함되지 않는다.

## 12/17

Python 3.12 환경에서 합성 PDF를 각자 재현한다. 위에서 설정한 DATABASE_URL은 반드시 별도 로컬 개발 DB를 가리켜야 한다. 모델은 저장소 바깥에 한 번 다운로드한다. 문서 처리 시에는 로컬 파일만 읽는다.

```powershell
& $py -m pip install -r requirements.txt
$env:E5_DIR = Join-Path $env:LOCALAPPDATA "ieum-e5"
& $py -m worker.embedding $env:E5_DIR
$env:DEMO_DATABASE_URL = $env:DATABASE_URL
& $py migrate.py
& $py -m worker.demo
$env:TEST_DATABASE_URL = $env:DATABASE_URL
& $py -m pytest -q
```

D 검색 대상은 HR / GENERAL / 70da9a9b-9732-45dd-98b7-c98b55dd1217 / v1이다.
“연차 휴가는 어디에서 신청하나요?”의 예상 1위는 2쪽, chunk_index 1이다.
E5_DIR 미설정 시 실제 모델 테스트는 생략한다. D의 mock 4차원 설정을 intfloat/multilingual-e5-small, 384차원으로 바꾸고 query 접두어와 L2 정규화를 적용한다. 본문은 passage 접두어로 처리하며 양쪽 모두 콜론과 공백을 붙인다. 512토큰 초과분은 잘린다.

등록된 로컬 작업 하나를 처리하려면 다음처럼 job_id와 문서 버전을 전달한다.
```powershell
& $py -m worker.indexer $job_id 1
```
임베딩 중에는 DB 행 잠금을 유지한다. 작업 자동 소비와 재시도 스케줄링은 별도 구현 대상이다.

## 1주차 로컬 통합 및 B 환경 빌드

12/18 계획분을 12/19에 로컬 검증했다. D 브랜치 28d6f0c의 검색 저장소와 Mock 응답을 사용했다.
현재는 API가 작업을 PENDING으로 등록하고 운영자가 Worker를 한 건씩 실행한다.
S3, SQS, MinIO 및 상시 소비 루프는 아직 연결하지 않았다.

### B 환경에서 임시 빌드

role/e-aws-sre의 지정된 커밋을 체크아웃한 깨끗한 저장소 루트에서 실행한다.

```sh
sha=$(git rev-parse HEAD)
image=ieum-document:$sha
docker build --label org.opencontainers.image.revision=$sha -t "$image" ./document_backend
docker image inspect "$image" --format '{{.Id}}'
docker run --rm --env-file "$IEUM_ENV" "$image" python migrate.py
docker run --rm -p 127.0.0.1:8000:8000 --env-file "$IEUM_ENV" -v ieum-pdf:/data/pdf "$image"
```

IEUM_ENV는 저장소 밖 파일의 경로다. DATABASE_URL은 컨테이너에서 접근 가능한 개발 DB를 사용한다.
GATEWAY_SECRET, DEPARTMENTS도 필요하다. 운영에서는 DB 마이그레이션 계정을 분리한다.
K8s에서는 document-api-runtime Secret과 document-api의 8000 포트를 사용한다.
GET /health는 프로세스 상태만 확인한다. 준비된 E5 모델 두 파일을 Worker에만 읽기 전용으로 마운트한다.
API와 Worker에는 동일 원본 볼륨이 필요하다. API는 쓰기, Worker는 읽기만 필요하며 UID 10001을 사용한다.
로컬 이미지가 K8s 노드 런타임에도 보이는지 확인하고 커밋, 이미지 태그, 이미지 ID를 함께 기록한다.

### 한 건 실행 및 검증

별도 셸에 같은 image, IEUM_ENV 값과 E5_DIR 절대 경로를 설정한다.
POST /documents 응답의 job_id와 GET /documents/{document_id} 응답의 version을 사용한다.

```sh
docker run --rm --env-file "$IEUM_ENV" -v ieum-pdf:/data/pdf:ro -v "$E5_DIR:/models/e5:ro" "$image" python -m worker.process_document "$JOB_ID" --version "$VERSION"
```

GET /documents/{document_id}는 document_id, version, status를 반환한다.
GET /jobs/{job_id}는 document_id, job_id, status를 반환한다.
등록 관리자 본인, 부서 및 등급이 일치해야 하며 삭제되거나 범위 밖인 자료는 404로 처리한다.
성공 시 READY / SUCCEEDED, 처리 오류 시 FAILED / FAILED를 확인한다.
D 통합 테스트는 별도 체크아웃한 D 저장소를 PYTHONPATH에 추가하고 D 의존성 및 로컬 E5를 준비한 다음
IEUM_RAG_TEST=1로 pytest를 실행한다. 모델이나 D가 없는 환경에서는 해당 테스트가 생략된다.
Docker 빌드와 K8s 실행은 B 환경에서 검증이 필요하다.
