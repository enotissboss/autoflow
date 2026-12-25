import { notifications } from "@mantine/notifications";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { copyText } from "../lib/clipboard";

/**
 * Как ``CopyButton`` из Mantine (тот же render-prop), но копирует и на http — без Clipboard API
 * (см. ``copyText``). Не получилось — подсказка скопировать вручную.
 */
export function CopyButton({
  value,
  timeout = 1500,
  children,
}: {
  value: string;
  timeout?: number;
  children: (state: { copied: boolean; copy: () => void }) => ReactNode;
}) {
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => () => clearTimeout(timer.current), []);

  const copy = () => {
    void copyText(value).then((ok) => {
      if (!ok) {
        notifications.show({
          color: "yellow",
          message: "Браузер не дал скопировать. Выделите текст и нажмите Ctrl+C.",
        });
        return;
      }
      setCopied(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setCopied(false), timeout);
    });
  };
  return <>{children({ copied, copy })}</>;
}
