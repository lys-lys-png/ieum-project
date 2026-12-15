from prometheus_client import Counter, Histogram

RAG_REQUESTS = Counter(
    "ieum_rag_requests_total",
    "Total RAG requests by route_mode and status",
    ["route_mode", "status"],
)
RAG_LATENCY = Histogram(
    "ieum_rag_latency_seconds",
    "RAG processing latency in seconds",
    ["route_mode", "stage"],
)
RAG_RETRIEVED_CHUNKS = Histogram(
    "ieum_rag_retrieved_chunks",
    "Number of valid retrieved chunks per query",
    ["route_mode"],
)
