import { Checkbox, Stack, Text } from "@mantine/core";
import { modals } from "@mantine/modals";
import { isConfirmSkipped, skipConfirmFor } from "./skipConfirm";

type ConfirmOptions = {
  title: string;
  message?: string;
  confirmLabel?: string;
  danger?: boolean;
  /** Если задан — в окне есть галочка «Не спрашивать 30 минут» для этого вида действий. */
  skipKey?: string;
};

/** Подтверждение деструктивного действия. Возвращает true, если пользователь согласился. */
export function confirmAction({
  title,
  message,
  confirmLabel = "Подтвердить",
  danger = true,
  skipKey,
}: ConfirmOptions) {
  if (skipKey && isConfirmSkipped(skipKey)) return Promise.resolve(true);
  return new Promise<boolean>((resolve) => {
    let done = false;
    let skip = false;
    const finish = (v: boolean) => {
      if (!done) {
        done = true;
        if (v && skip && skipKey) skipConfirmFor(skipKey);
        resolve(v);
      }
    };
    modals.openConfirmModal({
      title,
      centered: true,
      children:
        message || skipKey ? (
          <Stack gap="sm">
            {message && <Text size="sm">{message}</Text>}
            {skipKey && (
              <Checkbox
                label="Не спрашивать 30 минут"
                onChange={(e) => {
                  skip = e.currentTarget.checked;
                }}
              />
            )}
          </Stack>
        ) : null,
      labels: { confirm: confirmLabel, cancel: "Отмена" },
      confirmProps: { color: danger ? "red" : "blue" },
      onConfirm: () => finish(true),
      onCancel: () => finish(false),
      onClose: () => finish(false),
    });
  });
}
