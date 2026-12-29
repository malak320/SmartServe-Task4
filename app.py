import os, hmac
import streamlit as st
from dotenv import load_dotenv
load_dotenv()
from database import init, connect, rows, today
from agent import Agent, format_datetime
from tools import staff_update_order_status, Tools
from ingestion import collect_chunks, KNOWLEDGE_DIR
from vector_store import index_stats

st.set_page_config(page_title='SmartServe AI',page_icon='◈',layout='wide')
init()
st.markdown('''<style>
.stApp {background:#10141e;color:#edf2f7;} [data-testid="stSidebar"] {background:#171d2b;} h1,h2,h3 {color:#e8c77b !important;} [data-testid="stChatMessage"] {border:1px solid #333e50;border-radius:14px;padding:12px;} [data-testid="stChatMessageContent"] p {direction:rtl;text-align:right;} .hero {background:linear-gradient(120deg,#202c42,#332b1d);padding:26px;border:1px solid #6e5b35;border-radius:18px;margin-bottom:18px;} .hero h1 {margin:0;font-size:2.4rem;} .hero p {color:#e5e7eb;margin:8px 0 0;}
[data-testid="stChatMessage"] {
    background-color: #FFFFFF !important;
    border: 1px solid #E2E8F0 !important;
    border-radius: 16px !important;
}

[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"],
[data-testid="stChatMessage"] [data-testid="stMarkdownContainer"] * {
    color: #1E293B !important;
}
</style><div class="hero"><h1>◈ SmartServe AI</h1><p>Task 3 · AI Agent &amp; RAG Knowledge Base</p></div>''',unsafe_allow_html=True)

def secret(name,default=''):
    value=os.getenv(name)
    if value: return value
    try: return st.secrets.get(name,default)
    except Exception: return default
with st.sidebar:
    st.header('إعدادات التشغيل')
    key=secret('GEMINI_API_KEY') or st.text_input('Gemini API key',type='password',help='لا تحفظ المفتاح في GitHub.')
    model=st.text_input('Gemini model',value=secret('GEMINI_MODEL','gemini-3.5-flash-lite'))
    st.caption('بيئة عرض ببيانات وهمية فقط. اختيار الحساب محاكاة للهوية وليس مصادقة حقيقية.')
    selection=st.selectbox('الحساب التجريبي',['عميل 1 — 0791234567']+[f'عميل {i}' for i in range(2,11)]+['ضيف / حساب جديد'])
    customer=None if selection.startswith('ضيف') else int(selection.split()[1])
    reset=st.button('محادثة جديدة',use_container_width=True)
    showlogs=st.checkbox('عرض Tool Calling',value=True)
    st.caption('SQLite · Gemini Embeddings · FAISS')
    available=index_stats()
    if available: st.success(f"قاعدة المعرفة مفهرسة: {available['files']} مستندات · {available['chunks']} مقطعاً")
    else: st.info('تتم الفهرسة تلقائياً عند أول سؤال عن المستندات.')
identity=(selection,model,key)
if reset or st.session_state.get('identity')!=identity:
    st.session_state.identity=identity; st.session_state.messages=[]; st.session_state.agent=None
if key and st.session_state.agent is None:
    try: st.session_state.agent=Agent(key,model,customer)
    except Exception as e: st.error('تعذر تهيئة Gemini: '+type(e).__name__)
