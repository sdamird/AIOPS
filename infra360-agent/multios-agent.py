# app.py

import os
import time
import streamlit as st
import paramiko
import winrm
from google import genai
from openai import OpenAI

APP_NAME = "🚀 Infra360 Multi-OS AIOps Agent"
SSH_TIMEOUT = 15

# -----------------------------
# AI SWITCH
# -----------------------------
USE_GROQ = True   # True = Groq, False = Gemini

# -----------------------------
# GEMINI
# -----------------------------
gemini_client = genai.Client(api_key=os.getenv("GOOGLE_API_KEY"))
GEMINI_MODEL = "gemini-2.0-flash"

# -----------------------------
# GROQ
# -----------------------------
groq_client = OpenAI(
    api_key=os.getenv("GROQ_API_KEY"),
    base_url="https://api.groq.com/openai/v1"
)
GROQ_MODEL = "llama-3.3-70b-versatile"

# -----------------------------
# COMMAND MAP
# -----------------------------
CMD_MAP = {

"Linux":{
"hostname":"hostname",
"os":"grep PRETTY_NAME /etc/os-release",
"kernel":"uname -r",
"uptime":"uptime -p",
"cpu":"top -bn1 | grep 'Cpu(s)'",
"memory":"free -m",
"disk":"df -h",
"topcpu":"ps -eo pid,cmd,%cpu --sort=-%cpu | head -5",
"errors":"journalctl -p err -n 10 --no-pager",
"network":"ip -brief a",
"ports":"ss -tulpn | head -10"
},

"Solaris":{
"hostname":"hostname",
"os":"uname -a",
"kernel":"uname -r",
"uptime":"uptime",
"cpu":"mpstat 1 1",
"memory":"vmstat 1 2",
"disk":"df -h",
"topcpu":"prstat -a 1 1 | head",
"errors":"dmesg | tail -20",
"network":"ifconfig -a",
"ports":"netstat -an | grep LISTEN"
},

"AIX":{
"hostname":"hostname",
"os":"oslevel -s",
"kernel":"oslevel",
"uptime":"uptime",
"cpu":"mpstat 1 1",
"memory":"svmon -G | head",
"disk":"df -g",
"topcpu":"ps aux | head",
"errors":"errpt | head",
"network":"ifconfig -a",
"ports":"netstat -an | grep LISTEN"
},

"HP-UX":{
"hostname":"hostname",
"os":"uname -a",
"kernel":"uname -r",
"uptime":"uptime",
"cpu":"sar -u 1 1",
"memory":"vmstat 1 2",
"disk":"bdf",
"topcpu":"top -d 1 -n 1 | head",
"errors":"dmesg | tail -20",
"network":"ifconfig -a",
"ports":"netstat -an | grep LISTEN"
},

"Windows":{
"hostname":"hostname",
"os":"wmic os get Caption",
"kernel":"wmic os get Version",
"uptime":"net stats srv | find \"Statistics since\"",
"cpu":"wmic cpu get loadpercentage",
"memory":"wmic OS get FreePhysicalMemory,TotalVisibleMemorySize",
"disk":"wmic logicaldisk get size,freespace,caption",
"topcpu":"powershell \"Get-Process | Sort CPU -desc | Select -First 5\"",
"errors":"wevtutil qe System /c:10 /rd:true /f:text",
"network":"ipconfig",
"ports":"netstat -ano | find \"LISTEN\""
}
}

# -----------------------------
# SSH
# -----------------------------
def connect_ssh(host, user, pwd):
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(hostname=host, username=user, password=pwd, timeout=SSH_TIMEOUT)
    return ssh

def run_ssh(ssh, cmd):
    try:
        stdin, stdout, stderr = ssh.exec_command(cmd)
        return stdout.read().decode() or stderr.read().decode()
    except:
        return ""

# -----------------------------
# WINDOWS
# -----------------------------
def connect_win(host, user, pwd):
    return winrm.Session(
        f'http://{host}:5985/wsman',
        auth=(user, pwd),
        transport='ntlm'
    )

def run_win(session, cmd):
    try:
        r = session.run_cmd(cmd)
        return r.std_out.decode() + r.std_err.decode()
    except:
        return ""

