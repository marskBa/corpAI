from __future__ import annotations

import html
import io
from pathlib import Path

import streamlit as st

import database as db
from ai_service import generate_answer

st.set_page_config(
    page_title="CorpAI — корпоративний ШІ",
    page_icon="✦",
    layout="wide",
    initial_sidebar_state="expanded",
)

CHAT_PAGE = "Корпоративний AI-чат"
KNOWLEDGE_PAGE = "База знань компанії"
ANALYTICS_PAGE = "Аналітика та контроль"
TEAM_PAGE = "Команда та запрошення"

PERMISSION_LABELS = {
    "chat": "Чат із ШІ",
    "documents": "База знань (завантаження та видалення)",
    "analytics": "Аналітика та журнал запитів",
    "invites": "Запрошення нових учасників",
    "members": "Видалення співробітників",
    "manage_admins": "Призначення адміністраторів",
}


def inject_css() -> None:
    st.markdown(
        """
        <style>
          .stApp {
            background:
              radial-gradient(1200px 500px at 90% -10%, rgba(79, 70, 229, 0.10), transparent 55%),
              radial-gradient(900px 420px at -10% 0%, rgba(14, 165, 233, 0.10), transparent 50%),
              #f5f7fb;
            color: #0f172a;
          }
          html, body, [class*="css"] {
            font-family: "Segoe UI", "Helvetica Neue", sans-serif;
          }
          section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0f172a 0%, #162033 100%);
            border-right: 1px solid rgba(255, 255, 255, 0.06);
          }
          section[data-testid="stSidebar"] .stMarkdown,
          section[data-testid="stSidebar"] label,
          section[data-testid="stSidebar"] p,
          section[data-testid="stSidebar"] span {
            color: #e2e8f0;
          }
          section[data-testid="stSidebar"] .stCaption, 
          section[data-testid="stSidebar"] small {
            color: #94a3b8 !important;
          }
          section[data-testid="stSidebar"] input {
            background: #0b1220;
            color: #f8fafc;
            border: 1px solid #334155;
          }
          .brand {
            font-size: 1.35rem;
            font-weight: 700;
            letter-spacing: -0.03em;
            color: #f8fafc;
            margin-bottom: 0.15rem;
          }
          .brand span { color: #a5b4fc; }
          .user-card {
            background: rgba(255, 255, 255, 0.05);
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 16px;
            padding: 14px 14px 12px;
            margin: 8px 0 16px;
          }
          .user-name { font-size: 1.05rem; font-weight: 650; color: #f8fafc; }
          .user-role {
            display: inline-block;
            margin-top: 8px;
            padding: 3px 8px;
            border-radius: 999px;
            background: rgba(165, 180, 252, 0.16);
            color: #c7d2fe;
            font-size: 0.78rem;
          }
          .user-company { margin-top: 8px; color: #cbd5e1; font-size: 0.92rem; }
          .hero-kicker {
            color: #4f46e5;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            font-size: 0.78rem;
            margin-bottom: 8px;
          }
          .hero-title {
            font-size: 2.6rem;
            line-height: 1.1;
            letter-spacing: -0.04em;
            font-weight: 750;
            margin: 0 0 12px;
            color: #0f172a;
          }
          .hero-text { color: #475569; font-size: 1.05rem; line-height: 1.55; }
          .feature {
            background: #fff;
            border: 1px solid #e2e8f0;
            border-radius: 14px;
            padding: 12px 14px;
            margin-bottom: 10px;
          }
          .feature b { display: block; margin-bottom: 2px; }
          .panel-title {
            font-size: 1.7rem;
            letter-spacing: -0.03em;
            font-weight: 720;
            margin-bottom: 0.2rem;
          }
          [data-testid="stMetric"] {
            background: #fff;
            border: 1px solid #e2e8f0;
            border-radius: 16px;
            padding: 14px 16px 10px;
            box-shadow: 0 10px 30px rgba(15, 23, 42, 0.04);
          }
          .doc-row {
            background: #fff;
            border: 1px solid #e2e8f0;
            border-radius: 14px;
            padding: 10px 12px 2px;
            margin-bottom: 8px;
          }
          div[data-testid="stForm"] {
            background: #fff;
            border: 1px solid #e2e8f0;
            border-radius: 18px;
            padding: 8px 16px 16px;
            box-shadow: 0 16px 40px rgba(15, 23, 42, 0.05);
          }
        </style>
        """,
        unsafe_allow_html=True,
    )


