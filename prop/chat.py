import os, re, asyncio, io, sqlite3, json
from datetime import datetime
import streamlit as st
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from pypdf import PdfReader
from PIL import Image
from google import genai
from google.genai import types
from docx import Document
from pptx import Presentation
import edge_tts
from gtts import gTTS

st.set_page_config(page_title="المساعد الهندسي الذكي", page_icon="⚙️", layout="centered", initial_sidebar_state="collapsed")

st.markdown("""
<style>
#MainMenu,footer,header{visibility:hidden}
html, body, [data-testid="stAppViewContainer"] {
    overscroll-behavior-y: none !important;
}
.welcome-box{text-align:center;padding:40px 20px}
.welcome-icon{font-size:70px}
.welcome-title{font-size:26px;font-weight:700}
.welcome-sub{font-size:15px;color:#9aa0a6}
</style>
""", unsafe_allow_html=True)

DB_FILE = "mageco_chats.db"
MAX_SAVED_CHATS = 15

def init_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, title TEXT, updated_at TEXT, messages TEXT)")
    conn.commit()
    conn.close()

def get_all_chats():
    init_db()
    conn = sqlite3.connect(DB_FILE)
    rows = conn.execute("SELECT id, title, updated_at FROM chats ORDER BY updated_at DESC LIMIT ?", (MAX_SAVED_CHATS,)).fetchall()
    conn.close()
    return rows

def load_chat_messages(chat_id):
    init_db()
    conn = sqlite3.connect(DB_FILE)
    row = conn.execute("SELECT messages FROM chats WHERE id = ?", (chat_id,)).fetchone()
    conn.close()
    if row:
        return json.loads(row[0])
    return []

def save_chat_messages(chat_id, msgs):
    if not msgs:
        return
    init_db()
    title = msgs[0]["content"][:35].replace("\n", " ") + "..."
    now = datetime.now().isoformat()
    conn = sqlite3.connect(DB_FILE)
    conn.execute(
        "INSERT OR REPLACE INTO chats (id, title, updated_at, messages) VALUES (?, ?, ?, ?)",
        (chat_id, title, now, json.dumps(msgs, ensure_ascii=False))
    )
    conn.execute(f"DELETE FROM chats WHERE id NOT IN (SELECT id FROM chats ORDER BY updated_at DESC LIMIT {MAX_SAVED_CHATS})")
    conn.commit()
    conn.close()

def delete_chat(chat_id):
    init_db()
    conn = sqlite3.connect(DB_FILE)
    conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
    conn.commit()
    conn.close()

BAD_WORDS = ["شتيمة1", "شتيمة2"]
def is_clean_input(text):
    t = text.lower()
    return not any(w in t for w in BAD_WORDS)

def load_docs_once(folder="docs"):
    if "docs_data" in st.session_state:
        return st.session_state.docs_data
    if not os.path.exists(folder):
        os.makedirs(folder)
        st.session_state.docs_data = ([], [], [])
        return st.session_state.docs_data
    chunks, files_out, subjs = [], [], set()
    for root, _, files in os.walk(folder):
        for fn in files:
            fp = os.path.join(root, fn)
            rel = os.path.relpath(fp, folder)
            subj = rel.split(os.sep)[0] if os.sep in rel else "عام"
            subjs.add(subj)
            ext = fn.lower()
            try:
                if ext.endswith(".pdf"):
                    for i, p in enumerate(PdfReader(fp).pages):
                        t = p.extract_text() or ""
                        if t.strip():
                            chunks.append((subj, rel, f"[{rel} | ص{i+1}]\n{t}"))
                    files_out.append(rel)
                elif ext.endswith(".docx"):
                    t = "\n".join(p.text for p in Document(fp).paragraphs if p.text.strip())
                    for i in range(0, len(t), 2000):
                        chunks.append((subj, rel, f"[{rel}]\n{t[i:i+2000]}"))
                    files_out.append(rel)
                elif ext.endswith(".pptx"):
                    for i, s in enumerate(Presentation(fp).slides):
                        t = "\n".join(sh.text for sh in s.shapes if hasattr(sh, "text") and sh.text.strip())
                        if t:
                            chunks.append((subj, rel, f"[{rel} | شريحة{i+1}]\n{t}"))
                    files_out.append(rel)
                elif ext.endswith(".txt"):
                    with open(fp, encoding="utf-8") as f:
                        t = f.read()
                    for i in range(0, len(t), 2000):
                        chunks.append((subj, rel, f"[{rel}]\n{t[i:i+2000]}"))
                    files_out.append(rel)
            except Exception:
                pass
    st.session_state.docs_data = (chunks, files_out, sorted(subjs))
    return st.session_state.docs_data

all_chunks, files_list, subjects_list = load_docs_once()

if "current_chat_id" not in st.session_state:
    saved_list = get_all_chats()
    if saved_list:
        st.session_state.current_chat_id = saved_list[0][0]
        st.session_state.messages = load_chat_messages(saved_list[0][0])
    else:
        st.session_state.current_chat_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        st.session_state.messages = []

