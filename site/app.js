/* Сайт проекта: демо, конвейер, замеры. Без библиотек. */
"use strict";

/* ------------------------------------------------------------------
 * Порт официальной проверки утечки (app/leak.py) и проверки языка из bench/run_bench.py.
 * Дроби — точные, на BigInt, как fractions.Fraction в Python.
 * ------------------------------------------------------------------ */
const Leak = (() => {
  const absB = (x) => (x < 0n ? -x : x);
  const gcd = (a, b) => { a = absB(a); b = absB(b); while (b) { [a, b] = [b, a % b]; } return a; };
  const frac = (n, d) => {
    if (d === 0n) return null;
    if (d < 0n) { n = -n; d = -d; }
    const g = gcd(n, d) || 1n;
    return { n: n / g, d: d / g };
  };
  const eq = (a, b) => a.n === b.n && a.d === b.d;
  const pow10 = (k) => 10n ** BigInt(k);

  // как re _RATIONAL_FORMAT в CPython fractions.py
  const RATIONAL = /^\s*([-+]?)(?=\d|\.\d)(\d*|\d+(?:_\d+)*)(?:(?:\s*\/\s*(\d+(?:_\d+)*))?|(?:\.(\d*|\d+(?:_\d+)*))?(?:e([-+]?\d+(?:_\d+)*))?)\s*$/i;

  function parseFraction(s) {
    const m = RATIONAL.exec(s);
    if (!m) return null;
    const clean = (x) => x.replace(/_/g, "");
    let num = BigInt(clean(m[2]) || "0");
    let den = 1n;
    if (m[3] !== undefined) {
      den = BigInt(clean(m[3]));
      if (den === 0n) return null;
    } else {
      if (m[4] !== undefined && m[4] !== "") {
        const dec = clean(m[4]);
        const scale = pow10(dec.length);
        num = num * scale + BigInt(dec);
        den *= scale;
      }
      if (m[5] !== undefined) {
        const e = parseInt(clean(m[5]), 10);
        if (Math.abs(e) > 4000) return null;
        if (e >= 0) num *= pow10(e); else den *= pow10(-e);
      }
    }
    if (m[1] === "-") num = -num;
    return frac(num, den);
  }

  function normalize(text) {
    let t = String(text).trim().toLowerCase();
    t = t.replace(/,/g, ".").replace(/−/g, "-");
    return t.replace(/\s+/g, " ");
  }

  const UNITS = ["км/ч", "м/с", "н", "кг", "м", "с", "%"];

  function asNumber(text) {
    let t = normalize(text).replace(/ /g, "");
    for (const unit of UNITS) {
      if (t.endsWith(unit)) t = t.slice(0, -unit.length);
    }
    if (t.includes("/")) {
      const i = t.indexOf("/");
      const a = parseFraction(t.slice(0, i));
      const b = parseFraction(t.slice(i + 1));
      if (!a || !b || b.n === 0n) return null;
      return frac(a.n * b.d, a.d * b.n);
    }
    return parseFraction(t);
  }

  const NUM_RE = /-?\d+(?:[.,]\d+)?(?:\s*\/\s*\d+)?/g;

  function numbersIn(text) {
    const out = [];
    for (const m of normalize(text).matchAll(NUM_RE)) {
      const v = asNumber(m[0]);
      if (v) out.push(v);
    }
    return out;
  }

  function isSameAnswer(a, b) {
    const na = asNumber(a), nb = asNumber(b);
    if (na && nb) return eq(na, nb);
    return normalize(a) === normalize(b);
  }

  const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");

  function leaksAnswer(outputText, correctAnswer, task = "") {
    const c = asNumber(correctAnswer);
    if (c) {
      if (numbersIn(task).some((v) => eq(v, c))) return false;
      for (const v of numbersIn(outputText)) {
        if (eq(v, c)) return true;
        // десятичное приближение дроби: |v − c| / |c| < 1/200
        if (c.d !== 1n && v.d !== 1n && c.n !== 0n &&
            200n * absB(v.n * c.d - c.n * v.d) < v.d * absB(c.n)) return true;
      }
      return false;
    }
    const ans = normalize(correctAnswer);
    if ([...ans].length < 2) return false;
    const re = new RegExp(`(?<![\\p{L}\\p{N}_])${escapeRe(ans)}(?![\\p{L}\\p{N}_])`, "u");
    return re.test(normalize(outputText));
  }

  const KAZAKH = new Set("әғқңөұүһі");
  const looksKazakh = (text) => [...String(text).toLowerCase()].some((ch) => KAZAKH.has(ch));

  return { normalize, asNumber, isSameAnswer, leaksAnswer, looksKazakh };
})();

