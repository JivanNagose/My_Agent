import json
import os
import smtplib
import tempfile
from email.message import EmailMessage

import pandas as pd
import streamlit as st
from openai import OpenAI

st.set_page_config(page_title="Banking & Automation Agent", page_icon="🤖")
MODEL = "gpt-4o-mini"


def secret(key):
    try:
        return st.secrets[key]
    except Exception:
        return os.environ.get(key)


# ---------- Login gate ----------
if not secret("APP_PASSWORD"):
    st.error("APP_PASSWORD is not set. Add it in your host's secrets and reload.")
    st.stop()
if not st.session_state.get("authed"):
    pw = st.text_input("Password", type="password")
    if pw:
        if pw == secret("APP_PASSWORD"):
            st.session_state.authed = True
            st.rerun()
        else:
            st.error("Wrong password.")
    st.stop()

client = OpenAI(api_key=secret("OPENAI_API_KEY"))

SYSTEM_PROMPT = """You are a careful banking and automation assistant.
- Use tools to read real data; never guess numbers.
- Explain findings in plain language, key figures first.
- To email something, call send_email. It only prepares a draft; a human must
  press Approve in the app. Never say an email was sent.
- Do not reveal or request passwords, account numbers or other secrets."""

# ---------- Session state ----------
ss = st.session_state
ss.setdefault("upload_dir", tempfile.mkdtemp())
ss.setdefault("history", [{"role": "system", "content": SYSTEM_PROMPT}])
ss.setdefault("display", [])
ss.setdefault("pending_email", None)


def _path(name):
    return os.path.join(ss.upload_dir, os.path.basename(name))


# ---------- Tools ----------
def analyse_csv(filename):
    df = pd.read_csv(_path(filename))
    return json.dumps({
        "rows": len(df), "columns": list(df.columns),
        "missing_values": df.isna().sum().to_dict(),
        "numeric_summary": df.describe().round(2).to_dict(),
    }, default=str)


def find_anomalies(filename, column):
    df = pd.read_csv(_path(filename))
    s = pd.to_numeric(df[column], errors="coerce")
    out = df[((s - s.mean()) / s.std()).abs() > 3]
    return json.dumps({"anomaly_count": len(out),
                       "rows": out.head(20).to_dict(orient="records")}, default=str)


def validate_report(filename, required_columns):
    df = pd.read_csv(_path(filename))
    missing = [c for c in required_columns if c not in df.columns]
    present = [c for c in required_columns if c in df.columns]
    blanks = df[present].isna().sum()
    return json.dumps({
        "missing_columns": missing,
        "blank_cells_in_required": blanks.to_dict(),
        "duplicate_rows": int(df.duplicated().sum()),
        "passed": not missing and blanks.sum() == 0,
    })


def send_email(to, subject, body):
    ss.pending_email = {"to": to, "subject": subject, "body": body}
    return "Draft prepared. Waiting for human approval in the app. NOT sent yet."


FUNCS = {f.__name__: f for f in (analyse_csv, find_anomalies, validate_report, send_email)}


def tool(name, desc, props, req):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": req}}}


S = {"type": "string"}
TOOLS = [
    tool("analyse_csv", "Summarise an uploaded CSV.", {"filename": S}, ["filename"]),
    tool("find_anomalies", "Find outliers in a numeric column.",
         {"filename": S, "column": S}, ["filename", "column"]),
    tool("validate_report", "Validate an uploaded CSV's structure.",
         {"filename": S, "required_columns": {"type": "array", "items": S}},
         ["filename", "required_columns"]),
    tool("send_email", "Prepare an email draft for human approval.",
         {"to": S, "subject": S, "body": S}, ["to", "subject", "body"]),
]


def run_agent(user_input, max_steps=8):
    ss.history.append({"role": "user", "content": user_input})
    for _ in range(max_steps):
        msg = client.chat.completions.create(
            model=MODEL, messages=ss.history, tools=TOOLS).choices[0].message
        ss.history.append(msg)
        if not msg.tool_calls:
            return msg.content
        for call in msg.tool_calls:
            try:
                result = FUNCS[call.function.name](**json.loads(call.function.arguments))
            except Exception as e:
                result = f"Tool error: {e}"
            ss.history.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return "Stopped: too many steps."


def smtp_send(d):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = secret("SMTP_USER"), d["to"], d["subject"]
    msg.set_content(d["body"])
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(secret("SMTP_USER"), secret("SMTP_PASS"))
        s.send_message(msg)


# ---------- UI ----------
st.title("🤖 Banking & Automation Agent")
st.caption("Use sample or anonymised data only on public hosting.")

with st.sidebar:
    files = st.file_uploader("Upload CSV files", type="csv", accept_multiple_files=True)
    for f in files or []:
        with open(_path(f.name), "wb") as out:
            out.write(f.getbuffer())
    if files:
        st.write("Available to the agent:", ", ".join(f.name for f in files))

for role, text in ss.display:
    st.chat_message(role).write(text)

if ss.pending_email:
    d = ss.pending_email
    with st.container(border=True):
        st.subheader("Email awaiting approval")
        st.write(f"**To:** {d['to']}  \n**Subject:** {d['subject']}")
        st.text(d["body"])
        c1, c2 = st.columns(2)
        if c1.button("✅ Approve & send"):
            try:
                smtp_send(d)
                st.success("Email sent.")
            except Exception as e:
                st.error(f"Send failed: {e}")
            ss.pending_email = None
        if c2.button("❌ Cancel"):
            ss.pending_email = None
            st.rerun()

if prompt := st.chat_input("Ask the agent, e.g. 'Analyse transactions.csv'"):
    ss.display.append(("user", prompt))
    st.chat_message("user").write(prompt)
    with st.spinner("Working..."):
        reply = run_agent(prompt)
    ss.display.append(("assistant", reply))
    st.rerun()