with st.sidebar:
    st.subheader("👤 الحساب")
    try:
        if not st.user.is_logged_in:
            st.caption("تتصفح كزائر (يمكنك الدردشة بحرية)")
            if st.button("تسجيل الدخول بحساب Google", use_container_width=True):
                st.login("google")
        else:
            if hasattr(st.user, "picture") and st.user.picture:
                st.image(st.user.picture, width=45)
            st.success(f"أهلاً، {st.user.name}")
            if st.button("تسجيل الخروج", use_container_width=True):
                st.logout()
    except Exception:
        st.caption("وضع الزائر مفعل")
    st.divider()

    st.subheader("💬 المحادثات المحفوظة (آخر 15)")
    if st.button("➕ محادثة جديدة", use_container_width=True):
        st.session_state.current_chat_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        st.session_state.messages = []
        st.rerun()

    saved_chats = get_all_chats()
    for cid, ctitle, _ in saved_chats:
        col_btn, col_del = st.columns([4, 1])
        is_active = (cid == st.session_state.current_chat_id)
        if col_btn.button(f"{'🟢 ' if is_active else ''}{ctitle}", key=f"sel_{cid}", use_container_width=True):
            st.session_state.current_chat_id = cid
            st.session_state.messages = load_chat_messages(cid)
            st.rerun()
        if col_del.button("🗑️", key=f"del_{cid}"):
            delete_chat(cid)
            if is_active:
                st.session_state.current_chat_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                st.session_state.messages = []
            st.rerun()
    st.divider()

    st.header("🎯 المادة الدراسية")
    subj = st.selectbox("اختر الفولدر:", ["الكل"] + subjects_list)
    if st.session_state.get("last_subj") != subj:
        st.session_state.last_subj = subj
    st.divider()
    voice_choice = st.radio("🎙️ صوت القارئ:", ["شاب مصري (شاكر)", "بنت مصرية (سلمى)"])
    voice_id = "ar-EG-ShakirNeural" if "شاكر" in voice_choice else "ar-EG-SalmaNeural"
    st.divider()
    st.success(f"تم تحميل {len(files_list)} ملف")
    c1, c2 = st.columns(2)
    if c1.button("🔄 تحديث"):
        st.session_state.pop("docs_data", None)
        st.rerun()
    if c2.button("🗑️ مسح"):
        delete_chat(st.session_state.current_chat_id)
        st.session_state.messages = []
        st.rerun()

@st.cache_data(show_spinner=False)
def _tts_cached(txt, vid):
    async def _run():
        comm = edge_tts.Communicate(txt, vid, rate="+18%")
        out = bytearray()
        async for ch in comm.stream():
            if ch["type"] == "audio":
                out.extend(ch["data"])
        return bytes(out)
    try:
        return asyncio.run(_run())
    except Exception:
        loop = asyncio.new_event_loop()
        data = loop.run_until_complete(_run())
        loop.close()
        return data

def speak(text, vid):
    t3 = chr(96) * 3
    clean = re.sub(r"\s+", " ", re.sub(r"[#*`_~>\[\]\(\)|]", " ", re.sub(t3 + r".*?" + t3, "", text, flags=re.DOTALL))).strip()
    if not clean:
        return None
    try:
        return _tts_cached(clean[:600], vid)
    except Exception:
        return None

def read_att(f):
    n, txt, img = f.name.lower(), "", None
    if n.endswith((".png", ".jpg", ".jpeg", ".webp")):
        img = Image.open(f)
    elif n.endswith(".pdf"):
        txt = "\n".join(p.extract_text() or "" for p in PdfReader(f).pages[:10])
    elif n.endswith(".docx"):
        txt = "\n".join(p.text for p in Document(f).paragraphs)
    elif n.endswith(".pptx"):
        txt = "\n".join(sh.text for s in Presentation(f).slides for sh in s.shapes if hasattr(sh, "text"))
    elif n.endswith(".txt"):
        txt = f.getvalue().decode("utf-8", errors="ignore")
    return txt, img

def search_docs(q, chunks, s_filter):
    ignore = {"هاي", "هلو", "اهلا", "أهلا", "السلام", "عليكم", "ازيك", "عامل", "ايه", "إيه", "hi", "hello", "hey", "مرحبا", "صباح", "مساء", "زهقان", "هزر", "يا", "عم", "عايز", "ممكن", "اشرح", "شرح", "معنى", "ماهو", "كيف", "لماذا", "اعمل", "ارسم", "فهمني", "قولي", "يعني"}
    kws = [re.sub(r'[^\w]', '', w.lower()) for w in q.split() if len(w) >= 3 and re.sub(r'[^\w]', '', w.lower()) not in ignore]
    if not kws:
        return ""
    filt = [(rel, t) for s, rel, t in chunks if s_filter == "الكل" or s == s_filter]
    scored = sorted([(sc, t) for rel, t in filt if (sc := sum(15 for k in kws if k in rel.lower()) + sum(len(re.findall(r'\b' + re.escape(k) + r'\b', t.lower())) * len(k) for k in kws)) >= 10], key=lambda x: x[0], reverse=True)
    return "\n---\n".join(t for sc, t in scored[:2])[:4000]

@st.cache_data(show_spinner=False)
def get_fast_audio(clean_txt, vid):
    try:
        async def _run():
            comm = edge_tts.Communicate(clean_txt, vid, rate="+18%")
            out = bytearray()
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    out.extend(ch["data"])
            return bytes(out)
        loop = asyncio.new_event_loop()
