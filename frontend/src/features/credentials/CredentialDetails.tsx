import { Alert, Anchor, Button, Group, Skeleton, Stack, Text } from "@mantine/core";
import { CopyButton } from "../../components/CopyButton";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { userMessage } from "../../api/errors";
import { useAiSpending } from "../../api/queries/ai";
import { useCredentialUsages } from "../../api/queries/credentials";
import type { Credential, CredentialInfo } from "../../api/types";
import { StatusBadge } from "../../components/StatusBadge";
import { formatDateTime, formatUsd } from "../../lib/format";

/** Строка карточки «поле — значение». */
function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <Text size="sm" c="dimmed" className="af-fact__label">
        {label}
      </Text>
      <div className="af-fact__value">{children}</div>
    </>
  );
}

type Check = { data?: CredentialInfo; error: unknown; isFetching: boolean };

const str = (v: unknown) => (typeof v === "string" && v ? v : null);

/**
 * Развёрнутая строка подключения: сведения своего типа (бот, ключ Google, баланс OpenRouter)
 * из GET /credentials/{id}/info и общие — где используется, когда изменено и проверено. Секрет не показывается.
 */
export function CredentialDetails({ c, check, owner = true }: { c: Credential; check: Check; owner?: boolean }) {
  const info = check.data;
  const details = info?.details ?? {};
  const loading = check.isFetching && !info;

  return (
    <div className="af-facts">
      {c.type === "telegram_bot" && <TelegramFacts loading={loading} checked={!!info} details={details} />}
      {c.type === "telegram_user" && <AccountFacts loading={loading} checked={!!info} details={details} />}
      {c.type in SERVICE_FACTS && <ServiceFacts loading={loading} type={c.type} details={details} />}
      {c.type === "google_service_account" && (
        <GoogleFacts loading={loading} checked={!!info} details={details} />
      )}
      {/* Точные расходы ключа видит только его владелец (в группе — владелец группы). */}
      {c.type === "openrouter" && owner && <OpenRouterFacts id={c.id} />}

      <Fact label="Секрет">
        <Text size="sm">•••••••• (не показывается)</Text>
      </Fact>
      <Fact label="Используется">
        <Usages c={c} />
      </Fact>
      <Fact label="Изменено">
        <Text size="sm">{formatDateTime(c.updated_at)}</Text>
      </Fact>
      <Fact label="Проверка">
        {loading ? (
          <Skeleton h={18} w={200} />
        ) : check.error && !info ? (
          <Text size="sm" c="orange">
            Проверить сейчас не удалось: {userMessage(check.error)}
          </Text>
        ) : info ? (
          <Text size="sm" c={info.check_ok ? undefined : "red"}>
            {info.check_ok ? "✅ работает" : `❌ ${info.check_message}`} · {formatDateTime(info.checked_at)}
          </Text>
        ) : (
          <Text size="sm" c="dimmed">
            ещё не проверяли
          </Text>
        )}
      </Fact>
    </div>
  );
}

/** Где используется: ссылки на автоматизации и их статус. */
function Usages({ c }: { c: Credential }) {
  const usages = useCredentialUsages(c.id, c.used_in_automations > 0);
  if (c.used_in_automations === 0) return <Text size="sm">нигде</Text>;
  if (usages.isPending) return <Skeleton h={18} w={220} />;
  if (usages.error || !usages.data)
    return <Text size="sm">{`в автоматизациях: ${c.used_in_automations}`}</Text>;
  return (
    <Stack gap={4}>
      {usages.data.map((u) => (
        <Group key={u.automation_id} gap="xs" wrap="nowrap">
          <Anchor component={Link} to={`/automations/${u.automation_id}`} size="sm" truncate>
            {u.name}
          </Anchor>
          <StatusBadge status={u.status} />
        </Group>
      ))}
    </Stack>
  );
}

function NotYet({ checked }: { checked: boolean }) {
  return (
    <Text size="sm" c="dimmed">
      {checked ? "проверка не вернула эти сведения" : "появится после проверки"}
    </Text>
  );
}

/** Сведения сервисов (почта, API-ключ, CRM): поле ответа → подпись. */
const SERVICE_FACTS: Record<string, Record<string, string>> = {
  api_key: { allowed_domain: "Домен ключа" },
  email: { address: "Ящик", smtp: "Отправка", imap: "Входящие" },
  bitrix24: { portal: "Портал", user: "Пользователь вебхука" },
  notion: { workspace: "Пространство", name: "Интеграция" },
  amocrm: { name: "Аккаунт", account: "Адрес" },
  yandex_metrika: { name: "Счётчик", site: "Сайт" },
};

function ServiceFacts({
  loading,
  type,
  details,
}: {
  loading: boolean;
  type: string;
  details: Record<string, unknown>;
}) {
  return (
    <>
      {Object.entries(SERVICE_FACTS[type]).map(([key, label]) => {
        const raw = details[key];
        const value = raw === "ok" ? "работает" : str(raw);
        if (!loading && !value) return null;
        return (
          <Fact key={key} label={label}>
            {loading ? <Skeleton h={18} w={160} /> : <Text size="sm">{value}</Text>}
          </Fact>
        );
      })}
    </>
  );
}

