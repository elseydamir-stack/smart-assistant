import os, re, asyncio, io, sqlite3, json, uuid
from datetime import datetime
import streamlit as st
import streamlit.components.v1 as components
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

st.set_page_config(page_title="mageco Ai", page_icon="⚙️", layout="centered", initial_sidebar_state="collapsed")

if "theme_mode" not in st.session_state:
    st.session_state.theme_mode = "light"

is_dark = (st.session_state.theme_mode == "dark")

theme_css = """
    [data-testid="stAppViewContainer"], .stApp, body, html {
        background-color: #0e1117 !important;
        color: #f1f5f9 !important;
    }
    [data-testid="stChatMessage"] {
        background-color: #1e293b !important;
        color: #f8fafc !important;
        border: 1px solid #334155 !important;
    }
    [data-testid="stChatMessage"] p, [data-testid="stChatMessage"] span, [data-testid="stChatMessage"] li {
        color: #f8fafc !important;
    }
    [data-testid="stSidebar"] {
        background-color: #161b22 !important;
        color: #f1f5f9 !important;
    }
    div[data-testid="stHorizontalBlock"]:first-of-type button,
    div[data-testid="stHorizontalBlock"]:first-of-type summary {
        background-color: #1e293b !important;
        color: #f8fafc !important;
        border-color: #334155 !important;
    }
    [data-testid="stBottom"], [data-testid="stBottom"] > div {
        background-color: #0e1117 !important;
    }
""" if is_dark else """
    [data-testid="stAppViewContainer"], .stApp, body, html {
        background-color: #ffffff !important;
        color: #0f172a !important;
    }
    [data-testid="stChatMessage"] {
        background-color: #f8fafc !important;
        color: #0f172a !important;
        border: 1px solid #e2e8f0 !important;
    }
    [data-testid="stChatMessage"] p, [data-testid="stChatMessage"] span, [data-testid="stChatMessage"] li {
        color: #0f172a !important;
    }
    [data-testid="stBottom"], [data-testid="stBottom"] > div {
        background-color: #ffffff !important;
    }
"""

st.markdown(f"""
<style>
#MainMenu, footer, header,
[data-testid="stToolbar"], [data-testid="stDecoration"], [data-testid="stStatusWidget"],
[data-testid="manage-app-button"], .stAppDeployButton,
div[class*="viewerBadge"], div[class*="StatusWidget"], a[href*="streamlit.io"] {{
    display: none !important;
    visibility: hidden !important;
    opacity: 0 !important;
    pointer-events: none !important;
    height: 0 !important;
    width: 0 !important;
}}
html, body, [data-testid="stAppViewContainer"] {{
    overscroll-behavior-y: none !important;
    -webkit-overflow-scrolling: touch !important;
}}
.block-container {{
    padding-top: 0.4rem !important;
    padding-bottom: 4.5rem !important;
}}
div[data-testid="stHorizontalBlock"]:first-of-type {{
    display: flex !important;
    flex-direction: row !important;
    gap: 8px !important;
    align-items: center !important;
    margin-bottom: 6px !important;
}}
div[data-testid="stHorizontalBlock"]:first-of-type > div {{
    width: auto !important;
    flex: 0 0 auto !important;
    min-width: unset !important;
}}
div[data-testid="stHorizontalBlock"]:first-of-type summary {{
    padding: 4px 10px !important;
    font-size: 18px !important;
    min-height: 36px !important;
}}
div[data-testid="stHorizontalBlock"]:first-of-type summary svg {{
    display: none !important;
}}
div[data-testid="stHorizontalBlock"]:first-of-type button {{
    padding: 4px 12px !important;
    font-size: 18px !important;
    min-height: 36px !important;
}}
.welcome-box{{text-align:center;padding:20px 15px}}
.welcome-icon{{font-size:60px}}
.welcome-title{{font-size:22px;font-weight:700}}
.welcome-sub{{font-size:14px;color:#9aa0a6}}
{theme_css}
</style>
""", unsafe_allow_html=True)

