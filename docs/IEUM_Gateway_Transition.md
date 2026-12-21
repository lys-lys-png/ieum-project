> 이전 버전 기록입니다. 현재 배포 방법과 API는 [계약 문서](contract.md)를 따르세요.

# IEUM | Security Gateway 배포 전환 수정안

김기현 · C / Application & Security · 2026-12-20 · 검토용 제안

**목표**는 테스트에서 통과한 C의 요청 생성·권한·분류·응답 검사 코드를 팀 서비스 연결 때 그대로 쓰는 것이다. D·E의 준비 여부는 테스트에서 주입할 연결 대상만 결정한다. 계약이 미확정인 부분은 명시적으로 보류한다.

## 1. 검토용 사본 읽는 법

`IEUM_Gateway_Review.zip`의 두 폴더는 각각 독립적이다. 두 폴더에 같은 이름의 Python 모듈이 있으므로 한 디렉터리에 합치거나 둘을 동시에 Python 경로에 넣지 않는다.

| 폴더 | 원본 | 용도 |
|---|---|---|
| `application/` | docs.zip | 개발 기준. 자유 채팅, 관리자 등록, 작업 조회, 두 처리 경로 유지 |
| `lab/` | __pycache__.zip | 별도 실습. D용 서명·응답 검사를 참고하고 고정 질문은 테스트에 보존 |

VS Code의 전체 검색에서 `IEUM-REVIEW`를 찾는다. 먼저 `application/gateway/router.py`의 `send()`와 `lab/gateway/router.py`의 `service_token()`, `send()`를 나란히 본다. 다음으로 두 `main.py`의 채팅 처리와 문서 라우트 차이를 확인한다.

**검토 사본은 기존 동작을 유지한다.** 24개 Python 파일에 설명 주석 62개를 추가했다. 캐시는 제외했다. 폴더 안의 기존 README, 계약 초안, CSV는 당시 자료다. 이 검토안은 기존 팀 정책과 일정을 바꾸지 않는다. 아래 파일 분리와 함수명은 구현 제안이다.

## 2. 테스트와 배포에서 실제로 달라질 부분

| 구분 | 두 환경이 함께 쓰는 코드 | 테스트에서만 교체 | 실제 연결 시 확인 |
|---|---|---|---|
| 사용자 인증 | JWT 검증, 그룹 해석, 서버 사용자 정보 생성 | 가상 발급자·계정·공개키 응답 | A의 issuer, 앱 ID, JWKS, 실제 토큰 종류와 그룹 |
| 보안 판단 | 권한 검사, 질문·이력·첨부·PDF 검사, 반출 정책 | 합성 입력과 승인된 시험 자료 | 반출 승인 근거, 미분류 처리 합의 |
| D 호출 | 대상 선택, 서명, JSON 생성, 출처·오류 검사 | 키 자료 및 HTTP 응답 | 일반·기밀 RAG 주소, D의 검증 설정과 C 공개키 접근 |
| E 호출 | PDF 검사, multipart 생성, 상태 해석, 권한 재검사 | 합성 PDF와 작업 응답 | E의 경로·토큰·상태·작업 식별 계약 |
| UI | 로그인 후 /me, 자유 채팅, 문서 관리, 오류 표시 | 계정 선택기·세 버튼·진단 화면 | 로그인 반환 주소 및 GATEWAY_URL |

**첫 번째 수정 대상**은 기존 `router.send()`의 분기다. 현재는 Mock에서 서비스 JWT 생성과 실제 HTTP 요청 조립을 건너뛴다. 이 때문에 구 발급자를 사용해도 기본 검사가 통과할 수 있다. 실습본은 HTTP 직전까지 실행하지만 내부 경로만 지원한다. 두 구현에서 재사용할 부분을 아래와 같이 나눈다.

## 3. 구현 순서와 완료 조건

### ① 설정과 테스트 실행 경로를 분리한다

