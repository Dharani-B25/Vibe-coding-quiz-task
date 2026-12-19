(() => {
  const form = document.getElementById("quiz-form");
  if (!form) return;

  const cards = Array.from(form.querySelectorAll(".question-card"));
  const dots = Array.from(document.querySelectorAll(".question-dot"));
  const timer = document.querySelector("#timer strong");
  const timerBox = document.getElementById("timer");
  const progress = document.getElementById("progress-bar");
  const currentLabel = document.getElementById("current-number");
  const previous = document.getElementById("prev-question");
  const next = document.getElementById("next-question");
  const submit = document.getElementById("submit-quiz");
  const answeredCount = document.getElementById("answered-count");
  const csrfToken = form.querySelector('[name="_csrf_token"]').value;
  let current = 0;
  let seconds = Number(document.querySelector('meta[name="quiz-remaining"]').content);
  let submitted = false;

  function updateAnswered() {
    const answered = cards.filter((card) => card.querySelector("input[type=radio]:checked")).length;
    answeredCount.textContent = `${answered} answered`;
    cards.forEach((card, index) => {
      dots[index].classList.toggle("answered", Boolean(card.querySelector("input[type=radio]:checked")));
    });
  }

  function showQuestion(index) {
    if (!cards.length) return;
    current = Math.max(0, Math.min(index, cards.length - 1));
    cards.forEach((card, i) => { card.hidden = i !== current; });
    dots.forEach((dot, i) => dot.classList.toggle("current", i === current));
    currentLabel.textContent = String(current + 1);
    progress.style.width = `${((current + 1) / cards.length) * 100}%`;
    previous.disabled = current === 0;
    next.hidden = current === cards.length - 1;
    submit.hidden = current !== cards.length - 1;
    updateAnswered();
  }

  function displayAnswerFeedback(card, result) {
    const feedback = card.querySelector(".answer-feedback");
    const radios = Array.from(card.querySelectorAll("input[type=radio]"));
    card.querySelectorAll(".answer-option").forEach((label) => {
      label.classList.remove("is-correct", "is-wrong");
    });
    const correctRadio = radios.find((radio) => radio.value === String(result.correct_option_id));
    const selectedRadio = radios.find((radio) => radio.value === String(result.selected_option_id));
    if (correctRadio) correctRadio.closest(".answer-option").classList.add("is-correct");
    if (!result.is_correct && selectedRadio) {
      selectedRadio.closest(".answer-option").classList.add("is-wrong");
    }
    radios.forEach((radio) => {
      radio.checked = radio === selectedRadio;
      radio.disabled = true;
    });
    feedback.className = `answer-feedback ${result.is_correct ? "feedback-correct" : "feedback-wrong"}`;
    feedback.textContent = result.message;
    feedback.hidden = false;
    updateAnswered();
  }

  async function checkSelectedAnswer(radio) {
    const card = radio.closest(".question-card");
    const feedback = card.querySelector(".answer-feedback");
    const radios = Array.from(card.querySelectorAll("input[type=radio]"));
    radios.forEach((item) => { item.disabled = true; });
    feedback.className = "answer-feedback";
    feedback.textContent = "Checking your answer…";
    feedback.hidden = false;
    updateAnswered();
    try {
      const response = await fetch(form.dataset.answerUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        body: JSON.stringify({
          question_id: Number(radio.name.slice("question_".length)),
          option_id: Number(radio.value),
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.description || result.message || "Answer check failed.");
      displayAnswerFeedback(card, result);
    } catch (error) {
      feedback.className = "answer-feedback feedback-wrong";
      feedback.textContent = "Couldn't check your answer. Check your connection and choose again.";
      radios.forEach((item) => { item.disabled = false; });
    }
  }

  function tick() {
    const minutes = Math.floor(seconds / 60);
    const remainder = seconds % 60;
    timer.textContent = `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
    timerBox.classList.toggle("timer-warning", seconds <= 60);
    if (seconds <= 0) {
      submitted = true;
      form.submit();
      return;
    }
    seconds -= 1;
  }

  previous.addEventListener("click", () => showQuestion(current - 1));
  next.addEventListener("click", () => showQuestion(current + 1));
  dots.forEach((dot) => dot.addEventListener("click", () => showQuestion(Number(dot.dataset.jump))));
  form.addEventListener("change", (event) => {
    if (event.target.matches("input[type=radio]")) checkSelectedAnswer(event.target);
  });
  form.addEventListener("submit", (event) => {
    if (submitted) {
      event.preventDefault();
      return;
    }
    submitted = true;
    submit.disabled = true;
    submit.textContent = "Submitting…";
  });

  if (cards.length) {
    showQuestion(0);
    tick();
    window.setInterval(() => {
      if (!submitted) tick();
    }, 1000);
  }
})();
