import {
  Alert,
  Anchor,
  Button,
  Code,
  Group,
  PasswordInput,
  Select,
  Stack,
  Text,
  TextInput,
  ThemeIcon,
  UnstyledButton,
} from "@mantine/core";
import { CopyButton } from "../../components/CopyButton";
import { useRef, useState, type DragEvent } from "react";
import { fieldErrors, isApiError, userMessage } from "../../api/errors";
import { useCreateCredential, useRenameCredential, useTestCredential } from "../../api/queries/credentials";
import type { Credential, CredentialType } from "../../api/types";
import { CredentialForm } from "./CredentialForm";
import { TelegramAccountFlow } from "./TelegramAccountFlow";
import {
  botUsername,
  GUIDES,
  humanCheckResult,
  parseServiceAccountKey,
  SHEETS_URL,
  type CheckResult,
  type CredentialGuide,
  type GuideField,
} from "./guides";

type Props = {
  types: CredentialType[];
  initialType?: string | null;
  onCancel: () => void;
  /** Подключение сохранено и человек нажал «Готово». */
  onDone: (c: Credential) => void;
};

/** Тип подключения с мастером: поля мастера есть в data_schema типа. */
function guideOf(t: CredentialType | undefined): CredentialGuide | null {
  const g = t ? GUIDES[t.type] : undefined;
  const props = (t?.data_schema as { properties?: Record<string, unknown> } | undefined)?.properties;
  if (!g || !props) return null;
  const names = g.input === "fields" ? (g.fields ?? []).map((f) => f.name) : [g.field];
  return names.every((n) => n in props) ? g : null;
}

/**
 * Новое подключение: выбор типа → короткие шаги с прямыми ссылками → вставка токена/ключа/файла →
 * проверка и понятный результат («Бот @shop_bot найден», email сервисного аккаунта Google).
 */
export function CredentialWizard({ types, initialType, onCancel, onDone }: Props) {
  const [type, setType] = useState<string | null>(
    types.find((t) => t.type === initialType)?.type ?? (types.length === 1 ? types[0].type : null),
  );
  const def = types.find((t) => t.type === type);

  if (!def)
    return (
      <Stack gap="sm">
        <Text size="sm">Что подключаем?</Text>
        {types.map((t) => (
          <UnstyledButton key={t.type} className="af-wizard-type" onClick={() => setType(t.type)}>
            <Text fw={600}>{t.title}</Text>
            <Text size="xs" c="dimmed" lineClamp={2}>
              {t.description}
            </Text>
          </UnstyledButton>
        ))}
        <Group justify="flex-end">
          <Button variant="default" onClick={onCancel}>
            Отмена
          </Button>
        </Group>
      </Stack>
    );

  // Аккаунт Telegram подключается входом по коду, а не вставкой секрета.
  if (def.login)
    return (
      <TelegramAccountFlow
        onBack={!initialType && types.length > 1 ? () => setType(null) : undefined}
        onCancel={onCancel}
        onDone={onDone}
      />
    );
  const guide = guideOf(def);
  // Тип без мастера — прежняя форма по data_schema.
  if (!guide)
    return <CredentialForm types={[def]} initialType={def.type} onCancel={onCancel} onCreated={onDone} />;
  return (
    <GuideFlow
      key={def.type}
      def={def}
      guide={guide}
      onBack={!initialType && types.length > 1 ? () => setType(null) : undefined}
      onCancel={onCancel}
      onDone={onDone}
    />
  );
}

type FlowProps = {
  def: CredentialType;
  guide: CredentialGuide;
  onBack?: () => void;
  onCancel: () => void;
  onDone: (c: Credential) => void;
};