# 1. عزل محادثات كل مستخدم عن الآخر باستخدام معرف فريد لكل جهاز (localStorage + URL uid)
# 2. إخفاء شارات Streamlit السفلية تماماً
# 3. زر الكاميرا المدمج
components.html("""
<script>
(function() {
    const win = window.parent;
    const doc = win.document;

    // إنشاء أو استرجاع معرف الجهاز الفريد لعزل محادثات كل شخص
    let uid = win.localStorage.getItem('mageco_device_uid');
    if (!uid) {
        uid = 'u_' + Math.random().toString(36).substring(2, 10) + Date.now().toString(36);
        win.localStorage.setItem('mageco_device_uid', uid);
    }
    const url = new URL(win.location.href);
    if (url.searchParams.get('uid') !== uid) {
        url.searchParams.set('uid', uid);
        win.location.replace(url.toString());
        return;
    }

    function setupUI() {
        // إزالة شارة Streamlit الحمراء والتاج من الجذور
        doc.querySelectorAll('[class*="viewerBadge"], [data-testid="manage-app-button"], [data-testid="stDecoration"], a[href*="streamlit.io"]').forEach(el => {
            el.remove();
        });

        const chatInput = doc.querySelector('[data-testid="stChatInput"]');
        if (!chatInput || doc.getElementById('mageco-cam-btn')) return;

        const fileInput = chatInput.querySelector('input[type="file"]');
        const micBtn = chatInput.querySelector('button[aria-label*="audio"], button[aria-label*="Record"], button[data-testid="stChatInputAudioButton"]') 
                    || chatInput.querySelectorAll('button')[chatInput.querySelectorAll('button').length - 2];

        if (!fileInput || !micBtn) return;

        const isMobile = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);

        if (!isMobile && !doc.getElementById('mageco-cam-modal')) {
            const modal = doc.createElement('div');
            modal.id = 'mageco-cam-modal';
            modal.style.cssText = 'display:none;position:fixed;inset:0;background:rgba(0,0,0,0.92);z-index:999999;flex-direction:column;align-items:center;justify-content:center;padding:16px;';
            modal.innerHTML = `
                <video id="mageco-cam-video" autoplay playsinline style="width:100%;max-width:480px;border-radius:14px;background:#000;max-height:70vh;object-fit:cover;"></video>
                <div style="display:flex;gap:14px;margin-top:16px;align-items:center;">
                    <button id="mageco-cam-snap" type="button" style="background:#ef4444;color:#fff;border:4px solid #fff;border-radius:50%;width:68px;height:68px;font-size:24px;cursor:pointer;">📸</button>
                    <button id="mageco-cam-close" type="button" style="background:#334155;color:#fff;border:none;border-radius:50%;width:48px;height:48px;font-size:20px;cursor:pointer;">✖</button>
                </div>
            `;
            doc.body.appendChild(modal);

            let currentStream = null;
            doc.getElementById('mageco-cam-close').onclick = function() {
                if (currentStream) { currentStream.getTracks().forEach(t => t.stop()); currentStream = null; }
                modal.style.display = 'none';
            };
            doc.getElementById('mageco-cam-snap').onclick = function() {
                const video = doc.getElementById('mageco-cam-video');
                const canvas = doc.createElement('canvas');
                canvas.width = video.videoWidth || 1280;
                canvas.height = video.videoHeight || 720;
                canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
                canvas.toBlob(function(blob) {
                    const file = new File([blob], "camera_" + Date.now() + ".jpg", { type: "image/jpeg" });
                    const dt = new DataTransfer();
                    dt.items.add(file);
                    fileInput.files = dt.files;
                    fileInput.dispatchEvent(new Event('change', { bubbles: true }));
                    if (currentStream) { currentStream.getTracks().forEach(t => t.stop()); currentStream = null; }
                    modal.style.display = 'none';
                }, 'image/jpeg', 0.9);
            };
            win.openDesktopCam = async function() {
                try {
                    currentStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
                    doc.getElementById('mageco-cam-video').srcObject = currentStream;
                    modal.style.display = 'flex';
                } catch (e) {
                    fileInput.click();
                }
            };
        }

        const camBtn = doc.createElement('button');
        camBtn.id = 'mageco-cam-btn';
        camBtn.type = 'button';
        camBtn.title = 'تصوير أو اختيار صورة';
        camBtn.innerHTML = '📷';
        camBtn.style.cssText = 'background:transparent;border:none;font-size:20px;cursor:pointer;padding:0 6px;display:inline-flex;align-items:center;justify-content:center;opacity:0.9;';
        camBtn.onclick = function(e) {
            e.preventDefault();
            e.stopPropagation();
            if (!isMobile && win.openDesktopCam) {
                win.openDesktopCam();
            } else {
                fileInput.removeAttribute('capture');
                fileInput.setAttribute('accept', 'image/*');
                fileInput.click();
                setTimeout(() => {
                    fileInput.setAttribute('accept', '.pdf,.docx,.pptx,.txt,.png,.jpg,.jpeg');
                }, 1500);
            }
        };

        micBtn.parentNode.insertBefore(camBtn, micBtn);
    }
    setInterval(setupUI, 500);
})();
</script>
""", height=0, width=0)

