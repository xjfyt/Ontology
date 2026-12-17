"""把本体和【抽取出的】实例数据灌进 DozerDB / Neo4j。
数据来自 data/extracted/（由 extract.py 生成）。

做四件事：约束 / 本体元图 / 实例(实体+关系) / 文件节点(Document + ABOUT 挂载)。
运行：python setup_neo4j.py
"""
import json
import os
import yaml
from neo4j import GraphDatabase
import config

BASE = config.BASE_DIR
EXTRACTED = os.path.join(BASE, "data", "extracted")


def load_files():
    with open(os.path.join(BASE, "ontology.yaml"), encoding="utf-8") as f:
        onto = yaml.safe_load(f)
    def rd(n):
        with open(os.path.join(EXTRACTED, n), encoding="utf-8") as f:
            return json.load(f)
    return onto, rd("entities.json"), rd("relationships.json"), rd("documents.json")


def create_constraints(session, onto):
    print("\n[1/4] 约束（唯一性）")
    # 注：属性存在性约束（REQUIRE ... IS NOT NULL）是企业版特性。部分社区版内核
    # 对不支持的约束不是"干净报错"，而是提交到事务日志后才在 store 层失败，
    # 会把整个数据库拖入 critical error（需要 DROP/CREATE 才能恢复）。
    # 这里只建唯一性约束（社区版支持），必填属性的校验交给 validate.py 离线把关。
    for cls, spec in onto["classes"].items():
        session.run(f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:`{cls}`) REQUIRE n.uid IS UNIQUE")
    print("    完成")


def build_meta(session, onto):
    print("\n[2/4] 本体元图（OntologyClass / OntologyRelation）")
    for cls, spec in onto["classes"].items():
        session.run("MERGE (c:OntologyClass {name:$n}) SET c.domain=$d, c.required=$r",
                    n=cls, d=spec.get("domain"), r=spec.get("required", []))
    for rt, spec in onto["relationships"].items():
        tgt = spec["target"]
        session.run("MERGE (r:OntologyRelation {name:$n}) SET r.source=$s, r.target=$t",
                    n=rt, s=spec["source"], t=tgt if isinstance(tgt, list) else [tgt])
    print("    完成")


def load_instances(session, onto, ents, rels):
    print("\n[3/4] 实例：实体 + 关系")
    valid_c, valid_r = set(onto["classes"]), set(onto["relationships"])
    for e in ents:
        assert e["class"] in valid_c
        props = dict(e["props"]); props["uid"] = e["uid"]
        session.run(f"MERGE (n:`{e['class']}` {{uid:$uid}}) SET n += $props",
                    uid=e["uid"], props=props)
    for r in rels:
        assert r["type"] in valid_r
        session.run(f"MATCH (a {{uid:$f}}),(b {{uid:$t}}) MERGE (a)-[:`{r['type']}`]->(b)",
                    f=r["from"], t=r["to"])
    print(f"    {len(ents)} 实体 / {len(rels)} 关系")


def load_documents(session, docs):
    """文件节点：Document 节点 + ABOUT 挂到本文抽出的所有实体。正文不进图（去 Milvus）。"""
    print("\n[4/4] 文件节点（挂载到图）")
    for d in docs:
        session.run("MERGE (doc:Document {uid:$uid}) "
                    "SET doc.title=$title, doc.doc_type=$dt, doc.source_file=$sf",
                    uid=d["uid"], title=d["title"], dt=d.get("doc_type", "markdown"),
                    sf=d.get("source_file", ""))
        for a in d.get("about", []):
            session.run("MATCH (doc:Document {uid:$uid}),(t {uid:$a}) MERGE (doc)-[:ABOUT]->(t)",
                        uid=d["uid"], a=a)
    print(f"    {len(docs)} 个文件节点")


def main():
    onto, ents, rels, docs = load_files()
    driver = GraphDatabase.driver(config.NEO4J_URI, auth=(config.NEO4J_USER, config.NEO4J_PASSWORD))
    with driver.session(database=config.NEO4J_DATABASE) as s:
        create_constraints(s, onto)
        build_meta(s, onto)
        load_instances(s, onto, ents, rels)
        load_documents(s, docs)
    driver.close()
    print("\n✓ Neo4j / DozerDB 灌库完成")


if __name__ == "__main__":
    main()
