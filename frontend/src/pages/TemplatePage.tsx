import { Badge, Button, Card, Group, Select, Stack, Text, Title } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { userMessage } from "../api/errors";
import { useBlocks } from "../api/queries/blocks";
import { useGroups } from "../api/queries/groups";
import { useCopyTemplate, useTemplate } from "../api/queries/templates";
import { setSpace, useSpace } from "../app/space";
import { QueryState } from "../components/QueryState";
import { GraphPreview } from "../features/flow-editor/GraphPreview";
import { formatRelative } from "../lib/format";

const NEED_LABEL: Record<string, string> = {
  telegram_bot: "Telegram-бот",
  telegram: "Telegram-бот или аккаунт",
  telegram_user: "Telegram-аккаунт",
  api_key: "API-ключ",
  email: "Почта",
  bitrix24: "Bitrix24",
  notion: "Notion",
  amocrm: "amoCRM",
  yandex_metrika: "Яндекс.Метрика",
  google_service_account: "Google: сервисный аккаунт",
  openrouter: "Ключ OpenRouter (ИИ)",
};

/** Шаблон по ссылке (ТЗ «удобство», этап 6): посмотреть схему и создать свою копию. */
export function TemplatePage() {
  const { token = "" } = useParams();
  const template = useTemplate(token);
  const blocks = useBlocks();
  const groups = useGroups();
  const space = useSpace();
  const [target, setTarget] = useState<string>(space ?? "personal");
  const copy = useCopyTemplate(token);
  const navigate = useNavigate();
  const targets = [
    { value: "personal", label: "Личное" },
    ...(groups.data?.items ?? [])
      .filter((g) => g.is_member !== false && g.my_role !== "viewer")
      .map((g) => ({ value: g.id, label: `Группа «${g.name}»` })),
  ];

  const create = () => {
    const groupId = target === "personal" ? null : target;
    copy.mutate(groupId, {
      onSuccess: (a) => {
        setSpace(groupId);
        notifications.show({ message: "Автоматизация создана. Выберите в блоках свои подключения." });
        navigate(`/automations/${a.id}`);
      },
      onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
    });
  };

  return (
    <Stack maw={960} mx="auto" w="100%">
      <QueryState query={template}>
        {(t) => (
          <Card withBorder p="lg">
            <Stack gap="sm">
              <Text size="xs" c="dimmed">
                Шаблон от {t.author_name || "пользователя AutoFlow"} · обновлён {formatRelative(t.updated_at)}
              </Text>
              <Title order={3}>{t.name}</Title>
              {t.description && <Text size="sm">{t.description}</Text>}
              {t.needs.length > 0 && (
                <Group gap={6}>
                  <Text size="sm">Понадобится:</Text>
                  {t.needs.map((n) => (
                    <Badge key={n} variant="light">
                      {NEED_LABEL[n] ?? n}
                    </Badge>
                  ))}
                </Group>
              )}
              {blocks.data && <GraphPreview graph={t.graph} blocks={blocks.data} height={420} />}
              <Group justify="flex-end" align="flex-end">
                {targets.length > 1 && (
                  <Select
                    label="Куда"
                    data={targets}
                    value={target}
                    onChange={(v) => setTarget(v ?? "personal")}
                    w={260}
                  />
                )}
                <Button onClick={create} loading={copy.isPending}>
                  Создать копию
                </Button>
              </Group>
              <Text size="xs" c="dimmed">
                Копия создаётся выключенной и без подключений автора — выберите свои в блоках и опубликуйте.
              </Text>
            </Stack>
          </Card>
        )}
      </QueryState>
    </Stack>
  );
}
