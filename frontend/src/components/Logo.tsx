import { Group, Text } from "@mantine/core";
import { useAppTheme } from "../app/appThemeContext";
import { config } from "../config";
import { Icon } from "./Icon";

import { LogoMark } from "./LogoMark";

export { LogoMark };

export function Logo({ size = 28, textSize = "lg" }: { size?: number; textSize?: string }) {
  const { option } = useAppTheme();
  return (
    <Group gap={10} wrap="nowrap">
      <LogoMark size={size} />
      <Text fw={700} size={textSize}>
        {config.appTitle}
      </Text>
      {option.decor && <Icon name={option.decor} size={20} className="af-logo-decor" />}
    </Group>
  );
}
