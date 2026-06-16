import os
import uuid
import re
import io
import sys
import base64
import pandas as pd
import matplotlib
matplotlib.use('Agg') 
import matplotlib.pyplot as plt
from groq import Groq
from dotenv import load_dotenv
from flask import Flask, request, jsonify, render_template, session, send_file, render_template_string
from werkzeug.utils import secure_filename

# ==========================================
# CONFIGURATION
# ==========================================
load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise ValueError("❌ GROQ_API_KEY not found")

client = Groq(api_key=GROQ_API_KEY)
LLM_MODEL = "llama-3.3-70b-versatile"

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "final-fix-key")
app.config["UPLOAD_FOLDER"] = "uploads"
app.config["MAX_CONTENT_LENGTH"] = 300 * 1024 * 1024
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

# ==========================================
# HELPER FUNCTIONS
# ==========================================

def read_file(filepath):
    """Robust file reader with Smart Header Detection"""
    ext = os.path.splitext(filepath)[1].lower()
    
    def find_header_index(df_raw):
        limit = min(25, len(df_raw))
        max_valid_cols = 0
        best_idx = 0
        for i in range(limit):
            row_data = df_raw.iloc[i]
            valid_count = row_data.count()
            if valid_count > max_valid_cols:
                max_valid_cols = valid_count
                best_idx = i
        return best_idx

    try:
        if ext in ['.xlsx', '.xls']:
            raw_df = pd.read_excel(filepath, header=None)
        else:
            try: raw_df = pd.read_csv(filepath, header=None, encoding='utf-8')
            except: raw_df = pd.read_csv(filepath, header=None, encoding='latin1')

        header_idx = find_header_index(raw_df)
        
        if ext in ['.xlsx', '.xls']:
            return pd.read_excel(filepath, header=header_idx)
        else:
            try: return pd.read_csv(filepath, header=header_idx, encoding='utf-8')
            except: return pd.read_csv(filepath, header=header_idx, encoding='latin1')
            
    except Exception as e:
        raise Exception(f"File error: {str(e)}")

def clean_dataframe(df):
    """Aggressive Cleaning"""
    df.columns = [str(c).strip().replace(' ', '_').replace('-', '_').replace('.', '') for c in df.columns]
    for col in df.select_dtypes(include=['object']).columns:
        try:
            s = df[col].astype(str).str.strip().str.lower()
            s = s.replace({'lf': 'low fat', 'low fat': 'low fat', 'reg': 'regular', 'regular': 'regular'})
            df[col] = s.str.title()
            df.loc[df[col] == 'Nan', col] = None
        except: pass
    return df

# ==========================================
# ROUTES
# ==========================================

@app.route('/')
def index(): return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    try:
        if 'file' not in request.files: return jsonify({'error': 'No file'}), 400
        file = request.files['file']
        if not file.filename: return jsonify({'error': 'No filename'}), 400
        
        filename = secure_filename(file.filename)
        sid = str(uuid.uuid4())
        folder = os.path.join(app.config['UPLOAD_FOLDER'], sid)
        os.makedirs(folder, exist_ok=True)
        
        path = os.path.join(folder, filename)
        file.save(path)
        
        df = clean_dataframe(read_file(path))
        pq_path = os.path.join(folder, "data.parquet")
        df.to_parquet(pq_path, index=False)
        
        session['data_path'] = pq_path
        session['filename'] = filename
        
        return jsonify({
            'success': True,
            'filename': filename,
            'rows': len(df),
            'columns': list(df.columns),
            'preview': f'<div id="preview-container">{df.head(10).to_html(classes="table table-sm table-striped", border=0, index=False)}</div>'
        })
    except Exception as e: return jsonify({'error': str(e)}), 500

@app.route('/view_data')
def view_data():
    if 'data_path' not in session: return "No Data."
    try:
        df = pd.read_parquet(session['data_path'])
        html = f"""<html><head><link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet"></head>
        <body class="p-4"><h3>Full Data ({len(df)} rows)</h3><div class="table-responsive">{df.to_html(classes="table table-striped", index=False)}</div></body></html>"""
        return render_template_string(html)
    except: return "Error loading data"

