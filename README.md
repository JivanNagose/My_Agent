# My Agent — AI Command Center

A Streamlit personal AI assistant for CSV analysis, banking report validation, anomaly detection and human-approved email drafting.

## Features
- Password-protected workspace
- OpenAI-powered natural-language assistant
- CSV upload, preview and summary
- Statistical anomaly detection in numeric columns
- Report validation (blank required cells and duplicate rows)
- Email drafting with explicit human approval before sending
- Premium dark blue/purple dashboard

## Deploy on Streamlit Community Cloud
1. Sign in at https://share.streamlit.io/ using GitHub.
2. Choose **Create app** and select the option for an existing app.
3. Repository: `JivanNagose/My_Agent`
4. Branch: `main`
5. Main file path: `app.py`
6. Under **Advanced settings → Secrets**, add:

```toml
APP_PASSWORD = "choose-a-strong-workspace-password"
OPENAI_API_KEY = "your-openai-api-key"

# Optional; required only to send approved email drafts
SMTP_USER = "your-gmail-address"
SMTP_PASS = "your-google-app-password"
```

7. Click **Deploy**. Streamlit will provide a public `*.streamlit.app` URL.

## Local run

```bash
pip install -r requirements.txt
streamlit run app.py
```

Set the same values as environment variables or in a local `.streamlit/secrets.toml` file. Never commit real secrets to GitHub.

## Security notes
- Do not store API keys, passwords, customer records or production banking data in GitHub.
- Use anonymised/sample CSV files unless you have explicit approval and a secure environment.
- Email drafts are not sent until a human selects **Approve & send**.
- Uploaded files are stored in the running app's temporary filesystem; they are not permanent storage.
- Review the application for your organisation's security, privacy and banking controls before production use.