# -----------------------------
# OS DETECTION
# -----------------------------
def detect_os(ssh):
    try:
        stdin, stdout, stderr = ssh.exec_command("uname")
        result = stdout.read().decode().lower()

        if "linux" in result:
            return "Linux"
        elif "aix" in result:
            return "AIX"
        elif "sunos" in result:
            return "Solaris"
        elif "hp-ux" in result:
            return "HP-UX"
        else:
            return "Linux"
    except:
        return "Unknown"

# -----------------------------
# ANALYSIS (SMART)
# -----------------------------
def analyze(data):

    issues = []
    severity = "🟢 Healthy"

    cpu = data.get("cpu","").lower()
    disk = data.get("disk","").lower()
    errors = data.get("errors","").lower()

    # SSH noise
    if "kex_exchange_identification" in errors:
        issues.append("SSH scan / invalid connection attempts")
        severity = "🟡 Warning"

    elif "error" in errors:
        issues.append("System errors detected")
        severity = "🔴 Critical"

    if "90" in cpu:
        issues.append("High CPU usage")
        severity = "🔴 Critical"

    if "80%" in disk:
        issues.append("Disk usage high")
        if severity != "🔴 Critical":
            severity = "🟡 Warning"

    if not issues:
        return severity, ["System operating normally"]

    return severity, issues

# -----------------------------
# AI (SRE PROMPT)
# -----------------------------
def ai_analysis(data, issues):

    prompt = f"""
You are a Senior Multi-OS SRE (Linux, Windows, AIX, Solaris, HP-UX).

IMPORTANT:
- Ignore noise (SSH scans, invalid protocols)
- Only mark CRITICAL for real system issues

OUTPUT:
Severity:
Root Cause:
Explanation:
Fix:

System Data:
{str(data)[:1500]}
"""

    if USE_GROQ:
        try:
            response = groq_client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[{"role": "user", "content": prompt}]
            )
            return response.choices[0].message.content
        except:
            return f"Fallback: {', '.join(issues)}"
    else:
        try:
            res = gemini_client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt
            )
            return res.text
        except:
            return f"Fallback: {', '.join(issues)}"

# -----------------------------
# UI
# -----------------------------
st.set_page_config(page_title=APP_NAME, layout="wide")
st.title(APP_NAME)

col1, col2 = st.columns(2)

with col1:
    servers = st.text_area("Servers", "34.207.123.71")

with col2:
    user = st.text_input("Username")
    pwd = st.text_input("Password", type="password")

# -----------------------------
# RUN
# -----------------------------
if st.button("🚀 Run Infra360"):

    server_list = [s.strip() for s in servers.splitlines() if s.strip()]
    results = []

    for host in server_list:

        try:
            ssh = connect_ssh(host, user, pwd)
            os_type = detect_os(ssh)

            data = {"host":host,"os":os_type}

            if os_type in CMD_MAP:
                for k,cmd in CMD_MAP[os_type].items():
                    data[k] = run_ssh(ssh,cmd)
            else:
                data["error"] = "Unsupported OS"

            ssh.close()

        except:
            try:
                session = connect_win(host,user,pwd)
                data = {"host":host,"os":"Windows"}

                for k,cmd in CMD_MAP["Windows"].items():
                    data[k] = run_win(session,cmd)

            except Exception as e:
                data = {"host":host,"error":str(e)}

        results.append(data)
        time.sleep(1)

    # SUMMARY
    st.subheader("📊 Executive Summary")

    summary = []
    for r in results:
        if "error" in r:
            status = "🔴 Critical"
        else:
            status, _ = analyze(r)

        summary.append({
            "Server": r.get("host"),
            "OS": r.get("os"),
            "Status": status
        })

    st.table(summary)

    # DETAILS
    for r in results:

        st.markdown("---")
        st.header(r.get("host"))

        if "error" in r:
            st.error(r["error"])
            continue

        for k,v in r.items():
            if k in ["host","os"]: continue
            with st.expander(k.upper()):
                st.code(v)

        severity, issues = analyze(r)

        st.subheader("🔍 Analysis")
        st.write(severity)

        for i in issues:
            st.write(f"• {i}")

        if severity != "🟢 Healthy":
            st.subheader("🤖 AI Insight")
            st.write(ai_analysis(r, issues))