# --- نظام حفظ المحادثات المعزول لكل مستخدم ---
DB_FILE = "mageco_private_chats.db"
MAX_SAVED_CHATS = 15

# تحديد هوية المستخدم (حساب جوجل إن سجل دخول، أو معرف جهازه الفريد uid)
try:
    if st.user.is_logged_in and getattr(st.user, "email", None):
        owner_id = f"google_{st.user.email}"
    else:
        owner_id = st.query_params.get("uid", "guest_default")
except Exception:
    owner_id = st.query_params.get("uid", "guest_default")

def init_db():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("CREATE TABLE IF NOT EXISTS user_chats (id TEXT PRIMARY KEY, owner_id TEXT, title TEXT, updated_at TEXT, messages TEXT)")
    conn.commit()
    conn.close()

def get_user_chats(uid):
    init_db()
    conn = sqlite3.connect(DB_FILE)
    rows = conn.execute(
        "SELECT id, title, updated_at FROM user_chats WHERE owner_id = ? ORDER BY updated_at DESC LIMIT ?",
        (uid, MAX_SAVED_CHATS)
    ).fetchall()
    conn.close()
    return rows

def load_chat_messages(chat_id, uid):
    init_db()
    conn = sqlite3.connect(DB_FILE)
    row = conn.execute("SELECT messages FROM user_chats WHERE id = ? AND owner_id = ?", (chat_id, uid)).fetchone()
    conn.close()
    if row:
        return json.loads(row[0])
    return []

def save_chat_messages(chat_id, uid, msgs):
    if not msgs:
        return
    init_db()
    title = msgs[0]["content"][:35].replace("\n", " ") + "..."
    now = datetime.now().isoformat()
    conn = sqlite3.connect(DB_FILE)
    conn.execute(
        "INSERT OR REPLACE INTO user_chats (id, owner_id, title, updated_at, messages) VALUES (?, ?, ?, ?, ?)",
        (chat_id, uid, title, now, json.dumps(msgs, ensure_ascii=False))
    )
    conn.execute(
        f"DELETE FROM user_chats WHERE owner_id = ? AND id NOT IN (SELECT id FROM user_chats WHERE owner_id = ? ORDER BY updated_at DESC LIMIT {MAX_SAVED_CHATS})",
        (uid, uid)
    )
    conn.commit()
    conn.close()

def delete_chat(chat_id, uid):
    init_db()
    conn = sqlite3.connect(DB_FILE)
    conn.execute("DELETE FROM user_chats WHERE id = ? AND owner_id = ?", (chat_id, uid))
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

qp_cid = st.query_params.get("cid", None)
if "current_chat_id" not in st.session_state or st.session_state.get("last_owner") != owner_id:
    st.session_state.last_owner = owner_id
    saved_list = get_user_chats(owner_id)
    if qp_cid and any(c[0] == qp_cid for c in saved_list):
        st.session_state.current_chat_id = qp_cid
        st.session_state.messages = load_chat_messages(qp_cid, owner_id)
    elif saved_list:
        st.session_state.current_chat_id = saved_list[0][0]
        st.session_state.messages = load_chat_messages(saved_list[0][0], owner_id)
        st.query_params["cid"] = saved_list[0][0]
    else:
        new_id = f"{owner_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        st.session_state.current_chat_id = new_id
        st.session_state.messages = []
        st.query_params["cid"] = new_id