a=st.session_state.agent
active_id=a.tools.customer_id if a else customer
chat,records,knowledge=st.tabs(['المحادثة الذكية','سجل حسابي','قاعدة المعرفة'])
with chat:
    left,right=st.columns([3,2])
    with left:
        st.subheader('كيف نقدر نساعدك؟')
        st.caption('السياسات والضمان • حجز المواعيد • الأسعار والطلبات')
        with st.chat_message('assistant'): st.write('أهلاً! أنا SmartServe. اسألني عن خدماتنا أو سياسات الإلغاء والضمان، أو احجز موعداً.')
        for msg in st.session_state.messages:
            with st.chat_message(msg['role']): st.write(msg['content'])
        def send(message,approved=False):
            st.session_state.messages.append({'role':'user','content':message})
            try:
                with st.spinner('جارٍ معالجة الطلب...'):
                    answer=a.reply(message,approved_event=approved)
            except Exception as e:
                # Do not replay uncertain side effects. Reset API conversation only; retain tool/DB records.
                a.history=[]; a.tools.approved=None
                answer='تعذر الاتصال بالنموذج ('+type(e).__name__+'). تحقق من المفتاح واسم النموذج والحصة. راجع سجل حسابك والأدوات قبل إعادة أي عملية.'
                print('Model error:',type(e).__name__,flush=True)
            st.session_state.messages.append({'role':'assistant','content':answer})
        if not a: st.warning('أدخل Gemini API key من الشريط الجانبي لتشغيل المحادثة الحقيقية.')
        if a and a.tools.pending:
            p=a.tools.pending; st.warning('عملية تنتظر تأكيدك — لم تُنفذ بعد')
            args=p['args']
            action={'book_appointment':'حجز موعد','reschedule_appointment':'تعديل موعد','cancel_appointment':'إلغاء موعد'}.get(p['name'],'عملية')
            st.write('**'+action+'**')
            if 'appointment_id' in args: st.write(f"رقم الموعد: {args['appointment_id']}")
            if 'service_id' in args:
                with connect() as c:
                    service=c.execute('SELECT name FROM services WHERE id=?',(args['service_id'],)).fetchone()
                if service: st.write('الخدمة: '+service['name'])
            value=args.get('datetime') or args.get('new_datetime')
            if value: st.write(format_datetime(value))
            c1,c2=st.columns(2)
            if c1.button('تأكيد العملية',type='primary',use_container_width=True):
                st.session_state.messages.append({'role':'user','content':'أؤكد العملية.'})
                st.session_state.messages.append({'role':'assistant','content':a.confirm_pending()})
                st.rerun()
            if c2.button('رفض العملية',use_container_width=True):
                st.session_state.messages.append({'role':'user','content':'أرفض العملية.'})
                st.session_state.messages.append({'role':'assistant','content':a.reject_pending()})
                st.rerun()
        prompt=st.chat_input('اكتب طلبك بالعربية أو الإنجليزية...',disabled=not bool(a))
        if prompt and a: send(prompt); st.rerun()
    with right:
        st.subheader('Tool Activity')
        if showlogs and a:
            for item in reversed(a.tools.logs[-30:]):
                result=item['result']
                with st.expander(('✓ ' if result.get('ok') else '⚠ ')+item['tool'],expanded=item['tool']=='search_knowledge_base' and item is a.tools.logs[-1]):
                    if item['tool']=='search_knowledge_base':
                        st.write('**Search query**'); st.write(result.get('query',item['arguments'].get('query','')))
                        if result.get('top_score') is not None: st.caption(f"أفضل تشابه: {result['top_score']:.3f} · الحد: {result.get('threshold',0):.2f}")
                        if not result.get('found'): st.warning(result.get('error') or 'لم تُسترجع مقاطع ملائمة.')
                        for hit in result.get('results',[]):
                            st.markdown(f"**{hit['title']} — {hit['section']}**")
                            st.caption(f"{hit['source']} | Cosine similarity: {hit['similarity']:.4f}")
                            st.progress(max(0.,min(1.,hit['similarity'])))
                            st.write(hit['text'])
                            st.divider()
                        if result.get('rejected'): st.caption('تم استبعاد المقاطع ذات التشابه المنخفض.')
                    st.json(item,expanded=False)
        else: st.caption('سيظهر سجل استدعاءات الأدوات عند تشغيل الوكيل.')
        st.divider(); st.markdown('**جرّب مثالاً:**')
        for q in ['شو سياسة الإلغاء عندكم؟','قديش سعر تصميم الموقع؟','بدي أحجز استشارة، وشو لازم أجهز قبلها؟','What is your warranty period?','هل بتقدموا خدمة تصميم ألعاب؟']:
            if st.button(q,disabled=not bool(a),use_container_width=True): send(q); st.rerun()
with records:
    if active_id:
        with connect() as c:
            for title,table in [('مواعيدي','appointments'),('طلباتي','orders'),('الإشعارات داخل التطبيق','notifications'),('الشكاوى','tickets'),('طلبات التواصل مع موظف','handoffs')]:
                st.subheader(title); data=rows(c.execute(f'SELECT * FROM {table} WHERE customer_id=? ORDER BY id DESC',(active_id,)))
                if data: st.dataframe(data,use_container_width=True,hide_index=True)
                else: st.caption('لا توجد سجلات.')
    else: st.info('اختر حساباً تجريبياً أو أنشئ حساباً جديداً في المحادثة.')
with knowledge:
    st.subheader('Knowledge Base')
    entries=collect_chunks()
    c1,c2,c3=st.columns(3)
    c1.metric('المستندات',len({x['source'] for x in entries}))
    c2.metric('المقاطع',len(entries))
    c3.metric('Chunk size',700)
    st.caption('Overlap: 100 characters · FAISS IndexFlatIP · Cosine similarity')
    for source in dict.fromkeys(x['source'] for x in entries):
        content=[x for x in entries if x['source']==source]
        with st.expander(content[0]['title']+' — '+source):
            st.caption(f"{len(content)} مقطعاً")
            file=KNOWLEDGE_DIR/source
            st.download_button('تنزيل المستند',file.read_bytes(),file_name=file.name,key='doc_'+source)
            for part in content:
                st.caption(part['section']+' · '+part['id'])
                st.write(part['text'])
                st.divider()
admin_password=secret('ADMIN_PASSWORD')
if admin_password:
    with st.expander('لوحة الموظف — محمية بكلمة مرور'):
        supplied=st.text_input('كلمة مرور الموظف',type='password')
        if supplied and hmac.compare_digest(supplied,admin_password):
            order=st.number_input('رقم الطلب',min_value=1,value=1024,step=1)
            status=st.selectbox('الحالة الجديدة',['Pending','In progress','Completed','Cancelled'])
            if st.button('تحديث حالة الطلب'):
                result=staff_update_order_status(order,status,is_staff=True); st.json(result); print('Staff update:',result,flush=True)
            with connect() as c:
                st.write('قائمة طلبات التواصل التجريبية'); st.dataframe(rows(c.execute('SELECT * FROM handoffs')),hide_index=True)
