import { onboardingSteps, type OnboardingFacts } from "./onboarding";

const facts = (f: Partial<OnboardingFacts> = {}): OnboardingFacts => ({
  credentialTypes: [],
  automations: 0,
  publishedAutomations: 0,
  executions: null,
  testRunDone: false,
  ...f,
});
const done = (f: Partial<OnboardingFacts>) => onboardingSteps(facts(f)).map((s) => s.done);

describe("onboardingSteps", () => {
  it("новичок — ничего не отмечено", () => {
    expect(done({})).toEqual([false, false, false, false]);
  });

  it("галочки по данным", () => {
    expect(done({ credentialTypes: ["google_service_account"] })[0]).toBe(false);
    expect(done({ credentialTypes: ["telegram_bot"], automations: 2 })).toEqual([true, true, false, false]);
    expect(done({ executions: 3 })[2]).toBe(true);
    // Истории запусков нет на сервере — засчитываем тестовый запуск из этого браузера.
    expect(done({ executions: null, testRunDone: true })[2]).toBe(true);
    expect(done({ publishedAutomations: 1 })[3]).toBe(true);
  });
});
