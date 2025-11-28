
import streamlit as st
import pandas as pd
import os
import re
import io
import time
import datetime
from dotenv import load_dotenv
import matplotlib.pyplot as plt
import seaborn as sns
from src.database import DatabaseManager
from src.llm import GeminiClient
from src.email_service import EmailService
import extra_streamlit_components as stx

# Load environment variables
load_dotenv()

# Allow OAuth over HTTP for localhost
os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'

# Page Config
st.set_page_config(page_title="AI SQL Analyst", page_icon="📊", layout="wide")

# Initialize Session State
if "messages" not in st.session_state:
    st.session_state.messages = []
if "db_manager" not in st.session_state:
    st.session_state.db_manager = DatabaseManager()
if "gemini_client" not in st.session_state:
    st.session_state.gemini_client = None
if "email_service" not in st.session_state:
    st.session_state.email_service = EmailService()
if "step_history" not in st.session_state:
    st.session_state.step_history = []
if "query_input" not in st.session_state:
    st.session_state.query_input = ""
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "username" not in st.session_state:
    st.session_state.username = None

# Initialize Users Table
st.session_state.db_manager.init_users_table()
st.session_state.db_manager.init_history_table()

# Cookie Manager
cookie_manager = stx.CookieManager()

# Check for existing session cookie
if not st.session_state.authenticated:
    cookies = cookie_manager.get_all()
    if "auth_user" in cookies:
        st.session_state.authenticated = True
        st.session_state.username = cookies["auth_user"]

# Ensure URL is clean if authenticated
if st.session_state.authenticated and "code" in st.query_params:
    st.query_params.clear()
    st.rerun()

CLIENT_CONFIG = {
    "web": {
        "client_id": os.getenv("GOOGLE_CLIENT_ID"),
        "client_secret": os.getenv("GOOGLE_CLIENT_SECRET"),
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": [os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8501")],
    }
}
SCOPES = ['https://www.googleapis.com/auth/userinfo.email', 'openid']

def validate_password(password):
    """Validates password strength."""
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Z]", password):
        return False, "Password must contain at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return False, "Password must contain at least one lowercase letter."
    if not re.search(r"[0-9]", password):
        return False, "Password must contain at least one digit."
    if not re.search(r"[^A-Za-z0-9]", password):
        return False, "Password must contain at least one special character."
    return True, ""

def check_password_criteria(password):
    """Checks password against criteria and returns a dict of booleans."""
    return {
        "length": len(password) >= 8,
        "upper": bool(re.search(r"[A-Z]", password)),
        "lower": bool(re.search(r"[a-z]", password)),
        "digit": bool(re.search(r"[0-9]", password)),
        "special": bool(re.search(r"[^A-Za-z0-9]", password))
    }

def validate_email(email):
    """Validates email format."""
    # Basic regex for email validation
    pattern = r"^[\w\.-]+@[\w\.-]+\.\w+$"
    if re.match(pattern, email):
        return True
    return False

import requests

def get_google_auth_url():
    import google_auth_oauthlib.flow
    flow = google_auth_oauthlib.flow.Flow.from_client_config(
        CLIENT_CONFIG, scopes=SCOPES)
    flow.redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8501")
    authorization_url, state = flow.authorization_url(
        access_type='offline',
        include_granted_scopes='true')
    return authorization_url

def get_github_auth_url():
    """Generates GitHub OAuth URL."""
    client_id = os.getenv("GITHUB_CLIENT_ID")
    redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8501") # Reuse same redirect URI
    state = "github_login"
    return f"https://github.com/login/oauth/authorize?client_id={client_id}&redirect_uri={redirect_uri}&scope=user:email&state={state}"

def handle_oauth_callback():
    """Handles OAuth callbacks for both Google and GitHub."""
    if "code" in st.query_params:
        # If already authenticated, just clear params and stop
        if st.session_state.authenticated:
            st.query_params.clear()
            st.rerun()
            return

        code = st.query_params["code"]
        state = st.query_params.get("state")
        
        if state == "github_login":
            handle_github_auth(code)
        else:
            # Assume Google if state is missing or different (Google generates its own state)
            handle_google_auth(code)

def handle_github_auth(code):
    """Exchanges code for GitHub access token and user info."""
    try:
        client_id = os.getenv("GITHUB_CLIENT_ID")
        client_secret = os.getenv("GITHUB_CLIENT_SECRET")
        redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8501")
        
        # Exchange code for token
        token_url = "https://github.com/login/oauth/access_token"
        payload = {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": redirect_uri
        }
        headers = {"Accept": "application/json"}
        response = requests.post(token_url, json=payload, headers=headers)
        
        if response.status_code == 200:
            token_data = response.json()
            access_token = token_data.get("access_token")
            
            if access_token:
                # Get User Info
                user_url = "https://api.github.com/user"
                user_headers = {"Authorization": f"Bearer {access_token}"}
                user_resp = requests.get(user_url, headers=user_headers)
                
                if user_resp.status_code == 200:
                    user_data = user_resp.json()
                    # Get Email (might be private)
                    email = user_data.get("email")
                    if not email:
                        # Fetch emails specifically
                        email_resp = requests.get("https://api.github.com/user/emails", headers=user_headers)
                        if email_resp.status_code == 200:
                            emails = email_resp.json()
                            # Find primary email
                            for e in emails:
                                if e.get("primary") and e.get("verified"):
                                    email = e.get("email")
                                    break
                    
                    username = email if email else user_data.get("login")
                    
                    st.session_state.authenticated = True
                    st.session_state.username = username
                    cookie_manager.set("auth_user", username, expires_at=datetime.datetime.now() + datetime.timedelta(days=7))
                    st.success(f"Successfully logged in as {username}")
                    st.query_params.clear()
                    st.rerun()
                else:
                    st.error("Failed to fetch GitHub user info.")
            else:
                # Handle specific GitHub errors (e.g., bad_verification_code)
                error_desc = token_data.get('error_description', 'Unknown error')
                if "bad_verification_code" in token_data.get('error', ''):
                     st.query_params.clear()
                     st.rerun()
                else:
                    st.error(f"GitHub Login Failed: {error_desc}")
        else:
            st.error("Failed to exchange GitHub code.")
            
    except Exception as e:
        st.error(f"GitHub Authentication Error: {e}")

