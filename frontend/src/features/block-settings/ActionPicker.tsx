import { Select, Stack, Switch } from "@mantine/core";
import type { BlockDefinition } from "../../api/types";
import type { BlockCatalog } from "../flow-editor/blockCatalog";
import { availableActions, familyOf } from "../flow-editor/families";

/**
 * «Что сделать» блока-семейства и «Для каждого элемента списка»: выбор меняет блок узла
 * (`FlowEditorHandle.changeBlock`), общие настройки остаются. У блока вне семейства — ничего.
 */
export function ActionPicker({
  type,
  blocks,
  readonly = false,
  onChange,
}: {
  type: string;
  blocks: BlockCatalog;
  readonly?: boolean;
  onChange: (def: BlockDefinition) => void;
}) {
  const place = familyOf(type);
  if (!place) return null;
  const actions = availableActions(place.family, (t) => blocks.has(t));
  const each = place.action.each && blocks.has(place.action.each) ? place.action.each : undefined;
  if (actions.length < 2 && !each) return null;
  const pick = (t: string) => {
    const def = blocks.get(t);
    if (def && t !== type) onChange(def);
  };
  return (
    <Stack gap="xs">
      {actions.length > 1 && (
        <Select
          label="Что сделать"
          required
          data={actions.map((x) => ({ value: x.type, label: x.title }))}
          value={place.action.type}
          allowDeselect={false}
          withCheckIcon={false}
          readOnly={readonly}
          onChange={(v) => v && pick(v)}
        />
      )}
      {each && (
        <Switch
          label="Для каждого элемента списка"
          description="Повторить действие по строкам списка: одно сообщение или запрос на строку"
          checked={place.each}
          disabled={readonly}
          onChange={(e) => pick(e.currentTarget.checked ? each : place.action.type)}
        />
      )}
    </Stack>
  );
}
