import { Avatar, Badge, Group, Tooltip } from "@mantine/core";
import { useReactFlow, ViewportPortal } from "@xyflow/react";
import { memberAvatarUrl } from "../../api/queries/groups";
import type { CollabStatus, Peer } from "./client";

const ROLE = { owner: "владелец", editor: "редактор", viewer: "наблюдатель" } as const;

/** Аватары тех, кто сейчас в редакторе; клик — к его курсору. Требует ReactFlowProvider выше. */
export function PresenceAvatars({
  groupId,
  peers,
  status,
}: {
  groupId: string;
  peers: Peer[];
  status: CollabStatus;
}) {
  const flow = useReactFlow();
  // Одного человека в двух вкладках показываем один раз.
  const people = [...new Map(peers.map((p) => [p.user_id, p])).values()];
  return (
    <Group gap={6} wrap="nowrap">
      {status === "offline" && (
        <Tooltip label="Правки сохранятся у вас и уйдут, когда связь вернётся">
          <Badge color="orange" variant="light">
            Нет связи…
          </Badge>
        </Tooltip>
      )}
      {status === "connecting" && (
        <Badge color="gray" variant="light">
          Подключение…
        </Badge>
      )}
      <Avatar.Group spacing={6}>
        {people.slice(0, 6).map((p) => (
          <Tooltip
            key={p.sid}
            label={`${p.name} · ${ROLE[p.role]}${p.editing ? " · правит блок" : ""}${p.cursor ? " — к курсору" : ""}`}
          >
            <Avatar
              src={memberAvatarUrl(groupId, p.user_id)}
              name={p.name}
              color="initials"
              size={28}
              radius="xl"
              style={{ border: `2px solid ${p.color}`, cursor: p.cursor ? "pointer" : "default" }}
              onClick={() => p.cursor && flow.setCenter(p.cursor.x, p.cursor.y, { duration: 300, zoom: flow.getZoom() })}
            />
          </Tooltip>
        ))}
        {people.length > 6 && <Avatar size={28} radius="xl">+{people.length - 6}</Avatar>}
      </Avatar.Group>
    </Group>
  );
}

/** Курсоры других в координатах схемы (двигаются вместе с холстом). Внутри <ReactFlow>. */
export function RemoteCursors({ peers }: { peers: Peer[] }) {
  return (
    <ViewportPortal>
      {peers
        .filter((p) => p.cursor)
        .map((p) => (
          <div
            key={p.sid}
            className="af-cursor"
            style={{ transform: `translate(${p.cursor!.x}px, ${p.cursor!.y}px)`, color: p.color }}
          >
            <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden>
              <path d="M1 1l6 15 2.5-6.5L16 7z" fill="currentColor" stroke="white" strokeWidth="1.2" />
            </svg>
            <span className="af-cursor__name" style={{ background: p.color }}>
              {p.name}
            </span>
          </div>
        ))}
    </ViewportPortal>
  );
}
