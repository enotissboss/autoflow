import { Button, Card, Center, Group, Stack, Text, Title } from "@mantine/core";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useLogout } from "../api/queries/auth";

export function StatusScreen({
  title,
  children,
  actions,
}: {
  title: string;
  children: ReactNode;
  actions?: ReactNode;
}) {
  const logout = useLogout();
  const navigate = useNavigate();
  return (
    <Center mih="100vh" p="md" className="af-blueprint">
      <Card withBorder shadow="sm" radius="md" p="xl" maw={460} w="100%">
        <Stack gap="md">
          <Title order={3}>{title}</Title>
          {children}
          <Group>
            {actions}
            <Button
              variant="default"
              loading={logout.isPending}
              onClick={() =>
                logout.mutate(undefined, { onSettled: () => navigate("/login", { replace: true }) })
              }
            >
              Выйти
            </Button>
          </Group>
        </Stack>
      </Card>
    </Center>
  );
}

export function StatusText({ children }: { children: ReactNode }) {
  return <Text c="dimmed">{children}</Text>;
}
