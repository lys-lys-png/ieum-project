# IEUM CPU integration smoke environment

Private synthetic-data integration environment.

## Services
- B: PostgreSQL, MinIO, CPU E5, Mock LLM
- C: Gateway and Streamlit
- D: RAG with Gateway JWKS authentication
- E: Document API and manual Worker

## Prerequisites
- Revision-pinned images built and loaded into Minikube
- Existing database migration and least-privilege accounts
- Existing database runtime Secrets
- Locally provisioned Gateway authentication keys
- Cognito runtime ConfigMap
- E5 ONNX model files provisioned in document-e5 PVC

Secret values, model weights and PDF contents are not committed.

## Validated scope
Synthetic PDF registration, indexing, 384-dimensional vector
search, Mock LLM, department ACL, Gateway service JWT,
internal JWKS connectivity and UI health.

Actual Cognito login, public HTTPS ingress, external AWS routes,
continuous Worker, production credentials and MinIO document
storage integration remain separate tasks.