def can(user: dict, permission: str) -> bool:
    return db.can(user["role"], permission)


def render_auth() -> None:
    left, right = st.columns([1.15, 0.85], gap="large")
    with left:
        st.markdown(
            """
            <div class="hero-kicker">SaaS для підприємств</div>
            <div class="hero-title">Корпоративний ШІ, який відповідає за вашими документами</div>
            <p class="hero-text">
              CorpAI ізолює дані кожної компанії, дає співробітникам чат з опорою на базу знань
              і залишає адміністраторам контроль над документами та статистикою запитів.
            </p>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            """
            <div class="feature"><b>Спільний чат для команди</b>Відповіді будуються лише за документами вашої компанії.</div>
            <div class="feature"><b>База знань</b>Адміністратор завантажує TXT і PDF — текст зберігається в SQLite.</div>
            <div class="feature"><b>Аналітика</b>Запити, співробітники та активність видні лише всередині компанії.</div>
            """,
            unsafe_allow_html=True,
        )
    with right:
        login_tab, register_tab = st.tabs(["Вхід", "Реєстрація"])
        with login_tab:
            with st.form("login_form", clear_on_submit=False):
                username = st.text_input("Логін")
                password = st.text_input("Пароль", type="password")
                submitted = st.form_submit_button("Увійти", width="stretch", type="primary")
            if submitted:
                user = db.authenticate(username, password)
                if user is None:
                    st.error("Невірний логін або пароль.")
                else:
                    st.session_state.user = user
                    st.session_state.pop("messages", None)
                    st.rerun()
        with register_tab:
            create_label = "Створити нову компанію"
            join_label = "Приєднатися за кодом запрошення"
            register_mode = st.radio("Що ви хочете зробити?", [create_label, join_label], key="register_mode")
            joining = register_mode == join_label
            mode_id = "join" if joining else "create"
            with st.form(f"register_form_{mode_id}", clear_on_submit=False):
                new_username = st.text_input(
                    "Логін", help="Від 3 до 32 символів, без пробілів.", key=f"reg_username_{mode_id}"
                )
                new_password = st.text_input(
                    "Пароль",
                    type="password",
                    help="Мінімум 6 символів. Зберігається лише хеш.",
                    key=f"reg_password_{mode_id}",
                )
                if joining:
                    invite_code = st.text_input(
                        "Код запрошення", help="Код надає адміністратор вашої компанії.", key="reg_invite_code"
                    )
                    company_name = None
                else:
                    company_name = st.text_input(
                        "Назва компанії", help="Ви станете власником нової компанії.", key="reg_company_name"
                    )
                    invite_code = None
                created = st.form_submit_button("Створити акаунт", width="stretch", type="primary")
            if created:
                try:
                    user = db.create_user(new_username, new_password, company_name=company_name, invite_code=invite_code)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.session_state.user = user
                    st.session_state.pop("messages", None)
                    st.rerun()


def render_sidebar(user: dict) -> None:
    with st.sidebar:
        st.markdown('<div class="brand">Corp<span>AI</span></div>', unsafe_allow_html=True)
        st.caption("Впровадження генеративного ШІ")
        st.markdown(
            f"""
            <div class="user-card">
              <div class="user-name">{html.escape(user["username"])}</div>
              <div class="user-role">{html.escape(user["role"])}</div>
              <div class="user-company">{html.escape(user["company_name"])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.markdown("**Google Gemini**")
        st.text_input(
            "API-ключ",
            type="password",
            key="gemini_api_key",
            placeholder="AIza...",
            help="Ключ зберігається лише в сесії браузера і не записується в базу.",
        )
        key_ready = bool((st.session_state.get("gemini_api_key") or "").strip())
        if key_ready:
            st.caption("Ключ збережено в сесії. Модель: gemini-2.5-flash.")
        else:
            st.caption("Без ключа чат не звертається до моделі. Вставте ключ із Google AI Studio.")
        st.divider()
        if st.button("Вийти", width="stretch"):
            for key in ("user", "messages", "gemini_api_key"):
                st.session_state.pop(key, None)
            st.rerun()


def ensure_messages(user: dict) -> list[dict]:
    if "messages" not in st.session_state:
        st.session_state.messages = db.get_messages(user["company_key"], user["username"])
    return st.session_state.messages


def render_chat(user: dict) -> None:
    st.markdown('<div class="panel-title">Корпоративний AI-чат</div>', unsafe_allow_html=True)
    st.caption("Відповіді спираються лише на документи вашої компанії. Історія зберігається в базі.")

    documents = db.get_document_texts(user["company_key"])
    if documents:
        st.info(f"У базі знань «{user['company_name']}»: {len(documents)} док.", icon="📄")
    elif can(user, "documents"):
        st.warning("База знань порожня. Завантажте TXT або PDF у вкладці «База знань компанії».")
    else:
        st.warning("База знань компанії поки що порожня. Попросіть адміністратора завантажити документи.")

    header_left, header_right = st.columns([4, 1])
    with header_right:
        if st.button("Очистити історію", width="stretch"):
            db.clear_messages(user["company_key"], user["username"])
            st.session_state.messages = []
            st.rerun()

    messages = ensure_messages(user)
    for message in messages:
        with st.chat_message("assistant" if message["role"] == "assistant" else "user"):
            st.markdown(message["content"])

    prompt = st.chat_input("Запитайте про регламенти, політики або факти з документів компанії")
    if not prompt:
        return

    messages.append({"role": "user", "content": prompt.strip()})
    db.add_message(user["company_key"], user["username"], "user", prompt.strip())
    with st.chat_message("user"):
        st.markdown(prompt.strip())

    with st.chat_message("assistant"):
        try:
            with st.spinner("Шукаю відповідь у документах компанії..."):
                result = generate_answer(
                    api_key=st.session_state.get("gemini_api_key", ""),
                    company_name=user["company_name"],
                    question=prompt,
                    documents=documents,
                    history=messages[:-1],
                )
            answer = result["answer"]
            tokens = result["tokens"]
            context = result["context"]
            if context["truncated"]:
                st.caption("У контекст потрапила лише частина бази знань: вона більша за ліміт вікна моделі.")
        except (ValueError, RuntimeError) as exc:
            answer = str(exc)
            tokens = None
        st.markdown(answer)

    messages.append({"role": "assistant", "content": answer})
    db.add_message(user["company_key"], user["username"], "assistant", answer)
    db.log_query(
        user["company_key"],
        user["company_name"],
        user["username"],
        prompt,
        token_count=tokens,
    )


def extract_text(filename: str, data: bytes) -> str:
    extension = Path(filename).suffix.lower()
    if extension == ".txt":
        for encoding in ("utf-8-sig", "utf-8", "cp1251"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")
    if extension == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("Встановіть pypdf: pip install -r requirements.txt") from exc
        try:
            reader = PdfReader(io.BytesIO(data))
            pages = [(page.extract_text() or "") for page in reader.pages]
        except Exception as exc:
            raise ValueError(f"Не вдалося прочитати PDF: {exc}") from exc
        return "\n".join(pages)
    raise ValueError("Допустимі лише файли .txt і .pdf.")


def render_knowledge(user: dict) -> None:
    st.markdown('<div class="panel-title">База знань компанії</div>', unsafe_allow_html=True)
    st.caption(f"Документи видимі лише співробітникам «{user['company_name']}» і використовуються в чаті як контекст.")

    uploads = st.file_uploader(
        "Завантажте регламенти, інструкції або політики",
        type=["txt", "pdf"],
        accept_multiple_files=True,
        help="Текст витягується одразу і зберігається в SQLite разом із назвою файлу.",
    )
    if st.button("Додати до бази знань", type="primary", disabled=not uploads):
        added = 0
        for uploaded in uploads:
            filename = Path(uploaded.name).name
            data = uploaded.getvalue()
            if len(data) > 8 * 1024 * 1024:
                st.error(f"«{filename}» більше 8 МБ.")
                continue
            try:
                text = extract_text(filename, data)
                db.add_document(
                    user["company_key"],
                    user["company_name"],
                    filename,
                    Path(filename).suffix.lower().lstrip(".") or "txt",
                    text,
                    user["username"],
                )
            except (ValueError, RuntimeError) as exc:
                st.error(f"«{filename}»: {exc}")
            else:
                added += 1
        if added:
            st.success(f"Додано документів: {added}.")

    documents = db.list_documents(user["company_key"])
    st.subheader(f"Завантажені документи · {len(documents)}")
    if not documents:
        st.info("Поки що немає файлів. Після завантаження співробітники зможуть ставити за ними запитання в чаті.")
        return

    for document in documents:
        with st.container():
            name_col, meta_col, action_col = st.columns([3.2, 2.4, 1])
            name_col.write(f"**{document['filename']}**")
            meta_col.caption(
                f"{document['file_type'].upper()} · {document['char_count']} симв. · "
                f"{document['uploaded_by']} · {document['uploaded_at']}"
            )
            if action_col.button("Видалити", key=f"delete_doc_{document['id']}", width="stretch"):
                db.delete_document(document["id"], user["company_key"])
                st.rerun()


def render_analytics(user: dict) -> None:
    import pandas as pd

    st.markdown('<div class="panel-title">Аналітика та контроль</div>', unsafe_allow_html=True)
    st.caption("Показники рахуються лише за вашою компанією.")

    metrics = db.company_metrics(user["company_key"])
    first, second, third = st.columns(3)
    first.metric("Усього запитів", metrics["queries"])
    second.metric("Завантажено документів", metrics["documents"])
    third.metric(
        "Активні співробітники",
        metrics["employees"],
        help="Облікові записи, зареєстровані в цій компанії.",
    )

    by_day = db.activity_by_day(user["company_key"])
    by_user = db.activity_by_user(user["company_key"])
    chart_left, chart_right = st.columns(2)
    with chart_left:
        st.subheader("Запити за днями")
        if by_day:
            st.bar_chart(pd.DataFrame(by_day), x="day", y="requests", color="#4f46e5")
        else:
            st.info("Графік з'явиться після першого запитання в чаті.")
    with chart_right:
        st.subheader("Запити за співробітниками")
        if by_user:
            st.bar_chart(pd.DataFrame(by_user), x="username", y="requests", color="#0ea5e9")
        else:
            st.info("Поки що ніхто з компанії не надсилав запити.")

    st.subheader("Останні запити")
    logs = db.recent_logs(user["company_key"])
    if not logs:
        st.info("Журнал порожній.")
        return
    frame = pd.DataFrame(logs)
    frame["question"] = frame["question"].str.replace("\n", " ", regex=False).str.slice(0, 240)
    frame = frame.rename(
        columns={
            "created_at": "Час",
            "username": "Співробітник",
            "char_count": "Символів",
            "token_count": "Токенів",
            "question": "Запитання",
        }
    )
    st.dataframe(frame, width="stretch", hide_index=True)


def render_permissions() -> None:
    import pandas as pd

    with st.expander("Які права мають ролі"):
        rows = []
        for permission, label in PERMISSION_LABELS.items():
            row = {"Право": label}
            for role in db.ROLES:
                row[role] = "✓" if db.can(role, permission) else "—"
            rows.append(row)
        st.table(pd.DataFrame(rows).set_index("Право"))


def render_members(user: dict) -> None:
    members = db.list_members(user["company_key"])
    st.subheader(f"Учасники · {len(members)}")
    for member in members:
        name_col, role_col, role_action_col, remove_col = st.columns([2.2, 2.4, 1.5, 1.3])
        is_self = member["username"] == user["username"]
        name_col.write(f"**{member['username']}**" + (" (ви)" if is_self else ""))
        role_col.caption(f"{member['role']} · з {member['created_at']}")
        if is_self:
            continue

        if can(user, "manage_admins") and member["role"] != db.ROLE_OWNER:
            if member["role"] == db.ROLE_EMPLOYEE:
                label, new_role = "Підвищити", db.ROLE_ADMIN
            else:
                label, new_role = "Понизити", db.ROLE_EMPLOYEE
            if role_action_col.button(label, key=f"role_{member['username']}", width="stretch"):
                try:
                    db.change_member_role(user["company_key"], user["username"], member["username"], new_role)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.rerun()

        if db.can_manage_member(user["role"], member["role"]):
            if remove_col.button("Видалити", key=f"remove_{member['username']}", width="stretch"):
                try:
                    db.remove_member(user["company_key"], user["username"], member["username"])
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.rerun()


def render_invites(user: dict) -> None:
    roles = db.assignable_roles(user["role"])
    if not can(user, "invites") or not roles:
        return

    st.divider()
    st.caption(
        f"Створіть одноразовий код і передайте його людині: вона зареєструється одразу в «{user['company_name']}». "
        f"Код діє {db.INVITE_TTL_DAYS} днів."
    )

    with st.form("invite_form"):
        role = st.selectbox("Роль нового користувача", list(roles), index=len(roles) - 1)
        created = st.form_submit_button("Створити запрошення", type="primary")
    if created:
        try:
            db.create_invitation(user["company_key"], role, user["username"])
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.success("Запрошення створено. Скопіюйте код зі списку нижче та передайте людині.")

    invites = db.list_invitations(user["company_key"])
    st.subheader(f"Запрошення · {len(invites)}")
    if not invites:
        st.info("Запрошень ще немає.")
        return

    now = db.now_stamp()
    for invite in invites:
        code_col, meta_col, action_col = st.columns([2.2, 3.2, 1.2])
        code_col.code(invite["code"])
        if invite["used_by"]:
            status = f"використано: {invite['used_by']}"
        elif invite["expires_at"] < now:
            status = "прострочено"
        else:
            status = f"діє до {invite['expires_at']}"
        meta_col.caption(f"{invite['role']} · {status}")
        if not invite["used_by"] and invite["role"] in roles and action_col.button(
            "Відкликати", key=f"revoke_{invite['code']}", width="stretch"
        ):
            try:
                db.revoke_invitation(invite["code"], user["company_key"], user["username"])
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.rerun()


def render_team(user: dict) -> None:
    st.markdown('<div class="panel-title">Команда та запрошення</div>', unsafe_allow_html=True)
    st.caption(f"Учасники та доступи компанії «{user['company_name']}».")
    render_permissions()
    render_members(user)
    render_invites(user)


def main() -> None:
    inject_css()
    if "gemini_api_key" not in st.session_state:
        st.session_state.gemini_api_key = ""

    user = st.session_state.get("user")
    if not user:
        render_auth()
        return

    user = db.get_user(user["id"])
    if user is None:
        for key in ("user", "messages", "gemini_api_key"):
            st.session_state.pop(key, None)
        st.rerun()
    st.session_state.user = user

    render_sidebar(user)
    pages = [CHAT_PAGE]
    if can(user, "documents"):
        pages.append(KNOWLEDGE_PAGE)
    if can(user, "analytics"):
        pages.append(ANALYTICS_PAGE)
    if can(user, "members") or can(user, "invites"):
        pages.append(TEAM_PAGE)

    selected = st.radio("Розділ", pages, horizontal=True, label_visibility="collapsed")
    if selected == CHAT_PAGE:
        render_chat(user)
    elif selected == KNOWLEDGE_PAGE and can(user, "documents"):
        render_knowledge(user)
    elif selected == ANALYTICS_PAGE and can(user, "analytics"):
        render_analytics(user)
    elif selected == TEAM_PAGE and (can(user, "members") or can(user, "invites")):
        render_team(user)


if __name__ == "__main__":
    main()
