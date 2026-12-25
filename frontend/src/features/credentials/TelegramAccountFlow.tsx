import { Alert, Anchor, Button, Group, List, NumberInput, PasswordInput, Stack, Text, TextInput } from "@mantine/core";
import { useState } from "react";
import { fieldErrors, isApiError, userMessage } from "../../api/errors";
import { useTelegramAccountLogin } from "../../api/queries/credentials";
import type { Credential } from "../../api/types";

type Props = {
  onBack?: () => void;
  onCancel: () => void;
  onDone: (c: Credential) => void;
};

type Stage =
  | { kind: "form" }
  | { kind: "code"; loginId: string }
  | { kind: "password"; loginId: string; hint: string | null }
  | { kind: "done"; credential: Credential };

const MY_TELEGRAM = "https://my.telegram.org/apps";

/**
 * Подключение аккаунта Telegram (юзербота): api_id и api_hash с my.telegram.org и номер →
 * код из Telegram → пароль двухэтапной проверки, если он есть. Секретов сайт не показывает.
 */
export function TelegramAccountFlow({ onBack, onCancel, onDone }: Props) {
  const login = useTelegramAccountLogin();
  const [stage, setStage] = useState<Stage>({ kind: "form" });
  const [apiId, setApiId] = useState<number | "">("");
  const [apiHash, setApiHash] = useState("");
  const [phone, setPhone] = useState("");
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");

  const pending = login.start.isPending || login.code.isPending || login.password.isPending;
  const active = stage.kind === "form" ? login.start : stage.kind === "code" ? login.code : login.password;
  const errors = fieldErrors(active.error);
  const common = (() => {
    const e = active.error;
    if (!e) return null;
    if (Object.keys(errors).length) return null;
    if (isApiError(e) && e.status === 503) return "Telegram сейчас не отвечает — попробуйте через минуту.";
    return userMessage(e);
  })();

  const next = (step: { login_id: string; step: string; hint?: string | null; credential?: Credential | null }) => {
    if (step.step === "done" && step.credential) setStage({ kind: "done", credential: step.credential });
    else if (step.step === "password") setStage({ kind: "password", loginId: step.login_id, hint: step.hint ?? null });
    else setStage({ kind: "code", loginId: step.login_id });
  };

  const sendCode = async () => {
    if (apiId === "" || !apiHash.trim() || !phone.trim()) return;
    try {
      next(await login.start.mutateAsync({ api_id: Number(apiId), api_hash: apiHash.trim(), phone, name: name.trim() }));
    } catch {
      // Ошибка показана под полями.
    }
  };
  const sendSecret = async () => {
    if (stage.kind !== "code" && stage.kind !== "password") return;
    try {
      next(
        stage.kind === "code"
          ? await login.code.mutateAsync({ loginId: stage.loginId, code: code.trim() })
          : await login.password.mutateAsync({ loginId: stage.loginId, password }),
      );
    } catch {
      // Ошибка показана под полем.
    }
  };
  const cancel = () => {
    if (stage.kind === "code" || stage.kind === "password") void login.cancel(stage.loginId);
    onCancel();
  };

  if (stage.kind === "done")
    return (
      <Stack gap="md">
        <Alert color="green" title="✅ Аккаунт подключён">
          <Text size="sm">Подключение «{stage.credential.name}» сохранено. Его можно выбрать в блоках Telegram.</Text>
        </Alert>
        <Text size="xs" c="dimmed">
          💡 Сеанс «AutoFlow» виден в Telegram → Настройки → Устройства. Завершите его там — и подключение перестанет
          работать.
        </Text>
        <Group justify="flex-end">
          <Button onClick={() => onDone(stage.credential)}>Готово</Button>
        </Group>
      </Stack>
    );

  return (
    <Stack gap="sm">
      <Text fw={600}>Telegram-аккаунт</Text>
      {stage.kind === "form" ? (
        <>
          <Alert color="yellow" p="xs">
            <Text size="sm">
              Автоматизации будут писать от вашего имени и видеть все ваши чаты. За спам и массовые рассылки Telegram
              блокирует сам аккаунт. Кнопки под сообщениями и реакции как триггер есть только у бота.
            </Text>
          </Alert>
          <List type="ordered" size="sm" spacing={4}>
            <List.Item>
              Войдите на{" "}
              <Anchor href={MY_TELEGRAM} target="_blank" rel="noopener noreferrer">
                my.telegram.org ↗
              </Anchor>{" "}
              по номеру телефона.
            </List.Item>
            <List.Item>«API development tools» → создайте приложение (название любое).</List.Item>
            <List.Item>Скопируйте сюда api_id и api_hash.</List.Item>
          </List>
          <Group grow align="flex-start">
            <NumberInput
              label="api_id"
              placeholder="1234567"
              value={apiId}
              onChange={(v) => setApiId(typeof v === "number" ? v : "")}
              hideControls
              allowDecimal={false}
              allowNegative={false}
              error={errors.api_id}
            />
            <PasswordInput
              label="api_hash"
              placeholder="32 символа"
              value={apiHash}
              onChange={(e) => setApiHash(e.currentTarget.value)}
              autoComplete="off"
              error={errors.api_hash}
            />
          </Group>
          <TextInput
            label="Номер телефона аккаунта"
            placeholder="+7 999 123-45-67"
            value={phone}
            onChange={(e) => setPhone(e.currentTarget.value)}
            autoComplete="off"
            inputMode="tel"
            error={errors.phone}
          />
          <TextInput
            label="Название (видите только вы)"
            description="Если не заполнять — назовём по @username аккаунта"
            value={name}
            onChange={(e) => setName(e.currentTarget.value)}
            maxLength={200}
          />
        </>
      ) : stage.kind === "code" ? (
        <>
          <Text size="sm">
            Telegram прислал код в приложение (сообщение от «Telegram») или по SMS. Введите его здесь — не пересылайте
            код никому, иначе Telegram отменит вход.
          </Text>
          <TextInput
            label="Код из Telegram"
            placeholder="12345"
            value={code}
            onChange={(e) => setCode(e.currentTarget.value)}
            autoComplete="one-time-code"
            inputMode="numeric"
            error={errors.code}
            data-autofocus
          />
        </>
      ) : (
        <>
          <Text size="sm">У аккаунта включена двухэтапная проверка: введите облачный пароль. Мы его не сохраняем.</Text>
          <PasswordInput
            label="Облачный пароль"
            description={stage.hint ? `Подсказка: ${stage.hint}` : undefined}
            value={password}
            onChange={(e) => setPassword(e.currentTarget.value)}
            autoComplete="current-password"
            error={errors.password}
            data-autofocus
          />
        </>
      )}
      {common && (
        <Alert color="red" p="xs" role="alert">
          <Text size="sm">{common}</Text>
        </Alert>
      )}
      <Text size="xs" c="dimmed">
        Сеанс хранится на сервере в зашифрованном виде и никому не показывается.
      </Text>
      <Group justify="space-between">
        {onBack && stage.kind === "form" ? (
          <Button variant="subtle" onClick={onBack}>
            ← Другой тип
          </Button>
        ) : (
          <span />
        )}
        <Group gap="xs">
          <Button variant="default" onClick={cancel}>
            Отмена
          </Button>
          {stage.kind === "form" ? (
            <Button onClick={sendCode} loading={pending} disabled={apiId === "" || !apiHash.trim() || !phone.trim()}>
              Получить код
            </Button>
          ) : (
            <Button
              onClick={sendSecret}
              loading={pending}
              disabled={stage.kind === "code" ? !code.trim() : !password}
            >
              Войти
            </Button>
          )}
        </Group>
      </Group>
    </Stack>
  );
}
