// script.js — FINAL UPDATED VERSION
// Features: Tables, Charts, Code Hiding, Full Data View

document.addEventListener('DOMContentLoaded', () => {
    const uploadForm = document.getElementById('upload-form');
    const fileInput = document.getElementById('file-input');
    const uploadSpinner = document.getElementById('upload-spinner');
    const dataInfoSection = document.getElementById('data-info-section');
    const filenameDisplay = document.getElementById('filename-display');
    const columnsUl = document.getElementById('columns-ul');
    const clearSessionBtn = document.getElementById('clear-session-btn');
    const clearSessionWrapper = document.getElementById('clear-session-wrapper');

    const initialMessage = document.getElementById('initial-message');
    const chatContainer = document.getElementById('chat-container');
    const chatInputContainer = document.getElementById('chat-input-container');
    const chatInput = document.getElementById('chat-input');
    const chatSubmit = document.getElementById('chat-submit');
    const scrollToBottomBtn = document.getElementById('scroll-to-bottom');

    // --- 1. File Upload Logic ---
    uploadForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        if (!fileInput.files || fileInput.files.length === 0) {
            alert('Please select a file to upload.');
            return;
        }

        const formData = new FormData();
        formData.append('file', fileInput.files[0]);

        uploadSpinner.style.display = 'block';

        try {
            const response = await fetch('/upload', {
                method: 'POST',
                body: formData
            });

            const data = await response.json();

            if (!response.ok) {
                throw new Error(data.error || 'File upload failed');
            }

            // UI Updates
            document.getElementById('upload-section').style.display = 'none';
            dataInfoSection.style.display = 'block';
            clearSessionWrapper.style.display = 'block';
            initialMessage.classList.add('d-none');
            chatContainer.style.display = 'block';
            chatInputContainer.style.display = 'flex';

            filenameDisplay.textContent = data.filename;
            updateColumnList(data.columns);

            // Welcome Message with Preview
            addMessage('assistant', `
                <p>File '<strong>${data.filename}</strong>' uploaded successfully!</p>
                <p><strong>Rows:</strong> ${data.rows} | <strong>Columns:</strong> ${data.columns.length}</p>
                <p>Data Preview:</p>
                <div id="preview-container">${data.preview}</div>
                <div class="mt-2">
                    <a href="/view_data" target="_blank" class="btn btn-sm btn-outline-primary">📄 View Full Dataset</a>
                </div>
            `);

        } catch (error) {
            alert(`Error: ${error.message}`);
        } finally {
            uploadSpinner.style.display = 'none';
        }
    });

    // --- 2. Chat Logic ---
    chatSubmit.addEventListener('click', handleChat);
    chatInput.addEventListener('keypress', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) { 
            e.preventDefault();
            handleChat();
        }
    });

    async function handleChat() {
        const prompt = chatInput.value.trim();
        if (!prompt) return;

        addMessage('user', prompt);
        chatInput.value = '';

        // Thinking Indicator
        const thinkingMessage = addMessage('assistant', `
            <div class="spinner-container">
                <div class="spinner-border spinner-border-sm" role="status"></div>
                <span class="ms-2">Thinking...</span>
            </div>
        `);

        try {
            const response = await fetch('/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ prompt: prompt })
            });

            const data = await response.json();
            thinkingMessage.remove(); // Remove spinner

            if (!response.ok) {
                throw new Error(data.error || 'Chat error');
            }

            // --- BUILD RESPONSE HTML ---
            let content = '';
            
            // 1. Explanation
            if (data.explanation) {
                content += `<p>${data.explanation}</p>`;
            }
            
            // 2. Text Result (e.g., "Total Sales: 500")
            if (data.text_result) {
                content += `<div class="alert alert-light border p-2 mb-2" role="alert">
                    <strong>Result:</strong><br>
                    <span style="white-space: pre-wrap;">${data.text_result}</span>
                </div>`;
            }

            // 3. Data Table (Scrollable)
            if (data.table_html) {
                content += `<div class="table-responsive bg-white p-2 rounded shadow-sm mb-2" style="max-height: 400px; overflow: auto;">
                    ${data.table_html}
                </div>`;
            }
            
            // 4. "View Full Data" Button (If applicable)
            if (data.show_full_btn) {
                content += `<div class="mb-3">
                    <a href="/view_data" target="_blank" class="btn btn-sm btn-primary">📄 View Full Updated Dataset</a>
                </div>`;
            }
            
            // 5. Matplotlib Image
            if (data.image_data) {
                content += `<div class="plot-container text-center mt-2 bg-white p-2 rounded shadow-sm">
                    <img src="data:image/png;base64,${data.image_data}" class="img-fluid rounded" alt="Chart">
                </div>`;
            }
            
            // 6. Collapsible Python Code
            if (data.python_code) {
                content += `
                <details class="mt-2">
                    <summary class="text-muted small" style="cursor:pointer;">View Python Code</summary>
                    <pre class="mt-2 bg-dark text-light p-2 rounded small" style="overflow-x:auto;"><code>${escapeHtml(data.python_code)}</code></pre>
                </details>`;
            }

            // 7. Error Message (if strictly returned as data.error)
            if (data.error) {
                 content += `<div class="alert alert-danger">${data.error}</div>`;
            }

            addMessage('assistant', content);

        } catch (error) {
            thinkingMessage.remove();
            addMessage('assistant', `<div class="alert alert-danger"><strong>Error:</strong> ${error.message}</div>`);
        }
    }

    // --- 3. Clear Session ---
    clearSessionBtn.addEventListener('click', async () => {
        if (!confirm('Are you sure? This will delete your uploaded data.')) return;
        try {
            await fetch('/clear', { method: 'POST' });
            window.location.reload();
        } catch (error) {
            alert(`Error: ${error.message}`);
        }
    });

    // --- 4. Auto-Scroll ---
    chatContainer.addEventListener('scroll', () => {
        if (chatContainer.scrollTop < chatContainer.scrollHeight - chatContainer.clientHeight - 100) {
            scrollToBottomBtn.style.display = 'block';
        } else {
            scrollToBottomBtn.style.display = 'none';
        }
    });
    
    scrollToBottomBtn.addEventListener('click', () => {
        chatContainer.scrollTop = chatContainer.scrollHeight;
    });

    // --- Helper Functions ---
    function addMessage(role, content) {
        const div = document.createElement('div');
        div.className = `chat-message ${role}`;
        div.innerHTML = content;
        chatContainer.appendChild(div);
        chatContainer.scrollTop = chatContainer.scrollHeight;
        return div;
    }

    function updateColumnList(columns) {
        columnsUl.innerHTML = '';
        if (columns) {
            columns.forEach(col => {
                const li = document.createElement('li');
                li.textContent = col;
                columnsUl.appendChild(li);
            });
        }
    }

    function escapeHtml(text) {
        if (!text) return '';
        return text
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }
});