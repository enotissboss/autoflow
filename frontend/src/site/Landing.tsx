import { animate, LazyMotion, domAnimation, m, useInView } from "framer-motion";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";
import { CURRENT } from "./changelog";
import { BLOCK_COUNT, templatesLabel } from "./stats";
import { Cursor, LiveSchema, PointCursor } from "./LiveSchema";
import { usePageMeta } from "./meta";
import { Reveal, useStill } from "./motion";
import { useSignedIn } from "../api/session";
import { EnterButton, SiteLogo } from "./SiteLogo";
import "@fontsource-variable/inter/wght.css";
import "./site.css";

export const LANDING_TITLE = "AutoFlow — автоматизации для Telegram и Google Таблиц без кода";
export const LANDING_DESCRIPTION =
  "Соберите бота, который принимает заявки, отвечает с помощью ИИ и ведёт таблицу, — из блоков на схеме. Работайте вместе с командой в реальном времени.";

const STEPS = [
  {
    title: "Подключите бота",
    text: "Вставьте токен из @BotFather — AutoFlow проверит его и зашифрует. Google и OpenRouter — так же.",
  },
  {
    title: "Соберите схему",
    text: "Перетащите блоки: триггер, условия, ИИ, таблица. Или попросите «Помощь ИИ» собрать схему за вас.",
  },
  {
    title: "Включите",
    text: "Проверьте тестовым запуском и опубликуйте. История каждого запуска — по шагам.",
  },
];

const FEATURES = [
  {
    icon: "◇",
    title: "Визуальный редактор",
    text: "Блоки и связи на схеме, заметки, горячие клавиши, отмена и версии.",
  },
  { icon: "✈", title: "Telegram", text: "Сообщения, кнопки, реакции, ожидание ответа, работа в группах." },
  { icon: "▦", title: "Google Таблицы", text: "Найти, добавить и изменить строку — по ссылке на таблицу." },
  {
    icon: "✦",
    title: "ИИ-блоки",
    text: "Ответ, извлечение данных, выбор варианта — на вашем ключе OpenRouter.",
  },
  {
    icon: "✧",
    title: "Помощь ИИ",
    text: "Опишите задачу словами, приложите файл или фото — ИИ соберёт схему.",
  },
  {
    icon: "☷",
    title: "Группы и роли",
    text: "Владелец, редактор, наблюдатель. Секреты остаются у владельца группы.",
  },
  { icon: "⟲", title: "Совместная правка", text: "Курсоры и правки коллег в реальном времени, своя отмена." },
  { icon: "≡", title: "История запусков", text: "Каждый шаг с входом и выходом — сразу видно, где ошибка." },
];

/** Те же шаблоны, что в сервисе («Создать из шаблона»); тест сверяет названия. */
export const LANDING_TEMPLATES = [
  {
    icon: "📝",
    title: "Заявки из чата в таблицу",
    text: "Сообщения со словом «заявка» записываются в Google Таблицу, бот отвечает «Заявка принята».",
    tags: "Telegram · Таблицы",
  },
  {
    icon: "✨",
    title: "ИИ отвечает на сообщения в чате",
    text: "Бот получает сообщение, ИИ пишет ответ, бот отвечает в том же чате.",
    tags: "Telegram · ИИ",
  },
  {
    icon: "📷",
    title: "Фото из чата в Google Таблицу",
    text: "Каждое фото из чата — строкой в таблицу: дата, автор, подпись, фото.",
    tags: "Telegram · Таблицы",
  },
  {
    icon: "⏰",
    title: "Ежедневное напоминание в канал",
    text: "Каждый день в 09:00 бот пишет сообщение в канал или группу.",
    tags: "Расписание · Telegram",
  },
  {
    icon: "💰",
    title: "Баланс кошельков ниже лимита",
    text: "Кошельки из таблицы проверяются каждые 30 минут; о каждом, что ниже лимита, — одно сообщение, без повторов.",
    tags: "Крипто · Таблицы · Telegram",
  },
  {
    icon: "💳",
    title: "Подтверждение оплат кнопками",
    text: "Каждое утро бот спрашивает «Пришла?» по каждой оплате из таблицы и присылает сводку.",
    tags: "Таблицы · Telegram",
  },
  {
    icon: "🧾",
    title: "Сверка смены по скриншоту",
    text: "ИИ читает суммы со скриншота кассы, бот сверяет итог и напоминает при расхождении.",
    tags: "Telegram · ИИ",
  },
];