def handle_google_auth(code):
    import google_auth_oauthlib.flow
    try:
        flow = google_auth_oauthlib.flow.Flow.from_client_config(
            CLIENT_CONFIG, scopes=SCOPES)
        flow.redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8501")
        flow.fetch_token(code=code)
        credentials = flow.credentials
        
        # Get User Info
        import google.auth.transport.requests
        import google.oauth2.id_token
        
        id_info = google.oauth2.id_token.verify_oauth2_token(
            credentials.id_token, 
            google.auth.transport.requests.Request(), 
            os.getenv("GOOGLE_CLIENT_ID")
        )
        
        email = id_info['email']
        st.session_state.authenticated = True
        st.session_state.username = email
        cookie_manager.set("auth_user", email, expires_at=datetime.datetime.now() + datetime.timedelta(days=7))
        st.success(f"Successfully logged in as {email}")
        # Clear query params to prevent re-auth loop
        st.query_params.clear()
        st.rerun()
        
    except Exception as e:
        # Handle invalid_grant (code expired/reused)
        error_str = str(e).lower()
        if "invalid_grant" in error_str:
            # Silently clear params and rerun to reset the flow
            st.query_params.clear()
            st.rerun()
        else:
            # Show actual error for configuration issues (invalid_request, etc.)
            st.error(f"Authentication failed: {e}")
            if "invalid_request" in error_str:
                st.warning("Tip: Check your Google Cloud Console. Ensure 'Authorized redirect URIs' includes exactly: " + os.getenv('GOOGLE_REDIRECT_URI', 'http://localhost:8501'))



from fpdf import FPDF
import tempfile
import json
import plotly.express as px

def render_chart_plotly(df, chart_config):
    """Renders an interactive Plotly chart."""
    chart_type = chart_config.get("chart_type")
    x_col = chart_config.get("x")
    y_col = chart_config.get("y")
    
    fig = None
    try:
        if chart_type == "bar":
            fig = px.bar(df, x=x_col, y=y_col, color=x_col if len(df[x_col].unique()) < 20 else None)
        elif chart_type == "line":
            fig = px.line(df, x=x_col, y=y_col, markers=True)
        elif chart_type == "scatter":
            fig = px.scatter(df, x=x_col, y=y_col, color=y_col, size=y_col if pd.api.types.is_numeric_dtype(df[y_col]) else None)
        elif chart_type == "histogram":
            fig = px.histogram(df, x=x_col, marginal="box")
        elif chart_type == "boxplot":
            fig = px.box(df, x=x_col, y=y_col)
        elif chart_type == "violin":
            fig = px.violin(df, x=x_col, y=y_col, box=True, points="all")
        elif chart_type == "swarm" or chart_type == "strip":
            fig = px.strip(df, x=x_col, y=y_col)
        elif chart_type == "kde":
            # Plotly doesn't have direct KDE, use histogram with kde-like curve or density heatmap
            fig = px.histogram(df, x=x_col, marginal="violin")
        elif chart_type == "area":
            fig = px.area(df, x=x_col, y=y_col)
        elif chart_type == "heatmap":
            if x_col and y_col and x_col in df.columns and y_col in df.columns:
                 fig = px.density_heatmap(df, x=x_col, y=y_col)
            else:
                 fig = px.imshow(df.corr(numeric_only=True), text_auto=True)
        elif chart_type == "count":
            fig = px.histogram(df, x=x_col)
        elif chart_type == "regplot":
            fig = px.scatter(df, x=x_col, y=y_col, trendline="ols")
        elif chart_type == "pie":
            fig = px.pie(df, values=y_col, names=x_col)
        
        if fig:
            fig.update_layout(template="plotly_dark" if st.session_state.get("theme") == "dark" else "plotly_white")
            return fig
    except Exception as e:
        st.warning(f"Plotly rendering failed: {e}")
        return None
    return None

