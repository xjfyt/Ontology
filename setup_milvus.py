"""把【抽取产物里】每篇文档的切片向量化后写入 Milvus。
每条向量带 doc_uid，指回 Neo4j 里的 Document 节点 -> 顺着 ABOUT 就能跳到相关实体。

运行：python setup_milvus.py
"""
import json
import os
from pymilvus import MilvusClient, DataType
import config
import embeddings

BASE = config.BASE_DIR
EXTRACTED = os.path.join(BASE, "data", "extracted")


def main():
    with open(os.path.join(EXTRACTED, "documents.json"), encoding="utf-8") as f:
        docs = json.load(f)

    dim = embeddings.dim()
    client = MilvusClient(uri=config.MILVUS_URI, user=config.MILVUS_USER,
                           password=config.MILVUS_PASSWORD, db_name=config.MILVUS_DATABASE)
    coll = config.MILVUS_COLLECTION

    if client.has_collection(coll):
        print(f"[milvus] 删除已存在集合 {coll}")
        client.drop_collection(coll)

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("chunk_id", DataType.VARCHAR, is_primary=True, max_length=160)
    schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=dim)
    schema.add_field("doc_uid", DataType.VARCHAR, max_length=128)
    schema.add_field("title", DataType.VARCHAR, max_length=512)
    schema.add_field("text", DataType.VARCHAR, max_length=8192)

    idx = client.prepare_index_params()
    idx.add_index(field_name="embedding", index_type="FLAT", metric_type="COSINE")
    client.create_collection(coll, schema=schema, index_params=idx)
    print(f"[milvus] 创建集合 {coll}（维度 {dim}）")

    rows = []
    for d in docs:
        chunks = d.get("chunks", [])
        vecs = embeddings.embed(chunks, is_query=False) if chunks else []
        for i, (c, v) in enumerate(zip(chunks, vecs)):
            rows.append({"chunk_id": f"{d['uid']}#{i}", "embedding": v,
                         "doc_uid": d["uid"], "title": d["title"], "text": c})
    client.insert(coll, data=rows)
    client.load_collection(coll)
    print(f"✓ Milvus 写入完成，共 {len(rows)} 个文档切片向量")


if __name__ == "__main__":
    main()