/** Реальные числа сервиса (ТЗ: только то, что правда; цен нет — сервис бесплатный по одобрению).
 * Шаблоны считаются по списку выше — число не устаревает. */
const STATS = [
  { value: BLOCK_COUNT, label: "блоков на схеме" },
  { value: LANDING_TEMPLATES.length, label: templatesLabel(LANDING_TEMPLATES.length) },
  { value: 20, label: "человек в одной группе" },
  { value: 0, label: "строк кода" },
];

const SECURITY = [
  {
    title: "🔒 Секреты зашифрованы",
    text: "Токены и ключи хранятся зашифрованными и никому не показываются — даже в группе.",
  },
  {
    title: "✅ Доступ по одобрению",
    text: "Вход через Telegram, новых пользователей одобряет администратор.",
  },
  { title: "🧾 Журнал действий", text: "Кто вступил, опубликовал, включил или удалил — всё записано." },
];

const FAQ = [
  {
    q: "Нужно ли уметь программировать?",
    a: "Нет. Схема собирается из блоков, а «Помощь ИИ» соберёт её по описанию.",
  },
  {
    q: "Сколько это стоит?",
    a: "Сервис пока бесплатный, доступ выдаёт администратор. За ИИ платит ваш ключ OpenRouter — по ценам выбранной модели.",
  },
  {
    q: "Где хранятся токены ботов?",
    a: "На сервере AutoFlow в зашифрованном виде. Их не видно ни в интерфейсе, ни в истории запусков, ни администратору.",
  },
  {
    q: "Можно работать командой?",
    a: "Да: группы с ролями владельца, редактора и наблюдателя, до 20 человек. Схему можно править одновременно.",
  },
];

const NAV = [
  { href: "#features", label: "Возможности" },
  { href: "#how", label: "Как работает" },
  { href: "#ai", label: "Помощь ИИ" },
  { href: "#faq", label: "FAQ" },
  { href: "/docs", label: "Docs" },
];

export function Landing() {
  const signedIn = useSignedIn();
  usePageMeta(LANDING_TITLE, LANDING_DESCRIPTION);
  return (
    // LazyMotion + m: только нужные анимации framer-motion — бандл обложки легче.
    <LazyMotion features={domAnimation} strict>
      <div className="site site-landing">
        <Nav signedIn={signedIn} />
        <main>
          <Hero signedIn={signedIn} />
          <Stats />
          <How />
          <Features />
          <Collaboration />
          <AiHelp />
          <Templates />
          <Security />
          <Faq />
          <Cta signedIn={signedIn} />
        </main>
        <footer className="lp-footer">
          <span>
            © 2026 AutoFlow ·{" "}
            <Link to="/changelog" className="lp-version">
              v{CURRENT.version}
            </Link>
          </span>
          <nav>
            <Link to="/docs">Docs</Link>
            <Link to="/changelog">Что нового</Link>
            <a href="#features">Возможности</a>
            <a href="#faq">FAQ</a>
            <a href={signedIn ? "/automations" : "/login"}>{signedIn ? "Открыть" : "Войти"}</a>
          </nav>
        </footer>
      </div>
    </LazyMotion>
  );
}

function Nav({ signedIn }: { signedIn: boolean }) {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  return (
    <header className={`lp-nav${scrolled ? " is-scrolled" : ""}${open ? " is-open" : ""}`}>
      <div className="lp-wrap lp-nav-row">
        <SiteLogo />
        <nav className="lp-nav-links" aria-label="Разделы" onClick={() => setOpen(false)}>
          {NAV.map((l) =>
            l.href.startsWith("/") ? (
              <Link key={l.href} to={l.href}>
                {l.label}
              </Link>
            ) : (
              <a key={l.href} href={l.href}>
                {l.label}
              </a>
            ),
          )}
        </nav>
        <div className="lp-nav-actions">
          <span className="lp-hide-sm">
            <EnterButton signedIn={signedIn} small />
          </span>
          <button
            className="lp-burger"
            aria-label="Меню"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            ☰
          </button>
        </div>
      </div>
    </header>
  );
}