- `gateway/config.py` **신규 제안**. 구성값을 한 번 검증해 각 클라이언트에 전달한다. 모듈을 가져오는 순간 모든 서비스를 필수로 요구하지 않는다. 예컨대 AWS 경로가 준비되지 않아도 내부 기밀 경로는 독립적으로 사용할 수 있어야 한다. 해당 경로의 필수 설정이 빠지면 그 경로만 호출 전 중단한다. 사용자 인증처럼 공통으로 필요한 검증 정보가 없으면 보호된 요청을 허용하지 않는다.
- `ui/api_client.py`는 `GATEWAY_URL`만 통해 C로 통신한다. 사용자 입력으로 주소를 받지 않는다. 앱에는 D/E 직접 호출을 추가하지 않는다.
- `lab/local_config.py`의 `D_CHAT_URL`은 전체 URL이다. 본 앱에서는 기본 주소와 경로를 결합하는 방식을 팀과 통일한다. 기본 주소 방식이라면 `/chat`이 정확히 한 번만 붙는지 요청으로 검사한다. 프록시 접두 경로가 있다면 보존한다.
- `LAB_MODE`, `MODE`, `TIMEOUT_SECONDS`는 각 실습본 전용이다. `REQUEST_TIMEOUT`의 단위와 값은 협의 후 검증한다. 연결 실패를 모의 200으로 대체하지 않는다.
- 배포 진입점에는 가상 로그인, 고정 질문 UI, 테스트 계정, 테스트 키 생성기, 임시 문서 저장소를 포함하지 않는다. 테스트 실행기는 같은 앱 생성 함수에 테스트 의존성을 넣는다. 소스에 남긴 주석만으로 테스트 기능이 차단되지는 않는다.

| 호출 대상 | 명세 환경변수 | 확인할 주체 |
|---|---|---|
| UI → Gateway | GATEWAY_URL | B/C |
| 사용자 인증 | COGNITO_ISSUER, COGNITO_JWKS_URL, COGNITO_CLIENT_ID | A/C |
| D 내부 / 외부 | INTERNAL_RAG_URL, AWS_RAG_URL | B/C/D, A/C/D |
| E 내부 / 외부 | INTERNAL_DOCUMENT_URL, AWS_DOCUMENT_URL | B/C/E, A/C/E |
| 대기 시간 | REQUEST_TIMEOUT | C와 해당 API 담당자 |

**통과 조건**은 배포 앱에서 가상 로그인 경로가 등록되지 않고, AWS 설정 누락을 모의한 상태에서도 독립적으로 준비된 내부 요청이 외부 호출 없이 처리되는 것이다.

### ② 요청 생성과 응답 검사를 한 경로로 모은다

`gateway/router.py`가 D와 E의 목적지를 선택하고, D는 JSON, E는 합의된 multipart 또는 상태 조회 요청을 만든다. 기존 `CALLS`, `DOCS`, `mock()`은 테스트로 옮긴다. 합성 응답은 실제 요청을 조립한 뒤 전송 단계에서 주입한다.

아래 코드는 구조 설명용이다. `settings`, `decision`, `sign_for_d` 등은 제안한 인터페이스이며 현 소스에 그대로 붙여 실행할 수는 없다.

```python
# 공통 코드. 정책에서 허용한 요청만 여기까지 도달한다.
def ask_d(client, settings, user, decision, cleaned, signer):
    url = settings.endpoint("D", decision.route, "/chat")
    token = signer.sign_for_d(user, decision)
    response = client.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "question": cleaned.question,
            "history": cleaned.history,
            "attachment": cleaned.attachment,
        },
    )
    return validate_d_response(response, user, decision)
```

```python
# tests/ 내부 예시. 테스트별로 호출 기록을 초기화한다.
with httpx.Client(transport=httpx.MockTransport(check_request_and_reply),
                  follow_redirects=False) as client:
    # 실제 앱과 같은 ask_d를 통과하도록 client를 주입한다.
    ...
```

