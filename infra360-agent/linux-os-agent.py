# app.py

import os
import json
import streamlit as st
import paramiko
from concurrent.futures import ThreadPoolExecutor
from openai import OpenAI

APP_NAME="Infra360 Agent"
SSH_TIMEOUT=15
MAX_THREADS=10
OPENAI_MODEL="llama-3.3-70b-versatile"

client = OpenAI(
 api_key=os.getenv("GROQ_API_KEY"),
 base_url="https://api.groq.com/openai/v1"
)

# ---------------------------------
# COMMAND MAP
# ---------------------------------

CMD_MAP={

"Linux":{
"hostname":"hostname",
"os":"cat /etc/os-release | head -1",
"kernel":"uname -r",
"uptime":"uptime -p",
"load":"uptime",
"mpstat":"mpstat -P ALL 1 3",
"cputrend":"sar -u 1 3",
"runqueue":"sar -q 1 3",
"memory":"free -m",
"swap":"swapon --show",
"paging":"sar -W 1 3",
"disk":"df -h",
"inodes":"df -i",
"diskio":"iostat -xz 1 3",
"topcpu":"ps -eo pid,cmd,%cpu --sort=-%cpu | head -10",
"topmem":"ps -eo pid,cmd,%mem --sort=-%mem | head -10",
"failed":"systemctl --failed --no-pager",
"errors":"journalctl -p err -n 50 --no-pager",
"dmesg":"dmesg | tail -50",
"ip":"ip a",
"route":"ip route",
"ports":"ss -tulpn",
"tcpstats":"sar -n TCP,DEV 1 3",
"ntp":"chronyc sources || ntpq -p",
"lvm":"vgs; pvs; lvs"
}

}

# ---------------------------------
# UI
# ---------------------------------

st.set_page_config(
page_title=APP_NAME,
layout="wide"
)

st.title(APP_NAME)

servers_input=st.text_area(
"Enter Servers",
"server1"
)

st.write(
"Infra360 tries passwordless SSH first"
)

use_manual_creds=st.checkbox(
"Use manual credentials only if needed"
)

ssh_user=""
ssh_pass=""

if use_manual_creds:

    ssh_user=st.text_input(
    "SSH Username"
    )

    ssh_pass=st.text_input(
    "SSH Password",
    type="password"
    )

# ---------------------------------
# FUNCTIONS
# ---------------------------------

def run_cmd(ssh,cmd):

    stdin,stdout,stderr=ssh.exec_command(cmd)

    out=stdout.read().decode().strip()
    err=stderr.read().decode().strip()

    return out if out else err


def detect_os(ssh):

    try:

        x=run_cmd(
        ssh,
        "uname -s"
        )

        if "Linux" in x:
            return "Linux"

        if "SunOS" in x:
            return "Solaris"

        if "AIX" in x:
            return "AIX"

    except:
        pass

    return "Linux"


# 🔥 ONLY FIXED FUNCTION
def connect_server(host):

    ssh=paramiko.SSHClient()
    ssh.set_missing_host_key_policy(
    paramiko.AutoAddPolicy()
    )

    try:

       # 🔥 FIXED PASSWORDLESS SSH
       ssh.connect(
       hostname=host,
       username="ec2-user",
       key_filename=os.path.expanduser("~/.ssh/id_rsa"),
       look_for_keys=True,
       allow_agent=True,
       timeout=SSH_TIMEOUT
       )

       return ssh,"SSH-Key"

    except Exception as e:

       if not ssh_user or not ssh_pass:

          raise Exception(
          f"Passwordless failed: {e}. Re-run with credential checkbox."
          )

       ssh.connect(
       hostname=host,
       username=ssh_user,
       password=ssh_pass,
       timeout=SSH_TIMEOUT
       )

       return ssh,"Password"


def collect_server(host):

    try:

       ssh,auth=connect_server(host)

       os_type=detect_os(ssh)

       cmds=CMD_MAP[os_type]

       data={

       "host":host,
       "auth_mode":auth,
       "os_detected":os_type

       }

       for k,v in cmds.items():

           data[k]=run_cmd(
           ssh,
           v
           )

       ssh.close()

       return data

    except Exception as e:

       return {

       "host":host,
       "error":str(e)

       }


def ai_analysis(data):

    prompt=f"""

Analyze this server health data:

{json.dumps(data,indent=2)}

Return exactly:

Overall Health:
Severity:
Root Cause:
Diagnostic Commands:
Fix Commands:
Risk:
Recommendation:

"""

    try:

       r=client.chat.completions.create(

       model=OPENAI_MODEL,

       messages=[

       {
       "role":"system",
       "content":"You are a senior Linux SRE."
       },

       {
       "role":"user",
       "content":prompt
       }

       ],

       temperature=0.2

       )

       return r.choices[0].message.content

    except Exception as e:

       return f"AI error: {e}"


# ---------------------------------
# RUN
# ---------------------------------

if st.button("Run Infra360"):

    servers=[

    s.strip()

    for s in
    servers_input.splitlines()

    if s.strip()

    ]

    with st.spinner(
    "Collecting data..."
    ):

        with ThreadPoolExecutor(
        max_workers=MAX_THREADS
        ) as ex:

            results=list(
            ex.map(
            collect_server,
            servers
            )
            )

    st.subheader(
    "Server Health Summary"
    )

    summary=[]

    for r in results:

        summary.append({

        "Server":r.get("host"),

        "Status":
        "Error"
        if "error" in r
        else "Collected",

        "Auth":
        r.get("auth_mode","N/A"),

        "OS":
        r.get("os_detected","N/A")

        })

    st.table(summary)

    for r in results:

        st.markdown("---")

        st.header(
        f"Server {r['host']}"
        )

        if "error" in r:

            st.error(
            r["error"]
            )

            continue

        st.subheader(
        "Health Summary"
        )

        st.write(
        f"OS: {r.get('os_detected')}"
        )
        st.write(
        f"Uptime: {r.get('uptime','Unknown')}"
        )

        st.write(
        f"Auth: {r.get('auth_mode')}"
        )

        if "^*" in r.get("ntp",""):
            st.write("NTP: Synced")
        else:
            st.write("NTP: Check")

        with st.expander("CPU Details"):
            st.code(r.get("mpstat",""))
            st.code(r.get("cputrend",""))
            st.code(r.get("runqueue",""))

        with st.expander("Memory Details"):
            st.code(r.get("memory",""))
            st.code(r.get("swap",""))
            st.code(r.get("paging",""))

        with st.expander("Disk Details"):
            st.code(r.get("disk",""))
            st.code(r.get("inodes",""))
            st.code(r.get("diskio",""))

        with st.expander("Process Details"):
            st.code(r.get("topcpu",""))
            st.code(r.get("topmem",""))

        with st.expander("Services + Logs"):
            st.code(r.get("failed",""))
            st.code(r.get("errors",""))
            st.code(r.get("dmesg",""))

        with st.expander("Network"):
            st.code(r.get("ip",""))
            st.code(r.get("route",""))
            st.code(r.get("ports",""))
            st.code(r.get("tcpstats",""))

        with st.expander("Time Sync"):
            st.code(r.get("ntp",""))

        with st.expander("Storage LVM"):
            st.code(r.get("lvm",""))

        with st.spinner(
        f"AI analyzing {r['host']}..."
        ):

            analysis=ai_analysis(r)

        st.subheader(
        "AI Diagnosis"
        )

        st.code(analysis)