def render_chart(df, chart_config, ax):
    """Renders a chart on the given axes based on config."""
    chart_type = chart_config.get("chart_type")
    x_col = chart_config.get("x")
    y_col = chart_config.get("y")
    
    if chart_type == "bar":
        sns.barplot(data=df, x=x_col, y=y_col, ax=ax, palette="viridis")
    elif chart_type == "line":
        sns.lineplot(data=df, x=x_col, y=y_col, ax=ax, marker='o')
    elif chart_type == "scatter":
        sns.scatterplot(data=df, x=x_col, y=y_col, ax=ax, hue=y_col, palette="deep")
    elif chart_type == "histogram":
        sns.histplot(data=df, x=x_col, kde=True, ax=ax)
    elif chart_type == "boxplot":
        sns.boxplot(data=df, x=x_col, y=y_col, ax=ax)
    elif chart_type == "violin":
        sns.violinplot(data=df, x=x_col, y=y_col, ax=ax)
    elif chart_type == "swarm":
        sns.swarmplot(data=df, x=x_col, y=y_col, ax=ax)
    elif chart_type == "strip":
        sns.stripplot(data=df, x=x_col, y=y_col, ax=ax)
    elif chart_type == "kde":
        sns.kdeplot(data=df, x=x_col, fill=True, ax=ax)
    elif chart_type == "area":
        df.plot.area(x=x_col, y=y_col, ax=ax)
    elif chart_type == "heatmap":
        if x_col and y_col and x_col in df.columns and y_col in df.columns:
                # 2D Density / Histogram
                sns.histplot(data=df, x=x_col, y=y_col, cbar=True, ax=ax)
        else:
                # Correlation Matrix
                sns.heatmap(df.corr(numeric_only=True), annot=True, ax=ax)
    elif chart_type == "count":
        sns.countplot(data=df, x=x_col, ax=ax)
    elif chart_type == "regplot":
        sns.regplot(data=df, x=x_col, y=y_col, ax=ax)
    elif chart_type == "pie":
        ax.pie(df[y_col], labels=df[x_col], autopct='%1.1f%%')

def generate_pdf_report(history, db_manager, dataset_name, description, preview_df):
    """Generates a PDF report from query history with dataset details."""
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    
    # Title
    pdf.set_font("Arial", "B", 20)
    pdf.cell(0, 10, f"Analysis Report: {dataset_name}", ln=True, align="C")
    pdf.ln(10)
    
    # Dataset Overview
    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 10, "Dataset Overview", ln=True)
    pdf.set_font("Arial", "", 11)
    pdf.multi_cell(0, 10, description)
    pdf.ln(5)
    
    # Data Preview Table
    pdf.set_font("Arial", "B", 10)
    pdf.cell(0, 10, "Data Sample (First 5 & Last 5 Rows):", ln=True)
    
    # Simple Table Renderer
    if not preview_df.empty:
        cols = preview_df.columns
        col_width = 190 / len(cols)
        pdf.set_font("Arial", "B", 8)
        for col in cols:
            pdf.cell(col_width, 8, str(col)[:15], border=1)
        pdf.ln()
        
        pdf.set_font("Arial", "", 8)
        for _, row in preview_df.iterrows():
            for col in cols:
                val = str(row[col])
                pdf.cell(col_width, 8, val[:15], border=1)
            pdf.ln()
    
    pdf.ln(10)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(10)

    # Query History
    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 10, "Analysis History", ln=True)
    pdf.ln(5)
    
    for i, item in enumerate(history):
        pdf.set_font("Arial", "B", 12)
        pdf.multi_cell(0, 10, f"Q{i+1}: {item['user_query']}")
        
        pdf.set_font("Arial", "I", 10)
        pdf.multi_cell(0, 10, f"SQL: {item['sql_query']}")
        
        pdf.set_font("Arial", "", 11)
        pdf.multi_cell(0, 10, f"Result: {item['explanation']}")
        
        # Check for chart
        if item.get('chart_metadata'):
            try:
                chart_config = json.loads(item['chart_metadata'])
                if chart_config.get('chart_type') != 'none':
                    # Re-run query to get data
                    success, df = db_manager.execute_query(item['sql_query'])
                    if success and not df.empty:
                        # Preprocess for chart
                        y_col = chart_config.get("y")
                        x_col = chart_config.get("x")
                        if y_col:
                            df[y_col] = pd.to_numeric(df[y_col], errors='coerce')
                            df = df.dropna(subset=[y_col])
                        
                        if not df.empty:
                            fig, ax = plt.subplots(figsize=(10, 6))
                            
                            if chart_config.get('chart_type') == 'map':
                                if x_col and y_col:
                                     sns.scatterplot(x=df[y_col], y=df[x_col], ax=ax)
                                     ax.set_title("Map Visualization (Scatter)")
                            else:
                                render_chart(df, chart_config, ax)
                            
                            # Save to temp file
                            with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                                fig.savefig(tmp.name, format="png", bbox_inches='tight')
                                tmp_path = tmp.name
                            
                            plt.close(fig)
                            
                            # Add to PDF
                            pdf.image(tmp_path, x=10, w=180)
                            os.unlink(tmp_path) # Delete temp file
            except Exception as e:
                pdf.set_font("Arial", "I", 10)
                pdf.cell(0, 10, f"Error rendering chart: {str(e)}", ln=True)

        pdf.ln(10)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(10)
        
    return pdf.output(dest='S').encode('latin-1')