function GuideFlow({ def, guide, onBack, onCancel, onDone }: FlowProps) {
  const create = useCreateCredential();
  const test = useTestCredential();
  const rename = useRenameCredential();
  const inputStep = guide.steps.length;
  const [active, setActive] = useState(0);
  const [secret, setSecret] = useState("");
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries((guide.fields ?? []).map((f) => [f.name, f.default ?? ""])),
  );
  const visible = (guide.fields ?? []).filter(
    (f) => !f.showIf || Object.entries(f.showIf).every(([k, allowed]) => allowed.includes(values[k] ?? "")),
  );
  const [fileInfo, setFileInfo] = useState<{ name: string; email?: string; error?: string } | null>(null);
  const [name, setName] = useState(guide.defaultName);
  const [nameTouched, setNameTouched] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [result, setResult] = useState<{ credential: Credential; check: CheckResult } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const readFile = (file: File | undefined) => {
    if (!file) return;
    file.text().then((text) => {
      const parsed = parseServiceAccountKey(text);
      if ("error" in parsed) {
        setSecret("");
        setFileInfo({ name: file.name, error: parsed.error });
      } else {
        setSecret(text);
        setFileInfo({ name: file.name, email: parsed.email });
      }
    });
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    readFile(e.dataTransfer.files[0]);
  };

  const dataErrors = fieldErrors(create.error, ["body", "data"]);
  const serverError = (() => {
    const e = create.error;
    if (!e) return null;
    // У мастера с полями ошибки поля — под самим полем.
    if (guide.input === "fields" && visible.some((f) => dataErrors[f.name])) return null;
    const msg = dataErrors[guide.field] ?? fieldErrors(e, ["body"]).data;
    if (msg) return msg;
    if (isApiError(e) && e.status === 503) return "Сервис сейчас не отвечает — попробуйте через минуту.";
    return userMessage(e);
  })();

  const save = async () => {
    setLocalError(null);
    let data: Record<string, unknown> = { [guide.field]: secret.trim() };
    if (guide.input === "fields") {
      const empty = visible.find((f) => !f.optional && !(values[f.name] ?? "").trim());
      if (empty) return setLocalError(`Заполните поле «${empty.label}»`);
      data = Object.fromEntries(
        visible.map((f) => [f.name, f.kind === "number" ? Number(values[f.name]) : (values[f.name] ?? "").trim()]),
      );
    } else if (!secret.trim())
      return setLocalError(guide.input === "file" ? "Добавьте файл ключа" : "Вставьте значение");
    let credential: Credential;
    try {
      credential = await create.mutateAsync({
        type: def.type,
        name: name.trim() || guide.defaultName,
        data,
      });
    } catch {
      return;
    }
    let check: CheckResult = { ok: true, title: "Подключение сохранено" };
    try {
      const r = await test.mutateAsync(credential.id);
      check = humanCheckResult(def.type, r.ok, r.message);
      // Бота удобнее узнавать по @username, если имя не меняли.
      const username = def.type === "telegram_bot" ? botUsername(r.message) : null;
      if (username && !nameTouched) {
        credential = await rename.mutateAsync({ id: credential.id, name: username }).catch(() => credential);
      }
    } catch {
      // Ключ уже проверен при сохранении — без повторной проверки просто показываем «сохранено».
    }
    setResult({ credential, check });
  };

  if (result)
    return <ResultView type={def.type} guide={guide} {...result} onDone={() => onDone(result.credential)} />;

  return (
    <Stack gap="sm">
      <Group justify="space-between" wrap="nowrap">
        <Text fw={600}>{def.title}</Text>
        {active < inputStep && (
          <Anchor component="button" type="button" size="xs" onClick={() => setActive(inputStep)}>
            Уже есть {guide.input === "file" ? "файл ключа" : guide.inputLabel.toLowerCase()}? Сразу к вставке
          </Anchor>
        )}
      </Group>
      <ol className="af-wizard-steps">
        {guide.steps.map((s, i) => (
          <li key={s.title} data-state={i < active ? "done" : i === active ? "active" : "todo"}>
            <UnstyledButton className="af-wizard-step__head" onClick={() => setActive(i)}>
              <ThemeIcon size={22} radius="xl" variant={i < active ? "filled" : "light"}>
                <Text size="xs" fw={700}>
                  {i < active ? "✓" : i + 1}
                </Text>
              </ThemeIcon>
              <Text size="sm" fw={i === active ? 600 : 400}>
                {s.title}
              </Text>
            </UnstyledButton>
            {i === active && (
              <Stack gap={6} className="af-wizard-step__body">
                {s.text && (
                  <Text size="sm" c="dimmed">
                    {s.text}
                  </Text>
                )}
                {s.copy && (
                  <Group gap="xs">
                    <Code fz="sm">{s.copy}</Code>
                    <CopyButton value={s.copy}>
                      {({ copied, copy }) => (
                        <Button size="compact-xs" variant="light" onClick={copy}>
                          {copied ? "Скопировано" : "Скопировать"}
                        </Button>
                      )}
                    </CopyButton>
                  </Group>
                )}
                <Group gap="xs">
                  {s.link && (
                    <Button
                      component="a"
                      href={s.link.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      size="xs"
                    >
                      {s.link.label} ↗
                    </Button>
                  )}
                  <Button size="xs" variant={s.link ? "default" : "filled"} onClick={() => setActive(i + 1)}>
                    Готово, дальше
                  </Button>
                </Group>
              </Stack>
            )}
          </li>
        ))}
        <li data-state={active === inputStep ? "active" : "todo"}>
          <UnstyledButton className="af-wizard-step__head" onClick={() => setActive(inputStep)}>
            <ThemeIcon size={22} radius="xl" variant="light">
              <Text size="xs" fw={700}>
                {inputStep + 1}
              </Text>
            </ThemeIcon>
            <Text size="sm" fw={active === inputStep ? 600 : 400}>
              {guide.input === "file"
                ? "Перетащите скачанный файл сюда"
                : guide.input === "fields"
                  ? `Заполните: ${guide.inputLabel.toLowerCase()}`
                : `Вставьте ${guide.inputLabel.toLowerCase()}`}
            </Text>
          </UnstyledButton>
          {active === inputStep && (
            <Stack gap="sm" className="af-wizard-step__body">
              {guide.input === "fields" ? (
                <Stack gap="xs">
                  {visible.map((f, i) => (
                    <GuideInput
                      key={f.name}
                      field={f}
                      value={values[f.name] ?? ""}
                      error={dataErrors[f.name]}
                      autoFocus={i === 0}
                      onChange={(v) => setValues((s) => ({ ...s, [f.name]: v }))}
                    />
                  ))}
                </Stack>
              ) : guide.input === "file" ? (
                <div
                  className="af-dropzone"
                  data-error={fileInfo?.error ? true : undefined}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={onDrop}
                  onClick={() => fileInput.current?.click()}
                  role="button"
                  tabIndex={0}
                  aria-label={guide.inputLabel}
                  onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && fileInput.current?.click()}
                >
                  <input
                    ref={fileInput}
                    type="file"
                    accept=".json,application/json"
                    hidden
                    data-testid="key-file"
                    onChange={(e) => readFile(e.currentTarget.files?.[0])}
                  />
                  {fileInfo ? (
                    <Stack gap={2} align="center">
                      <Text size="sm" fw={600}>
                        📄 {fileInfo.name}
                      </Text>
                      {fileInfo.email && (
                        <Text size="xs" c="dimmed">
                          Сервисный аккаунт: {fileInfo.email}
                        </Text>
                      )}
                      <Text size="xs" c="dimmed">
                        Нажмите, чтобы выбрать другой файл
                      </Text>
                    </Stack>
                  ) : (
                    <Stack gap={2} align="center">
                      <Text size="sm">Перетащите файл .json сюда</Text>
                      <Text size="xs" c="dimmed">
                        или нажмите, чтобы выбрать его на компьютере
                      </Text>
                    </Stack>
                  )}
                </div>
              ) : (
                <PasswordInput
                  label={guide.inputLabel}
                  placeholder={guide.inputPlaceholder}
                  value={secret}
                  onChange={(e) => setSecret(e.currentTarget.value)}
                  autoComplete="off"
                  data-autofocus
                />
              )}
              {(fileInfo?.error ?? localError ?? serverError) && (
                <Alert color="red" p="xs" role="alert">
                  <Text size="sm">{fileInfo?.error ?? localError ?? serverError}</Text>
                </Alert>
              )}
              <TextInput
                label="Название (видите только вы)"
                value={name}
                onChange={(e) => {
                  setName(e.currentTarget.value);
                  setNameTouched(true);
                }}
                maxLength={200}
                description={
                  def.type === "telegram_bot" && !nameTouched
                    ? "Если не менять — назовём по @username бота"
                    : undefined
                }
              />
              <Text size="xs" c="dimmed">
                Секрет хранится на сервере в зашифрованном виде и после сохранения больше не показывается.
              </Text>
            </Stack>
          )}
        </li>
      </ol>
      {guide.tip && (
        <Text size="xs" c="dimmed">
          💡 {guide.tip}
        </Text>
      )}
      <Group justify="space-between">
        {onBack ? (
          <Button variant="subtle" onClick={onBack}>
            ← Другой тип
          </Button>
        ) : (
          <span />
        )}
        <Group gap="xs">
          <Button variant="default" onClick={onCancel}>
            Отмена
          </Button>
          {active === inputStep && (
            <Button onClick={save} loading={create.isPending || test.isPending || rename.isPending}>
              Проверить и сохранить
            </Button>
          )}
        </Group>
      </Group>
    </Stack>
  );
}

