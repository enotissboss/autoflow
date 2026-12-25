import { Handle, Position, type NodeProps } from "@xyflow/react";
import { memo } from "react";
import { Icon, type IconName } from "../../components/Icon";
import { useEditorContext } from "./EditorContext";
import { useEditorSettings } from "./editorSettings";
import type { BlockFlowNode } from "./graphConvert";
import { blockOf, portsOf } from "./blockCatalog";
import { hintOf, metaOf, type BlockMeta } from "./blockMeta";
import { familyOf } from "./families";
import { splitKind } from "./splitNode";
import { missingCredentials } from "../credentials/credentialFields";
import { GUIDES } from "../credentials/guides";

/** Ширина колонки одного выхода, px: подпись помещается целиком, длинная — с многоточием. */
const PORT_WIDTH = 104;

/** Значок блока: форма для триггеров, условий, ожидания, ИИ; для действий — сервис. */
function iconOf(meta: BlockMeta): IconName {
  if (meta.shape === "trigger") return "bolt";
  if (meta.shape === "condition") return "branch";
  if (meta.shape === "wait") return "clock";
  if (meta.shape === "ai") return "sparkle";
  if (meta.shape === "data") return "calc";
  if (meta.shape === "stop") return "stop";
  return meta.group === "sheets" ? "table" : "send";
}

/** Выходы «Да»/«Нет» условия — по бокам ромба, остальные — снизу. */
const isYesNo = (ports: { id: string }[]) =>
  ports.length === 2 && ports[0].id === "true" && ports[1].id === "false";

