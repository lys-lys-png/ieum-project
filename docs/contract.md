# C Gateway 연동 기준 · 2026-12-27

## 배포 준비

- Cognito access token의 그룹은 employee/admin 중 하나, dept_it/dept_hr/dept_finance 중 하나, clearance_general/clearance_confidential 중 하나여야 합니다. E의 DEPARTMENTS와 IT, HR, Finance 표기를 대조합니다.
- D용 SERVICE_KEY_FILE은 RSA 개인 키이고 SERVICE_KID는 공개 JWKS의 키 ID입니다. D에서 AUTH_MODE=jwt와 검증 키를 확인합니다. RS256, iss=urn:ieum:gateway, aud=D를 쓰며 role, clearance, classification, route는 대문자입니다.
- E 인증은 `E_JWT_ALGORITHM`으로 배포 시 고정합니다. 새 운영 계약은 RS256을 제안합니다. E 브랜치 `e9d6497`은 HS256만 검증하며 DELETE 및 S3 업로드 승인 검사를 지원합니다. [현재 HS256 패치](../kubernetes/gateway-document-hs256.patch.yaml)를 사용합니다. 아래 전환 조건을 먼저 확인합니다.
- DOCUMENT_STATE_DB는 SQLite 파일의 절대 경로입니다. 컨테이너에서는 /var/lib/ieum을 UID 10001 전용 쓰기 가능 영속 볼륨으로 연결합니다. PDF와 토큰은 보관하지 않습니다. 등록자, 부서, 등급, UUID, 경로 매핑이 사라지면 기존 문서를 조회할 수 없습니다. 단일 인스턴스 기준이며 복제 배포 전 공유 저장소로 이전해야 합니다. 이전 암호화 작업 별칭은 호환되지 않습니다.
- 기존 JOB_HANDLE_KEY_FILE 및 E_JWT_AUDIENCE는 사용하지 않습니다. INTERNAL 및 AWS의 RAG, DOCUMENT 기본 URL은 서비스별로 실제 주소를 주입합니다. 장애 시 외부 경로로 재시도하지 않습니다.
- 학원 CPU 통합 환경에서 ClusterIP HTTP를 사용할 때 아래 변수를 설정합니다. URL에는 Service 포트를 넣고, 허용값에는 URL과 같은 `<service>.<namespace>.svc.cluster.local` 호스트명만 넣습니다. 표의 주소는 B 기본 매니페스트의 Service 이름·포트와 `cluster.local` 기준입니다.
- APPROVED_QUESTIONS_FILE 및 APPROVED_PDFS_FILE은 공백으로 구분한 소문자 SHA-256 목록입니다. 입력 전체가 승인된 경우에만 일반 외부 전송을 허용합니다. 목록이 비어 있으면 일반 외부 전송은 차단됩니다. 민감한 질문은 기밀 인가 후 내부에서만 처리하고 미분류 질문은 403으로 거부합니다. 이전 대화 포함을 선택하면 답변까지 승인 대상입니다.

| 배포 | 기본 URL 예시 | HTTP 허용 설정 |
| --- | --- | --- |
| Gateway → D | `INTERNAL_RAG_URL=http://rag.app.svc.cluster.local:8000` | `INTERNAL_RAG_HTTP_HOST=rag.app.svc.cluster.local` |
| Gateway → E | `INTERNAL_DOCUMENT_URL=http://document-api.app.svc.cluster.local:8000` | `INTERNAL_DOCUMENT_HTTP_HOST=document-api.app.svc.cluster.local` |
| UI → Gateway | `GATEWAY_URL=http://gateway.app.svc.cluster.local:8000` | `GATEWAY_HTTP_HOST=gateway.app.svc.cluster.local` |

위 HTTP 예외는 세 내부 주소에 적용합니다. Cognito 콜백에는 등록된 HTTPS 주소를 사용합니다. 기본 차단 NetworkPolicy를 적용한 환경에서는 D에서 Gateway 서비스 JWKS로 연결하고 UI와 Gateway에서 각자 사용하는 Cognito HTTPS 엔드포인트로 연결할 수 있어야 합니다.

기존 Gateway 상태 DB가 있을 때 E의 기본 URL을 변경하면 거기에 등록된 기존 작업은 `JOB_TARGET_CHANGED`로 조회가 차단됩니다. 시험용 문서는 변경 후 Gateway를 거쳐 새로 등록합니다.

