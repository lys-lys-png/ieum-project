# SafeDesk B starter-kit (학습용)

- 실제 팀 repo와 분리된 스테이징 파일이다. `k8s/`는 합의 후 팀 repo에 병합한다. 기존 파일을 덮지 않는다.
- `REPLACE_`가 하나라도 남은 활성 YAML/requirements/Dockerfile은 실행하지 않는다. 버전과 digest, 모델 파일은 승인 받은 실제 값으로 바꾼다. 예제는 app/data/monitoring이라는 **프로젝트 전용** namespace를 가정한다. 공용 K8s에서 이름이 이미 사용 중이면 전체 참조를 관리자 배정명으로 일괄 변경하거나 이 키트를 적용하지 않는다.
- 내부 정책은 기본 deny와 CPU 내부 경로만 정의한다. 실제 승인 일반 질문의 AWS/Cognito 경로, monitoring 접근, TLS/서비스 인증, 실제 DNS label은 팀 계약에 따라 추가해야 한다. 기밀 서비스 외부 egress를 추가하지 않는다. 적용 전 허용/차단 테스트를 별도로 실행한다.
- CPU Embedding은 CPU용 승인된 의존성/로컬 모델 가중치가 필요하다. 문서/질의 prefix, 정규화, 차원은 D/E 합의. 모델 파일을 Git에 넣지 않는다. 제공된 API는 합성 실습의 제한된 OpenAI 호환 형태이며 실제 D/E 계약과 비교한다.
- `templates/`는 해당 날짜에만 복사·수정한다. 실제 앱 health/port/Secret/worker 실행 및 migration은 팀원이 제공해야 한다.
- 본 키트는 클러스터에서 실제 실행되지 않았다. 문법 및 파일 구조를 검토했으며 현장 dry-run/health/통신/데이터 테스트가 필수다.


## V3 변경
- CPU overlay는 Day 1에 data만 포함한다. 16~18일에 **검증된** model-mock, embedding, apps, policies를 가이드대로 추가한다. 미완성 파일은 적용하지 않는다.
- `tools/check-render.sh`는 렌더링/placeholder/Secret 객체 확인용이며 실제 서버 검증은 아니다. 팀 저장소에 필요한 파일만 병합한다.
- `fallback-compose`는 K8s 권한 확보가 늦을 때 전용 승인 서버에서 합성 테스트만 진행하기 위한 선택지. Docker socket은 사실상 호스트 관리자 권한이므로 공유 환경에서 무단 사용 금지. `down -v` 금지.
- MinIO Community 배포 방식 변경으로 사전 빌드 이미지가 항상 제공된다고 가정하지 않는다. 관리자 승인 registry의 검증된 이미지 또는 승인된 source build 필요. 최신 upstream 확인: https://github.com/minio/minio .
- 운영 환경에 바로 쓰는 제품이 아니다. TLS·인증, secret 관리, backup 및 실제 CNI 테스트가 필수다.
