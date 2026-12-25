import { Button, Card, Stack, Text, Title } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useNavigate, useParams } from "react-router-dom";
import { userMessage } from "../api/errors";
import { useAcceptInvite, useInvitePreview } from "../api/queries/groups";
import { ROLE_LABEL } from "../app/roles";
import { setSpace } from "../app/space";
import { QueryState } from "../components/QueryState";

/** Ссылка-приглашение: в какую группу и кем зовут, кнопка «Вступить». */
export function InvitePage() {
  const { token } = useParams();
  const preview = useInvitePreview(token);
  const accept = useAcceptInvite();
  const navigate = useNavigate();

  return (
    <Stack align="center" mt="xl">
      <QueryState query={preview}>
        {(p) => (
          <Card withBorder maw={460} w="100%" p="lg">
            <Title order={3} mb="xs">
              Приглашение в группу «{p.group_name}»
            </Title>
            <Text size="sm" mb="md">
              {p.owner_name} приглашает вас как <b>{ROLE_LABEL[p.role]}</b>
              {p.role === "editor"
                ? ": сможете править схемы, тестировать и публиковать."
                : ": сможете смотреть схемы и запуски."}
            </Text>
            {p.valid ? (
              <Button
                fullWidth
                loading={accept.isPending}
                onClick={() =>
                  accept.mutate(token!, {
                    onSuccess: () => {
                      setSpace(p.group_id);
                      notifications.show({ message: `Вы в группе «${p.group_name}»` });
                      navigate("/automations");
                    },
                    onError: (e) => notifications.show({ color: "red", title: "Не получилось", message: userMessage(e) }),
                  })
                }
              >
                Вступить
              </Button>
            ) : (
              <Text c="red" size="sm">
                Ссылка больше не действует. Попросите владельца группы новую.
              </Text>
            )}
          </Card>
        )}
      </QueryState>
    </Stack>
  );
}