- `check_request_and_reply`는 목적지, 경로, 요청 본문 키 3개, JWT 서명과 claim을 검사한다. 테스트 중 모르는 주소로 요청이 나가면 즉시 실패시킨다. 토큰과 실제 본문은 로그에 남기지 않는다.
- 인증 테스트는 실제 검증기를 통과시킨다. UI·라우팅 단위 테스트에서만 이미 검증된 사용자를 대체한다. FastAPI 의존성 대체는 테스트 종료 후 해제한다.
- `main.py`의 비동기 업로드에서 동기 네트워크 호출을 직접 실행하는 구간도 점검한다. 비동기 클라이언트로 통일하거나 동기 처리를 별도로 실행하는 방향을 검토한다. 타임아웃 후 등록 요청을 임의로 재시도하지 않는다.

### ③ 사용자 인증과 서비스 인증을 분리한다

| 파일 | 수정할 위치 | 검증 기준 |
|---|---|---|
| `gateway/auth.py` | `current()`의 로컬 키·ACCOUNTS 조회를 실제 발급자 검증 및 그룹 매핑과 분리 | 실제 Cognito sub가 가상 계정 목록에 없어도 정상 검증. 그룹 누락·충돌은 거부 |
| `gateway/service_auth.py` 신규 제안 | 실습본 `service_token()`의 D용 claim 생성부를 이동. 서명 키와 kid는 주입 | JWT를 D 수신 조건으로 검증. 재시작 및 두 Pod에서 각각 발급한 토큰 검증 |
| `gateway/main.py` | `/lab/login`은 실습 앱에만 등록. D가 읽는 서비스 JWKS는 사용자 검증용 JWKS와 분리 | C에서 D 호출, D에서 C 공개키 접근을 별도 확인 |
| `ui/app.py`, `ui/auth.py` | 가상 로그인 선택기를 분리하고 로그인·로그아웃·만료 처리 연결 | 사용자 토큰이 Gateway까지 전달되는지 확인. 토큰 자체는 출력하지 않음 |

**A/C 확인**. Streamlit에서 직접 OIDC를 처리할 때 사용자 정보가 표시돼도 access token 전달을 별도로 확인해야 한다. `st.login`은 기본적으로 토큰을 노출하지 않는다. access token을 쓰기로 했다면 해당 설정과 `token_use=access`, `client_id`를 확인한다. ID token을 쓰는 계약이면 `token_use=id`, `aud`를 대조한다. 두 유형을 편의상 모두 허용하지 않는다. 서명·발급자·만료도 검증한다. 표시 이름과 직급은 권한의 근거로 쓰지 않는다.

**C/D 합의**. RS256, `iss=urn:ieum:gateway`, `aud=D`, 60초 수명과 `sub, role, department, clearance, classification, route`를 사용한다. 경로는 `internal/external`이다. D 실행 옵션 `ROUTE_MODE=confidential/general`과 혼동하지 않는다. 실습용 사용자 발급자 `urn:iuem:lab`은 별개다. 공용 키의 보관·배포·교체 시점과 JWKS 주소는 B/C/D가 확인해야 한다.

### ④ DLP 세부계획을 분류와 반출 결정에 연결한다

`gateway/dlp.py`에서 탐지 및 검사 성공 여부를 만들고, `policy.py`가 인가와 반출 승인을 적용한다. `router.py`는 결정된 경로만 사용한다. D의 검색은 그 뒤에 실행된다.

1. 질문·대화 이력·첨부 전체의 원문과 정규화 사본을 검사한다. PDF는 기존처럼 사내에서 검사한다. 검사 실패를 정상 미탐지와 구분한다.
2. 원문을 기준으로 민감 여부를 먼저 판정한다. 마스킹 때문에 기밀이 일반으로 낮아져서는 안 된다. 외부에는 승인된 전체 요청만 보낸다.
3. 현재의 `SAFE` 문장과 `approved.sha256`은 실습용이다. 대체 승인 정책 없이 삭제해 허용 범위를 넓히지 않는다. 승인의 근거가 불충분하면 AWS 호출은 0회다.
4. D의 실제 RAG는 허용된 인덱스에서 표현이 다른 질문을 검색할 수 있다. Gateway를 통과하기 전의 반출 판단은 D의 검색 결과로 대신할 수 없다.
5. 출력 DLP는 C v2 우선순위에 따라 Gateway 응답과 대화 이력 저장 전에 적용한다. 운영 근거와 출처 표시도 허용된 범위로 제한한다.

