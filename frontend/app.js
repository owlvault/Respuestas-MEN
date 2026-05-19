const API_URL = '/api'; // URL relativa para funcionar en cualquier entorno (Local y GCP)

document.addEventListener('DOMContentLoaded', () => {
    const btnSync = document.getElementById('btn-sync');
const progressSection = document.getElementById('progress-section');
const liveStatusText = document.getElementById('live-status-text');
const docsCount = document.getElementById('docs-count');
const pstDetCount = document.getElementById('pst-det-count');
const pstExtCount = document.getElementById('pst-ext-count');
const genStatusText = document.getElementById('gen-status-text');
    const inputFolderId = document.getElementById('folder-id');
    const syncStatus = document.getElementById('sync-status');
    const questionsSection = document.getElementById('questions-section');
    const btnLoadQuestions = document.getElementById('btn-load-questions');
    const questionsLoader = document.getElementById('questions-loader');
    const questionsList = document.getElementById('questions-list');

    // Search elements
    const searchSection = document.getElementById('search-section');
    const inputSearchQuery = document.getElementById('search-query');
    const btnSearch = document.getElementById('btn-search');
    const searchStatus = document.getElementById('search-status');
    const searchResultsList = document.getElementById('search-results-list');


    let currentFolderId = '';

    // Función para actualizar telemetría
    let pollingInterval = null;
    async function startPolling(folderId) {
        progressSection.classList.remove('disabled');
        if(pollingInterval) clearInterval(pollingInterval);
        pollingInterval = setInterval(async () => {
            try {
                const res = await fetch(`${API_URL}/progress/${folderId}`);
                if(res.ok) {
                    const data = await res.json();
                    liveStatusText.textContent = data.estado;
                    docsCount.textContent = data.docs_indexados;
                    pstDetCount.textContent = data.pst_detectados;
                    pstExtCount.textContent = data.pst_extraidos + data.emails_adjuntos_indexados;
                    genStatusText.textContent = data.indicadores_generacion;
                }
            } catch(e) {}
        }, 1500);
    }

    // 1. Sincronizar y Vectorizar
    btnSync.addEventListener('click', async () => {
        const folderId = inputFolderId.value.trim();
        if (!folderId) {
            showStatus(syncStatus, 'error', 'Por favor, ingresa el ID de la carpeta de Google Drive.');
            return;
        }

        currentFolderId = folderId;
        setLoading(btnSync, true);
        showStatus(syncStatus, 'info', 'Sincronizando fuentes e indexando... (Esto puede tomar unos minutos)');
        
        startPolling(folderId);

        try {
            const response = await fetch(`${API_URL}/sync_folder`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ folder_id: folderId })
            });

            const data = await response.json();
            clearInterval(pollingInterval);

            if (!response.ok) throw new Error(data.detail || 'Error en la sincronización');

            liveStatusText.textContent = "Indexación completada.";
            showStatus(syncStatus, 'success', `Sincronización exitosa. Se procesaron ${data.archivos_procesados} archivos y se generaron ${data.fragmentos} fragmentos en el índice FAISS.`);
            
            // Habilitar sección 2
            questionsSection.classList.remove('disabled');

        } catch (error) {
            clearInterval(pollingInterval);
            liveStatusText.textContent = "Error en el proceso.";
            showStatus(syncStatus, 'error', `Error: ${error.message}`);
        } finally {
            setLoading(btnSync, false);
        }
    });

    // 2. Cargar Preguntas del PDF
    btnLoadQuestions.addEventListener('click', async () => {
        currentFolderId = inputFolderId.value.trim();
        if (!currentFolderId) {
            alert('Por favor, ingresa el ID de la carpeta primero.');
            return;
        }

        btnLoadQuestions.disabled = true;
        questionsLoader.classList.remove('hidden');
        questionsList.innerHTML = '';

        try {
            const response = await fetch(`${API_URL}/questions`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ folder_id: currentFolderId })
            });

            const data = await response.json();

            if (!response.ok) throw new Error(data.detail || 'Error extrayendo preguntas');

            renderQuestions(data.preguntas);

        } catch (error) {
            questionsList.innerHTML = `<div class="status-msg error">Error: ${error.message}</div>`;
        } finally {
            btnLoadQuestions.disabled = false;
            questionsLoader.classList.add('hidden');
        }
    });

    // 3. Renderizar Preguntas y Botones de Generación
    function renderQuestions(preguntas) {
        if (!preguntas || preguntas.length === 0) {
            questionsList.innerHTML = `<p style="color:var(--text-muted);text-align:center;">No se detectaron preguntas en el PDF.</p>`;
            return;
        }

        preguntas.forEach(q => {
            const div = document.createElement('div');
            div.className = 'question-item';
            div.innerHTML = `
                <div class="question-header">
                    <div>
                        <span class="question-id">${q.id}</span>
                        <p class="question-text">${q.texto}</p>
                    </div>
                </div>
                <div style="display:flex; justify-content:flex-end; align-items:center; gap: 15px;">
                    <div id="status-${q.id}" style="font-size: 13px; font-weight: 500;"></div>
                    <button id="btn-ans-${q.id}" class="btn btn-primary" style="padding: 8px 16px;">
                        <span class="btn-text">Generar Respuesta Oficial</span>
                        <span class="loader hidden"></span>
                    </button>
                </div>
            `;
            questionsList.appendChild(div);

            // Event listener for Generate Answer
            document.getElementById(`btn-ans-${q.id}`).addEventListener('click', (e) => generateAnswer(q, e.currentTarget));
        });
    }

    // 4. Generar Respuesta
    async function generateAnswer(questionData, btnElement) {
        const statusEl = document.getElementById(`status-${questionData.id}`);
        
        setLoading(btnElement, true);
        statusEl.textContent = 'Iniciando generación...';
        statusEl.style.color = 'var(--text-muted)';
        
        startPolling(currentFolderId);

        try {
            const response = await fetch(`${API_URL}/generate_answer`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    folder_id: currentFolderId,
                    requerimiento_id: questionData.id,
                    pregunta: questionData.texto
                })
            });

            const data = await response.json();
            clearInterval(pollingInterval);
            
            if (!response.ok) throw new Error(data.detail || 'Error al generar la respuesta');

            statusEl.textContent = '¡Completado! Documentos (Oficio, Fuentes y Afinamiento) guardados en Drive.';
            statusEl.style.color = 'var(--success)';
            btnElement.classList.remove('btn-primary');
            btnElement.classList.add('btn-secondary');
            btnElement.querySelector('.btn-text').textContent = 'Generado';
            btnElement.disabled = true;

        } catch (error) {
            clearInterval(pollingInterval);
            statusEl.textContent = `Error: ${error.message}`;
            statusEl.style.color = 'var(--error)';
        } finally {
            setLoading(btnElement, false);
        }
    }

    // 5. Buscar en RAG por tema
    btnSearch.addEventListener('click', async () => {
        const query = inputSearchQuery.value.trim();
        if (!query) {
            showStatus(searchStatus, 'error', 'Por favor, ingresa un tema o palabras clave para buscar.');
            return;
        }

        setLoading(btnSearch, true);
        showStatus(searchStatus, 'info', 'Buscando en la base de datos RAG...');
        searchResultsList.innerHTML = '';

        try {
            const response = await fetch(`${API_URL}/search`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ query: query })
            });

            const data = await response.json();

            if (!response.ok) throw new Error(data.detail || 'Error en la búsqueda');

            if (data.resultados && data.resultados.length > 0) {
                showStatus(searchStatus, 'hidden', ''); // Ocultar mensaje de info
                renderSearchResults(data.resultados);
            } else {
                showStatus(searchStatus, 'info', 'No se encontraron resultados para el tema especificado.');
            }

        } catch (error) {
            showStatus(searchStatus, 'error', `Error: ${error.message}`);
        } finally {
            setLoading(btnSearch, false);
        }
    });

    function renderSearchResults(resultados) {
        searchResultsList.innerHTML = '';
        resultados.forEach((res, index) => {
            const div = document.createElement('div');
            div.className = 'question-item';
            div.style.flexDirection = 'column';
            div.style.alignItems = 'flex-start';
            div.innerHTML = `
                <div class="question-header" style="margin-bottom: 10px;">
                    <div>
                        <span class="question-id">Resultado #${index + 1}</span>
                        <p style="font-size: 13px; color: var(--text-muted); margin-top: 5px;">
                            <strong>Fuente:</strong> ${res.source} <br>
                            <strong>Tipo:</strong> ${res.tipo} <br>
                            <strong>Fecha:</strong> ${res.fecha}
                        </p>
                    </div>
                </div>
                <div style="background: rgba(0,0,0,0.1); padding: 10px; border-radius: 5px; font-size: 14px; width: 100%; box-sizing: border-box;">
                    ${res.content.replace(/\n/g, '<br>')}
                </div>
            `;
            searchResultsList.appendChild(div);
        });
    }

    // Utils
    function setLoading(btn, isLoading) {
        if (isLoading) {
            btn.querySelector('.btn-text').classList.add('hidden');
            btn.querySelector('.loader').classList.remove('hidden');
            btn.disabled = true;
        } else {
            btn.querySelector('.btn-text').classList.remove('hidden');
            btn.querySelector('.loader').classList.add('hidden');
            btn.disabled = false;
        }
    }

    function showStatus(element, type, message) {
        element.className = `status-msg ${type}`;
        element.textContent = message;
        if (!message) element.classList.add('hidden');
    }
});