def login_page():
    st.title("🔐 Login")
    
    # Hide Password Toggle for 'Password' field only
    st.markdown("""
        <style>
            /* Method 1: Target by aria-label of the input */
            div[data-testid="stTextInput"]:has(input[aria-label="Password"]) button {
                display: none !important;
                visibility: hidden !important;
            }
            
            /* Method 2: Target by label text content (if structure allows, but :has is best) */
            /* Note: Streamlit labels are usually in a p tag above the input, but inside the same container? 
               Sometimes they are separate. We rely on aria-label. */

            /* Extra specificity to override any defaults */
            div[data-testid="stTextInput"] input[aria-label="Password"] + div {
                display: none !important;
            }
        </style>
    """, unsafe_allow_html=True)
    
    # Check for OAuth callback
    handle_oauth_callback()
    
    tab1, tab2 = st.tabs(["Login", "Register"])
    
    with tab1:
        username = st.text_input("Email", key="login_user")
        password = st.text_input("Password", type="password", key="login_pass")
        if st.button("Login", type="primary"):
            if st.session_state.db_manager.verify_user(username, password):
                st.session_state.authenticated = True
                st.session_state.username = username
                cookie_manager.set("auth_user", username, expires_at=datetime.datetime.now() + datetime.timedelta(days=7))
                st.success("Logged in successfully!")
                st.rerun()
            else:
                st.error("Invalid username or password")
        
        st.markdown("---")
        st.markdown("#### Or sign in with:")
        col_google, col_github = st.columns(2)
        with col_google:
            client_id = os.getenv("GOOGLE_CLIENT_ID")
            client_secret = os.getenv("GOOGLE_CLIENT_SECRET")
            
            # Check if credentials are set and NOT placeholders
            if client_id and client_secret and "your_client_id_here" not in client_id:
                auth_url = get_google_auth_url()
                st.markdown(f'<a href="{auth_url}" target="_self"><img src="https://developers.google.com/identity/images/btn_google_signin_dark_normal_web.png" alt="Sign in with Google" style="border-radius: 5px;"></a>', unsafe_allow_html=True)
            else:
                if st.button("G Google (Simulated)"):
                    st.warning("Real Google Login requires CLIENT_ID in .env. Logging in as Simulated User.")
                    st.session_state.authenticated = True
                    st.session_state.username = "Google User"
                    st.rerun()
        with col_github:
            gh_client_id = os.getenv("GITHUB_CLIENT_ID")
            gh_client_secret = os.getenv("GITHUB_CLIENT_SECRET")
            
            if gh_client_id and gh_client_secret:
                gh_auth_url = get_github_auth_url()
                # Use a GitHub Sign-in image
                st.markdown(f'<a href="{gh_auth_url}" target="_self"><img src="https://github.githubassets.com/images/modules/logos_page/GitHub-Mark.png" alt="Sign in with GitHub" style="width: 40px; height: 40px; vertical-align: middle; margin-right: 10px;"> Sign in with GitHub</a>', unsafe_allow_html=True)
            else:
                if st.button("🐙 GitHub"):
                    st.session_state.authenticated = True
                    st.session_state.username = "GitHub User"
                    st.toast("Logged in with GitHub (Simulated)")
                    st.rerun()
    
    with tab2:
        new_email = st.text_input("Email", key="reg_email")
        
        # Interactive Email Validation
        is_email_valid = False
        if new_email:
            if validate_email(new_email):
                is_email_valid = True
            else:
                st.warning("⚠️ Please enter a valid email address to proceed.")
        
        # Disable password fields if email is not valid
        # Reverted to st.text_input due to installation issues with st_keyup
        col_pass, col_check = st.columns([0.85, 0.15])
        with col_pass:
            new_pass = st.text_input("Password", type="password", key="reg_pass", disabled=not is_email_valid)
        with col_check:
            # Add some vertical padding to align with input
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("Check", disabled=not is_email_valid, help="Click to check password strength"):
                pass # Just triggers a rerun
        
        # Real-time Password Strength Checklist
        is_password_strong = False
        if is_email_valid:
            # Calculate criteria (will be all False if password is empty)
            criteria = check_password_criteria(new_pass) if new_pass else {
                "length": False, "upper": False, "lower": False, "digit": False, "special": False
            }
            is_password_strong = all(criteria.values())
            
            st.caption("Password Requirements (Press Enter or click Check to update):")
            col_c1, col_c2 = st.columns(2)
            
            def get_icon(checked):
                return "✅" if checked else "❌"
            
            with col_c1:
                st.markdown(f"{get_icon(criteria['length'])} 8+ Characters")
                st.markdown(f"{get_icon(criteria['upper'])} Uppercase Letter")
                st.markdown(f"{get_icon(criteria['lower'])} Lowercase Letter")
            with col_c2:
                st.markdown(f"{get_icon(criteria['digit'])} Number")
                st.markdown(f"{get_icon(criteria['special'])} Special Character")
        
        # Disable confirm password if password is not strong
        confirm_pass = st.text_input("Confirm Password", type="password", key="reg_confirm_pass", disabled=not (is_email_valid and is_password_strong))
        
        if st.button("Register", disabled=not (is_email_valid and is_password_strong)):
            if new_email and new_pass and confirm_pass:
                if new_pass != confirm_pass:
                    st.error("Passwords do not match!")
                else:
                    # Validate Password Strength
                    is_valid, err_msg = validate_password(new_pass)
                    if not is_valid:
                        st.error(err_msg)
                    else:
                        # We use the email as the username in the database
                        success, msg = st.session_state.db_manager.register_user(new_email, new_pass)
                        if success:
                            st.success(msg)
                            # Send Welcome Email
                            email_service = EmailService()
                            email_success, email_msg = email_service.send_welcome_email(new_email)
                            if email_success:
                                st.toast(email_msg, icon="📧")
                            else:
                                st.warning(f"Registered successfully, but failed to send email: {email_msg}")
                        else:
                            st.error(msg)
            else:
                st.warning("Please fill in all fields")


if not st.session_state.authenticated:
    login_page()
    st.stop()

