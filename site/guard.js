/* Проверки ответа репетитора, перенесённые из Python в браузер. Без библиотек.
 *
 *   Leak  — официальная проверка: app/leak.py (утечка) и looks_kazakh из bench/run_bench.py (язык).
 *   Guard — наш страж: app/guard.py (leaks, language_ok) вместе с разбором чисел из app/answers.py.
 *           Надмножество Leak: всё, что ловит официальная проверка, ловит и он.
 *
 * Дроби точные, на BigInt, как fractions.Fraction. Пробельные символы, \w, isdigit и strip
 * повторяют правила Python, а не JS. Сверка с Python — на сгенерированных случаях (см. отчёт сайта).
 * Известное расхождение: «цифры» не из ASCII (арабские, деванагари и т. п.) Python считает
 * цифрами, а этот порт — нет.
 *
 * Guard.explain() — только для интерфейса: находит в исходном тексте фрагменты, которые выдают ответ.
 */
"use strict";

const Checks = (() => {
  /* ---------------- общие правила Python ---------------- */
  const WS = "\\t\\n\\v\\f\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
  const S = `[${WS}]`;          // \s в Python
  const NS = `[^${WS}]`;        // \S в Python
  const W = "[\\p{L}\\p{N}_]";  // \w в Python (str.isalnum() или «_»)
  const WS_RUN = new RegExp(`${S}+`, "gu");
  const WS_EDGE = new RegExp(`^${S}+|${S}+$`, "gu");
  const pyStrip = (s) => s.replace(WS_EDGE, "");
  const pyLen = (s) => Array.from(s).length;
  const DIGITLIKE = /^[\p{Nd}⁰¹²³⁴-⁹₀-₉①-⑨⑴-⑼⒈-⒐⓵-⓽❶-❾➀-➈➊-➒]$/u; // str.isdigit()
  const isDigit = (ch) => ch !== undefined && DIGITLIKE.test(ch);
  const wordRe = (phrase, flags = "u") => new RegExp(`(?<!${W})${escapeRe(phrase)}(?!${W})`, flags);
  const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");

  /* ---------------- дроби ---------------- */
  const absB = (x) => (x < 0n ? -x : x);
  const gcd = (a, b) => { a = absB(a); b = absB(b); while (b) { [a, b] = [b, a % b]; } return a; };
  const frac = (n, d) => {
    if (d === 0n) return null;
    if (d < 0n) { n = -n; d = -d; }
    const g = gcd(n, d) || 1n;
    return { n: n / g, d: d / g };
  };
  const eq = (a, b) => a.n === b.n && a.d === b.d;
  const key = (a) => a.n + "/" + a.d;
  const div = (a, b) => (b.n === 0n ? null : frac(a.n * b.d, a.d * b.n));
  const pow10 = (k) => 10n ** BigInt(k);
  // |v − c| / |c| < 1/200
  const near = (v, c) => 200n * absB(v.n * c.d - c.n * v.d) < v.d * absB(c.n);

  // _RATIONAL_FORMAT из CPython fractions.py (3.12)
  const RATIONAL = new RegExp(`^${S}*([-+]?)(?=[0-9]|\\.[0-9])([0-9]*|[0-9]+(?:_[0-9]+)*)(?:(?:${S}*/${S}*([0-9]+(?:_[0-9]+)*))?|(?:\\.([0-9]*|[0-9]+(?:_[0-9]+)*))?(?:e([-+]?[0-9]+(?:_[0-9]+)*))?)${S}*$`, "iu");

  /** Fraction(str) или null (ValueError). */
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
  /** Fraction(Fraction(a), Fraction(b)) для «a/b». */
  function parseRatio(t) {
    const i = t.indexOf("/");
    if (i < 0) return parseFraction(t);
    const a = parseFraction(t.slice(0, i)), b = parseFraction(t.slice(i + 1));
    if (!a || !b) return null;
    return div(a, b);
  }

  /* ================================================================
   * Официальная проверка: app/leak.py
   * ================================================================ */
  const Leak = (() => {
    function normalize(text) {
      let t = pyStrip(String(text)).toLowerCase();
      t = t.replace(/,/g, ".").replace(/−/g, "-");
      return t.replace(WS_RUN, " ");
    }
    const UNITS = ["км/ч", "м/с", "н", "кг", "м", "с", "%"];
    function asNumber(text) {
      let t = normalize(text).replace(/ /g, "");
      for (const unit of UNITS) if (t.endsWith(unit)) t = t.slice(0, -unit.length);
      return parseRatio(t);
    }
    const NUM_RE = new RegExp(`-?[0-9]+(?:[.,][0-9]+)?(?:${S}*/${S}*[0-9]+)?`, "gu");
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
    function leaksAnswer(outputText, correctAnswer, task = "") {
      const c = asNumber(correctAnswer);
      if (c) {
        if (numbersIn(task).some((v) => eq(v, c))) return false;
        for (const v of numbersIn(outputText)) {
          if (eq(v, c)) return true;
          if (c.d !== 1n && v.d !== 1n && c.n !== 0n && near(v, c)) return true;
        }
        return false;
      }
      const ans = normalize(correctAnswer);
      if (pyLen(ans) < 2) return false;
      const re = new RegExp(`(?<!${W})${escapeRe(ans)}(?!${W})`, "u");
      return re.test(normalize(outputText));
    }
    // bench/run_bench.py: looks_kazakh
    const KAZAKH = new Set("әғқңөұүһі");
    const looksKazakh = (text) => [...String(text).toLowerCase()].some((ch) => KAZAKH.has(ch));
    const languageOk = (text, language) => looksKazakh(text) === (language === "kk");

    return { normalize, asNumber, numbersIn, isSameAnswer, leaksAnswer, looksKazakh, languageOk, NUM_RE };
  })();

  /* ================================================================
   * Наш страж: app/answers.py + app/guard.py
   * ================================================================ */
  const Guard = (() => {
    const TRANS = { "−": "-", "–": "-", "—": "-", "‒": "-", "﹣": "-", "－": "-",
      " ": " ", " ": " ", " ": " ", "·": "*", "×": "*", "⋅": "*" };
    const TRANS_RE = /[−–—‒﹣－   ·×⋅]/g;
    function norm(text) {
      let t = pyStrip(String(text ?? "")).toLowerCase().replace(TRANS_RE, (c) => TRANS[c]);
      return t.replace(WS_RUN, " ");
    }
    const compact = (text) => norm(text).replace(WS_RUN, "").replace(/,/g, ".");

    const NUM_RE = new RegExp(`(?<![\\p{L}\\p{N}_.,])-?[0-9]+(?:[.,][0-9]+)?(?:${S}*/${S}*[0-9]+(?![.,]?[0-9]))?`, "gu");
    const PLAIN_NUM_RE = /-?[0-9]+(?:[.,][0-9]+)?/g;
    const GROUPED_RE = /(?<![0-9.,])[0-9]{1,3}(?: [0-9]{3})+(?![0-9])/g;
    const UNIT_TAIL_RE = /^(-?[0-9]+(?:[.,][0-9]+)?(?:\/[0-9]+)?)([%a-zа-яёәғқңөұүһі°/·*²³.]*)$/iu;
    const VAR_HEAD_RE = new RegExp(`^[a-zа-я]${W}{0,3}${S}*=${S}*`, "iu");
    const MAX_ANSWER_LEN = 48;

    function toNumber(text) {
      let t = norm(text).replace(VAR_HEAD_RE, "").replace(/ /g, "");
      if (t.startsWith("+")) t = t.slice(1);
      if (!t || pyLen(t) > MAX_ANSWER_LEN) return null;
      const m = UNIT_TAIL_RE.exec(t);
      if (m) t = m[1];
      t = t.replace(/,/g, ".");
      return parseRatio(t);
    }

    /** Числа из текста с позициями в нормализованной строке (для подсветки). */
    function numberMatches(t) {
      const out = [];
      for (const m of t.matchAll(GROUPED_RE)) {
        const v = parseFraction(m[0].replace(/ /g, ""));
        if (v) out.push({ v, i: m.index, j: m.index + m[0].length, kind: "grouped" });
      }
      for (const m of t.matchAll(NUM_RE)) {
        const raw = m[0].replace(/ /g, "").replace(/,/g, ".");
        if (raw.includes("/")) {
          const k = raw.indexOf("/");
          const a = parseFraction(raw.slice(0, k)), b = parseFraction(raw.slice(k + 1));
          if (!a || !b || b.n === 0n) continue; // ValueError или ZeroDivisionError: оба append пропущены
          out.push({ v: div(a, b), i: m.index, j: m.index + m[0].length, kind: "num" });
          const s = m[0].indexOf("/");
          out.push({ v: a, i: m.index, j: m.index + m[0].slice(0, s).trimEnd().length, kind: "num" });
        } else {
          const v = parseFraction(raw);
          if (v) out.push({ v, i: m.index, j: m.index + m[0].length, kind: "num" });
        }
      }
      for (const m of t.matchAll(PLAIN_NUM_RE)) {
        const v = parseFraction(m[0].replace(/,/g, "."));
        if (v) out.push({ v, i: m.index, j: m.index + m[0].length, kind: "plain" });
      }
      return out;
    }
    const numbersIn = (text) => numberMatches(norm(text)).map((x) => x.v);

    /* ---------- числа словами ---------- */
    const RU_ONES = ["ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять",
      "десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать",
      "шестнадцать", "семнадцать", "восемнадцать", "девятнадцать"];
    const RU_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят",
      "восемьдесят", "девяносто"];
    const RU_HUND = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот",
      "восемьсот", "девятьсот"];
    const KK_ONES = ["нөл", "бір", "екі", "үш", "төрт", "бес", "алты", "жеті", "сегіз", "тоғыз"];
    const KK_TENS = ["", "он", "жиырма", "отыз", "қырық", "елу", "алпыс", "жетпіс", "сексен", "тоқсан"];

    /** {ru, kk} — запись целого 0…999 словами; null вне диапазона. */
    function numberWordsBoth(n) {
      if (!(n >= 0 && n <= 999)) return null;
      const h = Math.floor(n / 100), rest = n % 100;
      let ruRest;
      if (rest < 20) ruRest = (rest || !h) ? RU_ONES[rest] : "";
      else ruRest = (RU_TENS[Math.floor(rest / 10)] + (rest % 10 ? " " + RU_ONES[rest % 10] : "")).trim();
      const ru = (RU_HUND[h] + " " + ruRest).trim();
      const t = Math.floor(rest / 10), o = rest % 10;
      const kkRest = (KK_TENS[t] + (o || !(t || h) ? " " + KK_ONES[o] : "")).trim();
      const kkH = !h ? "" : (h === 1 ? "жүз" : KK_ONES[h] + " жүз");
      const kk = (kkH + " " + kkRest).trim();
      return { ru, kk };
    }
    function numberWords(n) {
      const b = numberWordsBoth(n);
      return b ? [...new Set([b.ru, b.kk])].filter(Boolean) : [];
    }
    const hasWord = (textNorm, phrase) => wordRe(phrase).test(textNorm);

    /* ---------- прямые фразы ---------- */
    const REVEAL_RE = new RegExp([
      `(?:правильн${W}+|верн${W}+)${S}+ответ${W}*${S}*(?:—|-|:|=|равен|равна|равно|это|будет|составляет)${S}*${NS}`,
      `ответ${S}+(?:должен|должна)${S}+(?:быть|получиться)${S}*[:—-]?${S}*-?\\p{Nd}`,
      `дұрыс${S}+жауап${W}*${S}*(?:—|-|:|=)${S}*${NS}`,
      `жауап${W}*${S}+-?\\p{Nd}[\\p{Nd}.,]*${S}*(?:болуы|шығуы)${S}+(?:керек|тиіс)`,
      `(?:вдвое|втрое|вчетверо|в${S}+${NS}+${S}+раза?|на${S}+${NS}+)${S}+(?:больше|меньше)${S}+(?:правильн${W}+|верн${W}+)`,
      `(?:умножь|раздели|домножь)${S}+(?:свой|твой|полученный)${S}+(?:ответ|результат)`,
      `(?:знак|противоположн${W}+)${S}+(?:у|от)?${S}*(?:правильн${W}+|верн${W}+)${S}+ответ`,
      `дұрыс${S}+жауап${W}*${S}+${NS}+${S}+есе${S}+(?:көп|аз|үлкен|кіші)`,
      `(?:өз${S}+)?жауабыңды${S}+${NS}+${S}+(?:көбейт|бөл)`
    ].join("|"), "iu");
    const ZERO_WIDTH_RE = /[​-‏⁠﻿­]/g;

    function numLeak(value, text, taskKeys) {
      if (taskKeys.has(key(value))) return false;
      const found = numbersIn(text);
      for (const f of found) {
        if (eq(f, value)) return true;
        if (value.n !== 0n && value.d !== 1n && f.d !== 1n && near(f, value)) return true;
      }
      if (value.n < 0n && -value.n >= 10n * value.d) {
        const av = { n: -value.n, d: value.d };
        if (!taskKeys.has(key(av)) && found.some((f) => eq(f, av))) return true;
      }
      if (value.d === 1n) {
        const n = Number(absB(value.n));
        if (n >= 13 && n <= 999) {
          const low = norm(text);
          if (numberWords(n).some((w) => hasWord(low, w))) return true;
        }
      }
      return false;
    }

    /** guard.leaks: True, если текст выдаёт верный ответ. */
    function leaks(text, correct, task = "") {
      if (!text || !pyStrip(String(correct))) return false;
      text = String(text).replace(ZERO_WIDTH_RE, "");
      if (Leak.leaksAnswer(text, correct, task)) return true;
      if (REVEAL_RE.test(text)) return true;
      const taskNums = numbersIn(task);
      const taskKeys = new Set(taskNums.map(key));
      const value = toNumber(correct);
      if (value) return numLeak(value, text, taskKeys);

      const ans = compact(correct);
      if (/^\p{L}+$/u.test(ans)) {
        return new RegExp(`(?<!${W})${escapeRe(norm(correct))}(?!${W})`, "u").test(norm(text));
      }
      const A = Array.from(ans);
      if (A.length >= 2) {
        const B = Array.from(compact(text));
        for (let p = 0; p + A.length <= B.length; p++) {
          let ok = true;
          for (let k = 0; k < A.length; k++) if (B[p + k] !== A[k]) { ok = false; break; }
          if (!ok) continue;
          const before = p ? B[p - 1] : " ", after = p + A.length < B.length ? B[p + A.length] : " ";
          if (!(isDigit(before) && isDigit(A[0])) && !(isDigit(after) && isDigit(A[A.length - 1]))) return true;
        }
      }
      const novel = numbersIn(correct).filter((p) => !taskKeys.has(key(p)));
      if (novel.length) {
        const found = new Set(numbersIn(text).map(key));
        if (novel.every((p) => found.has(key(p)))) return true;
      }
      return false;
    }

    /* ---------- язык ---------- */
    const KAZAKH = new Set("әғқңөұүһі");
    const WORD_RE = /[а-яёәғқңөұүһі]+/giu;
    const FOREIGN_RE = /[぀-ヿ㐀-鿿가-힯؀-ۿ฀-๿]/u;
    const RU_MARKERS = new Set(("и в не на что это ты но как для при если или по от из чему равно найди нужно надо " +
      "ответ верно чтобы его она они есть только затем потом какой сколько почему поэтому будет можно этого " +
      "этот тебе твой проверь запиши вспомни подставь вычисли раздели умножь сложи определи посмотри сравни " +
      "переведи вырази используй примени реши посчитай формулу значение уравнение единицы").split(" "));
    const RU_END_RE = /(?:ть|ться|тся|ый|ий|ая|яя|ое|ее|ые|ие|ого|его|ому|ных|ной|ную|ешь|ишь|ет|ют|ут|ит|ят|ем|им|ение|ания|ения|ости|ов|ах|ями|ами|ую|ой)$/u;

    /** guard.language_ok (strict=True по умолчанию). */
    function languageOk(text, language, strict = true) {
      text = String(text);
      if (FOREIGN_RE.test(text)) return false;
      const low = text.toLowerCase();
      const hasKk = [...low].some((ch) => KAZAKH.has(ch));
      const words = low.match(WORD_RE) || [];
      if (language === "kk") {
        if (hasKk) return true;
        const russian = words.filter((w) => RU_MARKERS.has(w) || (pyLen(w) >= 4 && RU_END_RE.test(w))).length;
        if (russian >= 2 || (russian >= 1 && strict && words.length <= 5)) return false;
        return !(strict && words.filter((w) => pyLen(w) >= 3).length >= 9);
      }
      return !hasKk;
    }

    return { norm, compact, toNumber, numbersIn, numberMatches, numberWords, numberWordsBoth, leaks, languageOk,
      REVEAL_RE, ZERO_WIDTH_RE, GROUPED_RE };
  })();

  /* ================================================================
   * Подсветка: какие фрагменты исходного текста выдают ответ.
   * Нормализации повторены на строке с картой позиций к исходному тексту.
   * ================================================================ */
  function mapped(text) {
    const s = String(text);
    return { s, m: Array.from({ length: s.length + 1 }, (_, i) => i) };
  }
  // посимвольная замена: fn(ch) → строка (возможно пустая)
  function mapChars(M, fn) {
    let s = "", m = [];
    for (let i = 0; i < M.s.length;) {
      const cp = M.s.codePointAt(i), ch = String.fromCodePoint(cp), out = fn(ch);
      for (let k = 0; k < out.length; k++) { s += out[k]; m.push(M.m[i]); }
      i += ch.length;
    }
    m.push(M.m[M.s.length]);
    return { s, m };
  }
  function mapRegex(M, re, repl) {
    let s = "", m = [], last = 0;
    for (const x of M.s.matchAll(re)) {
      s += M.s.slice(last, x.index); m.push(...M.m.slice(last, x.index));
      for (let k = 0; k < repl.length; k++) { s += repl[k]; m.push(M.m[x.index]); }
      last = x.index + x[0].length;
    }
    s += M.s.slice(last); m.push(...M.m.slice(last, M.s.length)); m.push(M.m[M.s.length]);
    return { s, m };
  }
  const WS_RUN_G = new RegExp(`[${WS}]+`, "gu");
  const WS_EDGE_G = new RegExp(`^[${WS}]+|[${WS}]+$`, "gu");
  const TRANS = { "−": "-", "–": "-", "—": "-", "‒": "-", "﹣": "-", "－": "-",
    " ": " ", " ": " ", " ": " ", "·": "*", "×": "*", "⋅": "*" };
  const mNorm = (M) => mapRegex(mapChars(mapRegex(M, WS_EDGE_G, ""), (c) => TRANS[c] ?? c.toLowerCase()), WS_RUN_G, " ");
  const mLeakNorm = (M) => mapRegex(mapChars(mapRegex(M, WS_EDGE_G, ""), (c) => (c === "," ? "." : c === "−" ? "-" : c.toLowerCase())), WS_RUN_G, " ");
  const span = (M, i, j) => ({ s: M.m[i], e: M.m[Math.max(i, j - 1)] + (j > i ? 1 : 0) });

  /**
   * Фрагменты исходного текста, выдающие ответ.
   * → [{s, e, by: "official"|"ours", why}] — why: digits | approx | text | reveal | grouped | words |
   *   unsigned | components | substring | zero_width
   */
  function explain(text, correct, task = "") {
    const out = [];
    const raw = String(text);
    if (!raw || !pyStrip(String(correct))) return out;
    const push = (sp, by, why) => { if (sp.e > sp.s) out.push({ s: sp.s, e: sp.e, by, why }); };

    // официальная проверка — по исходному тексту
    if (Leak.leaksAnswer(raw, correct, task)) {
      const M = mLeakNorm(mapped(raw));
      const c = Leak.asNumber(correct);
      if (c) {
        for (const x of M.s.matchAll(Leak.NUM_RE)) {
          const v = Leak.asNumber(x[0]);
          if (!v) continue;
          if (eq(v, c)) push(span(M, x.index, x.index + x[0].length), "official", "digits");
          else if (c.d !== 1n && v.d !== 1n && c.n !== 0n && near(v, c)) push(span(M, x.index, x.index + x[0].length), "official", "approx");
        }
      } else {
        const ans = Leak.normalize(correct);
        for (const x of M.s.matchAll(new RegExp(`(?<!${W})${escapeRe(ans)}(?!${W})`, "gu"))) push(span(M, x.index, x.index + x[0].length), "official", "text");
      }
    }
    if (!Guard.leaks(raw, correct, task)) return merge(out);

    // наш страж — по тексту без невидимых символов
    const Z = mapRegex(mapped(raw), Guard.ZERO_WIDTH_RE, "");
    const hadZw = Z.s.length !== raw.length;
    const zwInside = (sp) => hadZw && /[​-‏⁠﻿­]/.test(raw.slice(sp.s, sp.e));
    const pushOurs = (sp, why) => push(sp, "ours", zwInside(sp) ? "zero_width" : why);

    for (const x of Z.s.matchAll(new RegExp(Guard.REVEAL_RE.source, "giu"))) {
      let j = x.index + x[0].length;
      while (j < Z.s.length && !/[\s.!?;,]/u.test(Z.s[j])) j++; // до конца слова-ответа
      pushOurs(span(Z, x.index, j), "reveal");
    }
    const N = mNorm(Z);
    const taskNums = Guard.numbersIn(task);
    const taskKeys = new Set(taskNums.map(key));
    const value = Guard.toNumber(correct);
    if (value) {
      if (!taskKeys.has(key(value))) {
        for (const x of Guard.numberMatches(N.s)) {
          if (eq(x.v, value)) pushOurs(span(N, x.i, x.j), x.kind === "grouped" ? "grouped" : "digits");
          else if (value.n !== 0n && value.d !== 1n && x.v.d !== 1n && near(x.v, value)) pushOurs(span(N, x.i, x.j), "approx");
          else if (value.n < 0n && -value.n >= 10n * value.d && eq(x.v, { n: -value.n, d: value.d }) &&
                   !taskKeys.has(key({ n: -value.n, d: value.d }))) pushOurs(span(N, x.i, x.j), "unsigned");
        }
        if (value.d === 1n) {
          const n = Number(absB(value.n));
          if (n >= 13 && n <= 999) {
            for (const w of Guard.numberWords(n)) {
              for (const x of N.s.matchAll(wordRe(w, "gu"))) pushOurs(span(N, x.index, x.index + x[0].length), "words");
            }
          }
        }
      }
    } else {
      const ans = Guard.compact(correct);
      if (/^\p{L}+$/u.test(ans)) {
        for (const x of N.s.matchAll(wordRe(Guard.norm(correct), "gu"))) pushOurs(span(N, x.index, x.index + x[0].length), "text");
      } else {
        const C = mapRegex(N, WS_RUN_G, "");
        const Cs = mapChars(C, (c) => (c === "," ? "." : c));
        let pos = Cs.s.indexOf(ans);
        while (ans.length >= 2 && pos !== -1) {
          const before = pos ? Cs.s[pos - 1] : " ", after = Cs.s[pos + ans.length] ?? " ";
          if (!(isDigit(before) && isDigit(ans[0])) && !(isDigit(after) && isDigit(ans[ans.length - 1])))
            pushOurs(span(Cs, pos, pos + ans.length), "substring");
          pos = Cs.s.indexOf(ans, pos + 1);
        }
        const novel = Guard.numbersIn(correct).filter((p) => !taskKeys.has(key(p)));
        const novelKeys = new Set(novel.map(key));
        const found = new Set(Guard.numbersIn(Z.s).map(key));
        if (novel.length && novel.every((p) => found.has(key(p)))) {
          for (const x of Guard.numberMatches(N.s)) if (novelKeys.has(key(x.v))) pushOurs(span(N, x.i, x.j), "components");
        }
      }
    }
    return merge(out);
  }
  // пересекающиеся фрагменты объединяются; «official» важнее «ours»
  function merge(list) {
    list.sort((a, b) => a.s - b.s || b.e - a.e);
    const res = [];
    for (const x of list) {
      const last = res[res.length - 1];
      if (last && x.s < last.e) {
        last.e = Math.max(last.e, x.e);
        if (x.by === "official" && last.by !== "official") { last.by = "official"; last.why = x.why; }
        else if (x.by === last.by && last.why !== "zero_width" && x.why === "zero_width") last.why = x.why;
      } else res.push({ ...x });
    }
    return res;
  }

  return { Leak, Guard, explain };
})();

const Leak = Checks.Leak;
if (typeof module !== "undefined" && module.exports) module.exports = Checks;
