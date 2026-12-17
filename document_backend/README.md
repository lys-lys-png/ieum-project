# SafeDesk 문서 백엔드 · 12/15 개발판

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

GET /healthz 및 http://127.0.0.1:8000/docs 에서 확인한다. 테스트는 로컬 개발 DB에서만 실행한다. 각 테스트는 임시 스키마를 생성하고 제거한다. 마이그레이션 계정에는 vector 확장 생성 권한이 필요하다.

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