/** Аккаунт Telegram (юзербот): кто это и номер без средних цифр. */
function AccountFacts({
  loading,
  checked,
  details,
}: {
  loading: boolean;
  checked: boolean;
  details: Record<string, unknown>;
}) {
  const tag = str(details.username);
  const name = str(details.first_name);
  return (
    <>
      <Fact label="Аккаунт">
        {loading ? (
          <Skeleton h={18} w={160} />
        ) : tag || name ? (
          <Text size="sm" fw={600}>
            {[name, tag && `@${tag}`].filter(Boolean).join(" · ")}
          </Text>
        ) : (
          <NotYet checked={checked} />
        )}
      </Fact>
      {str(details.phone) && (
        <Fact label="Телефон">
          <Text size="sm">{str(details.phone)}</Text>
        </Fact>
      )}
    </>
  );
}

function TelegramFacts({
  loading,
  checked,
  details,
}: {
  loading: boolean;
  checked: boolean;
  details: Record<string, unknown>;
}) {
  const tag = str(details.username);
  const yes = (v: unknown) => (v ? "да" : "нет");
  return (
    <>
      <Fact label="Бот">
        {loading ? (
          <Skeleton h={18} w={160} />
        ) : tag ? (
          <Group gap="xs">
            <Text size="sm" fw={600}>
              {str(details.first_name) ? `${details.first_name} · ` : ""}@{tag}
            </Text>
            <Anchor href={`https://t.me/${tag}`} target="_blank" rel="noopener noreferrer" size="sm">
              t.me/{tag} ↗
            </Anchor>
          </Group>
        ) : (
          <NotYet checked={checked} />
        )}
      </Fact>
      {tag && (
        <>
          <Fact label="Можно добавить в группы">
            <Text size="sm">{yes(details.can_join_groups)}</Text>
          </Fact>
          <Fact label="Видит все сообщения в группах">
            <Stack gap={2}>
              <Text size="sm">{yes(details.can_read_all_group_messages)}</Text>
              {!details.can_read_all_group_messages && (
                <Text size="xs" c="dimmed">
                  В группах бот видит только команды и ответы ему. Чтобы видел всё: @BotFather → /setprivacy →
                  Disable, затем заново добавьте бота в группу.
                </Text>
              )}
            </Stack>
          </Fact>
        </>
      )}
    </>
  );
}

function GoogleFacts({
  loading,
  checked,
  details,
}: {
  loading: boolean;
  checked: boolean;
  details: Record<string, unknown>;
}) {
  const email = str(details.client_email);
  const project = str(details.project_id);
  return (
    <>
      <Fact label="Сервисный аккаунт">
        {loading ? (
          <Skeleton h={18} w={260} />
        ) : email ? (
          <Stack gap={4}>
            <Group gap="xs" wrap="nowrap">
              <Text size="sm" ff="monospace" style={{ wordBreak: "break-all" }}>
                {email}
              </Text>
              <CopyButton value={email}>
                {({ copied, copy }) => (
                  <Button size="compact-xs" variant="light" onClick={copy} style={{ flexShrink: 0 }}>
                    {copied ? "Скопировано ✓" : "Скопировать"}
                  </Button>
                )}
              </CopyButton>
            </Group>
            <Text size="xs" c="dimmed">
              Добавьте этот адрес в таблицу как редактора: «Настройки доступа» → вставить адрес → «Редактор».
            </Text>
          </Stack>
        ) : (
          <NotYet checked={checked} />
        )}
      </Fact>
      {project && (
        <Fact label="Проект Google Cloud">
          <Text size="sm" ff="monospace">
            {project}
          </Text>
        </Fact>
      )}
    </>
  );
}

function OpenRouterFacts({ id }: { id: string }) {
  const spending = useAiSpending(id);
  const data = spending.data;
  const key = data?.key;
  if (spending.isPending)
    return (
      <Fact label="Баланс">
        <Skeleton h={18} w={180} />
      </Fact>
    );
  if (spending.error || !data)
    return (
      <Fact label="Баланс">
        <Text size="sm" c="orange">
          Сведения OpenRouter недоступны: {userMessage(spending.error)}
        </Text>
      </Fact>
    );
  return (
    <>
      {data.error && (
        <Fact label="OpenRouter">
          <Alert color="yellow" p={4}>
            <Text size="sm">{data.error}</Text>
          </Alert>
        </Fact>
      )}
      <Fact label="Баланс аккаунта">
        <Text size="sm" fw={600}>
          {data.credits ? formatUsd(data.credits.balance) : "ключ его не видит"}
        </Text>
      </Fact>
      {key && (
        <Fact label="Лимит ключа">
          <Text size="sm">
            {key.limit === null
              ? "без лимита"
              : `${formatUsd(key.limit)}, осталось ${formatUsd(key.limit_remaining)}`}
          </Text>
        </Fact>
      )}
      <Fact label="Расходы за месяц">
        <Text size="sm">
          {formatUsd(key?.usage_monthly ?? data.automations_total)}
          {key ? ` · сегодня ${formatUsd(key.usage_daily)} · всего ${formatUsd(key.usage)}` : ""}
        </Text>
      </Fact>
      {data.automations.length > 0 && (
        <Fact label="По автоматизациям">
          <Stack gap={2}>
            {data.automations.map((a) => (
              <Group key={a.automation_id} gap="xs" wrap="nowrap">
                {a.automation_name ? (
                  <Anchor component={Link} to={`/automations/${a.automation_id}`} size="sm" truncate>
                    {a.automation_name}
                  </Anchor>
                ) : (
                  <Text size="sm" c="dimmed">
                    удалённая автоматизация
                  </Text>
                )}
                <Text size="sm" c="dimmed" style={{ whiteSpace: "nowrap" }}>
                  {formatUsd(a.cost)} · {a.requests} запр.
                </Text>
              </Group>
            ))}
          </Stack>
        </Fact>
      )}
    </>
  );
}