# Sidebar
with st.sidebar:
    st.title("Navigation")
    navigation = st.radio("Go to", ["Chat", "Profile"])
    st.divider()

    # File Upload (Global)
    st.header("Data Upload")
    uploaded_file = st.file_uploader("Upload CSV", type=["csv"])
    
    if uploaded_file:
        # Check if it's a new file
        if st.session_state.get("last_uploaded_file") != uploaded_file.name:
            # Reset history and messages for new analysis
            st.session_state.step_history = []
            st.session_state.messages = []
            st.session_state.last_uploaded_file = uploaded_file.name
            
            # Process the new file
            success, message = st.session_state.db_manager.upload_csv(uploaded_file)
            if success:
                st.success(message)
                st.session_state.step_history.append(f"Uploaded file: {uploaded_file.name}")
            else:
                st.error(f"Upload failed: {message}")
        else:
            # File is already uploaded and processed
            st.success(f"File '{uploaded_file.name}' loaded.")

    st.divider()

    if navigation == "Chat":
        # Mode Selection
        mode = st.radio("Mode", ["Analysis", "Data Cleaning"])
        
        st.divider()
        st.header("Activity Log")
        for i, step in enumerate(st.session_state.step_history):
            st.text(f"{i+1}. {step}")
        
        if st.button("Undo Last Step"):
            if st.session_state.step_history:
                st.session_state.step_history.pop()
                # Also remove last message pair if it corresponds to a query
                if len(st.session_state.messages) >= 2:
                    st.session_state.messages.pop()
                    st.session_state.messages.pop()
                st.rerun()
            else:
                st.warning("Nothing to undo.")

    elif navigation == "Profile":
        pass

# Main Interface
# Theme Toggle Logic
if "theme" not in st.session_state:
    st.session_state.theme = "dark"

# Custom CSS for Light Mode
if st.session_state.theme == "light":
    st.markdown("""
        <style>
            .stApp {
                background-color: #ffffff;
                color: #000000;
            }
            .stSidebar {
                background-color: #f0f2f6;
            }
            div[data-testid="stMarkdownContainer"] p {
                color: #000000 !important;
            }
            h1, h2, h3 {
                color: #000000 !important;
            }
        </style>
    """, unsafe_allow_html=True)

col_title, col_theme = st.columns([0.85, 0.15])
with col_title:
    st.title("📊 AI SQL Analyst")
with col_theme:
    # Use a button to toggle
    btn_label = "☀️ Light" if st.session_state.theme == "dark" else "🌙 Dark"
    if st.button(btn_label):
        st.session_state.theme = "light" if st.session_state.theme == "dark" else "dark"
        st.rerun()

if navigation == "Profile":
    st.header("User Profile")
    st.markdown(f"**Username:** {st.session_state.username}")
    
    st.divider()
    st.subheader("Settings")
    
    # API Key Handling (Moved from Sidebar)
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        api_key_input = st.text_input("Enter Google API Key", type="password", value="" if not st.session_state.gemini_client else "********")
        if api_key_input and api_key_input != "********":
            st.session_state.gemini_client = GeminiClient(api_key_input)
            st.success("API Key Updated")
    else:
        st.success("API Key configured via Environment Variables")
        if not st.session_state.gemini_client:
             st.session_state.gemini_client = GeminiClient(api_key)

    st.divider()
    st.divider()
    if st.button("Logout", type="primary"):
        st.session_state.authenticated = False
        st.session_state.username = None
        cookie_manager.delete("auth_user")
        st.rerun()

    st.divider()
    st.subheader("Query History")
    
    history = st.session_state.db_manager.get_user_history(st.session_state.username)
    
    if history:
        # Group by dataset
        datasets = list(set([h['dataset_name'] for h in history]))
        
        for dataset in datasets:
            # Layout: Expander (85%) | Delete Dataset (15%)
            col_exp, col_del_ds = st.columns([0.85, 0.15])
            
            with col_del_ds:
                st.markdown("<br>", unsafe_allow_html=True) # Align with expander
                if st.button("🗑️ All", key=f"del_ds_{dataset}", help=f"Delete all history for {dataset}"):
                    success, msg = st.session_state.db_manager.delete_dataset_history(st.session_state.username, dataset)
                    if success:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

            with col_exp:
                with st.expander(f"Dataset: {dataset}"):
                    dataset_queries = [h for h in history if h['dataset_name'] == dataset]
                    
                    # Report Generation for this dataset
                    if st.button(f"Prepare Report for {dataset}", key=f"rep_{dataset}"):
                        with st.spinner("Analyzing dataset and generating report..."):
                            # 1. Get Head/Tail
                            # If this is the currently loaded dataset, the table is 'uploaded_data'
                            if dataset == st.session_state.get("last_uploaded_file"):
                                preview_df = st.session_state.db_manager.get_head_tail("uploaded_data")
                            else:
                                # For older datasets, we can't preview if the table is gone.
                                # (Unless we implement multi-table storage later)
                                preview_df = pd.DataFrame()
                            
                            # 2. Get Description from LLM
                            description = st.session_state.gemini_client.describe_dataset(preview_df)
                            
                            # 3. Generate PDF
                            pdf_bytes = generate_pdf_report(dataset_queries, st.session_state.db_manager, dataset, description, preview_df)
                            
                            # Store in session state to persist download button
                            st.session_state[f"pdf_{dataset}"] = pdf_bytes
                    
                    if f"pdf_{dataset}" in st.session_state:
                        st.download_button(
                            label=f"Download Report ({dataset})",
                            data=st.session_state[f"pdf_{dataset}"],
                            file_name=f"report_{dataset}.pdf",
                            mime="application/pdf",
                            key=f"dl_{dataset}"
                        )

                    st.divider()
                    for q in dataset_queries:
                        # Use columns for layout: Content (90%) | Delete (10%)
                        col_h_content, col_h_del = st.columns([0.9, 0.1])
                        
                        with col_h_content:
                            st.markdown(f"**Q:** {q['user_query']}")
                            st.code(q['sql_query'], language="sql")
                            st.markdown(f"**Result:** {q['explanation']}")
                            st.caption(f"Time: {q['timestamp']}")
                        
                        with col_h_del:
                            if st.button("🗑️", key=f"del_hist_{q['id']}", help="Delete this entry"):
                                success, msg = st.session_state.db_manager.delete_query_history(q['id'])
                                if success:
                                    st.success("Deleted!")
                                    st.rerun()
                                else:
                                    st.error(msg)
                        
                        st.divider()
    else:
        st.info("No query history found.")

