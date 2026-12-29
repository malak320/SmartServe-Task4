"""Offline tests use synthetic vectors only, never a fake embedding backend in the app."""
import tempfile, unittest, json, shutil
from pathlib import Path
import numpy as np
from ingestion import collect_chunks, split_text, KNOWLEDGE_DIR, CHUNK_SIZE
from vector_store import VectorStore, index_stats, normalized
from agent import ground_response
from tools import Tools, declarations

class FixtureEmbedder:
    """Synthetic coordinates to verify FAISS ordering, persistence, and caching."""
    signature="fixture-test-only:3"
    def __init__(self): self.doc_count=0
    def embed(self,texts,query=False):
        if not query: self.doc_count+=len(texts)
        def vec(s):
            if "استرداد" in s: return [1.,0.,0.]
            if "ضمان" in s: return [0.,1.,0.]
            return [0.,0.,1.]
        return normalized([vec(x) for x in texts])

class RagTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)
        self.folder=self.path/"knowledge"; self.folder.mkdir()
        self.embedder=FixtureEmbedder()
        self.db=self.path/"index.db"
        self.store=VectorStore(self.embedder,self.folder,self.db)
        (self.folder/"refund.md").write_text("# سياسة الاسترداد\nدليل استرداد المبلغ",encoding="utf8")
        (self.folder/"warranty.txt").write_text("## سياسة ضمان\nضمان الموقع",encoding="utf8")
    def tearDown(self): self.temp.cleanup()
    def test_real_documents_parse(self):
        chunks=collect_chunks()
        self.assertEqual(len({c["source"] for c in chunks}),5)
        self.assertGreaterEqual(len(chunks),15)
        self.assertTrue(all(len(c["text"])<=CHUNK_SIZE for c in chunks))
        pdf=[c for c in chunks if c["source"].endswith(".pdf")]
        self.assertTrue(all(c["page"]==1 for c in pdf))
        self.assertTrue(any("50%" in c["text"] and "12" in c["text"] for c in pdf))
        self.assertTrue(any("30 يوماً" in c["text"] for c in chunks))
    def test_chunk_overlap_and_long_token(self):
        pieces=list(split_text(" ".join("كلمة"+str(i) for i in range(400))))
        self.assertGreater(len(pieces),1)
        self.assertTrue(all(len(p)<=700 for p in pieces))
        self.assertGreater(len(list(split_text("x"*1900))),1)
    def test_faiss_index_persists_and_searches(self):
        out=self.store.ensure()
        self.assertEqual(out["new_embeddings"],2)
        self.assertEqual(index_stats(self.db),{"files":2,"chunks":2})
        # Reopen using a new store instance.
        ranked,hits=VectorStore(self.embedder,self.folder,self.db).retrieve("استرداد",2,0.55)
        self.assertEqual(hits[0]["source"],"refund.md")
        self.assertAlmostEqual(hits[0]["similarity"],1.0)
        self.assertEqual(len(hits),1)
        self.assertEqual(self.embedder.doc_count,2)
    def test_low_similarity(self):
        _,hits=self.store.retrieve("غير معروف",4,0.55)
        self.assertEqual(hits,[])
    def test_incremental_index_and_deleted_document(self):
        self.store.ensure()
        (self.folder/"more.txt").write_text("معلومات جديدة",encoding="utf8")
        self.assertEqual(self.store.ensure(force=True)["new_embeddings"],1)
        self.assertEqual(self.embedder.doc_count,3)
        (self.folder/"refund.md").unlink()
        self.assertEqual(self.store.ensure(force=True)["chunks"],2)
        self.assertFalse(self.store.retrieve("استرداد",4,0.5)[1])
        self.assertEqual(self.embedder.doc_count,3)
    def test_schema_excludes_staff(self):
        names={d["name"] for d in declarations()}
        self.assertIn("search_knowledge_base",names)
        self.assertNotIn("update_order_status",names)
    def test_sources_and_unknown_ids(self):
        chunk={"id":"KB-12345","title":"سياسة الإلغاء","section":"صفحة 1","page":1,"source":"a.pdf","text":"50%","similarity":0.9}
        results=[("search_knowledge_base",{"ok":True,"results":[chunk]})]
        out=ground_response("الاسترداد 50% [[KB-12345]]","كم الاسترداد؟",results)
        self.assertIn("سياسة الإلغاء",out)
        self.assertIn("50%",out)
        self.assertNotIn("[[KB-",out)
        wrong=ground_response("100% [[KB-unknown]]","كم الاسترداد؟",results)
        self.assertNotIn("100%",wrong)
        self.assertIn("لم أتمكن",wrong)
    def test_no_evidence_preserves_live_confirmation(self):
        res=[("search_knowledge_base",{"ok":True,"results":[]}),("book_appointment",{"ok":True,"confirmation_required":True})]
        ans=ground_response("invented policy","بدي أحجز",res)
        self.assertNotIn("invented",ans)
        self.assertIn("زر التأكيد",ans)
        self.assertIn("موظف",ans)
    def test_tool_dispatch_logs_retrieval(self):
        class Dummy:
            def search(self,query,top_k): return {"ok":True,"query":query,"results":[],"found":False}
        t=Tools(1,knowledge=Dummy())
        out=t.call("search_knowledge_base",{"query":"ضمان الموقع","top_k":4})
        self.assertFalse(out["found"])
        self.assertEqual(t.logs[-1]["tool"],"search_knowledge_base")

if __name__=="__main__": unittest.main(verbosity=2)