/** Поле мастера с несколькими полями. */
function GuideInput({
  field,
  value,
  error,
  autoFocus,
  onChange,
}: {
  field: GuideField;
  value: string;
  error?: string;
  autoFocus?: boolean;
  onChange: (value: string) => void;
}) {
  const common = {
    label: field.label,
    description: field.description,
    placeholder: field.placeholder,
    error,
    required: !field.optional,
    "data-autofocus": autoFocus || undefined,
  };
  if (field.kind === "select")
    return (
      <Select
        {...common}
        data={field.options ?? []}
        value={value || null}
        onChange={(v) => onChange(v ?? "")}
        allowDeselect={false}
        comboboxProps={{ withinPortal: true }}
      />
    );
  if (field.kind === "password")
    return <PasswordInput {...common} value={value} onChange={(e) => onChange(e.currentTarget.value)} autoComplete="off" />;
  return (
    <TextInput
      {...common}
      value={value}
      inputMode={field.kind === "number" ? "numeric" : undefined}
      onChange={(e) => onChange(e.currentTarget.value)}
      autoComplete="off"
    />
  );
}

function ResultView({
  type,
  guide,
  credential,
  check,
  onDone,
}: {
  type: string;
  guide: CredentialGuide;
  credential: Credential;
  check: CheckResult;
  onDone: () => void;
}) {
  return (
    <Stack gap="md">
      <Alert color={check.ok ? "green" : "orange"} title={`${check.ok ? "✅" : "⚠️"} ${check.title}`}>
        <Stack gap={4}>
          {check.detail && <Text size="sm">{check.detail}</Text>}
          <Text size="sm">Подключение «{credential.name}» сохранено.</Text>
        </Stack>
      </Alert>
      {type === "google_service_account" && check.email && (
        <Stack gap="xs">
          <Text fw={600}>Последний шаг: дайте этому адресу доступ к таблице</Text>
          <Group gap="xs" wrap="nowrap" className="af-big-email">
            <Text fz="lg" fw={600} ff="monospace" style={{ wordBreak: "break-all" }}>
              {check.email}
            </Text>
            <CopyButton value={check.email}>
              {({ copied, copy }) => (
                <Button size="xs" onClick={copy} style={{ flexShrink: 0 }}>
                  {copied ? "Скопировано ✓" : "Скопировать"}
                </Button>
              )}
            </CopyButton>
          </Group>
          <Text size="sm" c="dimmed">
            Откройте свою таблицу → «Настройки доступа» → вставьте этот адрес → роль «Редактор» → «Отправить».
            Так нужно сделать для каждой таблицы, с которой будет работать автоматизация.
          </Text>
          <Button
            component="a"
            href={SHEETS_URL}
            target="_blank"
            rel="noopener noreferrer"
            variant="light"
            w="fit-content"
          >
            Открыть Google Таблицы ↗
          </Button>
        </Stack>
      )}
      {guide.tip && type === "telegram_bot" && (
        <Text size="xs" c="dimmed">
          💡 {guide.tip}
        </Text>
      )}
      <Group justify="flex-end">
        <Button onClick={onDone}>Готово</Button>
      </Group>
    </Stack>
  );
}
