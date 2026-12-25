import { ActionIcon, Box, Group, ScrollArea, Text, Tooltip } from "@mantine/core";
import type { ReactNode } from "react";

type Props = {
  side: "left" | "right";
  width: number;
  /** Подпись свёрнутой панели и подсказок: «палитру», «настройки». */
  title: string;
  /** Заголовок развёрнутой панели: «Блоки», «Настройки». */
  heading: string;
  collapsed: boolean;
  onToggle: () => void;
  children: ReactNode;
};

/** Боковая панель редактора, которую можно свернуть в узкую полоску. */
export function SidePanel({ side, width, title, heading, collapsed, onToggle, children }: Props) {
  const border = {
    [side === "left" ? "borderRight" : "borderLeft"]: "1px solid var(--mantine-color-default-border)",
  };
  const arrow = (side === "left") === collapsed ? "›" : "‹";
  const toggle = (
    <Tooltip
      label={collapsed ? `Показать ${title}` : `Скрыть ${title}`}
      position={side === "left" ? "right" : "left"}
    >
      <ActionIcon
        variant="subtle"
        color="gray"
        size="sm"
        onClick={onToggle}
        aria-label={collapsed ? `Показать ${title}` : `Скрыть ${title}`}
      >
        {arrow}
      </ActionIcon>
    </Tooltip>
  );

  if (collapsed) {
    return (
      <Box
        w={32}
        py="xs"
        style={{
          ...border,
          background: "var(--mantine-color-body)",
          flexShrink: 0,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 8,
          cursor: "pointer",
        }}
        onClick={(e) => e.target === e.currentTarget && onToggle()}
      >
        {toggle}
        <Text
          size="xs"
          c="dimmed"
          style={{ writingMode: "vertical-rl", transform: side === "left" ? "rotate(180deg)" : undefined }}
          onClick={onToggle}
        >
          {heading}
        </Text>
      </Box>
    );
  }

  return (
    <Box
      w={width}
      style={{
        ...border,
        background: "var(--mantine-color-body)",
        flexShrink: 0,
        position: "relative",
        display: "flex",
        flexDirection: "column",
      }}
    >
      <Group
        justify="space-between"
        px="sm"
        h={30}
        wrap="nowrap"
        style={{ borderBottom: "1px solid var(--mantine-color-default-border)", flexShrink: 0 }}
      >
        <Text size="xs" fw={700} c="dimmed" tt="uppercase">
          {heading}
        </Text>
        {toggle}
      </Group>
      <ScrollArea style={{ flex: 1 }}>{children}</ScrollArea>
    </Box>
  );
}
