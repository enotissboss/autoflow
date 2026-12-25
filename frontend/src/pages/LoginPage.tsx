import {
  Alert,
  Anchor,
  Button,
  Card,
  Center,
  Group,
  Loader,
  Stack,
  Text,
  UnstyledButton,
} from "@mantine/core";
import { useMediaQuery } from "@mantine/hooks";
import { QRCodeSVG } from "qrcode.react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, type Location } from "react-router-dom";
import { isApiError, userMessage } from "../api/errors";
import { usePollTelegramLogin, useStartTelegramLogin } from "../api/queries/auth";
import { pathForUser } from "../app/paths";
import { Logo } from "../components/Logo";
import { telegramAppLink } from "../lib/telegramLink";

const POLL_MS = 2000;

type State =
  | { kind: "idle" }
  | { kind: "waiting"; token: string; link: string; expiresAt: number }
  | { kind: "expired" }
  | { kind: "error"; error: unknown };

export function LoginPage() {
  const navigate = useNavigate();
  // Пришли по ссылке (шаблон, приглашение) — после входа вернуться туда.
  const from = (useLocation().state as { from?: Location } | null)?.from;
  const back = from && from.pathname !== "/login" ? `${from.pathname}${from.search}` : null;
  const start = useStartTelegramLogin();
  const poll = usePollTelegramLogin();
  const [state, setState] = useState<State>({ kind: "idle" });
  const isDesktop = useMediaQuery("(min-width: 48em)");
  const timer = useRef<ReturnType<typeof setTimeout>>();

  const begin = useCallback(async () => {
    try {
      const res = await start.mutateAsync();
      // Сразу в приложение Telegram, без лишней вкладки «Launch @bot»: tg:// страницу не уводит.
      // Нет приложения — остаются QR-код и ссылка «открыть в браузере».
      const app = telegramAppLink(res.bot_link);
      if (app) window.location.href = app;
      setState({
        kind: "waiting",
        token: res.token,
        link: res.bot_link,
        expiresAt: Date.now() + res.expires_in * 1000,
      });
    } catch (e) {
      setState({ kind: "error", error: e });
    }
  }, [start]);

  const { mutateAsync: pollOnce } = poll;
  const waitingToken = state.kind === "waiting" ? state.token : null;
  const expiresAt = state.kind === "waiting" ? state.expiresAt : 0;

  useEffect(() => {
    if (!waitingToken) return;
    let cancelled = false;
    const tick = async (delay: number) => {
      timer.current = setTimeout(async () => {
        if (cancelled) return;
        if (Date.now() > expiresAt) return setState({ kind: "expired" });
        try {
          const res = await pollOnce(waitingToken);
          if (cancelled) return;
          if (res.status === "confirmed" && res.user)
            return navigate(back && res.user.status === "active" ? back : pathForUser(res.user), {
              replace: true,
            });
          if (res.status === "expired") return setState({ kind: "expired" });
          tick(POLL_MS);
        } catch (e) {
          if (cancelled) return;
          if (isApiError(e) && e.status === 429) return tick((e.retryAfter ?? 5) * 1000);
          setState({ kind: "error", error: e });
        }
      }, delay);
    };
    tick(POLL_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer.current);
    };
  }, [waitingToken, expiresAt, pollOnce, navigate, back]);

  return (
    <Center mih="100vh" p="md" className="af-blueprint">
      <Card withBorder shadow="sm" radius="md" p="xl" maw={420} w="100%">
        <Stack gap="md">
          <UnstyledButton component={Link} to="/" aria-label="AutoFlow — на главную" w="fit-content">
            <Logo size={40} textSize="xl" />
          </UnstyledButton>

          {state.kind === "waiting" ? (
            <>
              <Text>
                Откройте бота в Telegram, нажмите <b>«Start»</b>, а затем <b>«Это я, войти»</b>. Эта страница
                сама продолжит вход.
              </Text>
              {isDesktop && (
                <Center>
                  <QRCodeSVG value={state.link} size={180} aria-label="QR-код для входа" />
                </Center>
              )}
              <Group gap="xs">
                <Loader size="xs" />
                <Text size="sm" c="dimmed">
                  Ждём подтверждения в боте…
                </Text>
              </Group>
              {/* На телефоне QR не нужен — главная кнопка крупная, во всю ширину. */}
              <Stack gap="xs" hiddenFrom="sm">
                <Button
                  component="a"
                  href={telegramAppLink(state.link) ?? state.link}
                  size="lg"
                  fullWidth
                  color="#229ED9"
                >
                  Открыть Telegram
                </Button>
                <Button variant="subtle" onClick={() => setState({ kind: "idle" })}>
                  Отмена
                </Button>
              </Stack>
              <Group visibleFrom="sm">
                <Button component="a" href={telegramAppLink(state.link) ?? state.link}>
                  Открыть бота
                </Button>
                <Button variant="subtle" onClick={() => setState({ kind: "idle" })}>
                  Отмена
                </Button>
              </Group>
              <Text size="xs" c="dimmed">
                Нет приложения Telegram?{" "}
                <Anchor size="xs" href={state.link} target="_blank" rel="noreferrer">
                  Открыть в браузере
                </Anchor>
              </Text>
            </>
          ) : (
            <>
              <Text c="dimmed">Вход выполняется через Telegram-бота. Пароль не нужен.</Text>
              {state.kind === "expired" && (
                <Alert color="yellow">Время на вход истекло. Начните заново.</Alert>
              )}
              {state.kind === "error" && (
                <Alert color="red" role="alert">
                  {userMessage(state.error)}
                </Alert>
              )}
              <Button
                size={isDesktop ? "md" : "lg"}
                fullWidth={!isDesktop}
                onClick={begin}
                loading={start.isPending}
                color="#229ED9"
              >
                {state.kind === "idle" ? "Войти через Telegram" : "Начать заново"}
              </Button>
              <Text size="xs" c="dimmed">
                Если Telegram не открылся, нажмите кнопку ещё раз или{" "}
                <Anchor size="xs" href="https://telegram.org/apps" target="_blank" rel="noreferrer">
                  установите Telegram
                </Anchor>
                .
              </Text>
            </>
          )}
        </Stack>
      </Card>
    </Center>
  );
}
