# ieum-project
Team IEUM - Cloud Infrastructure Project

## C · Security Gateway 및 Streamlit

[HR 일반 검색 시연용 PDF 3종, 질문, 승인 목록과 배포 방법](demo/hr/README.md)

[대안 ⑤ 팀별 전달 사항과 배포 순서](docs/c/option5.md) · 보안채팅과 근거 전달은 단계적으로 활성화합니다. AWS 운영 조회에는 관리자 권한과 별도 승인이 필요합니다.

문서 업로드·상태·삭제는 관리자 UI에서 Gateway를 거쳐 E로 전달합니다.
H200 통합 시험에서는 아래 순서로 기능을 켭니다. 각 패치는 B의 오버레이에 복사해 Kustomize `patches`에 등록합니다. UI와 Gateway는 같은 수정 버전으로 빌드합니다.

1. E `e9d6497`에는 [HS256 패치](kubernetes/gateway-document-hs256.patch.yaml)를 사용합니다. 기존 볼륨의 `/run/ieum/keys/e-secret`에 E의 `GATEWAY_SECRET`과 동일한 전용 키를 넣습니다. D 인증은 RS256을 유지합니다. Gateway의 `/ready`와 실제 PDF 등록 → 작업 조회 → READY를 각각 확인합니다. QUEUED는 정상 대기 상태입니다.
2. [전용 테이블](docs/c/option5-contract.sql)과 런타임 권한, Gateway ↔ PostgreSQL 5432 통신을 확인합니다. app 네임스페이스의 `ieum-gateway-chat` Secret에 `dsn` 키를 준비하고 [보안채팅 패치](kubernetes/gateway-chat.patch.yaml)를 추가합니다. UID 10001에서 파일을 읽을 수 있도록 기존 fsGroup 설정을 유지합니다. 이 단계에서는 `CHAT_REFERENCES_ENABLED=false`로 내부 H200 답변과 출처를 먼저 확인합니다.
3. 외부 RAG가 `POST /rag/evidence/resolve`를 받고 승인된 일반 질문으로 출처를 반환하는지 확인합니다. `AWS_RAG_URL`과 `APPROVED_QUESTIONS_FILE`을 설정하고 `CHAT_RESOLVE_PATH=/rag/evidence/resolve`, `CHAT_REFERENCES_ENABLED=true`를 함께 적용합니다. 새 대화에서 근거 선택 → 동의 → 내부 답변을 확인합니다. 서버 설정을 바꾸기 전에 활성 대화를 종료합니다.

[현재 계약과 배포 점검표](docs/contract.md)를 먼저 확인하세요.

Python 3.12 가상환경에서 저장소 루트를 기준으로 실행합니다.

```sh
python -m pip install -r requirements.txt
python -m pytest -q
python -m uvicorn gateway.main:production --factory --no-access-log
# 별도 터미널에서 실행
python -m ui.start
```

환경변수는 gateway/.env.example 및 ui/.env.example을 참고해 프로세스에 주입합니다.
UI는 `ui/.env.example`에 있는 OIDC 환경변수 다섯 개가 주입되면 시작할 때 제한된 권한의 임시 설정 파일을 만듭니다. OIDC 변수를 하나도 주입하지 않으면 기존 `ui/secrets.example.toml` 방식으로 실행할 수 있습니다. 일부만 주입하면 누락된 키 이름을 표시하고 시작을 중단합니다.

Kubernetes에서는 [Secret 예제](kubernetes/streamlit-oidc-secret.example.yaml)를 복사해 실제 값을 배포 환경에서 채우고, [배포 패치](kubernetes/streamlit-oidc-envfrom.patch.yaml)를 UI 오버레이의 `patches`에 등록합니다. 실제 비밀값은 Git에 올리지 않습니다. 환경변수 인증을 지원하는 UI 이미지와 함께 오버레이를 적용합니다.

공개 통합 테스트의 `COGNITO_REDIRECT_URI`는 배포 패치에 `https://4ieum.cloud/oauth2callback`으로 설정돼 있습니다. Cognito 앱 클라이언트의 허용 콜백에도 같은 주소를 등록한 뒤 `https://4ieum.cloud`에서 로그인을 시작합니다. 배포 패치를 적용하면 UI Deployment가 새 설정으로 롤아웃됩니다.
자동화 테스트에서는 사용자 서명 키 조회와 D/E HTTP 전송을 대체합니다.

문서 API의 RS256 전환 순서와 [Gateway 배포 패치](kubernetes/gateway-document-rs256.patch.yaml) 적용 조건은 [문서 API 배포 절차](docs/contract.md#문서-api-배포-절차)에 정리했습니다.