@app.route('/chat', methods=['POST'])
def chat():
    try:
        if 'data_path' not in session: return jsonify({'error': 'Session expired'}), 400
        user_msg = request.json.get('prompt', '')
        df = pd.read_parquet(session['data_path'])
        
        context = f"Columns: {list(df.columns)}\nSample:\n{df.head(3).to_string()}"

        # --- THE LOGIC UPGRADE ---
        system_prompt = """You are a Python Data Analyst.
        
        LOGIC RULES:
        1. **Max/Min/Highest/Lowest**: 
           - NEVER just find the first row (e.g. do NOT use `idxmax` or `head(1)` alone).
           - ALWAYS filter for ALL rows matching the value.
           - Code Pattern: `max_val = df['col'].max(); result = df[df['col'] == max_val]`
           - PRINT the summary: `print(f"Max value is {max_val}, shared by {len(result)} items.")`
           
        2. **Cleaning**: 
           - Update in place (`inplace=True`).
           - Assign `result = df.head()` to show proof.
           - DO NOT PRINT dataframe.
           
        3. **General Analysis**:
           - PRINT the answer text.
           - Assign the data/table to `result`.
           
        4. **Safety**: Check `if not df.empty:` before calculations.
        5. **Output**: ONLY python code block.
        """

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {user_msg}"}
        ]
        
        response = client.chat.completions.create(model=LLM_MODEL, messages=messages, temperature=0.1, max_tokens=1000)
        ai_text = response.choices[0].message.content
        code_match = re.search(r'```python\n(.*?)```', ai_text, re.DOTALL)
        
        if not code_match: return jsonify({'explanation': ai_text, 'text_result': 'No code.'})
        
        code = code_match.group(1).replace("plt.show()", "")
        code = re.sub(r"pd\.read_\w+\(.*\)", "df", code)
        
        old_stdout = sys.stdout; sys.stdout = buffer = io.StringIO()
        plt.clf(); plt.close('all')
        exec_locals = {'df': df.copy(), 'result': None, 'pd': pd, 'plt': plt}
        
        try: exec(code, {}, exec_locals)
        except Exception as e: return jsonify({'error': f"Code Error: {str(e)}", 'code': code}), 500
        finally: sys.stdout = old_stdout
        
        printed = buffer.getvalue().strip()
        img_str = None
        if plt.get_fignums():
            buf = io.BytesIO(); plt.savefig(buf, format='png', bbox_inches='tight', dpi=100); buf.seek(0)
            img_str = base64.b64encode(buf.read()).decode('utf-8')
            plt.close('all')

        result_val = exec_locals.get('result')
        final_text, table_html = "", None
        show_full_btn = False

        if result_val is not None:
            if isinstance(result_val, (pd.DataFrame, pd.Series)):
                if isinstance(result_val, pd.Series): result_val = result_val.to_frame()
                # RENDER TABLE
                table_html = result_val.head(20).to_html(classes='table table-sm table-bordered table-striped', border=0)
                if len(result_val) > 20: final_text += f"(Previewing first 20 rows of {len(result_val)})"
            else:
                final_text += str(result_val)

        if printed: final_text = printed + "\n\n" + final_text

        new_df = exec_locals.get('df')
        if isinstance(new_df, pd.DataFrame) and not new_df.equals(df):
             new_df.to_parquet(session['data_path'], index=False)
             show_full_btn = True
             if not table_html:
                 table_html = new_df.head(10).to_html(classes='table table-sm table-bordered', border=0)
                 final_text += "\n(Data Updated Successfully)"

        return jsonify({
            'python_code': code,
            'image_data': img_str,
            'text_result': final_text.strip(),
            'table_html': table_html,
            'show_full_btn': show_full_btn
        })

    except Exception as e: return jsonify({'error': str(e)}), 500

@app.route('/clear', methods=['POST'])
def clear_session(): session.clear(); return jsonify({'message': 'Cleared'})

@app.route('/download')
def download():
    if 'data_path' not in session:
        return 'No data found. Please upload a file first.', 404
    
    try:
        # 1. Read the current data from Parquet
        df = pd.read_parquet(session['data_path'])
        
        # 2. Convert to CSV in memory (buffer)
        buffer = io.BytesIO()
        df.to_csv(buffer, index=False)
        buffer.seek(0)
        
        # 3. Send the buffer as a file
        return send_file(
            buffer,
            as_attachment=True,
            download_name='updated_data.csv',
            mimetype='text/csv'
        )
    except Exception as e:
        return f"Error downloading file: {str(e)}", 500

if __name__ == '__main__':
    app.run(debug=True, port=8080)