## 호출 순서

1. Gateway의 GET /health에서 mode=live를 확인하고 GET /ready와 UI /_stcore/health에서 200을 확인합니다. 상태 응답만으로 D/E 연결을 보장하지 않습니다.
2. Streamlit OIDC 로그인 후 Bearer access token으로 GET /me 또는 GET /auth/me를 호출합니다. 후자는 sub, role, department, clearance를 반환합니다. 쿠키 기반 로그인·갱신·로그아웃과 E 운영 요약 중계는 제안 단계입니다.
3. 관리자가 POST /documents에 multipart file을 전송합니다. application/pdf, 최대 10 MiB입니다. 부서는 인증 정보로 결정합니다. classification 생략 시 미분류이며 민감하거나 텍스트를 확인할 수 없는 페이지가 있으면 기밀로 상향합니다. 같은 등록 재시도에는 동일한 Idempotency-Key를 사용합니다.
4. 202의 document_id와 job_id를 별도로 보관합니다. GET /jobs/{job_id}에서 PENDING, QUEUED, PROCESSING, SUCCEEDED 또는 FAILED를 확인합니다. MinIO 등록 직후와 작업 재시도 중에는 QUEUED가 정상입니다. 작업을 다시 등록하지 않고 같은 job_id로 조회합니다. SUCCEEDED 이후 GET /documents/{document_id}로 version 및 READY를 확인합니다. 다른 등록자에게는 404입니다. 미분류 문서는 READY여도 검색되지 않습니다. 실패 원인은 작업 ID로 E Worker 로그에서 확인합니다.
5. POST /chat은 question 1~2000자, history 최대 12개, attachment 최대 10000자, top_k 1~20(기본 5), include_ops(기본 false)를 받습니다. 일반 경로에서 별도 승인된 관리자만 운영 근거를 요청할 수 있습니다. [보안채팅을 활성화](c/option5.md)하면 session_id와 revision이 필요합니다. sources가 비어 있는 200도 정상입니다. X-Request-ID로 D 요청과 C 응답을 연결합니다.
6. E의 409, 413, 415, 422와 하위 500, 503을 구분합니다. 하위 인증 실패 401은 Gateway에서 502로 처리하여 사용자 로그인 만료 401과 구분합니다. 오류 응답은 error.code, request_id를 포함합니다.

실배포 전 직원·관리자 각각의 로그인, 타 부서 차단, 승인 질문, 빈 출처, PDF 등록과 Worker 처리, 재시작 후 조회를 실제 환경에서 검증합니다.

## 문서 API 배포 절차

### C에서 제공하는 계약

| 구간 | 처리 기준 |
| --- | --- |
| UI → Gateway | 관리자만 등록합니다. 요청 등급 기본값은 미분류입니다. 클라이언트가 보낸 승인값과 경로는 무시합니다. 최종 등급, 승인 여부는 202 응답의 `classification`, `external_approved`에 추가합니다. |
| Gateway → E | `POST /documents`는 multipart 파일 `file`과 문자열 `external_approved=true` 또는 `false`를 보냅니다. 기존 `Idempotency-Key`를 유지합니다. JWT에는 같은 승인값을 JSON boolean으로, 원본 해시를 소문자 64자리 `pdf_sha256`으로 서명합니다. 두 필드는 업로드에만 포함합니다. |
| 승인 조건 | 부서·관리 권한 확인 후 PDF 검사를 통과한 최종 GENERAL 문서 중 운영 승인 목록과 바이트 해시가 일치할 때만 true입니다. 나머지는 내부 처리 또는 거부합니다. 승인 목록은 기동 때 읽습니다. 변경 후 재기동합니다. |
| 조회·삭제 | `GET /documents`는 Gateway의 본인·부서·등급별 등록 목록입니다. `GET /jobs/{job_id}`, `GET /documents/{document_id}`, `DELETE /documents/{document_id}`는 등록 당시 E 주소로만 보냅니다. 사용자 토큰을 E에 전달하지 않습니다. |
| 삭제 확인 | E가 검색 제외를 확정한 뒤 `200 {"document_id":"<요청 UUID>","status":"DELETED"}` 또는 빈 204를 반환하면 등록 기록을 제거합니다. 202·404·409·시간 초과·응답 불일치 시 성공으로 표시하지 않습니다. 405·501은 `DOCUMENT_DELETE_UNSUPPORTED`로 구분합니다. |

