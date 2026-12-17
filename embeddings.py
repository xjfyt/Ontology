"""向量化封装：调用远程 embeddings 接口（OpenAI 风格 /embeddings）。
区分'查询'与'文档'（部分 bge 系列查询需加指令前缀，bge-m3 默认不需要）。
"""
import requests
import config

_dim = None


def _post(texts):
    resp = requests.post(
        config.EMBED_BASE_URL,
        headers={
            "Authorization": f"Bearer {config.EMBED_API_KEY}",
            "Content-Type": "application/json",
        },
        json={"model": config.EMBED_MODEL, "input": texts},
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()["data"]
    data.sort(key=lambda d: d["index"])  # 接口按 index 标注顺序，保险起见显式排序
    return [d["embedding"] for d in data]


def embed(texts, is_query=False, batch_size=16):
    """返回 list[list[float]]。按 batch_size 分批调用，避免单次请求过大。"""
    if isinstance(texts, str):
        texts = [texts]
    if is_query and config.QUERY_INSTRUCTION:
        texts = [config.QUERY_INSTRUCTION + t for t in texts]
    vecs = []
    for i in range(0, len(texts), batch_size):
        vecs.extend(_post(texts[i:i + batch_size]))
    return vecs


def dim():
    global _dim
    if _dim is None:
        _dim = len(embed(["维度探测"])[0])
    return _dim