function Hero({ signedIn }: { signedIn: boolean }) {
  return (
    <section className="lp-hero">
      <div className="lp-glow" aria-hidden="true" />
      <div className="lp-wrap lp-hero-grid">
        <div className="lp-hero-copy">
          <Link to="/changelog" className="lp-badge lp-badge--link">
            <i /> Новое в {CURRENT.version}: {CURRENT.name} →
          </Link>
          <h1>Автоматизации для Telegram и Google Таблиц — без кода</h1>
          <p className="lp-sub">{LANDING_DESCRIPTION}</p>
          <div className="lp-ctas">
            <a href={signedIn ? "/automations" : "/login"} className="site-btn site-btn--primary">
              {signedIn ? "Открыть AutoFlow" : "Начать бесплатно"}
            </a>
            <a href="#how" className="site-btn site-btn--ghost">
              ▶ Смотреть, как работает
            </a>
          </div>
          <ul className="lp-trust">
            <li>✓ Вход через Telegram</li>
            <li>✓ Секреты зашифрованы</li>
            <li>✓ Готовые шаблоны</li>
          </ul>
        </div>
        <div className="lp-hero-visual">
          <LiveSchema />
        </div>
      </div>
    </section>
  );
}

function CountUp({ value }: { value: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const still = useStill();
  const [shown, setShown] = useState(value);
  useEffect(() => {
    if (still || !inView || value === 0) return;
    const controls = animate(0, value, {
      duration: 0.9,
      ease: "easeOut",
      onUpdate: (v) => setShown(Math.round(v)),
    });
    return () => controls.stop();
  }, [inView, still, value]);
  return <span ref={ref}>{shown}</span>;
}

function Stats() {
  return (
    <section className="lp-stats" aria-label="AutoFlow в цифрах">
      <div className="lp-wrap lp-stats-row">
        {STATS.map((s) => (
          <div key={s.label} className="lp-stat">
            <strong>
              <CountUp value={s.value} />
            </strong>
            <span>{s.label}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

function Heading({ kicker, title, text }: { kicker: string; title: string; text?: string }) {
  return (
    <Reveal className="lp-heading">
      <div className="lp-kicker">{kicker}</div>
      <h2>{title}</h2>
      {text && <p>{text}</p>}
    </Reveal>
  );
}

function How() {
  return (
    <section id="how" className="lp-section">
      <div className="lp-wrap">
        <Heading
          kicker="Как это работает"
          title="Три шага от идеи до работающего бота"
          text="Без серверов и программистов: всё настраивается на сайте, запускается само."
        />
        <div className="lp-steps">
          {STEPS.map((s, i) => (
            <Reveal key={s.title} delay={i * 0.06} className="lp-card lp-step">
              <span className="lp-step-num">{i + 1}</span>
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}

/** Карточка возможности: наклон до 6° за мышью и мятное свечение под курсором (только мышь). */
function TiltCard({ icon, title, text }: { icon: string; title: string; text: string }) {
  const still = useStill();
  const onMove = (e: MouseEvent<HTMLDivElement>) => {
    if (still) return;
    const r = e.currentTarget.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width;
    const y = (e.clientY - r.top) / r.height;
    e.currentTarget.style.setProperty("--ry", `${(x - 0.5) * 12}deg`);
    e.currentTarget.style.setProperty("--rx", `${(0.5 - y) * 12}deg`);
    e.currentTarget.style.setProperty("--mx", `${x * 100}%`);
    e.currentTarget.style.setProperty("--my", `${y * 100}%`);
  };
  const onLeave = (e: MouseEvent<HTMLDivElement>) => {
    e.currentTarget.style.setProperty("--rx", "0deg");
    e.currentTarget.style.setProperty("--ry", "0deg");
  };
  return (
    <div className="lp-card lp-feature" onMouseMove={onMove} onMouseLeave={onLeave}>
      <span className="lp-feature-icon">{icon}</span>
      <h3>{title}</h3>
      <p>{text}</p>
    </div>
  );
}

function Features() {
  return (
    <section id="features" className="lp-section">
      <div className="lp-wrap">
        <Heading
          kicker="Возможности"
          title="Всё, чтобы автоматизация работала, а не ломалась"
          text="Визуальный редактор, проверка схемы до публикации и понятная история каждого запуска."
        />
        <div className="lp-features">
          {FEATURES.map((f, i) => (
            <Reveal key={f.title} delay={(i % 4) * 0.06}>
              <TiltCard {...f} />
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}

function Checks({ items }: { items: string[] }) {
  return (
    <ul className="lp-checks">
      {items.map((t) => (
        <li key={t}>{t}</li>
      ))}
    </ul>
  );
}

/**
 * Анна по кругу: подводит мышь к блоку «ИИ: ответить» → правит его (подпись у блока) → уходит.
 * Подпись «Анна правит» горит, только пока её курсор на блоке.
 */
const ANNA_AT = [
  { left: "76%", top: "26%" },
  { left: "50%", top: "54%" },
  { left: "50%", top: "54%" },
  { left: "50%", top: "54%" },
  { left: "68%", top: "38%" },
];
const ANNA_EDITS = [false, false, true, true, false];

function Collaboration() {
  const still = useStill();
  const [phase, setPhase] = useState(2);
  useEffect(() => {
    if (still) return;
    const t = window.setInterval(() => setPhase((p) => (p + 1) % ANNA_AT.length), 1100);
    return () => window.clearInterval(t);
  }, [still]);
  const editing = still || ANNA_EDITS[phase];
  return (
    <section className="lp-section">
      <div className="lp-wrap lp-split">
        <Reveal className="lp-split-copy">
          <div className="lp-kicker">Командная работа</div>
          <h2>Правьте схему вместе — как документ</h2>
          <p>
            Группы с ролями: владелец, редактор и наблюдатель. Видно, кто сейчас в редакторе и какой блок
            правит.
          </p>
          <Checks
            items={[
              "Курсоры и выделения коллег в реальном времени",
              "Ctrl+Z отменяет только ваши правки",
              "Секреты подключений остаются у владельца группы",
            ]}
          />
        </Reveal>
        <Reveal className="lp-mock" delay={0.1}>
          <div className="lp-mock-bar">
            <span>Заявки из чата</span>
            <span className="lp-avatars" aria-hidden="true">
              <i className="lp-av lp-av--orange">А</i>
              <i className="lp-av lp-av--blue">Б</i>
              <i className="lp-av lp-av--mint">В</i>
            </span>
          </div>
          <div className="lp-mock-canvas" aria-hidden="true">
            <svg viewBox="0 0 680 384" preserveAspectRatio="none">
              <path className="lp-edge" d="M188 96 C188 150 314 140 314 194" />
              <path className="lp-edge" d="M314 239 C314 290 490 270 490 320" />
            </svg>
            <div className="lp-chip" style={{ left: "16%", top: "19%" }}>
              Сообщение в чат
            </div>
            <div
              className={`lp-chip${editing ? " lp-chip--editing" : ""}`}
              style={{ left: "37%", top: "50%" }}
            >
              {editing && <em>Анна правит</em>}
              ИИ: ответить
            </div>
            <div className="lp-chip" style={{ left: "62%", top: "83%" }}>
              Ответить в чат
            </div>
            {!still && (
              <>
                <PointCursor name="Анна" color="orange" {...ANNA_AT[phase]} />
                <Cursor
                  name="Борис"
                  color="blue"
                  path={{ left: ["14%", "24%", "10%", "14%"], top: ["72%", "60%", "80%", "72%"] }}
                  at={0.4}
                />
              </>
            )}
          </div>
        </Reveal>
      </div>
    </section>
  );
}

const AI_PROMPT = "Собери схему: заявки из чата в таблицу, жалобы — сразу менеджеру.";

function AiHelp() {
  const still = useStill();
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { once: true, margin: "-120px" });
  const [typed, setTyped] = useState(still ? AI_PROMPT.length : 0);
  const done = still || typed >= AI_PROMPT.length;
  useEffect(() => {
    if (still || !inView || done) return;
    const t = window.setTimeout(() => setTyped((n) => n + 1), 28);
    return () => window.clearTimeout(t);
  }, [still, inView, typed, done]);
  return (
    <section id="ai" className="lp-section">
      <div className="lp-wrap lp-split lp-split--reverse">
        <div ref={ref} className="lp-chat" aria-hidden="true">
          <div className="lp-chat-head">
            <strong>✦ Помощь ИИ</strong> <span>· ключ «Мой OpenRouter»</span>
          </div>
          <span className="lp-attach">📎 процесс-заявок.pdf</span>
          <div className="lp-bubble lp-bubble--user">
            {AI_PROMPT.slice(0, typed)}
            {!done && <i className="lp-caret" />}
          </div>
          {done && (
            <m.div
              className="lp-bubble lp-bubble--ai"
              initial={still ? false : { opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.4, duration: 0.4 }}
            >
              Готово: 5 блоков. Жалобы определяет блок «ИИ: выбрать вариант» и пересылает менеджеру, остальное
              пишется в таблицу «Заявки».
              <div className="lp-proposal">
                <b>+5 блоков</b> · 0 ошибок
              </div>
              <div className="lp-chat-buttons">
                <span className="site-btn site-btn--primary site-btn--sm">Применить</span>
                <span className="site-btn site-btn--ghost site-btn--sm">Показать на схеме</span>
              </div>
            </m.div>
          )}
          <div className="lp-chat-input">
            Опишите, что нужно, или приложите файл… <span>↑</span>
          </div>
        </div>
        <Reveal className="lp-split-copy">
          <div className="lp-kicker">Помощь ИИ</div>
          <h2>Опишите задачу словами — получите готовую схему</h2>
          <p>
            Чат прямо в редакторе работает на вашем ключе OpenRouter. Чинит ошибки, достраивает и собирает
            схемы с нуля — по тексту, файлу или фото.
          </p>
          <Checks
            items={[
              "Ничего не меняет без кнопки «Применить»",
              "Не видит секретов и не публикует сам",
              "PDF, DOCX, CSV и фото в запросе",
            ]}
          />
        </Reveal>
      </div>
    </section>
  );
}

function Templates() {
  return (
    <section className="lp-section">
      <div className="lp-wrap">
        <Heading kicker="Готовые сценарии" title="Начните с шаблона" />
        <div className="lp-templates">
          {LANDING_TEMPLATES.map((t, i) => (
            <Reveal key={t.title} delay={i * 0.06} className="lp-card lp-template">
              <span className="lp-template-icon">{t.icon}</span>
              <h3>{t.title}</h3>
              <p>{t.text}</p>
              <small>{t.tags}</small>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}

function Security() {
  return (
    <section className="lp-section lp-section--after">
      <div className="lp-wrap">
        <Heading kicker="Безопасность" title="Ключи и данные под защитой" />
        <div className="lp-security">
          {SECURITY.map((s, i) => (
            <Reveal key={s.title} delay={i * 0.06} className="lp-card">
              <h3>{s.title}</h3>
              <p>{s.text}</p>
            </Reveal>
          ))}
        </div>
      </div>
    </section>
  );
}

function Faq() {
  return (
    <section id="faq" className="lp-section">
      <div className="lp-wrap lp-faq">
        <h2>Частые вопросы</h2>
        {FAQ.map((f, i) => (
          <details key={f.q} className="lp-faq-item" open={i === 0}>
            <summary>{f.q}</summary>
            <p>{f.a}</p>
          </details>
        ))}
        <p className="lp-faq-more">
          Остальное — в <Link to="/docs/faq">документации</Link>.
        </p>
      </div>
    </section>
  );
}

function Cta({ signedIn }: { signedIn: boolean }) {
  return (
    <section className="lp-section lp-section--tight">
      <div className="lp-wrap">
        <Reveal className="lp-cta">
          <h2>Соберите первую автоматизацию сегодня</h2>
          <p>Войдите через Telegram и начните с шаблона или с «Помощи ИИ».</p>
          <EnterButton signedIn={signedIn} />
        </Reveal>
      </div>
    </section>
  );
}
