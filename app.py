import streamlit as st
import subprocess
import pandas as pd
import json
import os
import time

st.set_page_config(page_title="Candidate Finder AI", page_icon="🕵️‍♂️", layout="wide")

st.markdown("""
    # 🕵️‍♂️ Candidate Finder AI
    Sourcing and evaluating technical talent using Gemini CLI.
""")

with st.sidebar:
    st.header("Settings")
    target_count = st.number_input("Target Number of Candidates", min_value=1, max_value=100, value=20)
    st.info("This app uses the Gemini CLI to search LinkedIn and evaluate candidate fit.")

# User Inputs
col1, col2 = st.columns(2)
with col1:
    jd_url = st.text_input("Job Description URL", placeholder="https://careers.google.com/jobs/results/...")
with col2:
    location = st.text_input("Target Location", placeholder="Taiwan")

if st.button("Start AI Sourcing", type="primary"):
    if not jd_url or not location:
        st.error("Please provide both a JD URL and a Location.")
    else:
        # Determine the file name based on JD URL slug (simple version)
        slug = jd_url.split('/')[-1].split('?')[0]
        output_file = f"candidates-{slug}.jsonl"
        
        # In a real deployment, we'd ensure the skill is available to the CLI
        # For this wrapper, we assume the SKILL.md is in the same directory
        command = f"gemini /candidate-finder '{jd_url}' --location '{location}' --target {target_count}"
        
        st.subheader("AI Process Logs")
        log_area = st.empty()
        status_text = st.status("AI Agent is working...", expanded=True)
        
        # Start the process
        try:
            process = subprocess.Popen(
                command, 
                shell=True, 
                stdout=subprocess.PIPE, 
                stderr=subprocess.STDOUT, 
                text=True,
                bufsize=1
            )
            
            full_log = ""
            for line in iter(process.stdout.readline, ""):
                full_log += line
                log_area.code(full_log[-2000:]) # Show latest logs
                
            process.stdout.close()
            return_code = process.wait()
            
            status_text.update(label="AI Sourcing Complete!", state="complete", expanded=False)
            
            # Read and display results
            if os.path.exists(output_file):
                candidates = []
                with open(output_file, 'r') as f:
                    for line in f:
                        try:
                            candidates.append(json.loads(line))
                        except:
                            continue
                
                if candidates:
                    df = pd.DataFrame(candidates)
                    st.divider()
                    st.subheader("Qualified Candidates")
                    
                    # Sort and display
                    df = df.sort_values(by="score", ascending=False)
                    st.dataframe(
                        df, 
                        column_config={
                            "profile_url": st.column_config.LinkColumn("LinkedIn Profile"),
                            "score": st.column_config.ProgressColumn("Fit Score", min_value=0, max_value=1, format="%.2f")
                        },
                        hide_index=True,
                        use_container_width=True
                    )
                    
                    # Download
                    csv = df.to_csv(index=False).encode('utf-8')
                    st.download_button(
                        "Download Results (CSV)",
                        csv,
                        f"candidates_{location}.csv",
                        "text/csv",
                        key='download-csv'
                    )
                else:
                    st.warning("AI finished but no qualified candidates were found.")
            else:
                st.error(f"Output file {output_file} was not generated. Check logs above.")
                
        except Exception as e:
            st.error(f"An error occurred: {str(e)}")
