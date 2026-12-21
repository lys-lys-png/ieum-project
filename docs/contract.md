# C Gateway 연동 기준 · 2026-12-21

## 배포 준비

- Cognito access token의 그룹은 employee/admin 중 하나, dept_it/dept_hr/dept_finance 중 하나, clearance_general/clearance_confidential 중 하나여야 합니다. E의 DEPARTMENTS와 IT, HR, Finance 표기를 대조합니다.
- D용 SERVICE_KEY_FILE은 RSA 개인 키이고 SERVICE_KID는 공개 JWKS의 키 ID입니다. D에서 AUTH_MODE=jwt와 검증 키를 확인합니다. RS256, iss=urn:ieum:gateway, aud=D를 쓰며 role, clearance, classification, route는 대문자입니다.
- E_JWT_SECRET_FILE에 E와 같은 HS256 전용 비밀값을 주입합니다. 양끝 공백을 제외한 32바이트 이상이며 D 키와 분리합니다. iss=ieum-gateway, aud=document-api, role=admin, sub, department, classification, iat, exp를 전송합니다.
- DOCUMENT_STATE_DB는 SQLite 파일의 절대 경로입니다. 컨테이너에서는 /var/lib/ieum을 UID 10001 전용 쓰기 가능 영속 볼륨으로 연결합니다. PDF와 토큰은 보관하지 않습니다. 등록자, 부서, 등급, UUID, 경로 매핑이 사라지면 기존 문서를 조회할 수 없습니다. 단일 인스턴스 기준이며 복제 배포 전 공유 저장소로 이전해야 합니다. 이전 암호화 작업 별칭은 호환되지 않습니다.
- 기존 JOB_HANDLE_KEY_FILE 및 E_JWT_AUDIENCE는 사용하지 않습니다. INTERNAL 및 AWS의 RAG, DOCUMENT 기본 URL은 서비스별로 실제 주소를 주입합니다. 장애 시 외부 경로로 재시도하지 않습니다.
- APPROVED_QUESTIONS_FILE 및 APPROVED_PDFS_FILE은 공백으로 구분한 소문자 SHA-256 목록입니다. 입력 전체가 승인된 경우에만 일반 외부 전송을 허용합니다. 목록이 비어 있으면 일반 외부 전송은 차단됩니다. 민감한 질문은 기밀 인가 후 내부에서만 처리하고 미분류 질문은 403으로 거부합니다. 이전 대화 포함을 선택하면 답변까지 승인 대상입니다.

## 호출 순서

1. GET /health의 mode=live와 UI /_stcore/health를 확인합니다. 상태 응답만으로 D/E 연결을 보장하지 않습니다.
2. Streamlit OIDC 로그인 후 Bearer access token으로 GET /me 또는 GET /auth/me를 호출합니다. 후자는 sub, role, department, clearance를 반환합니다. 쿠키 기반 로그인·갱신·로그아웃과 E 운영 요약 중계는 제안 단계입니다.
3. 관리자가 POST /documents에 multipart file을 전송합니다. application/pdf, 최대 10 MiB입니다. 부서는 인증 정보로 결정합니다. classification 생략 시 미분류이며 민감하거나 텍스트를 확인할 수 없는 페이지가 있으면 기밀로 상향합니다. 같은 등록 재시도에는 동일한 Idempotency-Key를 사용합니다.
4. 202의 document_id와 job_id를 별도로 보관합니다. GET /jobs/{job_id}에서 PENDING, PROCESSING, SUCCEEDED 또는 FAILED를 확인합니다. SUCCEEDED 이후 GET /documents/{document_id}로 version 및 READY를 확인합니다. 다른 등록자에게는 404입니다. 미분류 문서는 READY여도 검색되지 않습니다. 실패 원인은 작업 ID로 E Worker 로그에서 확인합니다.
5. POST /chat은 question 1~2000자, history 최대 12개, attachment 최대 10000자, top_k 1~20(기본 5), include_ops(기본 false)를 받습니다. 관리자 일반 경로만 운영 근거를 요청할 수 있습니다. sources가 비어 있는 200도 정상입니다. X-Request-ID로 D 요청과 C 응답을 연결합니다.
6. E의 409, 413, 415, 422와 하위 500, 503을 구분합니다. 하위 인증 실패 401은 Gateway에서 502로 처리하여 사용자 로그인 만료 401과 구분합니다. 오류 응답은 error.code, request_id를 포함합니다.

실배포 전 직원·관리자 각각의 로그인, 타 부서 차단, 승인 질문, 빈 출처, PDF 등록과 Worker 처리, 재시작 후 조회를 실제 환경에서 검증합니다.
