import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import utils.rag as rag

print("片段数:", rag.build_index())
vs = rag.vectorstore
for q in [ "订单号怎么生成的？",
           "订单总额怎么算？",
           "公司食堂几点开门？",
           "怎么报销差旅费？",]:
    print("Q:", q)
    for d, s in vs.similarity_search_with_score(q, k=4):
        print(f"  {s:.3f}  {d.page_content[:40].replace(chr(10), ' ')}")
    print()