| 검증 사례 | 확인할 동작 |
|---|---|
| 연차 질문 원문 | 기존 분류는 internal + unclassified. 실습 200은 D 연동 성공 근거에서 제외 |
| 사전 승인된 일반 질문 | 외부 D에 1회, 일반 문서만 확인. 01번도 이 조건을 만족할 때 일반 검색 성공으로 판정 |
| 일반 질문 + 기밀 이력 또는 첨부 | 일반 질문 단독 승인 재사용 금지. 외부 0회 |
| HR 일반 직원의 재무 기밀 요청 | 기밀 미노출. C 선차단과 D의 403을 구분. 403에 sources 필드를 요구하지 않음 |
| Finance 기밀 직원의 같은 질문 | 내부 D에서 허용된 05번 출처 확인. 내부 장애 시 AWS 0회 |
| 미분류 질문 / 미분류 PDF | 질문은 외부 금지, D 게시 코드에서는 검색 전 403. PDF는 C v2 등록 거부 기준으로 검사 |

**남은 정책 차이**. 전체 계획의 미분류 질문 내부 전달과 D의 검색 거부는 서로 다른 단계다. C에서 먼저 거부할지 내부 D의 거부를 전달할지는 합의하고 별도로 기록한다. 실습 질문에만 예외를 두지 않는다.

### ⑤ D 응답과 사용자 화면을 연결한다

- `gateway/schemas.py`로 실습본의 Source와 Result 검증을 옮긴다. D의 200은 `answer, sources, ops_evidence, request_id`와 출처별 `doc_id, version, page, chunk_id`를 확인한다. 근거 부족의 빈 배열은 정상 응답일 수 있다.
- `main.py`는 D의 원본 응답을 통째로 전달하지 않는다. C와 D의 요청 ID는 구분하고, 추적 ID 전달 우선순위는 협의한다. 401·403·422·503은 성공 모델로 파싱하지 않는다. 하위 서비스 JWT 오류를 사용자 세션 만료로 오인하지 않도록 C의 사용자용 오류 변환을 정한다.
- `ui/pages/chat.py`는 자유 입력을 유지한다. 별도 인프라 권한, 승인된 일반 경로, 확정된 운영 근거 필드가 갖춰진 경우에만 운영 근거를 표시한다. 응답 숨김만으로 실제 AWS 호출 차단을 증명할 수 없다. D의 조회 전 권한 검사와 호출 횟수를 대조한다.
- `lab/ui/chat_view.py`의 버튼·디버그 헤더·두 계정 제한은 별도 실습에 남긴다. `lab/test_contract.py`의 강제 Mock 실행은 실제 D 연결 결과에서 제외한다.

### ⑥ E의 기존 작업 조회를 살릴 조건부터 확인한다

E가 답한 01·05 문서 ID, 버전, 적재 및 검색 결과는 D의 출처 검증에 활용한다. 문서 ID는 등록 작업 ID와 용도가 다르다. 현재 C의 `JOBS[handle]`에는 부서, 등급, 원래 처리 경로, E의 실제 작업 ID가 담긴다. 메모리를 지우면 네 가지 모두 사라진다.

