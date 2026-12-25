import { Button, Card, CloseButton, Group, Progress, Stack, Text, ThemeIcon } from "@mantine/core";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAutomations } from "../../api/queries/automations";
import { useCredentials } from "../../api/queries/credentials";
import { useExecutions } from "../../api/queries/executions";
import { useRecentAutomations } from "../../app/recentAutomations";
import {
  dismissOnboarding,
  isOnboardingDismissed,
  onboardingSteps,
  wasTestRunDone,
  type OnboardingStepId,
} from "./onboarding";
import { Icon } from "../../components/Icon";

/** Сколько автоматизаций смотреть, чтобы найти опубликованную. */
const SCAN_LIMIT = 100;

/**
 * «Первая автоматизация за 5 минут»: чек-лист для новичка на странице автоматизаций.
 * Галочки — по реальным данным. Прячется навсегда по «×», когда всё сделано, и сразу —
 * если у пользователя уже есть опубликованная автоматизация (он не новичок).
 */
export function OnboardingChecklist({ onCreate }: { onCreate: () => void }) {
  const [dismissed, setDismissed] = useState(isOnboardingDismissed);
  const automations = useAutomations({ limit: SCAN_LIMIT });
  const credentials = useCredentials();
  const executions = useExecutions({ limit: 1 });
  const recent = useRecentAutomations();

  // Опубликованная — та, у которой есть версия, даже если сейчас она выключена.
  const published = (automations.data?.items ?? []).filter((a) => a.latest_version != null).length;
  useEffect(() => {
    if (published > 0 && !dismissed) {
      dismissOnboarding();
      setDismissed(true);
    }
  }, [published, dismissed]);

  if (dismissed || published > 0 || automations.isPending || credentials.isPending) return null;
  if (automations.isError || credentials.isError) return null;

  const steps = onboardingSteps({
    credentialTypes: (credentials.data ?? []).map((c) => c.type),
    automations: automations.data.total,
    publishedAutomations: published,
    executions: executions.data?.total ?? null,
    testRunDone: wasTestRunDone(),
  });
  const doneCount = steps.filter((s) => s.done).length;
  if (doneCount === steps.length) return null;
  const next = steps.find((s) => !s.done)!;

  // Куда вести на шагах в редакторе: последняя открытая или первая автоматизация.
  const editorId = recent[0]?.id ?? automations.data.items[0]?.id;
  const action = (id: OnboardingStepId) => {
    if (id === "bot")
      return (
        <Button size="xs" component={Link} to="/credentials">
          Подключить
        </Button>
      );
    if (id === "automation")
      return (
        <Button size="xs" onClick={onCreate}>
          Создать
        </Button>
      );
    return editorId ? (
      <Button size="xs" component={Link} to={`/automations/${editorId}`}>
        Открыть редактор
      </Button>
    ) : null;
  };

  return (
    <Card withBorder radius="md" p="md" mb="md" className="af-onboarding">
      <Group justify="space-between" align="flex-start" wrap="nowrap" mb="xs">
        <div>
          <Text fw={700}>Первая автоматизация за 5 минут</Text>
          <Text size="xs" c="dimmed">
            Сделано {doneCount} из {steps.length}
          </Text>
        </div>
        <CloseButton
          aria-label="Скрыть подсказку"
          title="Скрыть — больше не показывать"
          onClick={() => {
            dismissOnboarding();
            setDismissed(true);
          }}
        />
      </Group>
      <Progress value={(doneCount / steps.length) * 100} size="sm" mb="sm" />
      <Stack gap={8}>
        {steps.map((s, i) => (
          <Group key={s.id} justify="space-between" wrap="nowrap" gap="sm">
            <Group gap="sm" wrap="nowrap" miw={0}>
              <ThemeIcon
                size={24}
                radius="xl"
                variant={s.done ? "filled" : "default"}
                color={s.done ? "green" : undefined}
                aria-label={s.done ? "Сделано" : "Не сделано"}
              >
                {s.done ? (
                  <Icon name="check" size={14} stroke={2.25} />
                ) : (
                  <Text size="xs" fw={700}>
                    {i + 1}
                  </Text>
                )}
              </ThemeIcon>
              <div style={{ minWidth: 0 }}>
                <Text
                  size="sm"
                  fw={s === next ? 600 : 400}
                  td={s.done ? "line-through" : undefined}
                  c={s.done ? "dimmed" : undefined}
                >
                  {s.title}
                </Text>
                {s === next && (
                  <Text size="xs" c="dimmed">
                    {s.hint}
                  </Text>
                )}
              </div>
            </Group>
            {s === next && <div style={{ flexShrink: 0 }}>{action(s.id)}</div>}
          </Group>
        ))}
      </Stack>
    </Card>
  );
}
