"""Load PDF/Markdown/TXT/DOCX files; retain section/page metadata."""
from pathlib import Path
from hashlib import sha256
import re, unicodedata, json

ROOT = Path(__file__).resolve().parent
KNOWLEDGE_DIR = ROOT / "knowledge"
CHUNK_SIZE = 700
OVERLAP = 100
SUPPORTED = {".pdf", ".md", ".txt", ".docx"}
TITLES = {
    "services_guide.md": "دليل الخدمات",
    "cancellation_refunds.pdf": "سياسة الإلغاء والاسترداد",
    "warranty_support.md": "سياسة الضمان والدعم الفني",
    "faq.md": "الأسئلة الشائعة",
    "company_info.txt": "معلومات الشركة",
}

def normalize(text):
    text=unicodedata.normalize("NFKC",text)
    text=re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", text)
    text=re.sub(r"(\d)\s+%", r"\1%",text)
    return re.sub(r"\s+", " ", text).strip()

def markdown_sections(text):
    section="المحتوى"
    current=[]
    for ln in text.splitlines():
        m=re.match(r"^#{1,6}\s+(.+)$",ln.strip())
        if m:
            if normalize(" ".join(current)):
                yield section,normalize(" ".join(current))
            section=m.group(1).strip(); current=[]
        else:
            current.append(ln)
    if normalize(" ".join(current)):
        yield section,normalize(" ".join(current))

def read_sections(path):
    if path.suffix.lower()==".pdf":
        import fitz
        with fitz.open(path) as pdf:
            for i,page in enumerate(pdf,1):
                text=normalize(page.get_text(sort=False))
                if text: yield f"صفحة {i}",i,text
                else: raise ValueError(f"No extractable text in {path.name}, page {i}; OCR needed")
    elif path.suffix.lower()==".docx":
        from docx import Document
        doc=Document(path)
        text="\n".join(("# " if p.style.name.startswith("Heading") else "")+p.text for p in doc.paragraphs)
        for section,body in markdown_sections(text): yield section,None,body
    else:
        for section,body in markdown_sections(path.read_text(encoding="utf-8-sig")):
            yield section,None,body

def split_text(text,size=CHUNK_SIZE,overlap=OVERLAP):
    if not 0<=overlap<size: raise ValueError("bad chunk configuration")
    text=normalize(text)
    start=0
    while start<len(text):
        end=min(start+size,len(text))
        if end<len(text):
            boundary=text.rfind(" ",start+size//2,end+1)
            if boundary>start+overlap: end=boundary
        yield text[start:end].strip()
        if end==len(text): break
        next_start=end-overlap
        # Preserve a word boundary when possible, without getting stuck on long words.
        boundary=text.rfind(' ',max(start+1,next_start-32),next_start+1)
        start=boundary+1 if boundary>=0 else next_start

def collect_chunks(folder=KNOWLEDGE_DIR):
    folder=Path(folder)
    chunks=[]
    for path in sorted(folder.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED: continue
        source=path.relative_to(folder).as_posix()
        title=TITLES.get(path.name,path.stem.replace("_"," "))
        found=False
        for section,page,body in read_sections(path):
            for i,chunk in enumerate(split_text(body),1):
                ident=sha256(json.dumps([source,section,page,i,chunk],ensure_ascii=False).encode()).hexdigest()[:16]
                chunks.append({"id":"KB-"+ident,"source":source,"title":title,
                               "section":section,"page":page,"text":chunk})
                found=True
        if not found: raise ValueError(f"Empty document: {source}")
    if not chunks: raise ValueError("No supported documents in knowledge/")
    return chunks

def main():
    import argparse, os
    from dotenv import load_dotenv
    from google import genai
    from vector_store import VectorStore, GeminiEmbedder, DEFAULT_MODEL
    parser=argparse.ArgumentParser(description="Index the knowledge folder; unchanged chunks are reused.")
    parser.add_argument("--reindex",action="store_true",help="Refresh after editing, adding or deleting documents")
    args=parser.parse_args()
    load_dotenv(ROOT/".env")
    key=os.getenv("GEMINI_API_KEY")
    if not key: parser.error("Set GEMINI_API_KEY in .env before indexing")
    embedder=GeminiEmbedder(genai.Client(api_key=key),os.getenv("GEMINI_EMBED_MODEL",DEFAULT_MODEL))
    store=VectorStore(embedder)
    print(json.dumps(store.ensure(force=args.reindex),ensure_ascii=False,indent=2))
if __name__=="__main__": main()
