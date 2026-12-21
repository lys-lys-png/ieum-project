# C ↔ D/E 공유용 초안 · 팀 합의 전

## 1. 역할과 부서

C는 인증·기능 권한·분류·경로를 결정한다. D는 RAG 검색 전에 부서·등급·READY·활성 버전·모델 ID를 제한한다. E는 API에서 소속·관리 권한·등급을 재검사하고 처리 상태를 관리한다. 문서 원본·JWT·질문을 외부 로그에 기록하지 않는다.

아래는 학습용 정책이다. 부서가 다르면 전부 거부한다. 관리자도 기밀 접근이 자동 부여되지 않는다.

| 합성 계정 | 부서 | 역할 | 인가 | 일반 검색 | 기밀 검색 | 등록 및 작업 조회 |
|---|---|---|---|---|---|---|
| EMP-001 | IT | 직원 | 일반 | O | X | X |
| EMP-002 | IT | 직원 | 기밀 | O | O | X |
| ADM-001 | IT | 관리자 | 일반 | O | X | 일반 |
| ADM-002 | IT | 관리자 | 기밀 | O | O | 일반·기밀 |
| ADM-003 | HR | 관리자 | 기밀 | O | O | 일반·기밀 |
| EMP-003 | Finance | 직원 | 일반 | O | X | X |

일반 승인만 AWS 경로 대상이다. 실습에서는 정확히 일치하는 단일 질문 또는 허용 해시의 합성 PDF로 한정한다. 미승인 일반 PDF는 내부, 미분류 질문은 내부, 미분류 PDF는 거부한다. 기밀 PDF는 기밀 인가 관리자만 내부 등록한다. 실습에서 미분류 문서는 검색하지 않는다. 질문 분류는 처리 위치를 결정하며 기밀 문서 열람 권한을 부여하지 않는다.

## 2. API 제안 · 코드와 대조할 항목

모든 UI 호출은 Gateway를 경유한다. 사용자 토큰과 서비스 토큰은 용도가 다르다. 이 예시는 루프백 테스트만 지원한다.

| UI → Gateway | Gateway → 대상 | 요청·응답 |
|---|---|---|
| POST /chat | D POST /chat | JSON question, history(문자열 배열), attachment(합성 텍스트). answer, sources 배열. 각 항목 doc_id/version/page/chunk_id. 근거 부족은 빈 배열. |
| POST /documents | E POST /documents | multipart file, department, classification. E의 202와 문자열 document_id/job_id 기대. UI에 반환하는 job_id는 Gateway 임시 별칭. |
| GET /jobs/{id} | E GET /jobs/{실제ID} | 부서·등급·관리자 재확인 후 status. QUEUED/PROCESSING/READY/FAILED. |
| GET /me | C 자체 | 검증한 프로필. 프론트가 보낸 role은 권한 근거로 사용하지 않음. |

실습 오류 예시 `{"error":{"code":"DENIED"},"request_id":"예시"}`. 400 PDF 검사, 401 인증, 403 권한, 404 알 수 없는 작업, 422 필드, 502 잘못된 응답, 503 하위 서비스 장애. 응답 헤더 X-Request-ID로 C 요청을 식별한다. 하위 오류 원문은 숨긴다.

## 3. 연결 전 확인

- [ ] A/C가 실제 Cognito 그룹과 속성, 사용자 ID, 직급 표시 출처를 합의한다. B와 내부 통신·엔드포인트를 확인한다.
- [ ] C/D/E가 clearance 도입, 등급 값, 미분류 처리, 권한 변경 및 작업 소유 범위를 확정한다.
- [ ] D는 출처 형태·근거 없음·답변 오류, E는 multipart 키·작업 ID·상태·오류를 확인한다. 실습은 D의 운영 근거와 E의 attempts/error_code를 아직 표시하지 않는다.
- [ ] local 모드는 D 내부 8101 / 외부 역할 8102, E 내부 8201 / 외부 역할 8202를 제안한다. 네 개 서비스가 필수라는 의미는 없다. 팀의 실제 포트와 경로에 맞게 C의 router.py를 조정한다.
- [ ] C→D/E는 실습용 RS256 Bearer 토큰이다. 고정한 로컬 공개키 주소 http://127.0.0.1:8000/lab/jwks 에서 검증한다. iss=urn:safedesk:gateway, aud=D 또는 E, exp=60초 수명, sub/role/department/clearance/classification/route. 재시작하면 공개키도 바뀐다. 실습용 발급 키는 사용자용과 공유하므로 팀 운영 환경에 쓰지 않는다. 실제 서비스 인증 방식·키 분리·전달 필드 최소화는 별도 합의한다.
- [ ] 허용 목록 관리 주체와 PDF 해시 승인 절차를 정한다. 실습 해시는 배포 승인 근거가 아니다. 하위 서비스는 AWS나 실 GPU에 연결하지 않은 합성 CPU 환경으로 준비한다.

공유·합의 여부는 미확인이다. 팀 API가 다르면 상대방의 코드를 바꾸기 전에 C 어댑터에서 매핑할 수 있는지 확인한다.
