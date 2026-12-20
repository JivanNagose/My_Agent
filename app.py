import json
import os
import smtplib
import tempfile
from email.message import EmailMessage

import pandas as pd
import streamlit as st
from openai import OpenAI

st.set_page_config(page_title="My Agent | AI Command Center", page_icon="🤖", layout="wide")
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")


def secret(key):
    try:
        value = st.secrets.get(key)
        if value:
            return value
    except Exception:
        pass
    return os.environ.get(key)


def styles():
    st.markdown(r"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap');
    :root{--muted:#9aa4c4;--line:#273453}
    html,body,[class*="css"]{font-family:'DM Sans',sans-serif}
    .stApp{background:radial-gradient(ellipse at 12% 0%,rgba(70,91,180,.18),transparent 34%),radial-gradient(ellipse at 90% 10%,rgba(130,75,220,.14),transparent 28%),#080e1d;color:#e8eaf6}
    [data-testid="stHeader"]{background:rgba(8,14,29,.75)}
    [data-testid="stSidebar"]{background:linear-gradient(180deg,#101a32,#0b1326);border-right:1px solid var(--line)}
    [data-testid="stSidebar"] *{color:#e8eaf6}
    h1,h2,h3{font-family:'Space Grotesk',sans-serif!important;letter-spacing:-.035em}
    .hero{padding:26px 28px;border:1px solid #34446b;border-radius:22px;background:linear-gradient(115deg,rgba(48,83,170,.35),rgba(105,62,171,.28)),#111a31;box-shadow:0 18px 55px #0004;margin-bottom:22px}
    .kicker{color:#b8c7ff;font-size:.78rem;text-transform:uppercase;letter-spacing:.16em;font-weight:700}
    .hero-title{font-family:'Space Grotesk';font-size:2rem;font-weight:700;margin:8px 0 4px;color:white}
    .hero-copy,.muted{color:#c1c9e1}
    .metric{border:1px solid var(--line);border-radius:17px;padding:17px 18px;background:linear-gradient(145deg,#172340,#0f182d);min-height:112px}
    .metric-label{color:var(--muted);font-size:.82rem}.metric-value{color:white;font-family:'Space Grotesk';font-size:1.75rem;font-weight:700;margin-top:7px}.metric-note{color:#8ea6ff;font-size:.75rem;margin-top:3px}
    .tile{border:1px solid var(--line);border-radius:16px;padding:18px;background:rgba(17,26,49,.78);margin-bottom:10px}
    .tag{display:inline-block;border:1px solid #40568c;background:#18294d;color:#c9d5ff;padding:4px 9px;border-radius:999px;font-size:.72rem;margin:3px}
    div.stButton>button,div[data-testid="stFormSubmitButton"]>button{border:1px solid #6d82df;border-radius:11px;background:linear-gradient(100deg,#3869d8,#7852d6);color:white;font-weight:700;min-height:42px}
    div.stButton>button:hover{border-color:#aab9ff;color:white;filter:brightness(1.12)}
    .stTextInput input,.stTextArea textarea{background:#101a31!important;color:#edf0ff!important;border-color:#344365!important}
    [data-testid="stChatMessage"]{background:rgba(20,31,56,.78);border:1px solid #263657;border-radius:15px}
    [data-testid="stFileUploader"]{background:rgba(17,26,49,.65);border:1px dashed #52689e;border-radius:14px;padding:10px}
    hr{border-color:#273453!important} footer{visibility:hidden}
    </style>""", unsafe_allow_html=True)


def init():
    ss = st.session_state
    ss.setdefault("authed", False)
    ss.setdefault("upload_dir", tempfile.mkdtemp(prefix="my_agent_"))
    ss.setdefault("files", {})
    ss.setdefault("history", [])
    ss.setdefault("display", [])
    ss.setdefault("pending_email", None)


def login():
    if not secret("APP_PASSWORD"):
        st.error("APP_PASSWORD is missing. Add it in your hosting platform's Secrets settings.")
        st.stop()
    if not st.session_state.authed:
        st.markdown('<div class="hero"><div class="kicker">SECURE WORKSPACE</div><div class="hero-title">Welcome to My Agent</div><div class="hero-copy">Your AI command center for banking analysis and automation.</div></div>', unsafe_allow_html=True)
        with st.form("login_form"):
            password = st.text_input("Workspace password", type="password")
            submitted = st.form_submit_button("Unlock workspace", use_container_width=True)
        if submitted:
            if password == secret("APP_PASSWORD"):
                st.session_state.authed = True
                st.rerun()
            st.error("Incorrect password. Please try again.")
        st.stop()


SYSTEM_PROMPT = """You are My Agent, a careful banking and automation assistant.
- Use tools to inspect uploaded CSV data; never invent figures.
- Explain findings in plain language and put key results first.
- Ask when a filename or column is ambiguous.
- send_email creates a draft only. A human must approve it in the app before sending.
- Never claim an email was sent unless SMTP sending succeeds.
- Encourage anonymised/sample data. Never request passwords or secrets."""


def path(name):
    return os.path.join(st.session_state.upload_dir, os.path.basename(name))


def dataframe(filename):
    if filename not in st.session_state.files:
        raise ValueError(f"File '{filename}' is not uploaded. Add it in Files & Data first.")
    return pd.read_csv(path(filename))


def analyse_csv(filename):
    df = dataframe(filename)
    return json.dumps({"filename": filename, "rows": len(df), "columns": list(df.columns),
        "missing_values": df.isna().sum().to_dict(), "duplicate_rows": int(df.duplicated().sum()),
        "numeric_summary": df.select_dtypes(include="number").describe().round(2).to_dict()}, default=str)


def find_anomalies(filename, column):
    df = dataframe(filename)
    if column not in df.columns:
        raise ValueError(f"Column '{column}' not found. Available: {list(df.columns)}")
    values = pd.to_numeric(df[column], errors="coerce")
    std = values.std()
    if pd.isna(std) or std == 0:
        return json.dumps({"anomaly_count": 0, "note": "Not enough variation to calculate z-score anomalies."})
    mask = ((values - values.mean()) / std).abs() > 3
    return json.dumps({"anomaly_count": int(mask.sum()), "column": column,
        "rows": df.loc[mask].head(25).to_dict(orient="records")}, default=str)


def validate_report(filename, required_columns):
    df = dataframe(filename)
    missing = [c for c in required_columns if c not in df.columns]
    present = [c for c in required_columns if c in df.columns]
    blanks = df[present].isna().sum()
    return json.dumps({"filename": filename, "missing_columns": missing,
        "blank_cells_in_required": blanks.to_dict(), "duplicate_rows": int(df.duplicated().sum()),
        "passed": not missing and int(blanks.sum()) == 0}, default=str)


def prepare_email(to, subject, body):
    st.session_state.pending_email = {"to": to, "subject": subject, "body": body}
    return "Email draft prepared. Waiting for human approval in the app. NOT sent yet."


def tool(name, desc, props, required):
    return {"type": "function", "function": {"name": name, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": required}}}


S = {"type": "string"}
TOOLS = [
    tool("analyse_csv", "Summarise an uploaded CSV.", {"filename": S}, ["filename"]),
    tool("find_anomalies", "Find statistical outliers in a numeric CSV column.", {"filename": S, "column": S}, ["filename", "column"]),
    tool("validate_report", "Check required columns, blank cells and duplicate rows.", {"filename": S, "required_columns": {"type": "array", "items": S}}, ["filename", "required_columns"]),
    tool("send_email", "Prepare an email draft for human approval; do not send it.", {"to": S, "subject": S, "body": S}, ["to", "subject", "body"]),
]
FUNCTIONS = {"analyse_csv": analyse_csv, "find_anomalies": find_anomalies,
             "validate_report": validate_report, "send_email": prepare_email}


def run_agent(prompt):
    api_key = secret("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is missing. Add it in app Secrets.")
    client = OpenAI(api_key=api_key)
    history = st.session_state.history
    if not history:
        history.append({"role": "system", "content": SYSTEM_PROMPT})
    history.append({"role": "user", "content": prompt})
    for _ in range(8):
        msg = client.chat.completions.create(model=MODEL, messages=history, tools=TOOLS).choices[0].message
        history.append(msg.model_dump(exclude_none=True))
        if not msg.tool_calls:
            return msg.content or "I couldn't produce a response. Please try again."
        for call in msg.tool_calls:
            try:
                result = FUNCTIONS[call.function.name](**json.loads(call.function.arguments or "{}"))
            except Exception as exc:
                result = f"Tool error: {exc}"
            history.append({"role": "tool", "tool_call_id": call.id, "content": str(result)})
    return "Stopped after the maximum number of tool steps. Please narrow your request."


def smtp_send(draft):
    user, password = secret("SMTP_USER"), secret("SMTP_PASS")
    if not user or not password:
        raise RuntimeError("SMTP_USER or SMTP_PASS is missing from app Secrets.")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = user, draft["to"], draft["subject"]
    msg.set_content(draft["body"])
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)


def hero(title, subtitle, kicker="MY AGENT / AI COMMAND CENTER"):
    st.markdown(f'<div class="hero"><div class="kicker">{kicker}</div><div class="hero-title">{title}</div><div class="hero-copy">{subtitle}</div></div>', unsafe_allow_html=True)


def metric(label, value, note):
    st.markdown(f'<div class="metric"><div class="metric-label">{label}</div><div class="metric-value">{value}</div><div class="metric-note">{note}</div></div>', unsafe_allow_html=True)


def sidebar():
    with st.sidebar:
        st.markdown("## ✦ My Agent")
        st.caption("PERSONAL AI WORKSPACE")
        st.markdown('<span class="tag">● SYSTEM READY</span><span class="tag">GPT POWERED</span>', unsafe_allow_html=True)
        page = st.radio("WORKSPACE", ["Overview", "AI Assistant", "Files & Data", "Report Validation", "Email Approval"], label_visibility="collapsed")
        st.divider()
        st.caption(f"📁 {len(st.session_state.files)} uploaded file(s)")
        st.caption(f"💬 {sum(1 for role, _ in st.session_state.display if role == 'user')} chat prompts")
        st.divider()
        if st.button("↪ Sign out", use_container_width=True):
            st.session_state.authed = False
            st.session_state.history = []
            st.session_state.display = []
            st.rerun()
        st.caption("Use anonymised or sample data only.")
    return page


def overview():
    hero("Your work, accelerated.", "A focused AI workspace for banking data, report checks and approved email workflows.")
    c1, c2, c3, c4 = st.columns(4)
    with c1: metric("Uploaded files", len(st.session_state.files), "CSV data sources")
    with c2: metric("Chat requests", sum(1 for r, _ in st.session_state.display if r == "user"), "This session")
    with c3: metric("Email drafts", int(st.session_state.pending_email is not None), "Awaiting approval")
    with c4: metric("Agent status", "Ready", "Tools available")
    st.write("")
    left, right = st.columns([1.2, 1])
    with left:
        st.markdown("### ✨ What can I help with?")
        for title, detail in [("Analyse a report", "Rows, columns, missing values and numeric statistics."),
            ("Detect anomalies", "Find unusual values in numeric columns using z-scores."),
            ("Validate a file", "Check required fields, blanks and duplicate rows."),
            ("Prepare an email", "Draft a message for your approval before sending.")]:
            st.markdown(f'<div class="tile"><b>{title}</b><br><span class="muted">{detail}</span></div>', unsafe_allow_html=True)
    with right:
        st.markdown("### 🚀 Quick start")
        for i, prompt in enumerate(["Summarise the uploaded transactions.csv file", "Find anomalies in the Amount column of transactions.csv", "Validate transactions.csv for columns Date, Reference, Amount"]):
            if st.button(prompt, key=f"quick_{i}", use_container_width=True):
                st.session_state.pending_prompt = prompt
                st.rerun()
        st.markdown('<div class="tile"><b>Privacy reminder</b><br><span class="muted">Mask customer names, account numbers and confidential fields before uploading.</span></div>', unsafe_allow_html=True)


def files_page():
    hero("Files & data", "Upload CSV files and inspect their structure before analysis.", "DATA WORKSPACE")
    uploads = st.file_uploader("Add CSV files", type=["csv"], accept_multiple_files=True)
    if uploads:
        for upload in uploads:
            name = os.path.basename(upload.name)
            with open(path(name), "wb") as handle:
                handle.write(upload.getbuffer())
            st.session_state.files[name] = True
        st.success(f"Uploaded {len(uploads)} file(s).")
    if not st.session_state.files:
        st.info("No files uploaded yet. Add a CSV file to get started.")
        return
    for name in list(st.session_state.files):
        with st.expander(f"📄 {name}", expanded=True):
            try:
                df = dataframe(name)
                a, b, c = st.columns(3)
                a.metric("Rows", len(df)); b.metric("Columns", len(df.columns)); c.metric("Duplicate rows", int(df.duplicated().sum()))
                st.dataframe(df.head(10), use_container_width=True)
                st.caption("Columns: " + ", ".join(map(str, df.columns)))
            except Exception as exc:
                st.error(str(exc))


def chat_page():
    hero("Talk to your agent.", "Ask naturally. Your agent can inspect uploaded CSVs and prepare email drafts.", "AI ASSISTANT")
    for role, content in st.session_state.display:
        with st.chat_message(role): st.markdown(content)
    prompt = st.chat_input("Ask about a CSV, validate a report, find anomalies, or draft an email…")
    if "pending_prompt" in st.session_state:
        prompt = st.session_state.pop("pending_prompt")
    if prompt:
        st.session_state.display.append(("user", prompt))
        with st.chat_message("user"): st.markdown(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Agent is thinking and using tools…"):
                try: answer = run_agent(prompt)
                except Exception as exc: answer = f"**I couldn't complete that request.** {exc}"
            st.markdown(answer)
        st.session_state.display.append(("assistant", answer))


def validation_page():
    hero("Report validation", "Run a structural check on a CSV without writing a prompt.", "QUALITY CONTROL")
    if not st.session_state.files:
        st.info("Upload a CSV first in Files & Data."); return
    filename = st.selectbox("Select file", list(st.session_state.files))
    df = dataframe(filename)
    columns = list(map(str, df.columns))
    required = st.multiselect("Required columns", columns, default=columns[:min(3, len(columns))])
    if st.button("Run validation", use_container_width=True):
        blanks = df[required].isna().sum() if required else pd.Series(dtype=int)
        duplicates = int(df.duplicated().sum())
        passed = int(blanks.sum()) == 0
        if passed: st.success("Validation passed — selected columns are present and contain no blank cells.")
        else: st.error("Validation failed — review blank-cell counts.")
        a, b, c = st.columns(3)
        a.metric("Required columns", len(required)); b.metric("Blank required cells", int(blanks.sum())); c.metric("Duplicate rows", duplicates)
        st.json({"file": filename, "required_columns": required, "blank_cells": blanks.to_dict(), "duplicate_rows": duplicates, "passed": passed})


def email_page():
    hero("Email approval", "Review AI-prepared drafts. Nothing is sent until you explicitly approve it.", "HUMAN IN THE LOOP")
    draft = st.session_state.pending_email
    if not draft:
        st.info("No email drafts are waiting. Ask the AI Assistant to prepare one."); return
    with st.container(border=True):
        st.markdown("### ✉️ Draft awaiting approval")
        st.write("**To:**", draft["to"]); st.write("**Subject:**", draft["subject"])
        st.text_area("Message", value=draft["body"], height=220, disabled=True)
        approve, cancel = st.columns(2)
        with approve:
            if st.button("✓ Approve & send", use_container_width=True):
                try:
                    smtp_send(draft); st.success("Email sent successfully."); st.session_state.pending_email = None
                except Exception as exc: st.error(f"Email was not sent: {exc}")
        with cancel:
            if st.button("Cancel draft", use_container_width=True):
                st.session_state.pending_email = None; st.rerun()


styles(); init(); login()
page = sidebar()
if page == "Overview": overview()
elif page == "AI Assistant": chat_page()
elif page == "Files & Data": files_page()
elif page == "Report Validation": validation_page()
elif page == "Email Approval": email_page()
st.markdown('<div style="text-align:center;color:#697797;font-size:.75rem;padding:26px 0 8px">MY AGENT • AI COMMAND CENTER • Verify important results before operational use.</div>', unsafe_allow_html=True)
