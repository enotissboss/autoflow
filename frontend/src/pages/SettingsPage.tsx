import {
  Anchor,
  Badge,
  Button,
  Card,
  Divider,
  Group,
  Paper,
  SegmentedControl,
  Skeleton,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
  Tooltip,
  UnstyledButton,
} from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useMe } from "../api/queries/auth";
import { useAutomations } from "../api/queries/automations";
import { useCredentials } from "../api/queries/credentials";
import { useExecutions } from "../api/queries/executions";
import type { UserRole, UserStatus } from "../api/types";
import { useAppTheme } from "../app/appThemeContext";
import { themeOption } from "../app/theme";
import { HotkeyList } from "../components/HotkeyList";
import { DELETE_BLOCK_SKIP_KEY, isConfirmSkipped, resetConfirmSkip } from "../components/skipConfirm";
import { setEditorSettings, useEditorSettings } from "../features/flow-editor/editorSettings";
import { Icon } from "../components/Icon";
import { UserAvatar } from "../components/UserAvatar";

const ROLE_LABEL: Record<UserRole, string> = {
  superadmin: "Главный владелец",
  admin: "Администратор",
  user: "Пользователь",
};
const STATUS_LABEL: Record<UserStatus, string> = {
  active: "Доступ открыт",
  pending: "Ждёт подтверждения",
  blocked: "Заблокирован",
};

type StatQuery = { data?: number; error: unknown };

function Stat({ label, query, to }: { label: string; query: StatQuery; to: string }) {
  return (
    <Paper withBorder px="xs" py={8} radius="md" component={Link} to={to} style={{ textDecoration: "none" }}>
      <Text size="xs" c="dimmed" fw={600} lh={1.25} className="af-stat__label">
        {label}
      </Text>
      {query.data !== undefined ? (
        <Text fz={26} fw={700} lh={1.3} c="var(--mantine-color-text)">
          {query.data}
        </Text>
      ) : query.error != null ? (
        <Tooltip label="Не удалось загрузить">
          <Text fz={26} fw={700} lh={1.3} c="dimmed">
            —
          </Text>
        </Tooltip>
      ) : (
        <Skeleton h={34} w={50} mt={2} />
      )}
    </Paper>
  );
}

function Section({
  title,
  children,
  grow,
  extra,
}: {
  title: string;
  children: ReactNode;
  grow?: boolean;
  /** Элемент справа от заголовка. */
  extra?: ReactNode;
}) {
  return (
    <Card withBorder radius="md" p="md" className={grow ? "af-settings__grow" : undefined}>
      <Group justify="space-between" align="center" gap="sm" mb="sm" wrap="wrap">
        <Title order={5}>{title}</Title>
        {extra}
      </Group>
      {children}
    </Card>
  );
}

/** Поле «Код темы»: верный код открывает сезонную тему до конца сессии. */
function ThemeCodeInput() {
  const { unlock, setThemeId } = useAppTheme();
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = () => {
    if (!code.trim()) return;
    const id = unlock(code);
    if (!id) {
      setError("Такого кода нет");
      return;
    }
    setThemeId(id);
    setCode("");
    setError(null);
    notifications.show({
      color: "green",
      message: `Тема «${themeOption(id).title}» открыта до конца сессии`,
    });
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <Group gap={6} wrap="nowrap" align="flex-start">
        <TextInput
          size="xs"
          w={150}
          placeholder="Код темы"
          aria-label="Код темы"
          value={code}
          error={error}
          onChange={(e) => {
            setCode(e.currentTarget.value);
            setError(null);
          }}
        />
        <Button size="xs" variant="default" className="af-framed-btn" type="submit" disabled={!code.trim()}>
          Открыть
        </Button>
      </Group>
    </form>
  );
}

