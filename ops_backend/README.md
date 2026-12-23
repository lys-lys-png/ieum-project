# IEUM 운영 API · 12/21

E 문서 백엔드와 별도 프로세스다. 기본 모드는 합성 응답만 반환한다. 실제 AWS 계정, 클러스터 및 C/D 서비스와의 연결은 검증 전이다.

## 로컬 확인 (Python 3.12)

ops_backend 안의 전용 가상환경에서 실행한다.

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
python export_contract.py
docker build -t ieum-ops:local .
docker run --rm -i --network none ieum-ops:local python - < smoke.py
```

독립 실행은 OPS_GATEWAY_KEY, OPS_RAG_KEY에 각각 다른 임의의 32바이트 이상 테스트 키를 환경변수로 주입한 뒤 `python -m uvicorn app.main:app --port 8010`을 사용한다. .env.example은 설명용이다. 이미지 내부 포트는 8000이다. GET /health는 기동 상태, GET /ready는 인증 설정 유무만 확인한다. AWS 접근 가능 여부는 별도 확인한다.

## C/D 연동 제안

[OpenAPI](docs/openapi.json)와 [합성 응답](docs/samples.json)을 참고한다. 인증 계약은 협의 전이다. Gateway와 RAG는 각각 전용 키로 짧은 수명의 HS256 JWT를 발급하고 Authorization 헤더로 Bearer 토큰을 전달한다. 문서용 키는 재사용하지 않는다. 사용자 권한을 확인한 서비스만 토큰을 발급해야 한다.

- iss는 gateway 또는 rag, aud는 ieum-ops. sub, iat, exp 필수. role은 admin, scope는 ops:read, resources는 허용 별칭의 문자열 배열이다.
- GET /v1/resources/ec2, /v1/resources/ecs, /v1/resources/rds에 region 및 resource_id를 전달한다. 합성 환경은 ap-northeast-2와 ec2-demo, ecs-demo, rds-demo를 사용한다. ECS는 서비스별 집계만 제공한다.
- GET /v1/metrics는 위 두 필드와 metric을 받는다. window_minutes 5~1440(기본 60), limit 1~288(기본 12). 최근 순 300초 평균으로 10분 초과는 delayed, 비었거나 불완전하면 unknown이다. latest가 null일 수 있다. 기간과 지연 기준은 초기 제안이다.
- 401은 토큰 문제, 403은 권한 범위, 404는 리소스 없음, 422는 입력 오류, 429는 호출 제한, 502/503은 연동·설정 문제다. AWS 원본 오류를 노출하지 않는다.
- 상태 요약은 GET /v1/health/summary에 region과 resource_id를 전달합니다. 진단은 POST /v1/diagnostics에 region, resource_id, resource_type, symptom을 전달합니다. 증상은 high_cpu, task_shortage, low_storage, missing_data입니다.

## A 승인 후 실제 조회

OPS_MODE=live와 OPS_TARGETS JSON을 별도로 주입한다. 예시의 값은 모두 합성이다. 서버 측 목록과 토큰의 허용 범위를 동시에 확인한다.

```json
{"web":{"region":"ap-northeast-2","service":"EC2","dimensions":{"InstanceId":"i-example"}},"api":{"region":"ap-northeast-2","service":"ECS","dimensions":{"ClusterName":"demo","ServiceName":"api"}},"db":{"region":"ap-northeast-2","service":"RDS","dimensions":{"DBInstanceIdentifier":"demo"}}}
```

승인된 읽기 전용 역할에 필요한 작업은 ec2:DescribeInstances, ec2:DescribeInstanceStatus, ecs:DescribeServices, rds:DescribeDBInstances, cloudwatch:GetMetricData다. AWS 리전과 리소스 범위는 A와 확정한다. AWS 키는 이미지에 넣지 않는다. EC2 CPU, ECS CPU 및 메모리, RDS CPU 및 잔여 저장공간만 조회한다. EC2 메모리는 수집 대상에서 제외한다.

## A·C·D 연동 회신

- [서울 리소스 목록 예시](docs/ops-targets.seoul.example.json)는 A가 공유한 ECS 서비스 3개와 RDS를 담는다. 승인 후 파일의 JSON 내용을 `OPS_TARGETS` 환경변수로 전달한다. 토큰 `resources`에는 AWS 이름 대신 JSON의 별칭을 넣는다. EC2 대상은 실제 통합 검증 일정에 확정한다.
- 상태 요약과 진단에서 AWS 읽기 권한이 거부되면 `200`과 `status=unknown`을 반환한다. 실패한 수집 단계는 `evidence[].state=access_denied`로 표시하며, 원본 AWS 오류 메시지는 응답에 포함하지 않는다. 호출자의 토큰 또는 대상 범위 문제는 기존 `401/403`으로 반환한다. 리소스·지표 조회 API의 AWS 권한 오류 응답은 기존 `403`을 유지한다.
- D는 일반 경로의 관리자 요청 중 `include_ops=true`일 때만 진단을 호출하기로 했다. E API는 서비스 토큰과 리소스 권한을 검사한다. D의 라우팅 및 사용자 정책 적용은 D 쪽 연동에서 검증한다.

### 합의 및 검증이 남은 항목

- **A** · 인프라 가동 일정과 EC2 대상, E 운영 API Task Role의 읽기 전용 IAM, 내부 배포 주소. 테스트는 승인된 리소스로 수행한다.
- **B·C** · 내부 HTTPS DNS, 인증서 신뢰와 서비스 공개 범위. C의 관리자 화면은 `unknown`을 판단 불가로 표시한다.
- **C·D·E** · 현행 HS256 계약(`iss=gateway` 또는 `rag`, `aud=ieum-ops`, `scope=ops:read`)과 C의 새 audience·scope 제안, 향후 RS256/JWKS 전환 여부. C의 단건 응답 집계, `ok` 표시값 매핑, `request_id` 전달 규격도 확정이 필요하다.
- **D** · 실제 RAG 호출과 `ops_evidence`의 근거·원인 후보·권장 점검 표시, 인증·입력·타임아웃 오류 처리 통합 검증.

## 검증 범위

CI는 ops_backend 변경과 워크플로 변경에 대해 Python 검사, 테스트, OpenAPI 비교, 이미지 빌드, 컨테이너 기동 및 Trivy HIGH/CRITICAL 검사를 수행하도록 구성했다. 배포 작업은 포함하지 않는다. GitHub 실행 결과는 별도 확인한다.

## 상태 판단 기준

CPU 5분 평균이 연속 3회 85% 이상, RDS 여유 공간 5 GiB 미만, ECS 실행 수가 목표보다 적을 때 warning으로 분류합니다. ECS 목표가 0이면 태스크 부족으로 보지 않습니다. EC2 상태 검사 실패와 명시적 RDS 장애는 critical입니다. 지표 누락, 지연, CPU 관측 구간 불연속은 unknown으로 표시합니다. 임계치는 초기 제안값입니다. candidates는 관측 기반 후보입니다. 진단은 조회만 수행합니다.