with st.sidebar:
    st.subheader("👤 الحساب")
    try:
        if not st.user.is_logged_in:
            st.caption("محادثاتك محفوظة ومحمية لهذا الجهاز فقط")
            if st.button("تسجيل الدخول بحساب Google", use_container_width=True):
                st.login("google")
        else:
            if hasattr(st.user, "picture") and st.user.picture:
                st.image(st.user.picture, width=45)
            st.success(f"أهلاً، {st.user.name}")
            if st.button("تسجيل الخروج", use_container_width=True):
                st.logout()
    except Exception:
        st.caption("محادثاتك معزولة ومحمية لهذا الجهاز فقط")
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
        delete_chat(st.session_state.current_chat_id, owner_id)
        st.session_state.messages = []
        st.rerun()

saved_chats = get_user_chats(owner_id)
top_c1, top_c2, top_c3 = st.columns([1, 1, 1])
with top_c1:
    with st.expander("💬", expanded=False):
        if not saved_chats:
            st.caption("لا توجد محادثات")
        for cid, ctitle, _ in saved_chats:
            b1, b2 = st.columns([4, 1])
            is_act = (cid == st.session_state.current_chat_id)
            if b1.button(f"{'🟢 ' if is_act else ''}{ctitle}", key=f"top_sel_{cid}", use_container_width=True):
                st.session_state.current_chat_id = cid
                st.session_state.messages = load_chat_messages(cid, owner_id)
                st.query_params["cid"] = cid
                st.rerun()
            if b2.button("🗑️", key=f"top_del_{cid}"):
                delete_chat(cid, owner_id)
                if is_act:
                    nid = f"{owner_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                    st.session_state.current_chat_id = nid
                    st.session_state.messages = []
                    st.query_params["cid"] = nid
                st.rerun()
with top_c2:
    if st.button("➕", help="شات جديد"):
        nid = f"{owner_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        st.session_state.current_chat_id = nid
        st.session_state.messages = []
        st.query_params["cid"] = nid
        st.rerun()
with top_c3:
    theme_icon = "☀️" if is_dark else "🌙"
    if st.button(theme_icon, help="تبديل الخلفية أبيض / أسود"):
        st.session_state.theme_mode = "light" if is_dark else "dark"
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
        data = loop.run_until_complete(_run())
        loop.close()
        if data:
            return data
    except Exception:
        pass
    fp = io.BytesIO()
    gTTS(text=clean_txt, lang="ar").write_to_fp(fp)
    return fp.getvalue()

def show_reply(text, idx, vid):
    t3 = chr(96) * 3
    pat = t3 + r"python_plot\n(.*?)" + t3
    codes = re.findall(pat, text, re.DOTALL)
    st.markdown(re.sub(pat, "", text, flags=re.DOTALL))
    for code in codes:
        try:
            plt.close('all')
            exec(code, {"plt": plt, "patches": patches})
            if plt.gcf().get_axes():
                st.pyplot(plt.gcf())
            plt.close('all')
        except Exception as e:
            st.warning(f"خطأ رسم: {e}")

    audio_key = f"aud_data_{idx}_{vid}"
    if st.button("🔊", key=f"spk_{idx}"):
        clean = re.sub(r"\s+", " ", re.sub(r"[#*`_~>\[\]\(\)|]", " ", re.sub(t3 + r".*?" + t3, "", text, flags=re.DOTALL))).strip()
        if clean:
            st.session_state[audio_key] = get_fast_audio(clean[:500], vid)

    if audio_key in st.session_state and st.session_state[audio_key]:
        st.audio(st.session_state[audio_key], format="audio/mp3", autoplay=True)

api_key = st.secrets.get("GEMINI_API_KEY", "")
if "client" not in st.session_state:
    st.session_state.client = genai.Client(api_key=api_key)
if "messages" not in st.session_state:
    st.session_state.messages = []

if not st.session_state.messages:
    st.markdown(f'<div class="welcome-box"><div class="welcome-icon">⚙️🤖</div><div class="welcome-title">أهلاً بك في مساعدك الهندسي الذكي</div><div class="welcome-sub">اسأل بالصوت أو الكتابة أو الكاميرا، أو أرفق ملفاتك في <b>{subj}</b></div></div>', unsafe_allow_html=True)

for idx, m in enumerate(st.session_state.messages):
    with st.chat_message(m["role"]):
        if m["role"] == "assistant":
            show_reply(m["content"], idx, voice_id)
        else:
            st.markdown(m["content"])

