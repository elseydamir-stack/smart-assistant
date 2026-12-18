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
    clean = re.sub(r"\s+", " ", re.sub(r"[#*`_~>\[\]\(\)\|]", " ", re.sub(t3 + r".*?" + t3, "", text, flags=re.DOTALL))).strip()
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
        clean = re.sub(r"\s+", " ", re.sub(r"[#*`_~>\[\]\(\)\|]", " ", re.sub(t3 + r".*?" + t3, "", text, flags=re.DOTALL))).strip()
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

with st.expander("📸 تصوير مسألة أو دائرة بالكاميرا", expanded=False):
    cam_pic = st.camera_input("التقط صورة ثم اكتب سؤالك بالأسفل أو أرسلها مباشرة")

sub = st.chat_input(f"اكتب، أرفق (+)، أو تحدث (🎤) في ({subj})...", accept_file=True, accept_audio=True, file_type=["pdf", "docx", "pptx", "txt", "png", "jpg", "jpeg"])

if sub:
    prompt_txt = sub.text or ("🎤 [رسالة صوتية]" if sub.audio else ("📸 اشرح وحل الصورة الملتقطة بالكاميرا." if cam_pic else "اشرح الملف المرفق."))
    files_in = sub.files or []
    audio_bytes = sub.audio.getvalue() if sub.audio else None

    if not is_clean_input(prompt_txt):
        st.warning("⚠️ من فضلك التزم بالأسلوب المهذب والمحتوى الهندسي والبرمجي.")
        st.stop()

    att_labels = [f.name for f in files_in]
    if cam_pic:
        att_labels.append("لقطة_كاميرا.jpg")
    disp = prompt_txt + (f"\n📎 `{', '.join(att_labels)}`" if att_labels else "")

    st.session_state.messages.append({"role": "user", "content": disp})
    with st.chat_message("user"):
        st.markdown(disp)

    att_txt, att_imgs = "", []
    if cam_pic:
        c_img = Image.open(cam_pic)
        st.image(c_img, width=250)
        att_imgs.append(c_img)

    for f in files_in:
        ft, fi = read_att(f)
        if ft:
            att_txt += f"\n[{f.name}]\n{ft[:10000]}"
        if fi:
            st.image(fi, width=250)
            att_imgs.append(fi)

    ctx = search_docs(prompt_txt, all_chunks, subj) if not audio_bytes else ""
    t3 = chr(96) * 3
    sys_msg = f"أنت مهندس خبير ومساعد ذكي شامل في كل العلوم، الهندسة، والبرمجة، وتتحدث بلهجة مصرية واضحة ومهذبة تماماً. ممنوع نهائياً استخدام أو ترديد أي شتائم أو ألفاظ غير لائقة. 1- الأسئلة النظرية: اشرح باللغة العربية فقط وبوضوح تام، وممنوع نهائياً كتابة أي أكواد برمجية في الأسئلة النظرية إلا إذا طلب المستخدم كلمة (كود) صراحةً. 2- الرسومات التوضيحية: إذا احتاج الشرح رسماً هندسياً أو طلب المستخدم رسماً، ارسمه مباشرة داخل بلوك {t3}python_plot ... {t3} فقط (بدون كتابة الكود في الشرح النصي، مع تفعيل ax.axis('off') في مخططات PLC وكتابة أسماء العناصر بالإنجليزية بوضوح). 3- الأسئلة البرمجية: اكتب الكود المطلوب فقط عندما يطلب المستخدم كتابة كود برمججي داخل {t3}python ... {t3}. 4- الكتب والمعرفة الخارجية: ادمج معلومات (المنهج) المرفق مع شرحك مع ذكر المصدر، وإذا كان المنهج ناقصاً أو فارغاً اعتمد فوراً على معلوماتك الواسعة دون أن تقول 'غير موجود في المنهج'."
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

    save_chat_messages(st.session_state.current_chat_id, st.session_state.messages)

    with st.chat_message("assistant"):
        show_reply(reply, len(st.session_state.messages) - 1, voice_id)
