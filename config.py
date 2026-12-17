"""读取 config.yaml，暴露成模块级常量。其他模块照常用 config.NEO4J_URI 等。"""
import os
import yaml

_BASE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_BASE, "config.yaml"), encoding="utf-8") as f:
    _c = yaml.safe_load(f)

# ---- DozerDB / Neo4j ----
NEO4J_URI      = _c["neo4j"]["uri"]
NEO4J_USER     = _c["neo4j"]["user"]
NEO4J_PASSWORD = _c["neo4j"]["password"]
NEO4J_DATABASE = _c["neo4j"]["database"]

# ---- Milvus ----
MILVUS_URI        = _c["milvus"]["uri"]
MILVUS_COLLECTION = _c["milvus"]["collection"]
MILVUS_USER       = _c["milvus"].get("user", "")
MILVUS_PASSWORD   = _c["milvus"].get("password", "")
MILVUS_DATABASE   = _c["milvus"].get("database", "")

# ---- 向量模型（远程 embeddings 接口）----
EMBED_BASE_URL    = _c["embedding"]["base_url"]
EMBED_API_KEY     = _c["embedding"].get("api_key", "")
EMBED_MODEL       = _c["embedding"]["model"]
QUERY_INSTRUCTION = _c["embedding"].get("query_instruction", "")

# ---- 可选 LLM ----
LLM_BASE_URL = _c["llm"].get("base_url", "")
LLM_API_KEY  = _c["llm"].get("api_key", "")
LLM_MODEL    = _c["llm"].get("model", "")

# ---- 检索 ----
TOP_K = int(_c["retrieval"].get("top_k", 3))

BASE_DIR = _BASE
