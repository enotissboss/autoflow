import {
  Alert,
  Anchor,
  Button,
  Collapse,
  Group,
  Paper,
  SimpleGrid,
  Skeleton,
  Stack,
  Text,
  UnstyledButton,
} from "@mantine/core";
import { notifications } from "@mantine/notifications";
import dayjs from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";
import { userMessage } from "../../api/errors";
import { useAiSpending, useRefreshAiSpending } from "../../api/queries/ai";
import type { AiSpending } from "../../api/types";
import { Icon } from "../../components/Icon";
import { formatDateTime, formatUsd } from "../../lib/format";
import { readStorage, writeStorage } from "../../lib/storage";

const RESET: Record<string, string> = {
  daily: "каждый день",
  weekly: "каждую неделю",
  monthly: "каждый месяц",
};

const MONTHS = [
  "январь",
  "февраль",
  "март",
  "апрель",
  "май",
  "июнь",
  "июль",
  "август",
  "сентябрь",
  "октябрь",
  "ноябрь",
  "декабрь",
];

/** Раскрыт ли блок — помнит каждый зритель, для каждого подключения отдельно. */
const openKey = (id: string) => `af.aiSpending.open.${id}`;

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Stack gap={0} style={{ minWidth: 0 }}>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text fw={600}>{value}</Text>
      {hint && (
        <Text size="xs" c="dimmed">
          {hint}
        </Text>
      )}
    </Stack>
  );
}

/** Свёрнутый блок: траты ключа за месяц, а без данных OpenRouter — траты автоматизаций. */
function summary(data: AiSpending | undefined) {
  if (!data) return "…";
  return `${formatUsd(data.key?.usage_monthly ?? data.automations_total)} за месяц`;
}

/** Расходы подключения OpenRouter: свёрнуто — одна строка, раскрыто — ключ, лимит, баланс, автоматизации. */
export function AiSpendingPanel({ credentialId }: { credentialId: string }) {
  const spending = useAiSpending(credentialId);
  const refresh = useRefreshAiSpending(credentialId);
  const [open, setOpen] = useState(() => readStorage(openKey(credentialId)) === "1");
  const data = spending.data;
  const automationsLabel = data ? `Автоматизации за ${MONTHS[dayjs(data.month_start).month()]}` : "";

  const toggle = () => {
    writeStorage(openKey(credentialId), open ? null : "1");
    setOpen(!open);
  };
  const onRefresh = () =>
    refresh.mutate(undefined, {
      onError: (e) => notifications.show({ color: "red", message: userMessage(e) }),
    });

  return (
    <Paper withBorder radius="md" px="sm" py="xs" className="af-ai-spending">
      <Group justify="space-between" wrap="nowrap" gap="xs" mih={26}>
        <UnstyledButton onClick={toggle} aria-expanded={open} style={{ minWidth: 0 }}>
          <Group gap={6} wrap="nowrap">
            <Icon
              name="chevron"
              size={16}
              style={{ transform: open ? "rotate(90deg)" : undefined, transition: "transform 150ms ease" }}
            />
            <Text size="sm" fw={600} truncate>
              Расходы: {spending.isError ? "—" : summary(data)}
            </Text>
          </Group>
        </UnstyledButton>
        {open && (
          <Button
            size="compact-xs"
            variant="default"
            onClick={onRefresh}
            loading={refresh.isPending}
            title={data ? `Обновлено ${formatDateTime(data.fetched_at)}` : undefined}
          >
            Обновить
          </Button>
        )}
      </Group>

      <Collapse in={open}>
        <Stack gap="sm" pt="sm">
          {spending.isPending ? (
            <Skeleton h={60} />
          ) : spending.error ? (
            <Alert color="red" p="xs">
              <Text size="sm">{userMessage(spending.error)}</Text>
            </Alert>
          ) : (
            data && (
              <>
                {data.error && (
                  <Alert color="yellow" p="xs">
                    <Text size="sm">{data.error}</Text>
                  </Alert>
                )}
                <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="sm" verticalSpacing="sm">
                  {data.key && (
                    <>
                      <Stat label="Сегодня" value={formatUsd(data.key.usage_daily)} />
                      <Stat label="За неделю" value={formatUsd(data.key.usage_weekly)} />
                      <Stat label="За месяц" value={formatUsd(data.key.usage_monthly)} />
                      <Stat label="Всего ключом" value={formatUsd(data.key.usage)} />
                      <Stat
                        label="Лимит ключа"
                        value={data.key.limit === null ? "без лимита" : formatUsd(data.key.limit)}
                        hint={
                          data.key.limit_reset && RESET[data.key.limit_reset]
                            ? `сброс ${RESET[data.key.limit_reset]}`
                            : undefined
                        }
                      />
                      <Stat
                        label="Остаток лимита"
                        value={data.key.limit === null ? "—" : formatUsd(data.key.limit_remaining)}
                      />
                      <Stat
                        label="Баланс аккаунта"
                        value={data.credits ? formatUsd(data.credits.balance) : "—"}
                        hint={data.credits ? undefined : "ключ его не видит"}
                      />
                    </>
                  )}
                  <Stat
                    label={automationsLabel}
                    value={formatUsd(data.automations_total)}
                    hint={`запросов: ${data.automations_requests}`}
                  />
                </SimpleGrid>
                {data.automations.length > 0 && (
                  <Stack gap={4}>
                    {/* Не Table: на телефоне строка подключения — карточка .af-cards, её стили задели бы вложенную таблицу. */}
                    {data.automations.map((a) => (
                      <Group key={a.automation_id} justify="space-between" wrap="nowrap" gap="xs">
                        {a.automation_name ? (
                          <Anchor component={Link} to={`/automations/${a.automation_id}`} size="sm" truncate>
                            {a.automation_name}
                          </Anchor>
                        ) : (
                          <Text c="dimmed" size="sm" truncate>
                            удалённая автоматизация
                          </Text>
                        )}
                        <Group gap="sm" wrap="nowrap">
                          <Text size="sm" c="dimmed" style={{ whiteSpace: "nowrap" }}>
                            {a.requests} запр.
                          </Text>
                          <Text size="sm" fw={600} style={{ whiteSpace: "nowrap" }}>
                            {formatUsd(a.cost)}
                          </Text>
                        </Group>
                      </Group>
                    ))}
                  </Stack>
                )}
              </>
            )
          )}
        </Stack>
      </Collapse>
    </Paper>
  );
}
