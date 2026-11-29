const hostname = window.location.hostname;
const metaApi = document.querySelector('meta[name="api-base"]')?.content?.trim();
const API = metaApi
    ? metaApi
    : (hostname === "localhost" || hostname === "127.0.0.1"
        ? "http://127.0.0.1:8001"
        : "");

let userId = localStorage.getItem("user_id");
let currentQuiz = null;

function showSection(section) {
    if (!userId) {
        alert("Please login first");
        return;
    }

    document.querySelectorAll(".main section").forEach(s => {
        s.classList.add("hidden");
    });

    document.getElementById(section).classList.remove("hidden");

    if (section === "gap") loadGapReport();
    if (section === "progress") loadProgress();
    if (section === "upload") loadDocuments();
}

function showRegister() {
    document.getElementById("login").classList.add("hidden");
    document.getElementById("register").classList.remove("hidden");
}

function showLogin() {
    document.getElementById("register").classList.add("hidden");
    document.getElementById("login").classList.remove("hidden");
}

async function register() {
    try {
        const response = await fetch(`${API}/auth/register`, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                name: document.getElementById("name").value,
                email: document.getElementById("regEmail").value,
                password: document.getElementById("regPassword").value
            })
        });

        const data = await response.json();

        if (!response.ok) throw new Error(data.detail);

        alert("Registration successful! Please login.");
        showLogin();

    } catch (error) {
        alert(error.message);
    }
}

async function login() {
    try {
        const response = await fetch(`${API}/auth/login`, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                email: document.getElementById("email").value,
                password: document.getElementById("password").value
            })
        });

        const data = await response.json();

        if (!response.ok) throw new Error(data.detail);

        userId = data.user_id;

        localStorage.setItem("user_id", userId);

        document.getElementById("welcome").innerText =
            "Welcome, " + data.name;

        showSection("dashboard");

    } catch (error) {
        alert(error.message);
    }
}

function logout() {
    localStorage.removeItem("user_id");
    userId = null;
    location.reload();
}

async function uploadDocument() {
    const file = document.getElementById("document").files[0];

    if (!file) {
        alert("Please select a document");
        return;
    }

    const formData = new FormData();
    const docType = document.getElementById("docType").value;

    formData.append("user_id", userId);
    formData.append("doc_type", docType);
    formData.append("file", file);

    try {
        const response = await fetch(`${API}/documents/upload`, {
            method: "POST",
            body: formData
        });

        const data = await response.json();

        if (!response.ok) throw new Error(data.detail);

        document.getElementById("uploadResult").innerText =
            `Uploaded successfully! Pages: ${data.total_pages},
            Chunks: ${data.total_chunks}`;

        if (docType === "syllabus") {
            const topicResponse = await fetch(`${API}/topics/extract/${userId}`, { method: "POST" });
            const topicData = await topicResponse.json();
            if (topicResponse.ok) {
                document.getElementById("uploadResult").innerText +=
                    ` Topics extracted: ${topicData.topics?.length || 0}.`;
            }
        } else if (docType === "past_papers") {
            const paperResponse = await fetch(`${API}/past-papers/extract/${userId}`, { method: "POST" });
            const paperData = await paperResponse.json();
            if (paperResponse.ok) {
                document.getElementById("uploadResult").innerText +=
                    " Past-paper frequency updated.";
            }
        }

    } catch (error) {
        alert(error.message);
    }
}

async function askAI() {
    const question = document.getElementById("question").value;

    if (!question.trim()) {
        alert("Enter your question");
        return;
    }

    const answerBox = document.getElementById("aiAnswer");
    answerBox.innerText = "Generating answer...";

    try {
        const url = `${API}/rag/ask?query=${encodeURIComponent(question)}&user_id=${userId}`;

        const response = await fetch(url, { method: "POST" });
        const data = await response.json();

        if (!response.ok) throw new Error(data.detail);

        answerBox.innerHTML = `
            <h3>AI Answer</h3>
            <p>${escapeHTML(data.answer).replace(/\n/g, "<br>")}</p>
            <h4>Sources</h4>
            ${data.sources.map(s =>
                `<p>${escapeHTML(s.filename)} - Page ${s.page_number}</p>`
            ).join("")}
        `;

    } catch (error) {
        answerBox.innerText = error.message.includes("temporarily")
            ? "The AI service is temporarily busy. Please retry in a moment."
            : error.message;
    }
}

async function generateQuiz() {
    const topic = document.getElementById("topic").value;
    const count = document.getElementById("numQuestions").value;

    const box = document.getElementById("quizQuestions");

    box.innerText = "Generating quiz...";

    try {
        const url = `${API}/quiz/generate?user_id=${userId}&topic=${encodeURIComponent(topic)}&num_questions=${count}`;

        const response = await fetch(url);
        const data = await response.json();

        if (!response.ok) throw new Error(data.detail);

        if (!data.quiz_id || !data.questions?.length) {
            throw new Error(data.message || "No quiz questions generated");
        }

        currentQuiz = data;

        box.innerHTML = data.questions.map((q, index) => `
            <div class="quiz-question">
                <h3>${index + 1}. ${escapeHTML(q.question)}</h3>
                <p><small>${escapeHTML(q.difficulty || "Medium")} |
                    Source: ${escapeHTML(q.source)} - Page ${escapeHTML(q.page)}</small></p>

                ${Object.entries(q.options).map(([key, value]) => `
                    <label>
                        <input type="radio"
                               name="question${index}"
                               value="${key}">
                        ${key}. ${escapeHTML(value)}
                    </label>
                `).join("")}
            </div>
        `).join("");

        document.getElementById("submitQuiz").classList.remove("hidden");

    } catch (error) {
        box.innerText = error.message.includes("temporarily")
            ? "The AI service is temporarily busy. Please retry in a moment."
            : error.message;
    }
}