elif navigation == "Chat":
    # Ensure variables from sidebar are available or handle their absence
    # 'mode' and 'uploaded_file' are defined in the sidebar block for 'Chat'
    # But we need to be careful if they are not defined in the local scope here if we switched from Profile?
    # Actually, Streamlit re-runs the whole script. So if we are in 'Chat' navigation, the sidebar block runs, and 'mode'/'uploaded_file' are defined.
    
    if mode == "Analysis":
        st.markdown("Upload your data and ask questions in plain English.")
    else:
        st.markdown("Describe how you want to clean your data (e.g., 'Remove rows with null Age').")

    # Data Preview
    if uploaded_file:
        with st.expander("Data Preview"):
            preview_df = st.session_state.db_manager.get_table_preview(limit=None)
            rows, cols = st.session_state.db_manager.get_table_info()
            st.markdown(f"**Shape:** {rows} rows × {cols} columns")
            st.dataframe(preview_df)
    
    # Chat Interface
    history_container = st.container()
    with history_container:
        for i, message in enumerate(st.session_state.messages):
            with st.chat_message(message["role"]):
                if message["role"] == "user":
                    # Use columns to put text on left and buttons on right edge
                    # Adjusted widths: Text (55%), Copy (15%), Delete (15%), Edit (15%)
                    col_text, col_copy, col_delete, col_edit = st.columns([0.55, 0.15, 0.15, 0.15])
                    
                    with col_text:
                        st.markdown(message["content"])
                    
                    with col_copy:
                        if st.button("📋", key=f"copy_{i}", help="Copy to clipboard"):
                            st.toast("Copied to clipboard! (Simulated)") 

                    with col_delete:
                        if st.button("🗑️", key=f"delete_{i}", help="Delete this message"):
                            # Delete the assistant response first if it exists
                            if i + 1 < len(st.session_state.messages) and st.session_state.messages[i+1]["role"] == "assistant":
                                del st.session_state.messages[i+1]
                            # Delete the user message
                            del st.session_state.messages[i]
                            st.rerun()
                    
                    with col_edit:
                        if st.button("✎", key=f"edit_{i}", help="Edit this question"):
                            st.session_state[f"editing_user_{i}"] = not st.session_state.get(f"editing_user_{i}", False)
                    
                    # Check if editing mode is active for this message
                    if st.session_state.get(f"editing_user_{i}", False):
                        new_prompt = st.text_area("Edit Query", value=message["content"], key=f"edit_area_{i}")
                        col_save, col_cancel = st.columns(2)
                        
                        if col_save.button("Save", key=f"save_{i}"):
                            # Update user message
                            st.session_state.messages[i]["content"] = new_prompt
                            st.session_state[f"editing_user_{i}"] = False
                            
                            # Re-run Analysis for this prompt
                            # We need to update the NEXT message (assistant) if it exists, or append if not.
                            # Assuming standard User -> Assistant flow.
                            
                            with st.spinner("Re-processing..."):
                                schema = st.session_state.db_manager.get_schema()
                                
                                if mode == "Data Cleaning":
                                    sql_query = st.session_state.gemini_client.generate_cleaning_sql(new_prompt, schema)
                                    success, msg = st.session_state.db_manager.clean_data(sql_query)
                                    response_content = f"Executed: {msg}" if success else f"Cleaning Failed: {msg}"
                                    
                                    # Update or Append Assistant Message
                                    if len(st.session_state.messages) > i + 1:
                                        st.session_state.messages[i+1] = {"role": "assistant", "content": response_content, "sql": sql_query}
                                    else:
                                        st.session_state.messages.append({"role": "assistant", "content": response_content, "sql": sql_query})
                                        
                                else: # Analysis Mode
                                    sql_query = st.session_state.gemini_client.generate_sql(new_prompt, schema)
                                    
                                    if sql_query.startswith("ERROR"):
                                        if len(st.session_state.messages) > i + 1:
                                            st.session_state.messages[i+1] = {"role": "assistant", "content": sql_query}
                                        else:
                                            st.session_state.messages.append({"role": "assistant", "content": sql_query})
                                    else:
                                        success, result = st.session_state.db_manager.execute_query(sql_query)
                                        
                                        if success:
                                            result_df = result
                                            explanation = st.session_state.gemini_client.explain_result(new_prompt, result_df)
                                            chart_config = st.session_state.gemini_client.suggest_chart(new_prompt, result_df)
                                            
                                            fig = None
                                            msg_data = {"role": "assistant", "content": explanation, "df": result_df, "sql": sql_query}

                                            # Plotly Rendering
                                            plotly_fig = None
                                            if chart_config and chart_config.get("chart_type") != "none":
                                                try:
                                                    chart_type = chart_config["chart_type"]
                                                    x_col = chart_config["x"]
                                                    y_col = chart_config["y"]
                                                    
                                                    if chart_type == "map":
                                                        # st.map expects columns named 'lat'/'latitude' and 'lon'/'longitude'
                                                        map_df = result_df.copy()
                                                        map_df = map_df.rename(columns={x_col: "latitude", y_col: "longitude"})
                                                        pass 
                                                    else:
                                                        plotly_fig = render_chart_plotly(plot_df, chart_config)
                                                    
                                                    if chart_type != "map" and plotly_fig:
                                                        st.plotly_chart(plotly_fig, use_container_width=True)
                                                        # Store config for PDF generation (which uses Matplotlib)
                                                        msg_data["chart_metadata"] = json.dumps(chart_config)
                                                        # We don't store 'chart_image' anymore for Plotly, 
                                                        # but we might want to store the plotly fig object if we want to cache it?
                                                        # Streamlit caches it in session state messages anyway.
                                                        msg_data["plotly_fig"] = plotly_fig

                                                except Exception as e:
                                                    st.warning(f"Could not generate chart: {e}")

                                            if chart_config and chart_config.get("chart_type") == "map":
                                                # Store map config specifically
                                                msg_data["map_config"] = {
                                                    "df": result_df.to_dict(orient='records'),
                                                    "lat_col": chart_config["x"],
                                                    "lon_col": chart_config["y"]
                                                }
                                                msg_data["chart_metadata"] = json.dumps(chart_config) # Store for PDF too if we figure out maps later

                                            if len(st.session_state.messages) > i + 1:
                                                st.session_state.messages[i+1] = msg_data
                                            else:
                                                st.session_state.messages.append(msg_data)
                                        else:
                                            err_msg = f"Query Execution Failed: {result}"
                                            if len(st.session_state.messages) > i + 1:
                                                st.session_state.messages[i+1] = {"role": "assistant", "content": err_msg, "sql": sql_query}
                                            else:
                                                st.session_state.messages.append({"role": "assistant", "content": err_msg, "sql": sql_query})
                            
                            st.rerun()
                        
                        if col_cancel.button("Cancel", key=f"cancel_{i}"):
                            st.session_state[f"editing_user_{i}"] = False
                            st.rerun()
                else:
                    st.markdown(message["content"])
            
            # Display SQL if present
            if "sql" in message:
                st.code(message["sql"], language="sql")
                
                # Edit SQL Button
                col_sql_space, col_sql_edit = st.columns([0.9, 0.1])
                with col_sql_edit:
                    if st.button("✎", key=f"edit_sql_{i}", help="Edit Generated SQL"):
                        st.session_state[f"editing_sql_{i}"] = not st.session_state.get(f"editing_sql_{i}", False)
                
                # SQL Editor
                if st.session_state.get(f"editing_sql_{i}", False):
                    new_sql = st.text_area("Edit SQL", value=message["sql"], key=f"sql_area_{i}")
                    if st.button("Run Modified SQL", key=f"run_sql_{i}"):
                        # Execute new SQL
                        success, result = st.session_state.db_manager.execute_query(new_sql)
                        if success:
                            # Update message
                            st.session_state.messages[i]["sql"] = new_sql
                            st.session_state.messages[i]["df"] = result
                            # Optionally regenerate explanation? For now, just update data.
                            st.session_state.messages[i]["content"] += "\n\n*(Result updated via manual SQL edit)*"
                            # Remove old chart if any, as it might be invalid
                            if "chart" in st.session_state.messages[i]:
                                del st.session_state.messages[i]["chart"]
                            
                            st.session_state[f"editing_sql_{i}"] = False
                            st.success("SQL Updated and Executed!")
                            st.rerun()
                        else:
                            st.error(f"Execution Failed: {result}")

            if "df" in message:
                st.dataframe(message["df"])
            
            if "plotly_fig" in message:
                st.plotly_chart(message["plotly_fig"], use_container_width=True)
            elif "chart_image" in message:
                # Fallback for old messages or if we switch back
                st.image(message["chart_image"])
            elif "chart" in message:
                # Fallback for old matplotlib figures
                try:
                    st.pyplot(message["chart"])
                except:
                    st.warning("Could not render cached chart.")
            
            if "map_config" in message:
                # Reconstruct dataframe for map
                map_data = pd.DataFrame(message["map_config"]["df"])
                lat_col = message["map_config"]["lat_col"]
                lon_col = message["map_config"]["lon_col"]
                
                # Rename for st.map
                map_data = map_data.rename(columns={lat_col: "latitude", lon_col: "longitude"})
                st.map(map_data)

