"""Retrieval tool exposed to the existing Task 2 agent."""
import os
from vector_store import GeminiEmbedder, VectorStore, DEFAULT_MODEL

class KnowledgeBase:
    def __init__(self,client,model=DEFAULT_MODEL):
        self.store=VectorStore(GeminiEmbedder(client,model))
        self.threshold=float(os.getenv("RAG_MIN_SCORE","0.52"))
        if not -1<=self.threshold<=1: raise ValueError("Invalid RAG_MIN_SCORE")
    def search(self,query,top_k=4):
        try:
            ranked,hits=self.store.retrieve(query,top_k,self.threshold)
            return {"ok":True,"query":query,"found":bool(hits),"threshold":self.threshold,
                    "top_score":ranked[0]["similarity"] if ranked else None,
                    "results":hits,
                    "rejected":[{"id":r["id"],"source":r["source"],"similarity":r["similarity"]} for r in ranked if r not in hits],
                    "message":"استخدم الأجزاء المترابطة فقط. إذا لم تجب فعلياً عن السؤال، اعترف بعدم توفر المعلومة." if hits
                              else "المعلومة غير متوفرة بدرجة تشابه كافية؛ اعرض التحويل لموظف دون تنفيذ التحويل قبل طلب العميل."}
        except Exception as exc:
            print("RAG error:",type(exc).__name__,flush=True)
            return {"ok":False,"found":False,"query":query,"results":[],
                    "error":"تعذر البحث في قاعدة المعرفة. تحقق من مفتاح Gemini والحصة والفهرس. لا تخمّن."}
