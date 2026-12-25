import { readStorage, writeStorage } from "../../lib/storage";

export type OnboardingStepId = "bot" | "automation" | "testRun" | "publish";

export type OnboardingFacts = {
  /** Типы подключений пользователя. */
  credentialTypes: string[];
  automations: number;
  /** Автоматизаций, у которых есть опубликованная версия (включены они или нет). */
  publishedAutomations: number;
  /** Запусков в истории; null — история недоступна (ручки ещё нет). */
  executions: number | null;
  /** Тестовый запуск уже делали в этом браузере. */
  testRunDone: boolean;
};

export type OnboardingStep = { id: OnboardingStepId; title: string; hint: string; done: boolean };

/** Шаги «Первая автоматизация за 5 минут»; галочки — по реальным данным. */
export function onboardingSteps(f: OnboardingFacts): OnboardingStep[] {
  return [
    {
      id: "bot",
      title: "Подключите Telegram-бота",
      hint: "Токен бота от @BotFather — на странице «Подключения». Или подключите свой аккаунт Telegram.",
      done: f.credentialTypes.includes("telegram_bot") || f.credentialTypes.includes("telegram_user"),
    },
    {
      id: "automation",
      title: "Создайте автоматизацию",
      hint: "Дайте ей понятное название, например «Заявки из чата».",
      done: f.automations > 0,
    },
    {
      id: "testRun",
      title: "Сделайте тестовый запуск",
      hint: "Соберите схему из блоков и нажмите «Тестовый запуск» — проверите без реальных сообщений.",
      done: f.testRunDone || (f.executions ?? 0) > 0,
    },
    {
      id: "publish",
      title: "Опубликуйте — и она заработает",
      hint: "Кнопка «Опубликовать» в редакторе сразу включает автоматизацию.",
      done: f.publishedAutomations > 0,
    },
  ];
}

const DISMISSED = "af.onboarding.dismissed";
const TEST_RUN = "af.onboarding.testRun";

export const isOnboardingDismissed = () => readStorage(DISMISSED) === "1";
export const dismissOnboarding = () => writeStorage(DISMISSED, "1");
export const wasTestRunDone = () => readStorage(TEST_RUN) === "1";
/** Тестовый запуск отправлен (история запусков на сервере может быть ещё недоступна). */
export const markTestRunDone = () => writeStorage(TEST_RUN, "1");