# Input Area
if navigation == "Chat" and uploaded_file:
    # Callback to handle submission
    def submit_query():
        st.session_state.processing_query = st.session_state.input_area
        st.session_state.input_area = ""
        st.session_state.submitted = True

    with st.container():
        # Ensure query_input is initialized if not present
        if "query_input" not in st.session_state:
            st.session_state.query_input = ""
            
        # We remove value=... because we are using key="input_area" to bind state.
        # To set initial value from "Edit", we rely on st.session_state.input_area being set before rerun.
        prompt_widget = st.text_area("Enter your query:", height=100, key="input_area")
        submit_button = st.button("Send", on_click=submit_query)

    # Check if we have a submitted query from callback
    if st.session_state.get("submitted", False):
        prompt = st.session_state.processing_query
        st.session_state.submitted = False # Reset flag
        
        # If we are "editing", we might want to remove the old message? 
        # For now, let's just treat it as a new query to keep history intact but allow easy correction.

        if not st.session_state.gemini_client:
            st.error("Please configure the API Key first.")
            st.stop()
            
        if not uploaded_file:
            st.error("Please upload a dataset first.")
            st.stop()

        # Add user message to history
        st.session_state.messages.append({"role": "user", "content": prompt})
        st.session_state.step_history.append(f"Query: {prompt}")
        
        # Render new user message in the history container
        with history_container:
            with st.chat_message("user"):
                # Use columns to put text on left and buttons on right edge
                col_text, col_copy, col_edit = st.columns([0.85, 0.075, 0.075])
                
                with col_text:
                    st.markdown(prompt)
                
                with col_copy:
                    # Use a unique key for this temporary button
                    if st.button("📋", key=f"copy_new", help="Copy to clipboard"):
                        st.toast("Copied to clipboard! (Simulated)") 
                
                with col_edit:
                    # Use a unique key for this temporary button
                    if st.button("✎", key=f"edit_new", help="Edit this question"):
                        st.session_state.query_input = prompt
                        st.session_state.input_area = prompt
                        st.rerun()

            # Process Query
            with st.chat_message("assistant"):
                with st.spinner("Processing..."):
                    # 1. Get Schema
                    schema = st.session_state.db_manager.get_schema()
                    
                    if mode == "Data Cleaning":
                        # Generate Cleaning SQL
                        sql_query = st.session_state.gemini_client.generate_cleaning_sql(prompt, schema)
                        st.code(sql_query, language="sql")
                        
                        # Execute Cleaning
                        # In a real app, we might ask for confirmation here.
                        success, message = st.session_state.db_manager.clean_data(sql_query)
                        
                        if success:
                            st.success(message)
                            st.session_state.messages.append({"role": "assistant", "content": f"Executed: {message}", "sql": sql_query})
                            # Refresh preview
                            st.rerun()
                        else:
                            st.error(f"Cleaning Failed: {message}")
                            st.session_state.messages.append({"role": "assistant", "content": f"Cleaning Failed: {message}", "sql": sql_query})
                    
                    else: # Analysis Mode
                        sql_query = st.session_state.gemini_client.generate_sql(prompt, schema)
                        
                        if sql_query.startswith("ERROR"):
                            response_text = sql_query
                            st.error(response_text)
                            st.session_state.messages.append({"role": "assistant", "content": response_text})
                        else:
                            st.code(sql_query, language="sql")
                            
                            # 3. Execute SQL
                            success, result = st.session_state.db_manager.execute_query(sql_query)
                            
                            if success:
                                result_df = result
                                st.dataframe(result_df)
                                
                                # 4. Explain Result
                                explanation = st.session_state.gemini_client.explain_result(prompt, result_df)
                                st.markdown(explanation)
                                
                                # 5. Generate Chart
                                chart_config = st.session_state.gemini_client.suggest_chart(prompt, result_df)
                                fig = None
                                if chart_config and chart_config.get("chart_type") != "none":
                                    try:
                                        # Validate columns
                                        chart_type = chart_config["chart_type"]
                                        x_col = chart_config["x"]
                                        y_col = chart_config["y"]
                                        
                                        if x_col not in result_df.columns or y_col not in result_df.columns:
                                            st.warning(f"Could not generate chart: Columns {x_col} or {y_col} not found in data.")
                                        else:
                                            # Preprocess Data: Convert Y to numeric
                                            plot_df = result_df.copy()
                                            plot_df[y_col] = pd.to_numeric(plot_df[y_col], errors='coerce')
                                            plot_df = plot_df.dropna(subset=[y_col, x_col])
                                            
                                            if plot_df.empty:
                                                st.warning("Could not generate chart: No valid numeric data found for plotting.")
                                            else:
                                                # Set Seaborn Theme based on App Theme
                                                if st.session_state.theme == "dark":
                                                    sns.set_theme(style="darkgrid")
                                                    plt.style.use('dark_background')
                                                else:
                                                    sns.set_theme(style="whitegrid")
                                                    plt.style.use('default')

                                                fig, ax = plt.subplots(figsize=(10, 6))
                                                
                                                if chart_type == "map":
                                                    # st.map expects columns named 'lat'/'latitude' and 'lon'/'longitude'
                                                    # We create a copy and rename the selected columns
                                                    map_df = result_df.copy()
                                                    map_df = map_df.rename(columns={x_col: "latitude", y_col: "longitude"})
                                                    # We don't use 'fig' for maps, we render directly or store config
                                                    pass 
                                                else:
                                                    render_chart(plot_df, chart_config, ax)
                                                
                                                st.pyplot(fig)
                                    except Exception as e:
                                        st.warning(f"Could not generate chart: {e}")
                                
                                # Save to history
                                msg_data = {"role": "assistant", "content": explanation, "df": result_df, "sql": sql_query}
                                if fig:
                                    msg_data["chart"] = fig
                                st.session_state.messages.append(msg_data)

                                # Log to Database History
                                if st.session_state.username:
                                    st.session_state.db_manager.log_query(
                                        st.session_state.username,
                                        st.session_state.get("last_uploaded_file", "Unknown Dataset"),
                                        prompt,
                                        sql_query,
                                        explanation,
                                        json.dumps(chart_config) if chart_config else None
                                    )
                                
                            else:
                                st.error(f"Query Execution Failed: {result}")
                                st.session_state.messages.append({"role": "assistant", "content": f"Query Execution Failed: {result}", "sql": sql_query})
