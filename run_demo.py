"""端到端演示。运行前依次跑：extract.py -> validate.py -> setup_neo4j.py -> setup_milvus.py。

运行：python run_demo.py
"""
import retrieve
import llm


def section(title):
    print("\n" + "=" * 66 + f"\n{title}\n" + "=" * 66)


def demo_graph():
    """A. 纯图谱多跳：展示跨域桥接关系能回答的问题（向量库做不到）。"""
    section("A. 纯图谱多跳查询（跨域桥接）")

    print("\nQ1: 采购了'搭载 ARM Cortex-A53 芯片'产品的客户有哪些？")
    print("    （供应商→元件→产品→采购→客户，一条 4 跳跨域链路）")
    rows = retrieve.run_cypher(
        "MATCH (c:Component)-[:USED_IN]->(p:Product)"
        "<-[:OF_PRODUCT]-(:Purchase)<-[:PLACED]-(cust:Customer) "
        "WHERE c.name CONTAINS $cname "
        "RETURN DISTINCT cust.name AS 客户, p.name AS 产品", cname="Cortex-A53")
    for r in rows:
        print("   ->", r)

    print("\nQ2: 智能网关 G200 有哪些功能？分别谁开发、在哪个版本发布？")
    rows = retrieve.run_cypher(
        "MATCH (p:Product)<-[:BELONGS_TO]-(f:Feature) WHERE p.name CONTAINS $pname "
        "OPTIONAL MATCH (e:Employee)-[:DEVELOPED]->(f) "
        "OPTIONAL MATCH (f)-[:RELEASED_IN]->(rel:Release) "
        "RETURN f.name AS 功能, e.name AS 开发者, rel.version AS 发布版本", pname="G200")
    for r in rows:
        print("   ->", r)


def demo_hybrid():
    """B. 混合检索问答：语义向量召回 + 图谱事实锚定，融合后（可选）交给 LLM。"""
    section("B. 混合检索问答（向量 + 图谱）")
    questions = [
        "有没有省电、续航长的产品？",                 # 纯语义，命中低功耗白皮书
        "华东制造集团买了什么？合同有什么特别条款？",   # 语义(合同) + 图谱(采购链路)
        "支持工业通信协议的网关是哪款？",             # 语义命中 Modbus/G200
    ]
    has_llm = llm.available()
    for q in questions:
        print(f"\n问题：{q}")
        result = retrieve.hybrid_retrieve(q)
        ctx = retrieve.format_context(result)
        print(ctx if ctx else "（无召回）")
        if has_llm:
            print("\n[LLM 答案] " + llm.generate_answer(q, ctx))
        print("-" * 66)
    if not has_llm:
        print("\n（未配置 LLM，只展示检索到的上下文。设置 LLM_BASE_URL + LLM_MODEL 即可生成自然语言答案。）")


if __name__ == "__main__":
    try:
        demo_graph()
        demo_hybrid()
    finally:
        retrieve.close()
