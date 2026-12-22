# IEUM AI (`ieum`) — RAG Backend (Role D: 이재준)

브랜치: `role/d-ai-rag`

## 1. 로컬 및 타 PC 실행 방법
```bash
git clone [https://github.com/lys-lys-png/ieum-project.git](https://github.com/lys-lys-png/ieum-project.git)
cd ieum-project
git checkout -t origin/role/d-ai-rag

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

docker rm -f ieum-pgvector 2>/dev/null || true
docker run -d --name ieum-pgvector \
  -e POSTGRES_USER=rag_user -e POSTGRES_PASSWORD=rag_password -e POSTGRES_DB=ieum_db \
  -p 5432:5432 -v "$(pwd)/init.sql:/docker-entrypoint-initdb.d/init.sql" \
  pgvector/pgvector:pg16
until docker exec ieum-pgvector pg_isready -U rag_user -d ieum_db; do sleep 1; done

pytest -v
uvicorn rag.main:app --reload --port 8000
```

## 2. 주차별 검증 도구 실행
```bash
# [2주차] 고정 평가 세트 6종 실행 (서버 기동 상태에서 실행)
python eval/run_eval.py

# [2주차] Docker 배포 이미지 빌드 (non-root, port 8000)
docker build -t ieum-rag:mvp .

# [3주차] H200 vLLM + 내부 Embedding 스모크 테스트 (12/28 주소 수령 후)
VLLM_BASE_URL="[http://llm.app.svc.cluster.local:8000/v1](http://llm.app.svc.cluster.local:8000/v1)" \
VLLM_MODEL_ID="safedesk-local" \
VLLM_API_KEY="<B에게 받은 api-key>" \
EMBEDDING_BASE_URL="[http://embedding.app.svc.cluster.local:8000/v1](http://embedding.app.svc.cluster.local:8000/v1)" \
EMBEDDING_MODEL_ID="intfloat/multilingual-e5-small" \
EMBEDDING_DIM=384 \
python scripts/smoke_model.py

# [4주차] 분리 부하 테스트 및 최종 리포트 생성
TEST_ROUTE=general locust -f load/locust_rag.py --headless -u 5 -r 1 -t 30s --host http://localhost:8000 --csv=load/results
python scripts/generate_final_report.py
```

## 3. 주요 엔드포인트
- `GET /health` : 컨테이너 Liveness 프로브 및 `X-Request-ID` 전파
- `GET /ready` : `pgvector` DB 연결 및 임베딩 계약 일치 확인
- `GET /metrics` : Prometheus 비민감 메트릭 (관리망 전용)
- `POST /chat` : ACL 선필터 RAG 질의응답 및 출처 반환
- `GET /ops/summary` : 관리자 전용 AWS 읽기 전용 상태 요약 (일반 경로 전용)

## 4. 검증 현황
- [x] 1~4주차 독립 구현·검증 완료 (`pytest` 17/17, 고정 평가 6종, Docker MVP, H200 스모크, Locust)
- [x] E(`role/e-aws-sre`) `001.sql` 및 `test_rag_contract` 검색 SQL 규격 일치 확인
- [x] B(`role/b-onprem-gpu`) K8s `rag.yaml` · `VLLM_API_KEY` · `stream=False` 규격 반영
- [ ] A(`role/a-cloud-dr`) · C(`role/c-app-security`) 브랜치 푸시 후 실연동 대조
## B 환경 임시 빌드 (ECR 구축 전, 커밋 기준 재현 빌드)
```bash
sha=$(git rev-parse HEAD)
image=ieum-rag:$sha
docker build --label org.opencontainers.image.revision=$sha -t "$image" .
docker image inspect "$image" --format '{{.Id}}'
```
- B K8s(`k8s/base/apps/rag.yaml`): 포트 `8000`, `startupProbe: /health`, `readinessProbe: /ready`, Secret `rag-runtime`
- E 실데이터 E5 규격: `intfloat/multilingual-e5-small` (revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, 384차원, L2 정규화, `query: ` 접두어, `cosine` `<=>`)

- 확정 도메인: `4ieum.cloud` (내부 ALB: `https://api.4ieum.cloud` -> D 포트 `8000`, 헬스체크 `GET /health`)