function BlockNodeImpl({ id, data, selected }: NodeProps<BlockFlowNode>) {
  const {
    blocks,
    nodeErrors,
    runStatus,
    nodeMarks,
    onMissingCredential,
    nodeTakes,
    nodeSummaries,
    onSplit,
    remoteMarks,
  } = useEditorContext();
  const remote = remoteMarks?.get(id);
  const takes = nodeTakes?.get(id);
  const summary = nodeSummaries?.get(id);
  const { templatesAsCode } = useEditorSettings();
  const mark = nodeMarks?.get(id);
  const def = blockOf(blocks, data.blockType, data.version);
  const meta = def ? metaOf(def) : null;
  const shape = meta?.shape ?? "action";
  const missing = def && onMissingCredential ? missingCredentials(def, data.settings)[0] : undefined;
  const ports = def ? portsOf(def, data.settings) : [{ id: "default", title: "Далее" }];
  const sidePorts = shape === "condition" && isYesNo(ports);
  const bottomPorts = sidePorts ? [] : ports;
  // Триггер не пишет шага, но раз запуск есть — он сработал.
  const run = runStatus
    ? (runStatus.get(id) ?? (def?.category === "trigger" ? "success" : "not_reached"))
    : null;
  const classes = [
    "aa-node",
    `aa-node--${def?.category ?? "unknown"}`,
    `aa-node--shape-${shape}`,
    selected && "aa-node--selected",
    nodeErrors.has(id) && "aa-node--error",
    run && `aa-node--run-${run}`,
    mark && `aa-node--mark-${mark}`,
    bottomPorts.length > 1 && "aa-node--multi",
  ]
    .filter(Boolean)
    .join(" ");
  const name = data.title || meta?.short || data.blockType;
  // «Telegram · Фото»: семейство перед действием, если имя не своё. У ромба условия — без него: тесно.
  const place = familyOf(data.blockType);
  const family =
    !data.title && place && place.family.actions.length > 1 && shape !== "condition"
      ? place.family.title
      : null;
  const split = onSplit ? splitKind({ id, data } as BlockFlowNode, blocks) : null;
  // Название, которое не говорит точно, что делает блок, — с описанием в подсказке узла.
  const hint = def ? hintOf(def) : "";
  const fullName = def ? (hint ? `${def.title}
${hint}` : def.title) : `Неизвестный блок «${data.blockType}»`;

  return (
    <div
      className={classes}
      data-testid={`node-${id}`}
      title={templatesAsCode ? `${fullName} · ${id}` : fullName}
      // Под каждую подпись выхода — своя колонка, чтобы «Получено» и «Время вышло» не слипались.
      style={{
        ...(bottomPorts.length > 1 ? { minWidth: Math.max(180, bottomPorts.length * PORT_WIDTH) } : {}),
        ...(remote ? { boxShadow: `0 0 0 2px ${remote.color}` } : {}),
      }}
    >
      {remote && (
        <span className="af-remote-label" style={{ background: remote.color }}>
          {remote.editing ? `${remote.editing} правит` : remote.names.join(", ")}
        </span>
      )}
      {shape === "condition" && (
        <svg className="aa-node__diamond" viewBox="0 0 100 60" preserveAspectRatio="none" aria-hidden>
          <polygon points="50,1 99,30 50,59 1,30" vectorEffect="non-scaling-stroke" />
        </svg>
      )}
      {def?.category !== "trigger" && <Handle type="target" position={Position.Top} />}
      <div className="aa-node__head">
        <Icon
          name={iconOf(meta ?? ({ shape, group: "data" } as BlockMeta))}
          size={14}
          className="aa-node__icon"
        />
        <span className="aa-node__title">
          {family && <span className="aa-node__family">{family} · </span>}
          {name}
        </span>
        {templatesAsCode && <span className="aa-node__id">{id}</span>}
      </div>
      {missing && onMissingCredential ? (
        <button
          type="button"
          // nodrag/nopan: нажатие — кнопка, а не перетаскивание блока.
          className="aa-node__missing nodrag nopan"
          onClick={(e) => {
            e.stopPropagation();
            onMissingCredential(id, missing.field, missing.type);
          }}
        >
          ⚠ {GUIDES[missing.type]?.missing ?? "Не выбрано подключение"} — выбрать
        </button>
      ) : summary ? (
        <div className="aa-node__summary">{summary}</div>
      ) : takes && takes.length > 0 ? (
        <div
          className="aa-node__summary"
          title={`Берёт: ${takes.map((t) => `${t.label} из «${t.source}»`).join(", ")}`}
        >
          берёт: {takes.map((t) => `${t.icon} ${t.label}`).join(", ")}
        </div>
      ) : (
        def &&
        def.category !== "trigger" && (
          <div className="aa-node__summary aa-node__summary--empty">Настроить</div>
        )
      )}
      {split && (
        <button
          type="button"
          className="aa-node__missing aa-node__split nodrag nopan"
          onClick={(e) => {
            e.stopPropagation();
            onSplit?.(id);
          }}
        >
          {split === "trigger" ? "Условие теперь отдельный блок — разделить" : "Заменить на «Сравнить текст»"}
        </button>
      )}
      {sidePorts && (
        <>
          <span className="aa-node__side aa-node__side--true">{ports[0].title}</span>
          <Handle type="source" id="true" position={Position.Left} className="aa-port--true" />
          <span className="aa-node__side aa-node__side--false">{ports[1].title}</span>
          <Handle type="source" id="false" position={Position.Right} className="aa-port--false" />
        </>
      )}
      {bottomPorts.length > 1 ? (
        <div className="aa-node__ports">
          {bottomPorts.map((p, i) => (
            <div
              key={p.id}
              className="aa-node__port"
              style={{ left: `${((i + 1) / (bottomPorts.length + 1)) * 100}%` }}
            >
              <span title={p.title} style={{ maxWidth: PORT_WIDTH - 8 }}>
                {p.title}
              </span>
              <Handle type="source" id={p.id} position={Position.Bottom} />
            </div>
          ))}
        </div>
      ) : (
        bottomPorts.length === 1 && <Handle type="source" id={bottomPorts[0].id} position={Position.Bottom} />
      )}
    </div>
  );
}

export const BlockNode = memo(BlockNodeImpl);