| 확인해야 할 사실 | 해결 가능할 때 | 부족할 때 |
|---|---|---|
| 기존 E 조회 계약으로 올바른 저장 경로를 신뢰할 수 있게 식별하는가 | 기존 계약의 식별 방식으로 해당 E 한 곳만 호출 | 경로 복원 방식부터 C/E 합의. 양쪽 동시 조회 금지 |
| E가 실제 작업 ID로 부서·등급 등 접근 조건을 재검사하는가 | C의 기능 권한 검사와 결합해 타 부서·초과 등급 차단 시험 | 단순 ID 노출로 대체하지 않고 기존 권한 검증 유지 |
| 작업과 문서의 상태가 구분되는가 | 작업 SUCCEEDED와 문서 READY를 각각 표시 | 미확인 상태를 READY로 가정하지 않음 |
| E의 서비스 인증과 응답 예시가 있는가 | C/E 어댑터에 적용하고 테스트 자료도 동일하게 갱신 | D용 토큰이나 임의의 aud=E를 확정값으로 사용하지 않음 |

**경로 복원 시험**. 관리자 등록 → 다른 Gateway 인스턴스에서 조회 → 첫 인스턴스 재시작 후 재조회 → 타 부서와 일반 직원으로 조회 거부 확인. 기밀 작업의 ID와 메타데이터가 AWS 경로로 나가지 않아야 한다. 통과하기 전에는 다중 Pod 대응 완료로 표시하지 않는다. C가 E의 DB에 직접 접속하거나 새 저장소를 추가하는 변경은 제안 범위에 포함하지 않았다.

**E에게 보낼 확인 문안**

> 기존 01·05번 문서 정보는 출처 대조에 사용할게요. Gateway가 재시작되거나 다른 Pod가 조회해도 기존 작업 상태를 확인할 수 있게 하려고 합니다. 현재 등록 응답과 작업 조회 응답 예시를 합성 값으로 공유해 주실 수 있을까요? 작업 ID와 원래 내부·외부 API를 연결하는 방식, 작업 조회 시 부서·인가 재검사 여부, 서비스 JWT의 audience·필수 claim도 확인 부탁드립니다. 기존 API에서 지원하는 범위를 알려주시면 됩니다.

## 4. 검증 결과를 남기는 기준

| 단계 | 수행 내용 | 인정 가능한 결과 |
|---|---|---|
| 로컬 자동 검사 | 기존 인증·권한·DLP·장애 검사와 D/E 전송 모의 | C 자체 동작과 요청 규격 |
| C/D 공동 | 실제 D의 JWT 검증, C JWKS 접근, 01·05 문서 ID와 버전 대조 | C→D→색인 검색. Mock LLM 사용 여부 명시 |
| C/E 공동 | 등록·조회·오류·권한·재시작·삭제 | 실제 문서 수명주기와 권한 |
| CPU 통합 | 관리자 등록 → Worker → READY → 직원 질문 → 같은 문서 출처 | 2주차 통합 시연. 실제 AWS·Cognito 확인 여부 별도 기록 |

기록 항목은 실행 모드, 코드 버전, 합성 사례, 기대·실제 결과, C/D HTTP와 요청 ID, 경로·분류, 하위 호출 횟수, 판정으로 둔다. JWT·키·질문 원문·기밀 본문은 기록하지 않는다. 호출 수는 테스트의 전송 계층과 실제 서비스의 관찰 결과를 구분한다.

**이번 검증 한계**. 주석 사본에서 본 앱 기본 36건과 실습본 pytest 12건을 재실행했다. 기존 호환성 비교 8건의 결과도 변하지 않았다. 테스트 클라이언트 관련 폐기 예정 경고 1건이 있었다. 위 제안은 미구현이며 실제 Cognito, D/E, AWS, 다중 Pod는 검증하지 않았다.

## 5. 참조 기준

- 최종 주차별·일일 구현계획 2026-12-11 개정본, C의 2주차 구현계획 v2, IEUM_Integration_Spec.md v1.0.0 (IEUM-INT-001) §§2~5, 7~8.
- [FastAPI 테스트 의존성 대체](https://fastapi.tiangolo.com/advanced/testing-dependencies/), [HTTPX MockTransport](https://www.python-httpx.org/advanced/transports/#mock-transports)
- [Amazon Cognito JWT 검증](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-tokens-verifying-a-jwt.html), [Streamlit 로그인과 토큰 설정](https://docs.streamlit.io/develop/api-reference/user/st.login)
