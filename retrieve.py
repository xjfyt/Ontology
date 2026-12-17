"""混合检索核心。

  - 向量召回（Milvus）：按语义找最相关的文档切片，拿到它们的 doc_uid
  - 图谱锚定（Neo4j）：① 命中切片的 Document -[:ABOUT]-> 实体 作为锚点
                      ② 关键词锚定：问题里出现的实体名直接定位
  - 从锚点向外扩一跳拿结构化事实，和文档切片一起组成上下文（可选交给 LLM）
"""
from neo4j import GraphDatabase
from pymilvus import MilvusClient
import config
import embeddings

_driver = None
_milvus = None


def neo4j():
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(
            config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
    return _driver


def milvus():
    global _milvus
    if _milvus is None:
        _milvus = MilvusClient(uri=config.MILVUS_URI, user=config.MILVUS_USER,
                                password=config.MILVUS_PASSWORD, db_name=config.MILVUS_DATABASE)
    return _milvus


def vector_search(question, k=None):
    k = k or config.TOP_K
    qv = embeddings.embed(question, is_query=True)
    res = milvus().search(
        config.MILVUS_COLLECTION, data=qv, limit=k,
        output_fields=["doc_uid", "title", "text"],
        search_params={"metric_type": "COSINE"})
    out = []
    for h in res[0]:
        e = h["entity"]
        out.append({"doc_uid": e["doc_uid"], "title": e["title"],
                    "text": e["text"], "score": round(float(h["distance"]), 3)})
    return out


def _named_nodes(session):
    rows = session.run("MATCH (n) WHERE n.name IS NOT NULL OR n.title IS NOT NULL "
                       "RETURN n.uid AS uid, coalesce(n.name,n.title) AS disp")
    return [(r["uid"], r["disp"]) for r in rows]


def keyword_anchor(session, question):
    return [u for u, disp in _named_nodes(session) if disp and disp in question]


def doc_anchor(session, doc_uids):
    """命中的文档 -> 它挂载(ABOUT)的实体，作为图谱锚点。"""
    if not doc_uids:
        return []
    rows = session.run("MATCH (d:Document)-[:ABOUT]->(e) WHERE d.uid IN $ids "
                       "RETURN DISTINCT e.uid AS uid", ids=doc_uids)
    return [r["uid"] for r in rows]


def expand(session, uids):
    if not uids:
        return []
    rows = session.run(
        "UNWIND $uids AS u MATCH (n {uid:u})-[r]-(m) "
        "RETURN coalesce(n.name,n.title,n.version,n.uid) AS a, type(r) AS rel, "
        "startNode(r).uid = n.uid AS outgoing, "
        "coalesce(m.name,m.title,m.version,m.uid) AS b", uids=uids)
    facts, seen = [], set()
    for r in rows:
        line = (f"{r['a']} —{r['rel']}→ {r['b']}" if r["outgoing"]
                else f"{r['b']} —{r['rel']}→ {r['a']}")
        if line not in seen:
            seen.add(line); facts.append(line)
    return facts


def run_cypher(query, **params):
    with neo4j().session(database=config.NEO4J_DATABASE) as s:
        return [r.data() for r in s.run(query, **params)]


def hybrid_retrieve(question):
    hits = vector_search(question)
    with neo4j().session(database=config.NEO4J_DATABASE) as s:
        anchors = set(keyword_anchor(s, question))
        anchors.update(doc_anchor(s, [h["doc_uid"] for h in hits]))
        facts = expand(s, list(anchors))
    return {"doc_hits": hits, "graph_facts": facts}


def format_context(result):
    parts = []
    if result["graph_facts"]:
        parts.append("【图谱事实】\n" + "\n".join("- " + f for f in result["graph_facts"]))
    if result["doc_hits"]:
        parts.append("【相关文档片段】\n" + "\n\n".join(
            f"- 《{h['title']}》(相似度 {h['score']})\n  {h['text']}" for h in result["doc_hits"]))
    return "\n\n".join(parts)


def close():
    if _driver:
        _driver.close()
