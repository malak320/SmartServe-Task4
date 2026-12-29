"""Persistent FAISS cosine index with SQLite storage for vectors and provenance."""
import hashlib, json, os, sqlite3, threading
from contextlib import closing
from pathlib import Path
import numpy as np
import faiss
from ingestion import ROOT, KNOWLEDGE_DIR, collect_chunks

DEFAULT_MODEL="gemini-embedding-001"
DIM=768
STORE_PATH=ROOT/".rag_index"/"knowledge.sqlite"
LOCK=threading.RLock()

def normalized(values):
    a=np.ascontiguousarray(values,dtype=np.float32)
    if a.ndim!=2 or a.shape[1]<1 or not np.isfinite(a).all():
        raise ValueError("Invalid embedding matrix")
    norms=np.linalg.norm(a,axis=1)
    if np.any(norms<=0): raise ValueError("Zero embedding")
    faiss.normalize_L2(a)
    return a

class GeminiEmbedder:
    def __init__(self,client,model=DEFAULT_MODEL):
        self.client=client; self.model=model
        self.signature=f"{model}:{DIM}:retrieval-v1"
    def embed(self,texts,query=False):
        from google.genai import types
        # Embeddings 1 supports a separate task type for document/query.
        if self.model.removeprefix("models/")!="gemini-embedding-001":
            raise ValueError("This project is configured for gemini-embedding-001")
        response=self.client.models.embed_content(
            model=self.model,contents=texts,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
                output_dimensionality=DIM))
        arr=np.asarray([e.values for e in response.embeddings],dtype=np.float32)
        if arr.shape!=(len(texts),DIM): raise ValueError("Unexpected embedding response shape")
        return normalized(arr)

class VectorStore:
    def __init__(self,embedder,folder=KNOWLEDGE_DIR,path=STORE_PATH):
        self.embedder=embedder; self.folder=Path(folder); self.path=Path(path)
    def connect(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        c=sqlite3.connect(self.path,timeout=20); c.row_factory=sqlite3.Row
        c.executescript("""
            CREATE TABLE IF NOT EXISTS cached_embeddings(
                signature TEXT, chunk_id TEXT, vector BLOB NOT NULL,
                PRIMARY KEY(signature, chunk_id));
            CREATE TABLE IF NOT EXISTS snapshot(
                signature TEXT PRIMARY KEY, fingerprint TEXT, metadata TEXT, faiss_index BLOB);
        """)
        return c
    def ensure(self,force=False):
        with LOCK:
            chunks=collect_chunks(self.folder)
            fp=hashlib.sha256(json.dumps(chunks,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
            sig=self.embedder.signature
            with closing(self.connect()) as c, c:
                row=c.execute("SELECT fingerprint FROM snapshot WHERE signature=?",(sig,)).fetchone()
                if row and row["fingerprint"]==fp and not force:
                    return {"files":len({x["source"] for x in chunks}),"chunks":len(chunks),"new_embeddings":0,"status":"ready"}
                existing={r["chunk_id"]:np.frombuffer(r["vector"],dtype=np.float32).copy()
                          for r in c.execute("SELECT chunk_id,vector FROM cached_embeddings WHERE signature=?",(sig,))}
                missing=[x for x in chunks if x["id"] not in existing]
                for start in range(0,len(missing),16):
                    batch=missing[start:start+16]
                    vals=self.embedder.embed([f'{x["title"]} | {x["section"]}\n{x["text"]}' for x in batch])
                    if len(vals)!=len(batch): raise ValueError("Embedding batch incomplete")
                    for x,v in zip(batch,vals):
                        existing[x["id"]]=v
                matrix=normalized([existing[x["id"]] for x in chunks])
                index=faiss.IndexFlatIP(matrix.shape[1]); index.add(matrix)
                # Commit cache and serialized FAISS index + matching provenance atomically.
                c.executemany("INSERT OR REPLACE INTO cached_embeddings VALUES(?,?,?)",
                             [(sig,x["id"],matrix[i].tobytes()) for i,x in enumerate(chunks)])
                c.execute("INSERT OR REPLACE INTO snapshot VALUES(?,?,?,?)",
                          (sig,fp,json.dumps(chunks,ensure_ascii=False),faiss.serialize_index(index).tobytes()))
                # Prune only entries deleted from the current trusted document folder.
                current={x["id"] for x in chunks}
                c.executemany("DELETE FROM cached_embeddings WHERE signature=? AND chunk_id=?",
                              [(sig,k) for k in existing if k not in current])
            info={"files":len({x["source"] for x in chunks}),"chunks":len(chunks),
                  "new_embeddings":len(missing),"status":"ready"}
            print("RAG index:",json.dumps(info,ensure_ascii=False),flush=True)
            return info
    def retrieve(self,query,top_k=4,min_score=0.52):
        if not isinstance(query,str) or not query.strip(): raise ValueError("Empty query")
        if not 1<=int(top_k)<=8: raise ValueError("top_k must be between 1 and 8")
        top_k=int(top_k)
        with LOCK:
            self.ensure()
            with closing(self.connect()) as c, c:
                row=c.execute("SELECT metadata,faiss_index FROM snapshot WHERE signature=?",(self.embedder.signature,)).fetchone()
            if row is None: raise RuntimeError("Missing index")
            chunks=json.loads(row["metadata"])
            index=faiss.deserialize_index(np.frombuffer(row["faiss_index"],dtype=np.uint8).copy())
        q=normalized(self.embedder.embed([query.strip()],query=True))
        if q.shape[1]!=index.d or index.ntotal!=len(chunks): raise ValueError("Index mismatch")
        scores,ids=index.search(q,min(top_k,len(chunks)))
        ranked=[dict(chunks[int(i)],similarity=round(float(s),4)) for i,s in zip(ids[0],scores[0]) if i>=0]
        return ranked,[x for x in ranked if x["similarity"]>=min_score]

def index_stats(path=STORE_PATH):
    path=Path(path)
    if not path.exists(): return None
    try:
        with closing(sqlite3.connect(path)) as c, c:
            row=c.execute("SELECT metadata FROM snapshot ORDER BY rowid DESC LIMIT 1").fetchone()
        if not row: return None
        chunks=json.loads(row[0]); return {"files":len({x["source"] for x in chunks}),"chunks":len(chunks)}
    except (sqlite3.Error,ValueError): return None