async function submitQuiz() {
    if (!currentQuiz) return;

    const answers = {};

    for (let i = 0; i < currentQuiz.questions.length; i++) {
        const selected = document.querySelector(
            `input[name="question${i}"]:checked`
        );

        if (!selected) {
            alert("Please answer all questions");
            return;
        }

        answers[String(i)] = selected.value;
    }

    try {
        const response = await fetch(`${API}/quiz/submit`, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                quiz_id: currentQuiz.quiz_id,
                user_id: userId,
                answers: answers
            })
        });

        const data = await response.json();

        if (!response.ok) throw new Error(data.detail);

        document.getElementById("quizResult").innerHTML = `
            <h2>Quiz Result</h2>
            <p>Total Questions: ${data.total_questions}</p>
            <p>Correct Answers: ${data.score}</p>
            <p>Wrong Answers: ${data.wrong_answers}</p>
            <h3>Score: ${data.score}</h3>
            <h3>Percentage: ${data.percentage}%</h3>
            ${data.review.map((item, index) => `
                <div class="quiz-question">
                    <h3>${index + 1}. ${escapeHTML(item.question)}</h3>
                    <p>${item.is_correct ? "Correct" : "Incorrect"}</p>
                    <p>Correct answer: ${escapeHTML(item.correct_answer)}</p>
                    <p>${escapeHTML(item.explanation)}</p>
                    <p>Source: ${escapeHTML(item.source)} - Page ${escapeHTML(item.page)}</p>
                </div>
            `).join("")}
        `;

        document.getElementById("submitQuiz").classList.add("hidden");

        currentQuiz = null;

    } catch (error) {
        alert(error.message);
    }
}

async function loadGapReport() {
    const box = document.getElementById("gapReport");
    box.innerText = "Loading...";
    try {
        const response = await fetch(`${API}/diagnostic/gap-report?user_id=${userId}`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail);

        if (!data.all_topics?.length) {
            box.innerHTML = "<p>No topics or attempts yet. Upload a syllabus and extract topics.</p>";
            return;
        }

        box.innerHTML = data.all_topics.map(topic => `
            <div class="quiz-question">
                <h3>${escapeHTML(topic.topic)} <span>${escapeHTML(topic.status)}</span></h3>
                <p>Accuracy: ${topic.accuracy === null ? "Not attempted" : `${topic.accuracy}%`}</p>
                <p>Past papers: ${topic.past_paper_frequency}; Weightage: ${topic.exam_weightage}</p>
                <p>Priority: ${topic.priority_score}</p>
                <p>${escapeHTML(topic.reason)}</p>
            </div>
        `).join("");
    } catch (error) {
        box.innerText = error.message;
    }
}

async function generateRevisionPlan() {
    const box = document.getElementById("revisionPlan");
    box.innerText = "Generating...";
    try {
        const response = await fetch(`${API}/revision-plan/generate`, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                user_id: userId,
                days_remaining: Number(document.getElementById("daysRemaining").value),
                hours_per_day: Number(document.getElementById("hoursPerDay").value)
            })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail);

        if (!data.plan?.length) {
            box.innerHTML = "<p>No revision tasks are available yet. Upload a syllabus and extract topics.</p>";
            return;
        }

        box.innerHTML = data.plan.map(item => `
            <div class="quiz-question">
                <h3>Day ${item.day} - ${escapeHTML(item.date)}</h3>
                <p><strong>${escapeHTML(item.topic)}</strong></p>
                <p>${escapeHTML(item.task)}</p>
                <p>${item.duration_minutes} minutes | Source: ${escapeHTML(item.source)}</p>
            </div>
        `).join("");
    } catch (error) {
        box.innerText = error.message;
    }
}

async function loadProgress() {
    const box = document.getElementById("progressHistory");
    box.innerText = "Loading...";
    try {
        const response = await fetch(`${API}/quiz/history/${userId}`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail);

        if (!data.attempts?.length) {
            box.innerHTML = "<p>No quiz attempts have been recorded.</p>";
            return;
        }

        box.innerHTML = data.attempts.map(attempt => `
            <div class="quiz-question">
                <h3>Attempt ${attempt.attempt_id}</h3>
                <p>Score: ${attempt.score}/${attempt.total_questions} (${attempt.percentage}%)</p>
                <p>Date: ${escapeHTML(attempt.attempted_at)}</p>
                <p>${Object.entries(attempt.topic_performance || {}).map(([topic, result]) =>
                    `${escapeHTML(topic)}: ${result.correct}/${result.total} (${result.accuracy}%)`
                ).join("<br>")}</p>
            </div>
        `).join("");
    } catch (error) {
        box.innerText = error.message;
    }
}

async function loadDocuments() {
    const box = document.getElementById("documentList");
    if (!box || !userId) return;
    box.innerText = "Loading...";
    try {
        const response = await fetch(`${API}/documents/${userId}`);
        const documents = await response.json();
        if (!response.ok) throw new Error(documents.detail);

        if (!documents.length) {
            box.innerHTML = "<p>No documents uploaded yet.</p>";
            return;
        }

        box.innerHTML = documents.map(document => `
            <div class="quiz-question">
                <h3>${escapeHTML(document.filename)}</h3>
                <p>Category: ${escapeHTML(document.doc_type)} | Uploaded and indexed</p>
            </div>
        `).join("");
    } catch (error) {
        box.innerText = error.message;
    }
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[char]);
}

window.onload = function() {
    if (userId) {
        showSection("dashboard");
    } else {
        document.getElementById("login").classList.remove("hidden");
    }
};