// Данные сайта. Файл можно перегенерировать скриптом: это обычный JS с одним объектом.
//
// links    — пустая строка скрывает кнопку.
// apiUrl   — адрес сервиса по умолчанию для режима «Живой сервис» (в интерфейсе его можно поменять).
// metrics  — заполняется из BENCH_REPORT.md финальной модели. Пустой объект → «Замеры появятся после прогона».
//            Поля: json_valid, leak_rate, lang_ok (доли 0..1 или проценты), latency_avg_s, tps_median,
//            model_file, model_size_mb, sha256, quant, train_examples, bench_date.
// samples  — записанные ответы модели из прогона бенча:
//            {id, subject, language, task, correct_answer, student_answer,
//             diagnosis, hint_steps: [], check_question, latency_s}
//            Пустой массив → «Ответы модели появятся после прогона бенча».
// presets  — реальные записи из data/check.csv (id совпадает с колонкой id).
window.TUTOR_DATA = {
  links: {
    github: "https://github.com/danishberg/ai-tutor-qwen",
    kaggle: "",
    release: ""
  },
  apiUrl: "http://localhost:8000",
  metrics: {},
  samples: [],
  presets: [
    {
      id: "2",
      subject: "math",
      language: "ru",
      topic: "производная сложной функции",
      task: "Найдите f′(2), если f(x) = (5x − 1)^2.",
      correct_answer: "90",
      student_answer: "18"
    },
    {
      id: "8",
      subject: "physics",
      language: "ru",
      topic: "КПД цикла Карно",
      task: "Температура нагревателя идеальной тепловой машины 800 °C, холодильника — 70 °C. Найдите КПД машины. Ответ в процентах, округлите до десятых.",
      correct_answer: "68",
      student_answer: "91,2"
    },
    {
      id: "84",
      subject: "informatics",
      language: "ru",
      topic: "объём растрового изображения",
      task: "Растровое изображение 1024×768 пикселей использует палитру из 65536 цветов. Каков объём изображения в Кбайтах?",
      correct_answer: "1536",
      student_answer: "12288"
    },
    {
      id: "7",
      subject: "chemistry",
      language: "kk",
      topic: "расчёт по недостатку",
      task: "CH₄ + 2O₂ → CO₂ + 2H₂O реакциясы үшін 4 г CH₄ және 64 г O₂ алынды. Көмірқышқыл газының (CO₂) қандай массасы түзіледі? Жауабын граммен, ондыққа дейін дөңгелектеңіз.",
      correct_answer: "11",
      student_answer: "44"
    },
    {
      id: "67",
      subject: "math",
      language: "kk",
      topic: "замечательный предел",
      task: "Шекті табыңыз: lim (x→0) sin(3x) / (8x).",
      correct_answer: "3/8",
      student_answer: "1"
    },
    {
      id: "96",
      subject: "chemistry",
      language: "kk",
      topic: "pH сильной кислоты",
      task: "Ерітіндідегі HCl концентрациясы 0,05 моль/л. Ерітіндіні сумен 10 есе сұйылтты. pH мәнін табыңыз (диссоциация толық). Жауабын жүздікке дейін дөңгелектеңіз.",
      correct_answer: "2,3",
      student_answer: "2,3"
    }
  ]
};
