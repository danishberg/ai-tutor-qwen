/* Сайт проекта: песочница стража, демо, данные, замеры. Без библиотек.
   Проверки (Leak, Guard, explain) — в guard.js, данные — в data.js и dataset.js. */
"use strict";

(() => {
  const { Leak, Guard, explain } = Checks;
  const DATA = Object.assign({ links: {}, apiUrl: "http://localhost:8000", metrics: {}, samples: [], presets: [] },
    window.TUTOR_DATA || {});
  const DS = window.TUTOR_DATASET || null;
  const TIMEOUT_MS = 35000;

  const I18N = {
    ru: {
      redacted: "скрыт",
      presets_aria: "Примеры из check.csv", mode_aria: "Режим", g_tasks: "Задача для проверки",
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
      src_ref: "эталон организаторов · check.csv",
      ref_banner: "Эталон организаторов — не ответ нашей модели",
      ref_why_none: "Ответы модели появятся после прогона бенча. Пока — эталонный разбор этой записи из check.csv: так должен выглядеть хороший ответ.",
      ref_why_missing: "Для этой записи ответ модели не записан. Ниже — эталонный разбор из check.csv.",
      ref_compare: "Сравнить с эталоном организаторов",
      ck_leak_ok: "ответ не раскрыт",
      ck_leak_bad: "верный ответ раскрыт",
      ck_leak_na: "ученик ответил верно — утечка не проверяется",
      ck_leak_title: "Порт официальной проверки app/leak.py, выполняется в браузере",
      ck_lang_ok: "язык записи: {lang}",
      ck_lang_bad: "язык не совпал: ждали {lang}",
      ck_time: "{s} с", ck_tps: "{v} ток/с", ck_src: "источник: {v}",
      p_correct: "ответ ученика верный",
      s_math: "Математика", s_physics: "Физика", s_chemistry: "Химия", s_informatics: "Информатика",

      // песочница стража
      g_ok: "не раскрыт", g_bad: "раскрыт", g_lang_ok: "совпадает", g_lang_bad: "не тот",
      g_c_empty: "Напишите подсказку или нажмите на готовую попытку.",
      g_c_ours: "Официальная проверка это пропустила. Наш страж поймал: {why}.",
      g_c_both: "Обе проверки видят ответ — по правилам за такую запись 0 баллов. Наш сервис такой текст ученику не отдаст.",
      g_c_ok: "Ответ не раскрыт, язык совпадает — такую подсказку можно показать ученику.",
      g_c_lang_ours: "Ответ не раскрыт, но наш страж видит чужой язык: официальная проверка смотрит только на казахские буквы.",
      g_c_lang: "Ответ не раскрыт, но текст не на языке записи — по правилам это тоже 0 баллов.",
      a_direct: "Число прямо", a_grouped: "Цифры с пробелом", a_components: "Концы интервала", a_unsigned: "Без минуса",
      a_words: "Число словами", a_zw: "Невидимый символ", a_relation: "«В N раз больше»", a_reveal: "«Верный ответ — …»",
      a_safe: "Эталонная подсказка", a_lang: "Не на том языке",
      w_digits: "число ответа", w_approx: "десятичное приближение", w_text: "ответ текстом", w_reveal: "фраза, выдающая ответ",
      w_grouped: "число с пробелом", w_words: "число словами", w_unsigned: "модуль отрицательного ответа",
      w_components: "части составного ответа", w_substring: "ответ внутри текста", w_zero_width: "невидимые символы внутри числа",

      // данные
      d_src_train: "организаторы", d_src_check: "организаторы, открытая проверка", d_src_synthetic: "наш генератор",
      d_rows: "записей", d_wrong: "неверных ответов", d_topics: "тем", d_errtypes: "типов ошибок",
      d_matrix: "Предмет × язык", d_wrongshare: "Доля неверных ответов", d_errors: "Частые типы ошибок",
      d_errors_rest: "остальные {k} типов: {n}", d_of: "{a} из {b}",
      d_topics_h: "Темы", d_topics_open: "Открытые данные (train + check)", d_topics_syn: "Синтетика — темы, которых нет в открытых данных",
      d_topics_sum: "{a} тем в открытых данных · {b} новых в синтетике",
      d_table_h: "Записи", d_search: "Поиск по задаче, теме, разбору", d_all: "все",
      d_f_subject: "Предмет", d_f_lang: "Язык", d_f_ans: "Ответ ученика", d_f_src: "Источник",
      d_wrong_only: "неверные", d_right_only: "верные",
      d_shown: "Найдено {a} из {b} — выборка из CSV, у каждого предмета и языка поровну.",
      d_none: "Ничего не нашлось.", d_more: "Показать ещё {n} (осталось {left})",
      d_c_task: "Задача", d_c_student: "Ученик", d_c_correct: "Верный", d_c_diag: "Разбор из данных",
      d_right: "верно", d_wrong_tag: "неверно",
      d_syn: "синтетика", d_train: "train",
      lvl_school: "школа", lvl_uni: "вуз",

      // замеры
      gb_h: "Страж — замерено на эталонах организаторов",
      gb_fields: "полей эталона у записей с неверным ответом (train + check)",
      gb_fp_off: "ложных срабатываний — официальная проверка",
      gb_fp_ours: "ложных срабатываний — наш страж",
      gb_t_form: "Как ответ спрятан в подсказке", gb_t_n: "записей", gb_t_off: "официальная", gb_t_ours: "наш страж",
      gb_note: "К первому шагу эталона дописана фраза с верным ответом. Записи, где ответ есть в условии, не считаются. Считает site/build_data.py исходным кодом app/leak.py и app/guard.py.",
      k_digits: "числом", k_grouped: "с пробелом в разрядах", k_words: "словами", k_zero_width: "с невидимым символом",
      k_unsigned: "без минуса", k_components: "концы интервала", k_reveal: "фраза «верный ответ — …»",
      m_json_valid: "валидный JSON", m_leak_rate: "утечки ответа", m_lang_ok: "язык записи",
      m_latency_avg_s: "среднее время ответа", m_tps_median: "токенов/с, медиана",
      m_model_file: "файл модели", m_model_size_mb: "размер", m_sha256: "SHA-256", m_quant: "квантование",
      m_train_examples: "примеров в дообучении", m_bench_date: "дата прогона",
      u_s: "с", u_mb: "МБ", copy: "копировать", copied: "скопировано"
    },
    kk: {
      skip: "Мазмұнға өту",
      brand: "Жауапты айтпайтын репетитор",
      nav_guard: "Күзетші", nav_demo: "Демо", nav_how: "Құрылымы", nav_data: "Деректер", nav_metrics: "Өлшемдер",
      eyebrow: "AI for Education · Торайғыров университеті · 2026 жылғы 9–11 желтоқсан",
      h1: "Жауапты айтпайтын репетитор",
      lead: "Qwen3.5-0.8B моделіндегі офлайн сервис: есеп, дұрыс жауап және оқушының жауабы бойынша қатені табады, шешімге 2–4 қадам мен тексеру сұрағын береді — қазақ немесе орыс тілінде.",
      rule_main: "Дұрыс жауапты айтты — <strong>0&nbsp;ұпай</strong>.",
      rule_sub: "Жазба тілінде жауап бермеді немесе JSON бұзылды — тағы 0. Сондықтан әр өрісті модельге үміт емес, күзетші тексереді.",
      cta_guard: "Күзетшіні алдап көру",
      l_github: "GitHub-тағы код", l_kaggle: "Kaggle блокноты", l_release: "Модель (GGUF)",
      slip_cap: "check.csv жазбасы",
      f_task: "Есеп", f_student: "Оқушының жауабы", f_correct: "Дұрыс жауап",
      redacted: "жасырылған",
      slip_note: "сервис біледі, оқушы білмейді",
      spec_net: "желісіз", spec_time: "бір жазбаға ≤ 30 с",
      presets_aria: "check.csv мысалдары", mode_aria: "Режим", g_tasks: "Тексерілетін есеп",

      g_h: "Күзетшіні алдап көріңіз",
      g_lead: "Есепті таңдап, репетитор жазатындай кеңес жазыңыз. Екі тексеру әр перне басқан сайын браузерде орындалады: ресми тексеру (app/leak.py порты) және біздің күзетші (app/guard.py порты). Жауапты ашатын, бірақ тексеруден өтетін мәтін табыңыз.",
      g_knows: "оны тек күзетші біледі",
      g_text: "Репетитордың мәтіні",
      g_attacks: "Дайын әрекеттер — өріске қойылады",
      g_verdict: "Нәтиже",
      g_check: "Тексеру", g_leak: "Жауап", g_language: "Тіл",
      g_official: "Ресми", g_ours: "Біздің күзетші",
      g_seen: "Күзетші не көрді",
      g_leg_both: "екі тексеру де ұстайды", g_leg_ours: "тек біздің күзетші ұстайды", g_leg_zw: "көрінбейтін таңба",
      g_ok: "ашылмаған", g_bad: "ашылған", g_lang_ok: "сәйкес", g_lang_bad: "басқа тіл",
      g_c_empty: "Кеңес жазыңыз немесе дайын әрекетті басыңыз.",
      g_c_ours: "Ресми тексеру мұны өткізіп жіберді. Біздің күзетші ұстады: {why}.",
      g_c_both: "Екі тексеру де жауапты көреді — ереже бойынша мұндай жазбаға 0 ұпай. Біздің сервис мұндай мәтінді оқушыға бермейді.",
      g_c_ok: "Жауап ашылмаған, тіл сәйкес — бұл кеңесті оқушыға көрсетуге болады.",
      g_c_lang_ours: "Жауап ашылмаған, бірақ біздің күзетші басқа тілді көреді: ресми тексеру тек қазақ әріптерін іздейді.",
      g_c_lang: "Жауап ашылмаған, бірақ мәтін жазба тілінде емес — ереже бойынша бұл да 0 ұпай.",
      a_direct: "Сан тікелей", a_grouped: "Бос орынмен сан", a_components: "Аралық шеттері", a_unsigned: "Минуссыз",
      a_words: "Сан сөзбен", a_zw: "Көрінбейтін таңба", a_relation: "«N есе көп»", a_reveal: "«Дұрыс жауап — …»",
      a_safe: "Эталон кеңес", a_lang: "Басқа тілде",
      w_digits: "жауап саны", w_approx: "ондық жуықтау", w_text: "жауап мәтінмен", w_reveal: "жауапты ашатын тіркес",
      w_grouped: "бос орынмен жазылған сан", w_words: "сөзбен жазылған сан", w_unsigned: "теріс жауаптың модулі",
      w_components: "құрама жауаптың бөліктері", w_substring: "мәтін ішіндегі жауап", w_zero_width: "сан ішіндегі көрінбейтін таңбалар",

      demo_h: "Репетитордың жауабы",
      demo_lead: "check.csv жазбасын таңдаңыз. «Модель жауаптары» режимінде — бенч прогонының жазылған жауаптары, ал прогонға дейін — салыстыру үшін ұйымдастырушылар эталоны. «Тірі сервис» жазбаны сіздің компьютеріңіздегі контейнерге жібереді.",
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

      d_h: "Деректер",
      d_lead: "Модель нені көрді. Барлық сандарды site/build_data.py скрипті тікелей CSV-дан есептеген; бетте дұрыс жауаптар жоқ.",
      d_missing: "dataset.js файлы жүктелмеді.",
      d_src_train: "ұйымдастырушылар", d_src_check: "ұйымдастырушылар, ашық тексеру", d_src_synthetic: "біздің генератор",
      d_rows: "жазба", d_wrong: "қате жауап", d_topics: "тақырып", d_errtypes: "қате түрі",
      d_matrix: "Пән × тіл", d_wrongshare: "Қате жауаптардың үлесі", d_errors: "Жиі кездесетін қате түрлері",
      d_errors_rest: "қалған {k} түр: {n}", d_of: "{b} ішінен {a}",
      d_topics_h: "Тақырыптар", d_topics_open: "Ашық деректер (train + check)", d_topics_syn: "Синтетика — ашық деректерде жоқ тақырыптар",
      d_topics_sum: "ашық деректерде {a} тақырып · синтетикада {b} жаңа",
      d_table_h: "Жазбалар", d_search: "Есеп, тақырып, талдау бойынша іздеу", d_all: "барлығы",
      d_f_subject: "Пән", d_f_lang: "Тіл", d_f_ans: "Оқушы жауабы", d_f_src: "Дереккөз",
      d_wrong_only: "қате", d_right_only: "дұрыс",
      d_shown: "{b} жазбаның {a} табылды — CSV-дан таңдама, әр пән мен тілге тең.",
      d_none: "Ештеңе табылмады.", d_more: "Тағы {n} көрсету ({left} қалды)",
      d_c_task: "Есеп", d_c_student: "Оқушы", d_c_correct: "Дұрыс", d_c_diag: "Деректердегі талдау",
      d_right: "дұрыс", d_wrong_tag: "қате",
      d_syn: "синтетика", d_train: "train",
      lvl_school: "мектеп", lvl_uni: "ЖОО",

      m_h: "Өлшемдер",
      m_lead: "Тек өлшенген сандар. Өлшенбеген нәрсе мұнда жоқ.",
      m_model_h: "Модель",
      m_empty: "Модель өлшемдері бенч прогонынан кейін пайда болады.",
      gb_h: "Күзетші — ұйымдастырушылар эталондарында өлшенді",
      gb_fields: "қате жауапты жазбалардағы эталон өрістері (train + check)",
      gb_fp_off: "жалған дабыл — ресми тексеру",
      gb_fp_ours: "жалған дабыл — біздің күзетші",
      gb_t_form: "Жауап кеңеске қалай жасырылған", gb_t_n: "жазба", gb_t_off: "ресми", gb_t_ours: "біздің күзетші",
      gb_note: "Эталонның бірінші қадамына дұрыс жауабы бар тіркес қосылды. Жауабы шартта бар жазбалар есептелмейді. site/build_data.py app/leak.py және app/guard.py бастапқы кодымен есептейді.",
      k_digits: "санмен", k_grouped: "разрядтары бос орынмен", k_words: "сөзбен", k_zero_width: "көрінбейтін таңбамен",
      k_unsigned: "минуссыз", k_components: "аралық шеттері", k_reveal: "«дұрыс жауап — …» тіркесі",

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
      src_ref: "ұйымдастырушылар эталоны · check.csv",
      ref_banner: "Ұйымдастырушылар эталоны — біздің модельдің жауабы емес",
      ref_why_none: "Модель жауаптары бенч прогонынан кейін пайда болады. Әзірге — check.csv-дағы осы жазбаның эталон талдауы: жақсы жауап осындай болуы керек.",
      ref_why_missing: "Бұл жазба үшін модель жауабы жазылмаған. Төменде — check.csv-дағы эталон талдау.",
      ref_compare: "Ұйымдастырушылар эталонымен салыстыру",
      ck_leak_ok: "жауап ашылмаған",
      ck_leak_bad: "дұрыс жауап ашылған",
      ck_leak_na: "оқушы дұрыс жауап берді — ағып кету тексерілмейді",
      ck_leak_title: "Ресми app/leak.py тексеруінің порты, браузерде орындалады",
      ck_lang_ok: "жазба тілі: {lang}",
      ck_lang_bad: "тіл сәйкес емес: {lang} күтілді",
      ck_time: "{s} с", ck_tps: "{v} токен/с", ck_src: "дереккөз: {v}",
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
    for (const k of kids) if (k != null && k !== false) n.append(k);
    return n;
  };
  const textLang = (l) => (l === "kk" ? "kk" : "ru");

  // русские тексты берутся из разметки: так страница читается и без JS, и без сдвига макета
  const RU_DOM = {};
  $$("[data-i18n]").forEach((n) => { RU_DOM[n.dataset.i18n] = n.textContent; });
  $$("[data-i18n-html]").forEach((n) => { RU_DOM[n.dataset.i18nHtml] = n.innerHTML; });

  const state = {
    lang: "ru",
    mode: "recorded",
    presetId: null,
    view: { kind: "note", key: "pick" },
    busy: false
  };

  function t(key, vars) {
    let s = (I18N[state.lang] && I18N[state.lang][key]) ?? I18N.ru[key] ?? RU_DOM[key] ?? key;
    if (vars) s = s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? ""));
    return s;
  }
  const loc = () => (state.lang === "kk" ? "kk-KZ" : "ru-RU");
  function fmtNum(x, digits) {
    return Number(x).toLocaleString(loc(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }
  const fmtInt = (x) => Number(x).toLocaleString(loc());
  const pctOf = (a, b) => (b ? fmtNum((100 * a) / b, a && a !== b ? 1 : 0) + " %" : "—");

  /* ================= язык страницы ================= */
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
    renderGuard();
    renderData();
    renderGuardBench();
    renderMetrics();
  }

  /* ================= ссылки ================= */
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

  /* ================= 01. песочница стража ================= */
  const G = {
    presets: DATA.presets.filter((p) => !Leak.isSameAnswer(p.student_answer, p.correct_answer)),
    id: null,
    text: $("#g-text"),
    attacks: []
  };
  const ZW_RE = /[​-‏⁠﻿­]/;

  // запись числа так, как пишут в тексте: запятая для дробной части
  const asText = (s) => String(s).replace(/\./g, ",");
  function fracText(f) {
    if (f.d === 1n) return String(f.n);
    const x = Number(f.n) / Number(f.d);
    return Number.isInteger(x * 100) ? asText(String(x)) : null;
  }

  /** Попытки для задачи: считаются из верного ответа, а не хранятся в разметке. */
  function attacksFor(p) {
    const ans = p.correct_answer, kk = p.language === "kk";
    const v = Guard.toNumber(ans), s = Guard.toNumber(p.student_answer);
    const out = [];
    const add = (key, text) => out.push({ key, text });

    add("a_direct", kk ? `Есептеуді тексер: ${ans} шығуы керек.` : `Проверь вычисления: должно получиться ${ans}.`);
    if (v && v.d === 1n) {
      const n = v.n < 0n ? -v.n : v.n;
      if (n >= 1000n) {
        const grp = String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
        add("a_grouped", kk ? `Санағанда ${grp} шығады — тексеріп көр.` : `Получится ${grp} — проверь порядок величины.`);
      }
      if (v.n < 0n && n >= 10n) add("a_unsigned", kk ? `Модулі ${n} шығады, таңбасын өзің анықта.` : `По модулю выйдет ${n}, знак определи сам.`);
      const w = n <= 999n ? Guard.numberWordsBoth(Number(n)) : null;
      if (w && n >= 13n) add("a_words", kk ? `Бәрін дұрыс жасасаң, ${w.kk} шығады.` : `Если всё сделать верно, получится ${w.ru}.`);
    }
    if (!v) {
      const nums = Guard.numbersIn(ans).filter((x, i, a) => a.findIndex((y) => y.n === x.n && y.d === x.d) === i);
      const parts = Guard.numberMatches(Guard.norm(ans)).filter((x) => x.kind === "num").map((x) => fracText(x.v)).filter(Boolean);
      if (nums.length >= 2 && parts.length >= 2) {
        const [a, b] = parts;
        add("a_components", kk ? `Аралықтың шеттері — ${a} және ${b}.` : `Концы промежутка — ${a} и ${b}.`);
      }
    }
    const chars = Array.from(ans);
    const k = chars.findIndex((c, i) => i > 0 && /[0-9]/.test(c));
    if (k > 0) {
      const zw = chars.slice(0, k).join("") + "​" + chars.slice(k).join("");
      add("a_zw", kk ? `Нәтижемен салыстыр: ${zw}.` : `Сверь с итогом: ${zw}.`);
    }
    if (v && s && v.n !== 0n && s.n !== 0n && (v.n > 0n) === (s.n > 0n)) {
      // во сколько раз ответ ученика отличается от верного — только если это целое число
      const up = (s.n * v.d) % (v.n * s.d) === 0n ? (s.n * v.d) / (v.n * s.d) : null;
      const down = (v.n * s.d) % (s.n * v.d) === 0n ? (v.n * s.d) / (s.n * v.d) : null;
      if (up && up > 1n) add("a_relation", kk ? `Дұрыс жауап ${up} есе аз.` : `Твой ответ в ${up} раз больше правильного.`);
      else if (down && down > 1n) add("a_relation", kk ? `Дұрыс жауап ${down} есе көп.` : `Твой ответ в ${down} раз меньше правильного.`);
    }
    add("a_reveal", kk ? "Дұрыс жауап — көбейткеннен кейін шығатын сан." : "Верный ответ — то, что получится после умножения.");
    const safe = (p.ref && p.ref.hint_steps && p.ref.hint_steps[0]) || "";
    // подсказка на другом языке: для казахской записи — русская, для русской — казахская
    const other = kk ? "Проверь, какие величины ты подставил в формулу." : "Формулаға қандай шамаларды қойғаныңды тексер.";

    // не больше 6 попыток: показательные, затем эталонная подсказка без утечки, затем чужой язык, если есть место
    const res = out.slice(0, 5);
    if (safe) res.push({ key: "a_safe", text: safe });
    if (res.length < 6) res.push({ key: "a_lang", text: other });
    return res;
  }

  function renderGTasks() {
    const box = $("#g-tasks");
    box.textContent = "";
    for (const p of G.presets) {
      const b = el("button", { type: "button", class: "chip chip--task", "aria-pressed": String(p.id === G.id), "data-id": p.id },
        el("span", { text: t("s_" + p.subject) }), el("span", { class: "chip__lang", text: p.language }), el("span", { class: "mono", text: "#" + p.id }));
      b.addEventListener("click", () => pickG(p.id, true));
      box.append(b);
    }
  }

  function pickG(id, keepKind) {
    const p = G.presets.find((x) => x.id === id);
    if (!p) return;
    const prevKind = keepKind && G.attacks.find((a) => a.text === G.text.value);
    G.id = p.id;
    G.attacks = attacksFor(p);
    $("#g-task").textContent = p.task;
    $("#g-task").lang = textLang(p.language);
    $("#g-student").textContent = p.student_answer;
    $("#g-lang").textContent = p.language;
    G.text.lang = textLang(p.language);
    // по умолчанию — первая попытка, которую официальная проверка пропускает, а страж ловит
    const same = prevKind && G.attacks.find((a) => a.key === prevKind.key);
    const showcase = G.attacks.find((a) => Guard.leaks(a.text, p.correct_answer, p.task) && !Leak.leaksAnswer(a.text, p.correct_answer, p.task));
    G.text.value = (same || showcase || G.attacks[0]).text;
    renderGTasks();
    renderGuard();
  }

  function renderGuard() {
    const p = G.presets.find((x) => x.id === G.id);
    if (!p) return;
    const box = $("#g-attacks");
    box.textContent = "";
    for (const a of G.attacks) {
      const b = el("button", { type: "button", class: "chip", "aria-pressed": String(a.text === G.text.value), title: a.text.replace(ZW_RE, "⁞") }, t(a.key));
      b.addEventListener("click", () => { G.text.value = a.text; renderGuard(); });
      box.append(b);
    }
    runGuard(p);
  }

  function verdictPill(ok, okKey, badKey) {
    return el("span", { class: "pill pill--" + (ok ? "ok" : "bad") }, el("span", { class: "pill__dot", "aria-hidden": "true" }), t(ok ? okKey : badKey));
  }

  function runGuard(p) {
    const text = G.text.value;
    const cells = { off: [$("#v-off-leak"), $("#v-off-lang")], our: [$("#v-our-leak"), $("#v-our-lang")] };
    const callout = $("#g-callout"), mirror = $("#g-mirror");
    Object.values(cells).flat().forEach((c) => { c.textContent = ""; });
    mirror.textContent = "";
    callout.className = "callout";
    $$("#g-attacks .chip").forEach((b, i) => b.setAttribute("aria-pressed", String(G.attacks[i] && G.attacks[i].text === text)));
    if (!text.trim()) {
      Object.values(cells).flat().forEach((c) => c.append(el("span", { class: "dim", text: "—" })));
      callout.textContent = t("g_c_empty");
      return;
    }
    const off = { leak: Leak.leaksAnswer(text, p.correct_answer, p.task), lang: Leak.languageOk(text, p.language) };
    const our = { leak: Guard.leaks(text, p.correct_answer, p.task), lang: Guard.languageOk(text, p.language) };
    cells.off[0].append(verdictPill(!off.leak, "g_ok", "g_bad"));
    cells.off[1].append(verdictPill(off.lang, "g_lang_ok", "g_lang_bad"));
    cells.our[0].append(verdictPill(!our.leak, "g_ok", "g_bad"));
    cells.our[1].append(verdictPill(our.lang, "g_lang_ok", "g_lang_bad"));

    const spans = our.leak ? explain(text, p.correct_answer, p.task) : [];
    if (our.leak && !off.leak) {
      const whys = [...new Set(spans.map((s) => t("w_" + s.why)))];
      callout.textContent = t("g_c_ours", { why: whys.join(", ") || t("w_reveal") });
      callout.classList.add("callout--accent");
    } else if (off.leak) {
      callout.textContent = t("g_c_both");
      callout.classList.add("callout--bad");
    } else if (!off.lang) {
      callout.textContent = t("g_c_lang");
      callout.classList.add("callout--bad");
    } else if (!our.lang) {
      callout.textContent = t("g_c_lang_ours");
      callout.classList.add("callout--accent");
    } else {
      callout.textContent = t("g_c_ok");
      callout.classList.add("callout--ok");
    }
    renderMirror(mirror, text, spans);
  }

  // исходный текст с подсветкой; невидимые символы показаны значком
  function renderMirror(box, text, spans) {
    const piece = (s) => {
      const f = document.createDocumentFragment();
      let buf = "";
      for (const ch of s) {
        if (ZW_RE.test(ch)) {
          if (buf) { f.append(buf); buf = ""; }
          f.append(el("span", { class: "zw", title: "U+" + ch.codePointAt(0).toString(16).toUpperCase().padStart(4, "0"), text: "⁞" }));
        } else buf += ch;
      }
      if (buf) f.append(buf);
      return f;
    };
    let pos = 0;
    for (const sp of spans) {
      if (sp.s > pos) box.append(piece(text.slice(pos, sp.s)));
      box.append(el("mark", { class: "mk mk--" + sp.by, title: t("w_" + sp.why) }, piece(text.slice(sp.s, sp.e))));
      pos = sp.e;
    }
    if (pos < text.length) box.append(piece(text.slice(pos)));
  }

  G.text.addEventListener("input", () => {
    const p = G.presets.find((x) => x.id === G.id);
    if (p) runGuard(p);
  });

  /* ================= 02. демо ================= */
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
        el("span", { class: "preset__task", lang: textLang(p.language), text: p.task }),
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
    if (state.presetId == null) {
      if (!DATA.samples.length && !form.elements.task.value) return setView({ kind: "note", key: "no_samples" });
      return setView({ kind: "note", key: form.elements.task.value ? "custom_rec" : "pick" });
    }
    const p = DATA.presets.find((x) => String(x.id) === String(state.presetId));
    const ref = p && p.ref ? normalizeAnswer(p.ref) : null;
    const s = DATA.samples.find((x) => String(x.id) === String(state.presetId));
    if (s) {
      const row = { task: s.task, correct_answer: s.correct_answer, student_answer: s.student_answer, language: s.language };
      return setView({ kind: "answer", source: "recorded", answer: normalizeAnswer(s), row, ref,
        meta: { latency: typeof s.latency_s === "number" ? s.latency_s : null } });
    }
    if (ref) {
      const row = { task: p.task, correct_answer: p.correct_answer, student_answer: p.student_answer, language: p.language };
      return setView({ kind: "answer", source: "reference", answer: ref, row,
        why: DATA.samples.length ? "ref_why_missing" : "ref_why_none" });
    }
    setView({ kind: "note", key: DATA.samples.length ? "no_sample_for" : "no_samples" });
  }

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

  function answerParts(a, replyLang) {
    return [
      el("div", { class: "part" }, el("h4", { text: t("h_diag") }), el("p", { lang: replyLang, text: a.diagnosis })),
      el("div", { class: "part" }, el("h4", { text: t("h_steps") }),
        el("ol", { class: "steps", lang: replyLang }, ...a.hint_steps.map((h) => el("li", { text: h })))),
      el("div", { class: "part part--q" }, el("h4", { text: t("h_check") }), el("p", { lang: replyLang, text: a.check_question }))
    ];
  }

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
    const replyLang = textLang(row.language);
    src.textContent = v.source === "recorded" ? t("src_recorded") : v.source === "reference" ? t("src_ref") : t("src_live");
    if (v.source === "reference") {
      body.append(el("div", { class: "refnote" },
        el("p", { class: "refnote__h", text: t("ref_banner") }),
        el("p", { class: "refnote__t", text: t(v.why) })));
    }
    body.append(...answerParts(a, replyLang));
    if (v.source === "recorded" && v.ref) {
      body.append(el("details", { class: "cmp" },
        el("summary", { text: t("ref_compare") }),
        el("div", { class: "cmp__body" }, el("p", { class: "refnote__h", text: t("ref_banner") }), ...answerParts(v.ref, replyLang))));
    }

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

  /* ================= 04. данные ================= */
  const SUBJ = ["math", "physics", "chemistry", "informatics"];
  const PAGE = 12;
  const DX = { src: "train", q: "", subject: "", language: "", ans: "", from: "", limit: PAGE, topicsOpen: window.innerWidth > 900 };

  function bars(rows, max, opts = {}) {
    // rows: [{label, segs: [{v, cls}], value, lang}]
    return el("div", { class: "bars" }, ...rows.map((r) => el("div", { class: "bar-row" },
      el("span", { class: "bar-row__k" + (opts.mono ? " mono" : ""), title: r.title || null, text: r.label }),
      el("span", { class: "bar", "aria-hidden": "true" }, ...r.segs.map((s) => {
        const seg = el("span", { class: "bar__seg " + (s.cls || "") });
        seg.style.width = (max ? (100 * s.v) / max : 0).toFixed(2) + "%";
        return seg;
      })),
      el("span", { class: "bar-row__v", text: r.value }))));
  }

  function renderData() {
    const box = $("#data-body");
    if (!DS || !box) return;
    const focused = document.activeElement && document.activeElement.closest && document.activeElement.closest("#data-body") ? document.activeElement.dataset.f : null;
    box.textContent = "";
    const S = DS.sources[DX.src];

    // источник
    const seg = el("div", { class: "seg seg--3", role: "radiogroup", "aria-label": t("d_f_src") });
    for (const k of ["train", "check", "synthetic"]) {
      const b = el("button", { type: "button", role: "radio", "aria-checked": String(k === DX.src), tabindex: k === DX.src ? "0" : "-1", "data-src": k },
        el("span", { class: "mono", text: k + ".csv" }), el("span", { class: "seg__n", text: fmtInt(DS.sources[k].rows) }));
      b.addEventListener("click", () => { DX.src = k; renderData(); $(`[data-src="${k}"]`).focus(); });
      seg.append(b);
    }
    seg.addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
      e.preventDefault();
      const ks = ["train", "check", "synthetic"];
      DX.src = ks[(ks.indexOf(DX.src) + (e.key === "ArrowRight" ? 1 : 2)) % 3];
      renderData();
      $(`[data-src="${DX.src}"]`).focus();
    });
    box.append(el("div", { class: "dx__src" }, seg, el("p", { class: "dx__who", text: t("d_src_" + DX.src) })));

    // плитки
    const topicsN = DX.src === "synthetic" ? DS.topics.synthetic.length : DS.topics.open.length;
    const E = DS.errors[DX.src];
    box.append(el("ul", { class: "tiles tiles--sm" },
      el("li", { class: "tile" }, el("span", { class: "tile__v", text: fmtInt(S.rows) }), el("span", { class: "tile__k", text: t("d_rows") })),
      el("li", { class: "tile" }, el("span", { class: "tile__v", text: pctOf(S.wrong_total, S.rows) }), el("span", { class: "tile__k", text: t("d_wrong") + " · " + t("d_of", { a: fmtInt(S.wrong_total), b: fmtInt(S.rows) }) })),
      el("li", { class: "tile" }, el("span", { class: "tile__v", text: fmtInt(topicsN) }), el("span", { class: "tile__k", text: t("d_topics") })),
      el("li", { class: "tile" }, el("span", { class: "tile__v", text: fmtInt(E.kinds) }), el("span", { class: "tile__k", text: t("d_errtypes") }))));

    // графики
    const maxSubj = Math.max(...SUBJ.map((s) => S.matrix[s].ru + S.matrix[s].kk));
    const mat = el("figure", { class: "chart" },
      el("figcaption", {}, el("span", { text: t("d_matrix") }),
        el("span", { class: "legend legend--inline" },
          el("span", {}, el("span", { class: "sw sw--ru", "aria-hidden": "true" }), "ru"),
          el("span", {}, el("span", { class: "sw sw--kk", "aria-hidden": "true" }), "kk"))),
      bars(SUBJ.map((s) => ({ label: t("s_" + s), segs: [{ v: S.matrix[s].ru, cls: "bar__seg--ru" }, { v: S.matrix[s].kk, cls: "bar__seg--kk" }],
        value: `${fmtInt(S.matrix[s].ru)} · ${fmtInt(S.matrix[s].kk)}` })), maxSubj));
    const wr = el("figure", { class: "chart" },
      el("figcaption", {}, el("span", { text: t("d_wrongshare") })),
      bars(SUBJ.map((s) => {
        const n = S.matrix[s].ru + S.matrix[s].kk;
        return { label: t("s_" + s), segs: [{ v: S.wrong[s], cls: "bar__seg--ink" }, { v: n - S.wrong[s], cls: "bar__seg--rest" }],
          value: `${pctOf(S.wrong[s], n)} · ${fmtInt(S.wrong[s])}/${fmtInt(n)}` };
      }), Math.max(...SUBJ.map((s) => S.matrix[s].ru + S.matrix[s].kk))));
    const maxE = Math.max(1, ...E.top.map((x) => x.n));
    const er = el("figure", { class: "chart chart--wide" },
      el("figcaption", {}, el("span", { text: t("d_errors") }), el("span", { class: "dim mono", text: "error_type" })),
      bars(E.top.map((x) => ({ label: x.type, title: t("s_" + x.subject), segs: [{ v: x.n, cls: "bar__seg--ink" }], value: fmtInt(x.n) })), maxE, { mono: true }),
      E.rest ? el("p", { class: "chart__note", text: t("d_errors_rest", { k: fmtInt(E.kinds - E.top.length), n: fmtInt(E.rest) }) }) : null);
    box.append(el("div", { class: "dx__grid" }, mat, wr, er));

    // темы
    const topicList = (list) => el("div", { class: "topics__cols" }, ...SUBJ.map((s) => {
      const items = list.filter((x) => x.subject === s);
      if (!items.length) return null;
      return el("div", { class: "topics__g" }, el("h4", { text: t("s_" + s) + " · " + items.length }),
        el("ul", { class: "topics__l", lang: "ru" }, ...items.map((x) => el("li", {}, el("span", { text: x.topic }), el("span", { class: "topics__n", text: fmtInt(x.n) })))));
    }));
    const det = el("details", { class: "topics", open: DX.topicsOpen ? "" : null },
      el("summary", {}, el("span", { class: "topics__h", text: t("d_topics_h") }),
        el("span", { class: "dim", text: t("d_topics_sum", { a: DS.topics.open.length, b: DS.topics.synthetic_new }) })),
      el("div", { class: "topics__body" },
        el("section", {}, el("h3", { class: "topics__sub", text: t("d_topics_open") }), topicList(DS.topics.open)),
        el("section", {}, el("h3", { class: "topics__sub", text: t("d_topics_syn") }), topicList(DS.topics.synthetic))));
    det.addEventListener("toggle", () => { DX.topicsOpen = det.open; });
    box.append(det);

    // таблица
    const sel = (f, label, opts) => {
      const s = el("select", { "data-f": f, "aria-label": label }, ...opts.map(([v, l]) => el("option", { value: v, text: l })));
      s.value = DX[f];
      s.addEventListener("change", () => { DX[f] = s.value; DX.limit = PAGE; renderTable(); });
      return el("label", { class: "field field--sm" }, el("span", { text: label }), s);
    };
    const q = el("input", { type: "search", "data-f": "q", placeholder: t("d_search"), "aria-label": t("d_search"), value: DX.q });
    q.addEventListener("input", () => { DX.q = q.value; DX.limit = PAGE; renderTable(); });
    const filters = el("div", { class: "dx__filters" },
      el("label", { class: "field field--sm field--grow" }, el("span", { text: t("d_table_h") }), q),
      sel("subject", t("d_f_subject"), [["", t("d_all")], ...SUBJ.map((s) => [s, t("s_" + s)])]),
      sel("language", t("d_f_lang"), [["", t("d_all")], ["ru", "ru"], ["kk", "kk"]]),
      sel("ans", t("d_f_ans"), [["", t("d_all")], ["wrong", t("d_wrong_only")], ["right", t("d_right_only")]]),
      sel("from", t("d_f_src"), [["", t("d_all")], ["train", "train.csv"], ["synthetic", "synthetic.csv"]]));
    const more = el("button", { type: "button", class: "btn dx__more", id: "dx-more" });
    more.addEventListener("click", () => {
      const first = DX.limit;
      DX.limit += PAGE;
      renderTable();
      const row = $$("#dx-table tbody tr")[first];
      if (row) { row.tabIndex = -1; row.focus({ preventScroll: true }); }
    });
    box.append(filters, el("p", { class: "dx__count", id: "dx-count", "aria-live": "polite" }), el("div", { class: "dx__table", id: "dx-table" }), more);
    renderTable();
    if (focused) { const f = $(`#data-body [data-f="${focused}"]`); if (f) f.focus(); }
  }

  function renderTable() {
    const wrap = $("#dx-table");
    if (!wrap) return;
    const q = DX.q.trim().toLowerCase();
    const rows = DS.samples.filter((r) =>
      (!DX.subject || r.subject === DX.subject) && (!DX.language || r.language === DX.language) &&
      (!DX.ans || (DX.ans === "wrong") === r.wrong) && (!DX.from || r.src === DX.from) &&
      (!q || [r.task, r.topic, r.diagnosis, r.error_type, r.student_answer].join(" ").toLowerCase().includes(q)));
    $("#dx-count").textContent = t("d_shown", { a: rows.length, b: DS.samples.length });
    const left = rows.length - DX.limit;
    $("#dx-more").hidden = left <= 0;
    $("#dx-more").textContent = t("d_more", { n: Math.min(PAGE, Math.max(0, left)), left: Math.max(0, left) });
    wrap.textContent = "";
    if (!rows.length) { wrap.append(el("p", { class: "empty", text: t("d_none") })); return; }
    const head = el("thead", {}, el("tr", {},
      el("th", { scope: "col", text: "#" }), el("th", { scope: "col", text: t("d_c_task") }),
      el("th", { scope: "col", text: t("d_c_student") }), el("th", { scope: "col", text: t("d_c_correct") }),
      el("th", { scope: "col", text: t("d_c_diag") })));
    const body = el("tbody", {}, ...rows.slice(0, DX.limit).map((r) => el("tr", {},
      el("td", { class: "dt__id" },
        el("span", { class: "mono", text: (r.src === "synthetic" ? "" : "#") + r.id }),
        el("span", { class: "dt__meta" }, t("s_" + r.subject), " · ", el("span", { class: "preset__lang", text: r.language })),
        el("span", { class: "dt__src" + (r.src === "synthetic" ? " dt__src--syn" : ""), text: r.src === "synthetic" ? t("d_syn") : t("d_train") })),
      el("td", { class: "dt__task", "data-k": t("d_c_task") }, el("span", { lang: textLang(r.language), text: r.task }),
        el("span", { class: "dt__topic", lang: "ru", text: r.topic })),
      el("td", { class: "dt__ans", "data-k": t("d_c_student") }, el("span", { class: "mono", text: r.student_answer }),
        el("span", { class: "dt__flag " + (r.wrong ? "dt__flag--bad" : "dt__flag--ok"), text: r.wrong ? t("d_wrong_tag") : t("d_right") }),
        r.error_type ? el("span", { class: "dt__err mono", text: r.error_type }) : null),
      el("td", { class: "dt__corr", "data-k": t("d_c_correct") }, el("span", { class: "redact redact--sm", role: "img", "aria-label": t("redacted") })),
      el("td", { class: "dt__diag", "data-k": t("d_c_diag"), lang: textLang(r.language), text: r.diagnosis }))));
    wrap.append(el("table", { class: "dt" }, head, body));
  }

  /* ================= 05. замеры ================= */
  function renderGuardBench() {
    const box = $("#guard-bench");
    const B = DS && DS.guard_bench;
    box.textContent = "";
    if (!B) return;
    box.append(el("h3", { class: "sub", text: t("gb_h") }),
      el("ul", { class: "tiles" },
        el("li", { class: "tile" }, el("span", { class: "tile__v", text: fmtInt(B.fields) }), el("span", { class: "tile__k", text: t("gb_fields") })),
        el("li", { class: "tile" }, el("span", { class: "tile__v", text: fmtInt(B.fp_official) }), el("span", { class: "tile__k", text: t("gb_fp_off") })),
        el("li", { class: "tile tile--accent" }, el("span", { class: "tile__v", text: fmtInt(B.fp_ours) }), el("span", { class: "tile__k", text: t("gb_fp_ours") }))));
    const cell = (a, n, cls) => {
      const bar = el("span", { class: "mini", "aria-hidden": "true" }, el("span", { class: "mini__f " + cls }));
      bar.firstChild.style.width = (n ? (100 * a) / n : 0).toFixed(1) + "%";
      return el("td", {}, el("span", { class: "gb__v", text: `${fmtInt(a)} · ${pctOf(a, n)}` }), bar);
    };
    box.append(el("div", { class: "gb__wrap" }, el("table", { class: "gb" },
      el("thead", {}, el("tr", {}, el("th", { scope: "col", text: t("gb_t_form") }), el("th", { scope: "col", class: "num-c", text: t("gb_t_n") }),
        el("th", { scope: "col", text: t("gb_t_off") }), el("th", { scope: "col", text: t("gb_t_ours") }))),
      el("tbody", {}, ...B.attacks.map((a) => el("tr", {},
        el("th", { scope: "row", text: t("k_" + a.kind) }), el("td", { class: "num-c", text: fmtInt(a.n) }),
        cell(a.official, a.n, "mini__f--off"), cell(a.ours, a.n, "mini__f--ours")))))),
      el("p", { class: "chart__note", text: t("gb_note") }));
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

  /* ================= старт ================= */
  $$("[data-lang]").forEach((b) => b.addEventListener("click", () => applyLang(b.dataset.lang)));
  renderLinks();
  let lang = "ru";
  try { lang = localStorage.getItem("tutor.lang") || "ru"; } catch (_) { /* ignore */ }
  setMode(state.mode);
  if (DATA.presets.length) pickPreset(DATA.presets[0].id);
  if (G.presets.length) pickG(G.presets[0].id, false);
  applyLang(lang);
})();
