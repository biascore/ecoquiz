const $ = (id) => document.getElementById(id);

const TYPE_LABELS = {
  mcq: "Multiple choice",
  true_false: "True / False",
  fill_blank: "Fill in the blank",
};

let currentQuiz = null;

function show(sectionId) {
  for (const id of ["setup", "loading", "quiz", "result"]) {
    $(id).hidden = id !== sectionId;
  }
}

$("topic").addEventListener("change", (e) => {
  $("custom-topic").hidden = e.target.value !== "__custom";
});

$("num").addEventListener("input", (e) => {
  $("num-out").textContent = e.target.value;
});

$("quiz-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errorEl = $("setup-error");
  errorEl.hidden = true;

  const topic = $("topic").value === "__custom" ? $("custom-topic").value.trim() : $("topic").value;
  const difficulty = document.querySelector('input[name="difficulty"]:checked').value;
  const types = [...document.querySelectorAll('input[name="types"]:checked')].map((c) => c.value);
  const numQuestions = Number($("num").value);
  const forceRegenerate = $("force").checked;

  if (!topic) return showError("Please enter a topic.");
  if (!types.length) return showError("Select at least one question type.");

  show("loading");
  try {
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        topic, difficulty, types, num_questions: numQuestions, force_regenerate: forceRegenerate,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to generate quiz.");
    currentQuiz = data;
    renderQuiz(data, topic, difficulty);
    show("quiz");
  } catch (err) {
    show("setup");
    showError(err.message);
  }

  function showError(msg) {
    errorEl.textContent = msg;
    errorEl.hidden = false;
  }
});

function renderQuiz(quiz, topic, difficulty) {
  $("quiz-title").textContent = quiz.title;
  const diff = difficulty[0].toUpperCase() + difficulty.slice(1);
  $("quiz-meta").textContent = `${diff} · ${quiz.questions.length} questions`;

  const container = $("questions");
  container.replaceChildren();
  $("progress-bar").style.width = "0%";
  const submitBtn = $("answers-form").querySelector("button");
  submitBtn.hidden = false;
  submitBtn.disabled = false;

  quiz.questions.forEach((q, i) => {
    const card = document.createElement("div");
    card.className = "card question";
    card.id = `q-${i}`;

    const num = document.createElement("div");
    num.className = "qnum";
    num.textContent = `Q${String(i + 1).padStart(2, "0")} · ${TYPE_LABELS[q.type]}`;

    const text = document.createElement("p");
    text.className = "qtext";
    text.textContent = q.question;

    card.append(num, text);

    if (q.type === "fill_blank") {
      const input = document.createElement("input");
      input.type = "text";
      input.name = `a-${i}`;
      input.placeholder = "Type your answer";
      input.autocomplete = "off";
      input.className = "fill-input";
      card.append(input);
    } else {
      const letters = ["A","B","C","D","E"];
      q.options.forEach((opt, j) => {
        const label = document.createElement("label");
        label.className = "option";
        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = `a-${i}`;
        radio.value = opt;
        const ltr = document.createElement("span");
        ltr.className = "option-letter";
        ltr.textContent = letters[j] || String(j + 1);
        const txt = document.createElement("span");
        txt.className = "option-text";
        txt.textContent = opt;
        label.append(radio, ltr, txt);
        card.append(label);
      });
    }
    container.append(card);
  });
}

// update progress bar as user answers questions
$("answers-form").addEventListener("change", () => {
  if (!currentQuiz) return;
  const total = currentQuiz.questions.length;
  let answered = 0;
  currentQuiz.questions.forEach((q, i) => {
    if (q.type === "fill_blank") {
      const el = document.querySelector(`input[name="a-${i}"]`);
      if (el && el.value.trim()) answered++;
    } else if (document.querySelector(`input[name="a-${i}"]:checked`)) {
      answered++;
    }
  });
  $("progress-bar").style.width = `${(answered / total) * 100}%`;
});

$("answers-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const answers = {};
  currentQuiz.questions.forEach((q, i) => {
    if (q.type === "fill_blank") {
      const val = document.querySelector(`input[name="a-${i}"]`).value.trim();
      if (val) answers[i] = val;
    } else {
      const checked = document.querySelector(`input[name="a-${i}"]:checked`);
      if (checked) answers[i] = checked.value;
    }
  });

  const unanswered = currentQuiz.questions.length - Object.keys(answers).length;
  if (unanswered > 0 && !confirm(`You left ${unanswered} question(s) unanswered. Submit anyway?`)) {
    return;
  }

  const submitBtn = e.target.querySelector("button");
  submitBtn.disabled = true;
  try {
    const res = await fetch("/api/submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quiz_id: currentQuiz.quiz_id, answers }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to submit.");
    renderResults(data);
  } catch (err) {
    alert(err.message);
    submitBtn.disabled = false;
  }
});

function renderResults(data) {
  data.results.forEach((r, i) => {
    const card = $(`q-${i}`);
    card.classList.add(r.correct ? "correct" : "wrong");
    card.querySelectorAll("input").forEach((inp) => (inp.disabled = true));

    const fb = document.createElement("div");
    fb.className = "feedback";
    const verdict = document.createElement("span");
    verdict.className = `verdict verdict--${r.correct ? "ok" : "no"}`;
    verdict.textContent = r.correct ? "Correct" : "Incorrect";
    fb.append(verdict);

    if (!r.correct) {
      const p = document.createElement("p");
      const yours = r.your_answer ?? "not answered";
      p.innerHTML = `<strong>Your answer:</strong> ${yours} &nbsp;·&nbsp; <strong>Correct answer:</strong> ${r.correct_answer}`;
      fb.append(p);
    }
    const expl = document.createElement("p");
    expl.textContent = r.explanation;
    fb.append(expl);
    card.append(fb);
  });

  $("answers-form").querySelector("button").hidden = true;
  $("progress-bar").style.width = "100%";

  const pct = Math.round((data.score / data.total) * 100);
  $("score").textContent = `${data.score} / ${data.total}`;
  $("score-pct").textContent = `${pct}%`;
  const msgs = [
    [80, "Strong result."],
    [60, "Good effort — review the explanations below."],
    [40, "Some gaps to address — read through each explanation."],
    [ 0, "Worth reviewing the material before retrying."],
  ];
  $("score-msg").textContent = msgs.find(([t]) => pct >= t)[1];

  $("result").hidden = false;
  $("result").scrollIntoView({ behavior: "smooth" });
}

$("retry-btn").addEventListener("click", () => {
  currentQuiz = null;
  show("setup");
  window.scrollTo({ top: 0, behavior: "smooth" });
});