sub = st.chat_input(f"اكتب، صوّر (📷)، أو تحدث (🎤)...", accept_file=True, accept_audio=True, file_type=["pdf", "docx", "pptx", "txt", "png", "jpg", "jpeg"])

if sub:
    prompt_txt = sub.text or ("🎤 [رسالة صوتية]" if sub.audio else "اشرح وحل الملف أو الصورة المرفقة.")
    files_in = sub.files or []
    audio_bytes = sub.audio.getvalue() if sub.audio else None

    if not is_clean_input(prompt_txt):
        st.warning("⚠️ من فضلك التزم بالأسلوب المهذب والمحتوى الهندسي والبرمجي.")
        st.stop()

    att_labels = [f.name for f in files_in]
    disp = prompt_txt + (f"\n📎 `{', '.join(att_labels)}`" if att_labels else "")

    st.session_state.messages.append({"role": "user", "content": disp})
    with st.chat_message("user"):
        st.markdown(disp)

    att_txt, att_imgs = "", []
    for f in files_in:
        ft, fi = read_att(f)
        if ft:
            att_txt += f"\n[{f.name}]\n{ft[:10000]}"
        if fi:
            st.image(fi, width=250)
            att_imgs.append(fi)

    ctx = search_docs(prompt_txt, all_chunks, subj) if not audio_bytes else ""
    t3 = chr(96) * 3
    sys_msg = f"أنت مهندس خبير ومساعد ذكي شامل في كل العلوم، الهندسة، والبرمجة، وتتحدث بلهجة مصرية واضحة ومهذبة تماماً. ممنوع نهائياً استخدام أو ترديد أي شتائم أو ألفاظ غير لائقة. 1- الأسئلة النظرية: اشرح باللغة العربية فقط وبوضوح تام، وممنوع نهائياً كتابة أي أكواد برمجية في الأسئلة النظرية إلا إذا طلب المستخدم كلمة (كود) صراحةً. 2- الرسومات التوضيحية: إذا احتاج الشرح رسماً هندسياً أو طلب المستخدم رسماً، ارسمه مباشرة داخل بلوك {t3}python_plot ... {t3} فقط (بدون كتابة الكود في الشرح النصي، مع تفعيل ax.axis('off') في مخططات PLC وكتابة أسماء العناصر بالإنجليزية بوضوح). 3- الأسئلة البرمجية: اكتب الكود المطلوب فقط عندما يطلب المستخدم كتابة كود برمجي داخل {t3}python ... {t3}. 4- الكتب والمعرفة الخارجية: ادمج معلومات (المنهج) المرفق مع شرحك مع ذكر المصدر، وإذا كان المنهج ناقصاً أو فارغاً اعتمد فوراً على معلوماتك الواسعة دون أن تقول 'غير موجود في المنهج'."
    hist = "\n".join([f"{m['role']}: {re.sub(t3 + r'python_plot.*?' + t3, '[رسم مخطط]', m['content'], flags=re.DOTALL)}" for m in st.session_state.messages[-40:]])
    full_q = f"المرفق:\n{att_txt}\n\nالمنهج:\n{ctx}\n\nتاريخ المحادثة:\n{hist}\n\nسؤال المستخدم الحالي: {prompt_txt}"
    contents = [full_q] + att_imgs + ([types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav")] if audio_bytes else [])

    reply, err = None, ""
    safety_cfg = [
        types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_HARASSMENT, threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE),
        types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH, threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE),
    ]
    with st.spinner("⚡"):
        for mod in ["gemini-3.1-flash-lite", "gemini-3.1-flash", "gemini-3-flash-preview"]:
            if reply is None:
                try:
                    cfg = types.GenerateContentConfig(system_instruction=sys_msg, temperature=0.3, safety_settings=safety_cfg)
                    res = st.session_state.client.models.generate_content(model=mod, contents=contents, config=cfg)
                    reply = res.text
                except Exception as e:
                    err = str(e)
    reply = reply or f"⚠️ خطأ:\n{chr(96)}{err}{chr(96)}"
    st.session_state.messages.append({"role": "assistant", "content": reply})

    save_chat_messages(st.session_state.current_chat_id, owner_id, st.session_state.messages)

    with st.chat_message("assistant"):
        show_reply(reply, len(st.session_state.messages) - 1, voice_id)