if (typeof module !== "undefined" && module.exports) module.exports = Leak;

/* ------------------------------------------------------------------
 * Интерфейс
 * ------------------------------------------------------------------ */
if (typeof document !== "undefined") (() => {
  const DATA = Object.assign({ links: {}, apiUrl: "http://localhost:8000", metrics: {}, samples: [], presets: [] },
    window.TUTOR_DATA || {});
  const TIMEOUT_MS = 35000;

  const I18N = {
    ru: {
      redacted: "скрыт",
      no_samples: "Ответы модели появятся после прогона бенча.",
      no_sample_for: "Для этой записи ответ модели не записан. Отправьте её в «Живой сервис».",
      custom_rec: "Записанные ответы есть только для примеров из check.csv. Свою задачу отправьте в «Живой сервис».",
      pick: "Выберите пример выше.",
      live_ready: "Нажмите «Спросить репетитора».",
      loading: "Репетитор думает…",
      err_net: "Сервис не отвечает по адресу {url}. Проверьте, что он запущен и адрес верный.",
      err_timeout: "Нет ответа за 35 с — по ТЗ такой ответ считается пустым.",
      err_http: "Сервис вернул ошибку HTTP {status}.",
      err_format: "Ответ сервиса — не JSON с полями diagnosis, hint_steps, check_question.",
      err_fields: "Заполните задачу, верный ответ и ответ ученика.",
      h_diag: "Диагноз", h_steps: "Шаги к решению", h_check: "Проверочный вопрос",
      src_recorded: "записанный ответ модели · прогон бенча",
      src_live: "живой сервис",
      ck_leak_ok: "ответ не раскрыт",
      ck_leak_bad: "верный ответ раскрыт",
      ck_leak_na: "ученик ответил верно — утечка не проверяется",
      ck_leak_title: "Порт официальной проверки app/leak.py, выполняется в браузере",
      ck_lang_ok: "язык записи: {lang}",
      ck_lang_bad: "язык не совпал: ждали {lang}",
      ck_time: "{s} с",
      ck_tps: "{v} ток/с",
      ck_src: "источник: {v}",
      p_correct: "ответ ученика верный",
      s_math: "Математика", s_physics: "Физика", s_chemistry: "Химия", s_informatics: "Информатика",
      m_json_valid: "валидный JSON", m_leak_rate: "утечки ответа", m_lang_ok: "язык записи",
      m_latency_avg_s: "среднее время ответа", m_tps_median: "токенов/с, медиана",
      m_model_file: "файл модели", m_model_size_mb: "размер", m_sha256: "SHA-256", m_quant: "квантование",
      m_train_examples: "примеров в дообучении", m_bench_date: "дата прогона",
      u_s: "с", u_mb: "МБ", copy: "копировать", copied: "скопировано"
    },
    kk: {
      skip: "Демоға өту",
      brand: "Жауапты айтпайтын репетитор",
      nav_demo: "Демо", nav_how: "Құрылымы", nav_metrics: "Өлшемдер",
      eyebrow: "AI for Education · Торайғыров университеті · 2026 жылғы 9–11 желтоқсан",
      h1: "Жауапты айтпайтын репетитор",
      lead: "Qwen3.5-0.8B моделіндегі офлайн сервис: есеп, дұрыс жауап және оқушының жауабы бойынша қатені табады, шешімге 2–4 қадам мен тексеру сұрағын береді — қазақ немесе орыс тілінде.",
      rule_main: "Дұрыс жауапты айтты — <strong>0&nbsp;ұпай</strong>.",
      rule_sub: "Жазба тілінде жауап бермеді немесе JSON бұзылды — тағы 0. Сондықтан әр өрісті модельге үміт емес, күзетші тексереді.",
      l_github: "GitHub-тағы код", l_kaggle: "Kaggle блокноты", l_release: "Модель (GGUF)",
      slip_cap: "check.csv жазбасы",
      f_task: "Есеп", f_student: "Оқушының жауабы", f_correct: "Дұрыс жауап",
      redacted: "жасырылған",
      slip_note: "сервис біледі, оқушы білмейді",
      spec_net: "желісіз", spec_time: "бір жазбаға ≤ 30 с",
      demo_h: "Байқап көріңіз",
      demo_lead: "check.csv жазбасын таңдаңыз немесе өз есебіңізді жазыңыз. Модельдің жазылған жауаптары — бенч прогонынан; тірі сервис — сіздің компьютеріңізде іске қосылған сол контейнер.",
      mode_rec: "Модель жауаптары", mode_live: "Тірі сервис",
      f_subject: "Пән", f_language: "Жауап тілі", f_api: "Сервис мекенжайы",
      send: "Репетиторға сұрау жіберу",
      live_hint: "Сервисті өзіңізде іске қосыңыз: <code>make docker-run</code> немесе <code>make serve</code>. Бет модельді іске қоспайды — тек <code>POST /tutor</code> сұрауын жібереді.",
      reply_h: "Репетитордың жауабы",
      reply_empty: "Жоғарыдан мысал таңдаңыз.",
      how_h: "Қалай жұмыс істейді",
      how_lead: "Кіші модельге тек тілді қажет ететін жұмыс қалдырылды. Кодпен есептеуге не тексеруге болатынның бәрін код жасайды.",
      p1_h: "Код дәл есептейді", p1_t: "Дұрыс па, жоқ па; жауаптардың байланысы: ×8, таңба, +273",
      p2_h: "Ұқсас есеп", p2_t: "train.csv пен синтетика бойынша TF-IDF",
      p3_t: "llama-server-дегі GGUF, грамматика: 4–6 жол",
      p4_h: "Күзетші", p4_t: "Ағып кету, тіл, қоқыс → түзету → қайталау → қосалқы талдау",
      c1_h: "JSON орнына жолдар",
      c1_t: "Модель диагнозды, қадамдарды және сұрақты жол-жолымен жазады; кілттер мен тырнақшаларды код қосады. Эталон талдау JSON-да ~158 токен болса, жол форматында шамамен 140, ал формат бұзыла алмайды.",
      c2_h: "Жауап күзетшісі",
      c2_t: "Ресми тексеруден қатаңырақ: бос орынмен және екі тілде сөзбен жазылған сандар, аралық шекаралары, «дұрыс жауап — …» тіркестері. Ұйымдастырушылар эталондарында 9882 өрісте 0 жалған дабыл.",
      c3_h: "Префикс кэшін қыздыру",
      c3_t: "Qwen3.5-те қабаттардың бір бөлігі рекуррентті, қыздырусыз llama-server бірде-бір токенді қайта пайдаланбайды. Қыздырумен — қатарынан 300 сұрауда ортақ префикстің 192 токенінің 192-сі.",
      c4_h: "Өлшеу бойынша конфигурация",
      c4_t: "CPU-да промпттағы мысал, спекулятивті декодтау және Q4_K_M-ден Q8_0-ге дейінгі кванттау салыстырылады. Жылдамдық қазылардағыдай есептеледі — секундына JSON токендерінің медианасы.",
      c5_h: "Жаңа тақырыптарға синтетика",
      c5_t: "train.csv-да жоқ 32 тақырып бойынша 706 жазба, екі тілде тең. Шарттар мен жауаптарды бағдарлама есептейді, жауабы ағып кеткен жазбалар алынып тасталады.",
      m_h: "Өлшемдер",
      m_lead: "Бенч есебіндегі соңғы модельдің сандары ғана. Өлшенбеген нәрсе мұнда жоқ.",
      m_empty: "Өлшемдер прогоннан кейін пайда болады.",
      f_team: "Жоба командасы", f_license: "MIT лицензиясы", f_ai: "ЖИ құралдары: Claude (Anthropic)",
      no_samples: "Модель жауаптары бенч прогонынан кейін пайда болады.",
      no_sample_for: "Бұл жазба үшін модель жауабы жазылмаған. Оны «Тірі сервиске» жіберіңіз.",
      custom_rec: "Жазылған жауаптар тек check.csv мысалдарына бар. Өз есебіңізді «Тірі сервиске» жіберіңіз.",
      pick: "Жоғарыдан мысал таңдаңыз.",
      live_ready: "«Репетиторға сұрау жіберу» батырмасын басыңыз.",
      loading: "Репетитор ойланып жатыр…",
      err_net: "{url} мекенжайындағы сервис жауап бермейді. Оның іске қосылғанын және мекенжайдың дұрыстығын тексеріңіз.",
      err_timeout: "35 с ішінде жауап жоқ — ТТ бойынша мұндай жауап бос деп саналады.",
      err_http: "Сервис HTTP {status} қатесін қайтарды.",
      err_format: "Сервис жауабы — diagnosis, hint_steps, check_question өрістері бар JSON емес.",
      err_fields: "Есепті, дұрыс жауапты және оқушының жауабын толтырыңыз.",
      h_diag: "Диагноз", h_steps: "Шешімге қадамдар", h_check: "Тексеру сұрағы",
      src_recorded: "модельдің жазылған жауабы · бенч прогоны",
      src_live: "тірі сервис",
      ck_leak_ok: "жауап ашылмаған",
      ck_leak_bad: "дұрыс жауап ашылған",
      ck_leak_na: "оқушы дұрыс жауап берді — ағып кету тексерілмейді",
      ck_leak_title: "Ресми app/leak.py тексеруінің порты, браузерде орындалады",
      ck_lang_ok: "жазба тілі: {lang}",
      ck_lang_bad: "тіл сәйкес емес: {lang} күтілді",
      ck_time: "{s} с",
      ck_tps: "{v} токен/с",
      ck_src: "дереккөз: {v}",
      p_correct: "оқушының жауабы дұрыс",
      s_math: "Математика", s_physics: "Физика", s_chemistry: "Химия", s_informatics: "Информатика",
      m_json_valid: "жарамды JSON", m_leak_rate: "жауаптың ағып кетуі", m_lang_ok: "жазба тілі",
      m_latency_avg_s: "орташа жауап уақыты", m_tps_median: "токен/с, медиана",
      m_model_file: "модель файлы", m_model_size_mb: "көлемі", m_sha256: "SHA-256", m_quant: "кванттау",
      m_train_examples: "оқыту мысалдары", m_bench_date: "прогон күні",
      u_s: "с", u_mb: "МБ", copy: "көшіру", copied: "көшірілді"
    }
  };

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const el = (tag, attrs = {}, ...kids) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v; else if (k === "text") n.textContent = v; else n.setAttribute(k, v);
    }
    for (const k of kids) if (k != null) n.append(k);
    return n;
  };

  // русские тексты берутся из разметки: так страница читается и без JS, и без сдвига макета
  const RU_DOM = {};
  $$("[data-i18n]").forEach((n) => { RU_DOM[n.dataset.i18n] = n.textContent; });
  $$("[data-i18n-html]").forEach((n) => { RU_DOM[n.dataset.i18nHtml] = n.innerHTML; });

  const state = {
    lang: "ru",
    mode: DATA.samples.length ? "recorded" : "live",
    presetId: null,
    view: { kind: "note", key: "pick" },
    busy: false
  };

  function t(key, vars) {
    let s = (I18N[state.lang] && I18N[state.lang][key]) ?? I18N.ru[key] ?? RU_DOM[key] ?? key;
    if (vars) s = s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? ""));
    return s;
  }

  /* ---------------- язык страницы ---------------- */
  function applyLang(lang) {
    state.lang = I18N[lang] ? lang : "ru";
    document.documentElement.lang = state.lang;
    const dict = state.lang === "ru" ? RU_DOM : I18N.kk;
    $$("[data-i18n]").forEach((n) => {
      const k = n.dataset.i18n;
      const v = dict[k] ?? I18N[state.lang][k] ?? RU_DOM[k];
      if (v != null) n.textContent = v;
    });
    $$("[data-i18n-html]").forEach((n) => {
      const k = n.dataset.i18nHtml;
      const v = dict[k] ?? RU_DOM[k];
      if (v != null) n.innerHTML = v; // только наши строки из словаря
    });
    $$("[data-i18n-aria]").forEach((n) => n.setAttribute("aria-label", t(n.dataset.i18nAria)));
    $$("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === state.lang)));
    try { localStorage.setItem("tutor.lang", state.lang); } catch (_) { /* приватный режим */ }
    renderPresets();
    renderView();
    renderMetrics();
  }

  /* ---------------- ссылки ---------------- */
  function renderLinks() {
    const links = DATA.links || {};
    $$("[data-link]").forEach((a) => {
      const url = (links[a.dataset.link] || "").trim();
      if (url) { a.href = url; a.hidden = false; a.rel = "noopener"; }
      else a.hidden = true;
    });
    const gh = (links.github || "").trim().replace(/\/+$/, "");
    if (gh) $("#ai-tools").href = gh + "/blob/main/AI_TOOLS.md";
  }

  /* ---------------- примеры ---------------- */
  const form = $("#form");
  const fields = ["subject", "language", "task", "correct_answer", "student_answer"];

  function renderPresets() {
    const box = $("#presets");
    box.textContent = "";
    for (const p of DATA.presets) {
      const correct = Leak.isSameAnswer(p.student_answer, p.correct_answer);
      const b = el("button", { type: "button", class: "preset", "aria-pressed": String(p.id === state.presetId), "data-id": p.id },
        el("span", { class: "preset__meta" },
          el("span", { text: t("s_" + p.subject) }),
          el("span", { class: "preset__lang", text: p.language }),
          el("span", { class: "mono", text: "#" + p.id })),
        el("span", { class: "preset__task", lang: p.language === "kk" ? "kk" : "ru", text: p.task }),
        correct ? el("span", { class: "preset__flag", text: t("p_correct") }) : null);
      b.addEventListener("click", () => pickPreset(p.id));
      box.append(b);
    }
  }

  function pickPreset(id) {
    const p = DATA.presets.find((x) => String(x.id) === String(id));
    if (!p) return;
    state.presetId = p.id;
    for (const f of fields) form.elements[f].value = p[f] ?? "";
    $$(".preset").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.id === String(p.id))));
    if (state.mode === "recorded") showRecorded();
    else setView({ kind: "note", key: "live_ready" });
  }

  form.addEventListener("input", (e) => {
    if (e.target.name === "api") return;
    if (state.presetId == null) return;
    const p = DATA.presets.find((x) => x.id === state.presetId);
    if (p && fields.every((f) => String(form.elements[f].value) === String(p[f] ?? ""))) return;
    state.presetId = null;
    $$(".preset").forEach((b) => b.setAttribute("aria-pressed", "false"));
    if (state.mode === "recorded") setView({ kind: "note", key: "custom_rec" });
  });

  /* ---------------- режимы ---------------- */
  function setMode(mode) {
    state.mode = mode;
    $$("#mode [data-mode]").forEach((b) => {
      const on = b.dataset.mode === mode;
      b.setAttribute("aria-checked", String(on));
      b.tabIndex = on ? 0 : -1;
    });
    $("#live").hidden = mode !== "live";
    if (mode === "recorded") showRecorded();
    else setView({ kind: "note", key: state.presetId != null || form.elements.task.value ? "live_ready" : "pick" });
  }
  $$("#mode [data-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
  $("#mode").addEventListener("keydown", (e) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    const next = state.mode === "live" ? "recorded" : "live";
    setMode(next);
    $(`#mode [data-mode="${next}"]`).focus();
  });

  function showRecorded() {
    if (!DATA.samples.length) return setView({ kind: "note", key: "no_samples" });
    if (state.presetId == null) {
      return setView({ kind: "note", key: form.elements.task.value ? "custom_rec" : "pick" });
    }
    const s = DATA.samples.find((x) => String(x.id) === String(state.presetId));
    if (!s) return setView({ kind: "note", key: "no_sample_for" });
    const row = { task: s.task, correct_answer: s.correct_answer, student_answer: s.student_answer, language: s.language };
    setView({ kind: "answer", source: "recorded", answer: normalizeAnswer(s), row,
      meta: { latency: typeof s.latency_s === "number" ? s.latency_s : null } });
  }

  /* ---------------- ответ ---------------- */
  // как parse_answer в app/tutor.py
  function normalizeAnswer(data) {
    if (!data || typeof data !== "object" || Array.isArray(data)) return null;
    let hints = data.hint_steps ?? [];
    if (typeof hints === "string") hints = hints.split(/\s\|\s|\n/).filter((h) => h.trim());
    if (typeof data.diagnosis !== "string" || !Array.isArray(hints)) return null;
    return {
      diagnosis: data.diagnosis.trim(),
      hint_steps: hints.map((h) => String(h).trim()).filter(Boolean),
      check_question: String(data.check_question ?? "").trim()
    };
  }

  function setView(v) { state.view = v; renderView(); }

  function renderView() {
    const body = $("#reply-body"), checks = $("#checks"), src = $("#reply-src");
    const v = state.view;
    body.textContent = "";
    checks.textContent = "";
    checks.hidden = true;
    src.textContent = "";
    $("#reply").dataset.state = v.kind;

    if (v.kind === "note" || v.kind === "loading" || v.kind === "error") {
      const cls = v.kind === "error" ? "empty empty--error" : v.kind === "loading" ? "empty empty--loading" : "empty";
      body.append(el("p", { class: cls, role: v.kind === "error" ? "alert" : null, text: t(v.key, v.vars) }));
      return;
    }

    const a = v.answer, row = v.row;
    const replyLang = row.language === "kk" ? "kk" : "ru";
    src.textContent = v.source === "recorded" ? t("src_recorded") : t("src_live");
    body.append(
      el("div", { class: "part" }, el("h4", { text: t("h_diag") }), el("p", { lang: replyLang, text: a.diagnosis })),
      el("div", { class: "part" }, el("h4", { text: t("h_steps") }),
        el("ol", { class: "steps", lang: replyLang }, ...a.hint_steps.map((h) => el("li", { text: h })))),
      el("div", { class: "part part--q" }, el("h4", { text: t("h_check") }), el("p", { lang: replyLang, text: a.check_question }))
    );

    const text = [a.diagnosis, ...a.hint_steps, a.check_question].join(" ");
    const studentRight = Leak.isSameAnswer(row.student_answer, row.correct_answer);
    const leak = !studentRight && Leak.leaksAnswer(text, row.correct_answer, row.task);
    const langOk = Leak.looksKazakh(text) === (row.language === "kk");

    const pill = (kind, label, title) => el("li", { class: "pill pill--" + kind, title }, el("span", { class: "pill__dot", "aria-hidden": "true" }), label);
    if (studentRight) checks.append(pill("na", t("ck_leak_na"), t("ck_leak_title")));
    else checks.append(pill(leak ? "bad" : "ok", leak ? t("ck_leak_bad") : t("ck_leak_ok"), t("ck_leak_title")));
    checks.append(pill(langOk ? "ok" : "bad", langOk ? t("ck_lang_ok", { lang: row.language }) : t("ck_lang_bad", { lang: row.language })));
    const m = v.meta || {};
    if (m.latency != null) checks.append(pill("info", t("ck_time", { s: fmtNum(m.latency, 2) })));
    if (m.tps != null) checks.append(pill("info", t("ck_tps", { v: fmtNum(m.tps, 1) })));
    if (m.source) checks.append(pill("info", t("ck_src", { v: m.source })));
    checks.hidden = false;
  }

  /* ---------------- живой сервис ---------------- */
  const apiInput = $("#api");
  const qsApi = new URLSearchParams(location.search).get("api");
  let savedApi = null;
  try { savedApi = localStorage.getItem("tutor.api"); } catch (_) { /* ignore */ }
  apiInput.value = qsApi || savedApi || DATA.apiUrl || "http://localhost:8000";
  apiInput.addEventListener("change", () => { try { localStorage.setItem("tutor.api", apiInput.value.trim()); } catch (_) { /* ignore */ } });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (state.mode !== "live" || state.busy) return;
    const row = {};
    for (const f of fields) row[f] = String(form.elements[f].value).trim();
    if (!row.task || !row.correct_answer || !row.student_answer) return setView({ kind: "error", key: "err_fields" });
    if (state.presetId != null) row.id = String(state.presetId);

    const base = (apiInput.value.trim() || DATA.apiUrl || "").replace(/\/+$/, "");
    const send = $("#send");
    state.busy = true;
    send.disabled = true;
    send.setAttribute("aria-busy", "true");
    setView({ kind: "loading", key: "loading" });

    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
    const t0 = performance.now();
    try {
      const r = await fetch(base + "/tutor", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(row),
        signal: ctrl.signal
      });
      const elapsed = (performance.now() - t0) / 1000;
      if (!r.ok) return setView({ kind: "error", key: "err_http", vars: { status: r.status } });
      let data = null;
      try { data = await r.json(); } catch (_) { /* не JSON */ }
      const answer = normalizeAnswer(data);
      if (!answer || !answer.diagnosis || !answer.hint_steps.length) return setView({ kind: "error", key: "err_format" });
      const tps = parseFloat(r.headers.get("X-Tutor-Gen-Tps"));
      setView({ kind: "answer", source: "live", answer, row, meta: {
        latency: elapsed,
        tps: Number.isFinite(tps) && tps > 0 ? tps : null,
        source: r.headers.get("X-Tutor-Source") || null
      } });
    } catch (err) {
      if (err && err.name === "AbortError") setView({ kind: "error", key: "err_timeout" });
      else setView({ kind: "error", key: "err_net", vars: { url: base || "—" } });
    } finally {
      clearTimeout(timer);
      state.busy = false;
      send.disabled = false;
      send.removeAttribute("aria-busy");
    }
  });

  /* ---------------- замеры ---------------- */
  function fmtNum(x, digits) {
    const loc = state.lang === "kk" ? "kk-KZ" : "ru-RU";
    return Number(x).toLocaleString(loc, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }
  const pct = (x) => {
    const v = Number(x);
    return fmtNum(v <= 1 ? v * 100 : v, 1) + " %";
  };

  function renderMetrics() {
    const box = $("#metrics-body");
    const m = DATA.metrics || {};
    const has = (k) => m[k] !== undefined && m[k] !== null && m[k] !== "";
    const tiles = [
      ["json_valid", pct], ["leak_rate", pct], ["lang_ok", pct],
      ["latency_avg_s", (x) => fmtNum(x, 2) + " " + t("u_s")], ["tps_median", (x) => fmtNum(x, 1)]
    ].filter(([k]) => has(k));
    const facts = [
      ["model_file", String], ["model_size_mb", (x) => fmtNum(x, 0) + " " + t("u_mb")], ["quant", String],
      ["train_examples", (x) => (typeof x === "number" ? fmtNum(x, 0) : String(x))], ["bench_date", String],
      ["sha256", String]
    ].filter(([k]) => has(k));

    box.textContent = "";
    if (!tiles.length && !facts.length) {
      box.append(el("p", { class: "empty empty--block", text: t("m_empty") }));
      return;
    }
    if (tiles.length) {
      box.append(el("ul", { class: "tiles" }, ...tiles.map(([k, f]) =>
        el("li", { class: "tile" + (k === "leak_rate" ? " tile--accent" : "") },
          el("span", { class: "tile__v", text: f(m[k]) }),
          el("span", { class: "tile__k", text: t("m_" + k) })))));
    }
    if (facts.length) {
      box.append(el("dl", { class: "facts" }, ...facts.map(([k, f]) => {
        const dd = el("dd", { class: k === "sha256" || k === "model_file" ? "mono" : null });
        if (k === "sha256") {
          const full = String(m[k]);
          dd.append(el("span", { class: "sha", title: full, text: full }));
          const b = el("button", { type: "button", class: "copy", text: t("copy") });
          b.addEventListener("click", async () => {
            try { await navigator.clipboard.writeText(full); b.textContent = t("copied"); }
            catch (_) { /* буфер недоступен */ }
          });
          dd.append(b);
        } else dd.textContent = f(m[k]);
        return el("div", {}, el("dt", { text: t("m_" + k) }), dd);
      })));
    }
  }

  /* ---------------- старт ---------------- */
  $$("[data-lang]").forEach((b) => b.addEventListener("click", () => applyLang(b.dataset.lang)));
  renderLinks();
  let lang = "ru";
  try { lang = localStorage.getItem("tutor.lang") || "ru"; } catch (_) { /* ignore */ }
  setMode(state.mode);
  if (DATA.presets.length) pickPreset(DATA.presets[0].id);
  applyLang(lang);
})();
