import { Affix, Button, Paper, Select, Stack, Text } from "@mantine/core";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { readScenario, writeScenario, type MockScenario } from "../api/mockScenario";

const ME = [
  { value: "", label: "по умолчанию (active)" },
  { value: "active", label: "active" },
  { value: "admin", label: "admin" },
  { value: "pending", label: "pending" },
  { value: "blocked", label: "blocked" },
  { value: "401", label: "нет сессии (401)" },
];
const POLL = [
  { value: "", label: "по умолчанию" },
  { value: "waiting", label: "waiting" },
  { value: "confirmed_active", label: "confirmed_active" },
  { value: "confirmed_pending", label: "confirmed_pending" },
  { value: "expired", label: "expired" },
];
const READ = ["", "403", "404", "429"].map((v) => ({ value: v, label: v || "нет" }));
const WRITE = ["", "403", "404", "409", "422", "429"].map((v) => ({ value: v, label: v || "нет" }));

/** Только в dev: выбор ответа Prism через заголовок Prefer. */
export function MockScenarioPanel() {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [s, setS] = useState<MockScenario>(readScenario);
  const active = s.me || s.poll || s.read || s.write;

  const update = (patch: Partial<MockScenario>) => {
    const next = { ...s, ...patch };
    setS(next);
    writeScenario(next);
    qc.invalidateQueries();
  };

  return (
    <Affix position={{ bottom: 12, left: 12 }} zIndex={1000}>
      {open ? (
        <Paper shadow="md" p="sm" withBorder w={240}>
          <Stack gap="xs">
            <Text size="xs" fw={700}>
              Mock-сценарий (Prism)
            </Text>
            <Select
              size="xs"
              label="GET /auth/me"
              data={ME}
              value={s.me}
              onChange={(v) => update({ me: (v ?? "") as MockScenario["me"] })}
              allowDeselect={false}
            />
            <Select
              size="xs"
              label="POST /auth/telegram/poll"
              data={POLL}
              value={s.poll}
              onChange={(v) => update({ poll: (v ?? "") as MockScenario["poll"] })}
              allowDeselect={false}
            />
            <Select
              size="xs"
              label="Ошибка при загрузке (GET)"
              data={READ}
              value={s.read}
              onChange={(v) => update({ read: (v ?? "") as MockScenario["read"] })}
              allowDeselect={false}
            />
            <Select
              size="xs"
              label="Ошибка при изменениях"
              data={WRITE}
              value={s.write}
              onChange={(v) => update({ write: (v ?? "") as MockScenario["write"] })}
              allowDeselect={false}
            />
            <Button size="xs" variant="subtle" onClick={() => setOpen(false)}>
              Свернуть
            </Button>
          </Stack>
        </Paper>
      ) : (
        <Button size="xs" variant={active ? "filled" : "default"} color="grape" onClick={() => setOpen(true)}>
          mock{active ? " ●" : ""}
        </Button>
      )}
    </Affix>
  );
}