export function SettingsPage() {
  const me = useMe();
  const { themeId, setThemeId, available, inSeason } = useAppTheme();
  const editor = useEditorSettings();
  // Счётчики — из total списков, по одной записи на запрос.
  const automations = useAutomations({ limit: 1 });
  const active = useAutomations({ limit: 1, status: "active" });
  const credentials = useCredentials();
  const executions = useExecutions({ limit: 1 });
  const failed = useExecutions({ limit: 1, status: "failed" });
  const user = me.data;
  const [deleteSkipped, setDeleteSkipped] = useState(() => isConfirmSkipped(DELETE_BLOCK_SKIP_KEY));

  const resetConfirms = () => {
    resetConfirmSkip(DELETE_BLOCK_SKIP_KEY);
    setDeleteSkipped(false);
    notifications.show({ color: "green", message: "Удаление блоков снова спрашивает подтверждение" });
  };

  return (
    <>
      <Title order={2} mb="sm">
        Настройки
      </Title>
      <div className="af-settings">
        <div className="af-settings__col">
          <Section title="Профиль">
            {user ? (
              <Group gap="md" wrap="nowrap" align="flex-start">
                <UserAvatar user={user} size={56} />
                <Stack gap={2} miw={0}>
                  <Group gap="xs" wrap="wrap">
                    <Text fz="lg" fw={700}>
                      {user.name}
                    </Text>
                    {user.username && (
                      <Anchor
                        href={`https://t.me/${user.username}`}
                        target="_blank"
                        rel="noreferrer"
                        size="sm"
                      >
                        @{user.username}
                      </Anchor>
                    )}
                  </Group>
                  <Group gap="xs">
                    <Badge variant="light">{ROLE_LABEL[user.role] ?? user.role}</Badge>
                    <Badge variant="light" color={user.status === "active" ? "green" : "yellow"}>
                      {STATUS_LABEL[user.status] ?? user.status}
                    </Badge>
                  </Group>
                  <Text size="xs" c="dimmed">
                    Telegram ID {user.telegram_id}. Имя и username берутся из Telegram.
                  </Text>
                </Stack>
              </Group>
            ) : (
              <Skeleton h={56} />
            )}
          </Section>

          <Section title="Мои результаты">
            <div className="af-stats">
              <Stat
                label="Автоматизации"
                query={{ data: automations.data?.total, error: automations.error }}
                to="/automations"
              />
              <Stat
                label="Включены"
                query={{ data: active.data?.total, error: active.error }}
                to="/automations"
              />
              <Stat
                label="Подключения"
                query={{ data: credentials.data?.length, error: credentials.error }}
                to="/credentials"
              />
              <Stat
                label="Запуски"
                query={{ data: executions.data?.total, error: executions.error }}
                to="/executions"
              />
              <Stat
                label="С ошибкой"
                query={{ data: failed.data?.total, error: failed.error }}
                to="/executions"
              />
            </div>
          </Section>

          <Section title="Оформление" grow extra={<ThemeCodeInput />}>
            <div className="af-theme-grid">
              {available.map((t) => {
                const selected = t.id === themeId;
                return (
                  <Tooltip key={t.id} label={t.description} openDelay={300}>
                    <UnstyledButton
                      onClick={() => setThemeId(t.id)}
                      aria-pressed={selected}
                      className="af-theme-card"
                      data-selected={selected || undefined}
                    >
                      <div
                        className="af-theme-card__preview"
                        style={{ background: t.swatches[0] }}
                        aria-hidden="true"
                      >
                        <div className="af-theme-card__panel" style={{ background: t.swatches[1] }} />
                        <div className="af-theme-card__node" style={{ borderTopColor: t.swatches[2] }} />
                        <div className="af-theme-card__button" style={{ background: t.swatches[2] }} />
                        {t.decor && <Icon name={t.decor} size={16} className="af-theme-card__decor" />}
                      </div>
                      <Group justify="space-between" mt={6} wrap="nowrap" gap={4}>
                        <Text fw={600} size="sm" truncate>
                          {t.title}
                        </Text>
                        {selected && <Icon name="check" size={16} title="Выбрана" className="af-accent" />}
                      </Group>
                      {t.seasonal && (
                        <Badge size="xs" variant="light" mt={4}>
                          {inSeason(t.id) ? "сезонная" : "по коду"}
                        </Badge>
                      )}
                    </UnstyledButton>
                  </Tooltip>
                );
              })}
            </div>
            <Text size="xs" c="dimmed" mt={6}>
              Тема хранится в этом браузере. Праздничные темы включаются сами в свой сезон.
            </Text>
          </Section>
        </div>

        <Section title="Настройки редактора" grow>
          <Stack gap={10}>
            <Switch
              label="Привязка к сетке"
              description="Блоки встают ровно по клеткам"
              checked={editor.snapToGrid}
              onChange={(e) => setEditorSettings({ snapToGrid: e.currentTarget.checked })}
            />
            <Switch
              label="Мини-карта"
              description="Обзор схемы в углу холста (на телефоне скрыта)"
              checked={editor.minimap}
              onChange={(e) => setEditorSettings({ minimap: e.currentTarget.checked })}
            />
            <div>
              <Text size="sm" mb={4}>
                Связи между блоками
              </Text>
              <SegmentedControl
                size="xs"
                value={editor.edgeStyle}
                onChange={(v) => setEditorSettings({ edgeStyle: v as "smooth" | "step" })}
                data={[
                  { value: "smooth", label: "Плавные" },
                  { value: "step", label: "Ломаные" },
                ]}
              />
            </div>
            <Switch
              label="Подсказки горячих клавиш"
              description="Клавиши в подсказках кнопок и шпаргалка в редакторе"
              checked={editor.hotkeyHints}
              onChange={(e) => setEditorSettings({ hotkeyHints: e.currentTarget.checked })}
            />
            <Switch
              label="Показать как код"
              description="Данные из прошлых блоков — строкой {{ n1.… }}, как они хранятся"
              checked={editor.templatesAsCode}
              onChange={(e) => setEditorSettings({ templatesAsCode: e.currentTarget.checked })}
            />
            <Group justify="space-between" align="center" wrap="nowrap" gap="sm">
              <div style={{ minWidth: 0 }}>
                <Text size="sm">Подтверждение удаления блоков</Text>
                <Text size="xs" c="dimmed">
                  {deleteSkipped ? "Сейчас не спрашивается (галочка «30 минут»)" : "Спрашивается"}
                </Text>
              </div>
              <Button
                size="compact-sm"
                variant="default"
                className="af-framed-btn"
                onClick={resetConfirms}
                disabled={!deleteSkipped}
              >
                Вернуть вопрос
              </Button>
            </Group>
            <Divider label="Горячие клавиши" labelPosition="left" />
            <HotkeyList />
          </Stack>
        </Section>
      </div>
    </>
  );
}
