import {
  ActionIcon,
  AppShell,
  Badge,
  Burger,
  Button,
  Group,
  NavLink,
  ScrollArea,
  Stack,
  Text,
  Tooltip,
  UnstyledButton,
} from "@mantine/core";
import { useDisclosure, useMediaQuery } from "@mantine/hooks";
import { useState } from "react";
import { NavLink as RouterLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { CURRENT } from "../site/changelog";
import { useNewVersionNotice } from "./newVersion";
import { useAdminUsers } from "../api/queries/admin";
import { useLogout, useMe } from "../api/queries/auth";
import { Logo } from "../components/Logo";
import { readStorage, writeStorage } from "../lib/storage";
import { useAppTheme } from "./appThemeContext";
import { useRecentAutomations } from "./recentAutomations";
import { SpaceSwitcher } from "./SpaceSwitcher";
import { useAcceptSuperadmin, useAdminMode, useSetAdminMode } from "./adminMode";
import { notifications } from "@mantine/notifications";
import type { NavItem } from "./theme";
import { Icon } from "../components/Icon";
import { UserAvatar } from "../components/UserAvatar";

type Link = { to: string; label: string; icon: NavItem };

const NAV: Link[] = [
  { to: "/automations", label: "Автоматизации", icon: "automations" },
  { to: "/executions", label: "Запуски", icon: "executions" },
  { to: "/credentials", label: "Подключения", icon: "credentials" },
];
const COLLAPSED_KEY = "af.nav.collapsed";

/** Документация и история версий (на обложку ведёт логотип). */
const SITE_LINKS = [
  { to: "/docs", label: "Документация", icon: "note" },
  { to: "/changelog", label: `Что нового · v${CURRENT.version}`, icon: "sparkle" },
] as const;

export function Layout() {
  useNewVersionNotice();
  const [opened, { toggle, close }] = useDisclosure();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const me = useMe();
  const logout = useLogout();
  const { option } = useAppTheme();
  const recent = useRecentAutomations();
  const isMobile = !!useMediaQuery("(max-width: 48em)");
  const [mini, setMini] = useState(() => readStorage(COLLAPSED_KEY) === "1");
  // «Админка» и счётчик заявок — только во включённом режиме администратора (ТЗ «удобство», п. 2).
  const { on: isAdmin } = useAdminMode();
  const setAdminMode = useSetAdminMode();
  const acceptSuperadmin = useAcceptSuperadmin();
  const pendingCount = useAdminUsers(
    { status: "pending", limit: 1 },
    { enabled: isAdmin, refetchInterval: 60_000 },
  );
  const fullBleed = /^\/automations\/[^/]+$/.test(pathname) || /^\/executions\/[^/]+$/.test(pathname);
  // Узкое меню — только на компьютере; в мобильном «бургере» всегда с подписями.
  const collapsed = mini && !isMobile;

  const onLogout = () => logout.mutate(undefined, { onSettled: () => navigate("/login", { replace: true }) });
  const toggleMini = () => {
    writeStorage(COLLAPSED_KEY, mini ? "0" : "1");
    setMini(!mini);
  };

  const links: Link[] = [
    ...NAV,
    ...(isAdmin ? [{ to: "/admin", label: "Админка", icon: "users" as const }] : []),
    { to: "/settings", label: "Настройки", icon: "settings" },
  ];
  const pending = pendingCount.data?.total ?? 0;
  const badge = (l: Link) =>
    l.to === "/admin" && pending > 0 ? (
      <Badge size="sm" color="red" circle={pending < 10} aria-label="Новых заявок">
        {pending}
      </Badge>
    ) : null;
  const icon = (l: Link) => <Icon name={option.navIcons[l.icon]} size={collapsed ? 22 : 18} />;
  // Без «/automations/…» в подсписке: пункт «Автоматизации» активен только на самом списке.
  const isActive = (l: Link) =>
    l.to === "/automations" ? pathname === "/automations" : pathname.startsWith(l.to);

  return (
    <AppShell
      header={{ height: "calc(56px + env(safe-area-inset-top))" }}
      navbar={{ width: collapsed ? 64 : 230, breakpoint: "sm", collapsed: { mobile: !opened } }}
      footer={{ height: "calc(60px + env(safe-area-inset-bottom))", collapsed: !isMobile || fullBleed }}
      padding={fullBleed ? 0 : "md"}
    >
      <AppShell.Header style={isAdmin ? { borderBottom: "3px solid var(--mantine-color-red-6)" } : undefined}>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" aria-label="Меню" />
            {/* Логотип — на обложку сервиса; сессия остаётся, там будет «Открыть AutoFlow». */}
            <UnstyledButton component={RouterLink} to="/" aria-label="AutoFlow — на главную">
              <Logo />
            </UnstyledButton>
            <SpaceSwitcher />
            {isAdmin && (
              <Tooltip label="Вы видите и правите чужие автоматизации. Нажмите, чтобы выключить." withArrow>
                <Badge
                  color="red"
                  variant="filled"
                  style={{ cursor: "pointer" }}
                  onClick={() => setAdminMode.mutate(false)}
                  rightSection="✕"
                >
                  Режим админа
                </Badge>
              </Tooltip>
            )}
            {me.data?.superadmin_offer && (
              <Button
                size="compact-xs"
                color="yellow"
                loading={acceptSuperadmin.isPending}
                onClick={() =>
                  acceptSuperadmin.mutate(undefined, {
                    onSuccess: () => notifications.show({ message: "Теперь вы главный владелец AutoFlow" }),
                  })
                }
              >
                Принять главное владение
              </Button>
            )}
          </Group>
          <Group gap="sm" wrap="nowrap">
            {me.data && (
              <UnstyledButton component={RouterLink} to="/settings" title="Настройки и профиль">
                <Group gap={8} wrap="nowrap">
                  <Stack gap={0} align="flex-end" visibleFrom="xs">
                    <Text size="sm" fw={500} lh={1.2}>
                      {me.data.name}
                    </Text>
                    {me.data.username && (
                      <Text size="xs" c="dimmed" lh={1.2}>
                        @{me.data.username}
                      </Text>
                    )}
                  </Stack>
                  <UserAvatar user={me.data} size={28} />
                </Group>
              </UnstyledButton>
            )}
            {/* На телефоне шапку занимает переключатель пространства — «Выйти» в меню слева. */}
            <Button
              variant="default"
              size="xs"
              onClick={onLogout}
              loading={logout.isPending}
              visibleFrom="sm"
            >
              Выйти
            </Button>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="xs">
        {me.data && (
          <AppShell.Section hiddenFrom="sm" mb="xs">
            <UnstyledButton component={RouterLink} to="/settings" onClick={close} p={8} w="100%">
              <Group gap="sm" wrap="nowrap">
                <UserAvatar user={me.data} size={36} />
                <div style={{ minWidth: 0 }}>
                  <Text size="sm" fw={600} truncate>
                    {me.data.name}
                  </Text>
                  {me.data.username && (
                    <Text size="xs" c="dimmed" truncate>
                      @{me.data.username}
                    </Text>
                  )}
                </div>
              </Group>
            </UnstyledButton>
            <Button
              variant="subtle"
              color="gray"
              size="xs"
              mt={4}
              onClick={onLogout}
              loading={logout.isPending}
            >
              Выйти
            </Button>
          </AppShell.Section>
        )}
        <AppShell.Section grow component={ScrollArea}>
          {links.map((l) =>
            collapsed ? (
              <Tooltip key={l.to} label={l.label} position="right">
                <NavLink
                  component={RouterLink}
                  to={l.to}
                  label={icon(l)}
                  aria-label={l.label}
                  active={isActive(l)}
                  // 64 px меню минус отступы — иконке 22 px не хватало места с полями NavLink: её срезало справа.
                  px={0}
                  styles={{
                    root: { justifyContent: "center" },
                    body: { flex: "none", overflow: "visible" },
                    label: { display: "flex", justifyContent: "center" },
                  }}
                />
              </Tooltip>
            ) : (
              <div key={l.to}>
                <NavLink
                  component={RouterLink}
                  to={l.to}
                  label={l.label}
                  leftSection={icon(l)}
                  active={isActive(l)}
                  onClick={close}
                  rightSection={badge(l)}
                />
                {l.to === "/automations" && recent.length > 0 && (
                  <Stack gap={0} pl={30} mb={4}>
                    <Text size="xs" c="dimmed" px={8} pt={2}>
                      Недавние
                    </Text>
                    {recent.map((r) => (
                      <Tooltip key={r.id} label={r.name} position="right" openDelay={400}>
                        <NavLink
                          component={RouterLink}
                          to={`/automations/${r.id}`}
                          label={r.name}
                          leftSection={
                            <span
                              aria-label={r.status === "active" ? "включена" : "выключена"}
                              style={{
                                width: 7,
                                height: 7,
                                borderRadius: 999,
                                background:
                                  r.status === "active"
                                    ? "var(--mantine-color-green-6)"
                                    : "var(--mantine-color-gray-5)",
                              }}
                            />
                          }
                          active={pathname === `/automations/${r.id}`}
                          onClick={close}
                          py={4}
                          styles={{ label: { fontSize: "var(--mantine-font-size-xs)" } }}
                          noWrap
                        />
                      </Tooltip>
                    ))}
                  </Stack>
                )}
              </div>
            ),
          )}
        </AppShell.Section>
        {/* Обложка и Docs открыты и вошедшим (ТЗ «удобство», п. 7). */}
        <AppShell.Section mb="xs">
          {SITE_LINKS.map((l) =>
            collapsed ? (
              <Tooltip key={l.to} label={l.label} position="right">
                <NavLink
                  component={RouterLink}
                  to={l.to}
                  label={<Icon name={l.icon} size={18} />}
                  aria-label={l.label}
                  px={8}
                />
              </Tooltip>
            ) : (
              <NavLink
                key={l.to}
                component={RouterLink}
                to={l.to}
                label={l.label}
                leftSection={<Icon name={l.icon} size={16} />}
                onClick={close}
                c="dimmed"
                styles={{ label: { fontSize: "var(--mantine-font-size-sm)" } }}
              />
            ),
          )}
        </AppShell.Section>
        <AppShell.Section visibleFrom="sm">
          <Tooltip label={collapsed ? "Развернуть меню" : "Свернуть меню"} position="right">
            <ActionIcon
              variant="subtle"
              color="gray"
              onClick={toggleMini}
              aria-label={collapsed ? "Развернуть меню" : "Свернуть меню"}
            >
              {collapsed ? "»" : "«"}
            </ActionIcon>
          </Tooltip>
        </AppShell.Section>
      </AppShell.Navbar>

      <AppShell.Main>
        {/* key — новый экран появляется с анимацией (af-page в styles.css). */}
        <div key={pathname} className="af-page">
          <Outlet />
        </div>
      </AppShell.Main>

      {/* На телефоне — нижняя панель вкладок; в редакторе её нет, чтобы не отнимать место. */}
      <AppShell.Footer hiddenFrom="sm" className="af-tabbar">
        <Group h="100%" grow gap={0} wrap="nowrap">
          {links.map((l) => (
            <UnstyledButton
              key={l.to}
              component={RouterLink}
              to={l.to}
              className="af-tabbar__item"
              data-active={isActive(l) || undefined}
              aria-label={l.label}
            >
              <Icon name={option.navIcons[l.icon]} size={22} />
              <Text fz={10} lh={1.2} truncate>
                {l.label}
              </Text>
            </UnstyledButton>
          ))}
        </Group>
      </AppShell.Footer>
    </AppShell>
  );
}
