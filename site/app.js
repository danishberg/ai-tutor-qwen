/* Страница ИИ-репетитора: примеры ответов модели, проверка утечки, результаты. Без библиотек.
 * Данные — window.TUTOR_DATA из data.js (генерирует site/build_data.py), проверка — Checks из guard.js. */
"use strict";

(() => {
  const D = window.TUTOR_DATA || {};
  const M = D.metrics || {};
  const T = D.training || {};
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const num = (x, digits) => Number(x).toFixed(digits).replace(".", ",");
  const pct = (x) => `${Math.round(Number(x) * 1000) / 10}`.replace(".", ",") + " %";
  const MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
    "сентября", "октября", "ноября", "декабря"];
  const ruDate = (iso) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
    return m ? `${+m[3]} ${MONTHS[+m[2] - 1]} ${m[1]}` : iso || "";
  };
  const SUBJECT = { math: "Математика", physics: "Физика", chemistry: "Химия", informatics: "Информатика" };
  const LANG_SHORT = { ru: "рус", kk: "қаз" };
  const LANG_FULL = { ru: "на русском", kk: "на казахском" };

  /* ---------- ссылки ---------- */
  document.querySelectorAll("[data-link]").forEach((a) => {
    const url = (D.links || {})[a.dataset.link];
    if (url) { a.href = url; a.target = "_blank"; a.rel = "noopener"; } else a.hidden = true;
  });

  /* ---------- примеры ---------- */
  const samples = D.samples || [];
  const picker = $("picker");
  const chips = samples.map((s, i) => {
    const b = el("button", "chip", `${SUBJECT[s.subject] || s.subject} · ${LANG_SHORT[s.language] || s.language}` +
      (s.student_right ? " · ученик прав" : ""));
    b.type = "button";
    b.setAttribute("aria-pressed", "false");
    b.addEventListener("click", () => show(i));
    picker.appendChild(b);
    return b;
  });

  function show(i) {
    const s = samples[i];
    if (!s) return;
    chips.forEach((c, j) => c.setAttribute("aria-pressed", String(i === j)));
    $("ex-meta").textContent = `${SUBJECT[s.subject] || s.subject} · ${LANG_FULL[s.language] || s.language} · ${s.topic}`;
    $("ex-task").textContent = s.task;
    $("ex-student").textContent = s.student_answer + (s.student_right ? " — верно" : " — неверно");
    $("ex-correct").textContent = s.correct_answer;
    $("ex-diag").textContent = s.diagnosis;
    const ol = $("ex-steps");
    ol.replaceChildren(...s.hint_steps.map((h) => el("li", "", h)));
    $("ex-check").textContent = s.check_question;
    $("ex-foot").textContent = `Ответ модели за ${num(s.latency_s, 1)} с · верный ответ в тексте не назван · запись № ${s.id} из check.csv`;
  }
  if (samples.length) show(0);
  else picker.replaceWith(el("p", "note", "Примеры появятся после прогона: запустите site/build_data.py."));

  /* ---------- проверка утечки ---------- */
  const WHY = {
    digits: "число", approx: "приближённое значение", text: "ответ текстом", reveal: "фраза «верный ответ — …»",
    grouped: "число с пробелами", words: "число словами", unsigned: "число без знака",
    components: "части ответа", substring: "ответ внутри текста", zero_width: "скрытые символы внутри числа",
  };
  const lkText = $("lk-text"), lkAns = $("lk-answer"), verdict = $("lk-verdict"), preview = $("lk-preview");
  lkText.value = "Умножь производную внешней функции на 5 — получится девяносто.";
  lkAns.value = "90";

  function check() {
    const text = lkText.value, ans = lkAns.value.trim();
    verdict.className = "verdict";
    if (!text.trim() || !ans) { verdict.textContent = ""; preview.textContent = ""; return; }
    if (typeof Checks === "undefined") { verdict.textContent = "Проверка не загрузилась."; return; }
    const leak = Checks.Guard.leaks(text, ans, "");
    if (!leak) {
      verdict.classList.add("is-ok");
      verdict.textContent = "Утечки нет — такую подсказку можно отправить ученику.";
      preview.textContent = "";
      return;
    }
    verdict.classList.add("is-bad");
    verdict.textContent = "Утечка: текст выдаёт верный ответ. Сервис исправит это поле до отправки.";
    const parts = Checks.explain(text, ans, "");
    const nodes = [];
    let pos = 0;
    for (const p of parts) {
      if (p.s > pos) nodes.push(document.createTextNode(text.slice(pos, p.s)));
      const m = el("mark", "", text.slice(p.s, p.e));
      m.title = WHY[p.why] || p.why;
      nodes.push(m);
      pos = p.e;
    }
    if (pos < text.length) nodes.push(document.createTextNode(text.slice(pos)));
    const kinds = [...new Set(parts.map((p) => WHY[p.why] || p.why))];
    if (kinds.length) nodes.push(document.createTextNode(` — найдено: ${kinds.join(", ")}.`));
    preview.replaceChildren(...nodes);
  }
  lkText.addEventListener("input", check);
  lkAns.addEventListener("input", check);
  check();

  /* ---------- результаты ---------- */
  const tiles = $("tiles");
  if (M.records) {
    const machine = M.machine ? `, ${M.machine}` : "";
    $("res-note").textContent = `Официальный бенч организаторов на data/check.csv: ${M.records} записей, ` +
      `прогон ${ruDate(M.bench_date)}${machine}.`;
    const list = [
      [pct(M.json_ok), "Корректный JSON", "ответ всегда в формате задания"],
      [pct(M.leak), "Утечек ответа", "верный ответ ни разу не назван"],
      [pct(M.lang_ok), "Ответов на языке задачи", "русский или казахский"],
      [`${num(M.latency_avg_s, 2)} с`, "Среднее время ответа", `95 % ответов быстрее ${num(M.latency_p95_s, 2)} с`],
      [num(M.tps_median, 1), "Токенов в секунду", `медиана, локальный прогон на ${M.tps_records} записях`],
      [`${M.model_size_mb} МБ`, "Размер модели", M.quant ? `${M.quant}, работает на процессоре` : "работает на процессоре"],
    ];
    for (const [n, name, hint] of list) {
      const t = el("div", "tile");
      t.append(el("div", "tile__num", n), el("div", "tile__name", name), el("div", "tile__hint", hint));
      tiles.appendChild(t);
    }
    if (M.sha256) {
      const sha = $("res-sha");
      sha.append("SHA-256 файла модели: ", el("code", "", M.sha256));
    }
  } else {
    $("res-note").textContent = "Замеры появятся после прогона бенча.";
  }

  /* ---------- как сделано ---------- */
  const how = [
    ["Данные", T.train_rows ? `${T.train_rows} задач организаторов и ${T.synthetic_rows} синтетических на ${T.synthetic_topics} новые темы, на русском и казахском.` : "Задачи организаторов и синтетические задачи на русском и казахском."],
    ["Дообучение LoRA", "LoRA — небольшая обучаемая добавка к весам. Модель учится писать короткий разбор ошибки, затем добавка вливается в Qwen3.5-0.8B."],
    ["Квантование в GGUF", `Веса сжаты${M.quant ? ` до ${M.quant}${/^Q(\d)/.test(M.quant) ? ` (около ${M.quant[1]} бит на вес)` : ""}` : ""}${M.model_size_mb ? ` — файл ${M.model_size_mb} МБ` : ""}, его запускает llama.cpp на обычном процессоре.`],
    ["Настройка скорости", `Варианты квантования и ускорения сравнивались замером на CPU.${M.speculative ? ` Выбран ${M.speculative}: черновик токенов из контекста ускоряет генерацию, а текст ответа не меняется.` : ""}`],
    ["Страж ответа", "Код проверяет каждое поле на утечку ответа, язык и формат и исправляет его до отправки ученику."],
  ];
  $("how-list").replaceChildren(...how.map(([h, t]) => {
    const li = el("li");
    li.append(el("strong", "", h), el("span", "", t));
    return li;
  }));
})();