**E와 합의할 검증 조건**
E는 서비스 서명과 만료, 관리자·부서·등급·대상 경로를 검증합니다. 업로드의 승인값과 해시를 본문과 대조합니다. 누락·불일치 시 외부 처리를 금지합니다. 외부 서비스는 GENERAL, EXTERNAL, 승인 true를 모두 요구합니다. 같은 키 재사용 시 삭제된 작업을 되살리지 않고, 재시도된 삭제에는 같은 소유자와 문서의 삭제 완료 응답을 다시 제공하는 방식이 안전합니다.

**삭제 정책 제안**
E가 먼저 DELETED를 반영하고 D는 READY 문서만 검색합니다. 처리 중인 작업이 삭제된 문서를 READY로 되돌리지 않도록 E에서 확인합니다. PDF·청크·벡터는 접근을 차단하고 정해진 보존 기간과 예외에 따라 정리합니다. 보존 근거가 없으면 지체 없이 파기합니다. UI는 검색 제외까지만 안내합니다.

대안 ⑤의 15분은 선택한 임시 근거의 수명입니다. 원본 PDF의 보관 기간에는 적용하지 않습니다. 선택 시 권한과 상태·버전을 확인하고 내부에 삭제·버전 변경이 반영된 근거는 사용을 차단해야 합니다. 보안채팅 전환 후 원격 재조회로 변경 여부를 확인하지 않습니다. 원격 변경이 내부에 반영되기 전까지 실시간 무효화는 보장되지 않습니다. 근거 저장과 세션 관리는 별도 연동 범위입니다.

### 전환과 복구

1. **기존 E 연동** — `E_JWT_ALGORITHM=HS256`, `E_JWT_SECRET_FILE`에 E의 `GATEWAY_SECRET`과 동일한 별도 키 파일(공백 제외 32바이트 이상)을 주입합니다. 기존 배포처럼 알고리즘 없이 공유키 경로만 지정하면 HS256을 유지합니다. 둘 다 없으면 RS256입니다. HS256 발급자는 `ieum-gateway`입니다. 새 환경에서는 알고리즘을 명시합니다.
2. **RS256 전환 준비** — Gateway만 2048비트 이상의 RSA 개인키와 `SERVICE_KID`를 읽습니다. E는 신뢰하는 Gateway의 `/.well-known/jwks.json`을 고정하고 kid로 공개키를 선택합니다. 외부 E에도 검증 키를 안전하게 배포합니다. B와 E → Gateway 공개키 조회 통신 정책을 확인합니다. Cognito 사용자 키와 서비스 키를 분리합니다.
3. **동시 전환** — 내부·외부에 설정된 모든 E가 `alg=RS256`, `iss=urn:ieum:gateway`, `aud=document-api`, `exp-iat=60초`와 `sub`, `role=admin`, `department`, `classification`(대문자), `route=INTERNAL|EXTERNAL`을 검증하는 버전인지 확인합니다. D의 audience는 D로 유지합니다. 문서 요청을 잠시 중단하고 E와 Gateway를 같은 배포 창에서 전환합니다. 인증 실패 시 다른 알고리즘이나 다른 주소로 재시도하지 않습니다.
4. **배포** — 저장소 루트에서 아래 이미지를 빌드합니다. 기존 Gateway 오버레이에서 이미지 태그를 갱신하고 [RS256 패치](../kubernetes/gateway-document-rs256.patch.yaml)를 적용합니다. 기존 공유키의 Secret 마운트·envFrom도 제거합니다. 운영 서비스 주소는 HTTPS를 사용합니다. Gateway 전용 키, 기존 PVC와 URL을 보존합니다. SQLite는 단일 복제본과 Recreate 전략이 필요합니다.
5. **검증** — `/ready`는 내부 D/E 주소, 문서 서비스 인증 설정과 SQLite 쓰기 가능 여부를 확인합니다. E의 실제 인증 검증, 네트워크, Worker 정상 동작은 별도로 확인합니다. 승인·미승인 PDF의 대상과 서명값, 기밀 외부 호출 0건, 본인 상태 조회와 타인 차단, 재기동 후 조회, 삭제 후 검색 제외를 확인합니다. 운영 원본을 검증에 사용하지 않습니다.
6. **복구** — 실패하면 문서 요청을 중지하고 E와 Gateway의 이전 이미지·인증 설정을 함께 복원합니다. 기존 키와 PVC, E 주소의 일치 여부를 확인한 후 재개합니다. Gateway는 한 번에 하나의 공개키를 제공합니다. 키 교체 시 이전 토큰 만료 시간 및 검증 측 JWKS 캐시 갱신을 고려합니다.

```sh
TAG=$(git rev-parse --short HEAD)
docker build -f gateway/Dockerfile -t "ieum-gateway:$TAG" .
docker build -f ui/Dockerfile -t "ieum-ui:$TAG" .
```

UI 이미지의 디렉터리 접근 권한 설정을 위해 기호식 `COPY --chmod`를 지원하는 BuildKit(Dockerfile 1.14 이상)을 사용합니다. 빌드 프록시의 사설 CA가 필요한 경우 두 명령에 `--secret id=build_ca,src=/path/to/approved-ca-bundle.crt`를 추가합니다. BuildKit이 패키지 설치 단계에만 해당 인증서 묶음을 마운트합니다.

## 일반 PDF의 등록 전 확인

UI와 Gateway를 함께 갱신합니다. 순차 배포 시 Gateway를 먼저 교체합니다. 구버전 Gateway는 민감한 일반 PDF를 자동으로 기밀 처리할 수 있습니다. 새 Gateway의 확인 요청은 구버전 UI에서 등록 충돌로 표시됩니다.

- 관리자가 `classification=general`로 올린 PDF에 연락처 또는 다른 민감정보가 있으면 Gateway는 E에 전송하기 전에 HTTP 409와 최상위 `code=CONFIRM_REQUIRED`를 반환합니다. 기존 오류의 `error.code`와 구별합니다. 응답에는 탐지 유형, 전화번호와 이메일 건수, 기밀 등록 가능 여부, 5분짜리 `confirmation`이 있습니다. 토큰은 로그에 남기지 않습니다.
- 취소하면 UI가 확인 상태를 지웁니다. 확정할 때는 같은 파일, 같은 등급, 같은 Idempotency-Key로 POST /documents를 다시 요청하고 폼에 `confirmation`과 `action`을 추가합니다. 사용자, 부서, 인가 등급, 파일 해시와 등록 키가 달라지거나 확인 시간이 지나면 처음부터 다시 검사합니다.
- `contacts`는 전화번호나 이메일만 탐지한 경우입니다. `action=redact`를 선택하면 격리된 검사 프로세스에서 해당 패턴을 [PHONE], [EMAIL]로 바꾼 텍스트로 새 PDF를 만듭니다. 원본 이미지, 표 배치, 서식, 메타데이터는 복사하지 않습니다. 글자가 손실되거나 한 페이지가 64줄을 넘는 등 재검증에 실패하면 일반 등록을 중단합니다. 원본의 승인은 승계되지 않으며 결과 파일의 SHA-256으로 외부 전송 여부를 결정합니다.
- `restricted`는 기밀 표시, 주민등록번호 패턴, 텍스트를 확인할 수 없는 스캔·도형 페이지 등이 있는 경우입니다. 일반 등록에서는 주석이 없고 내용 스트림이 없거나 비어 있거나 지원하는 ReportLab 초기화 명령만 있는 페이지를 공백으로 인정합니다. 다른 페이지의 검사는 계속하며 마스킹 후에도 빈 페이지와 원래 쪽 번호를 유지합니다. 전부 공백인 문서는 확인 대상으로 남습니다. 이때 마스킹은 허용하지 않습니다. 두 유형 모두 기밀 인가 관리자만 `action=confidential`로 원본을 사내에 등록할 수 있습니다. 인증정보나 위험 PDF는 등록을 차단합니다.
- 탐지는 추출된 텍스트의 규칙 기반 검사입니다. 이미지 OCR 및 문맥 기반 기밀 판단을 제공하지 않습니다. 명시적 기밀과 미분류 요청은 기존 정책을 유지합니다. 성공 응답은 기존 202이며 E API에는 확인용 필드를 전달하지 않습니다.
