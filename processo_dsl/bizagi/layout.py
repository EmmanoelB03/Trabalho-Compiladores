"""
layout.py — AutoLayout: posicionamento topológico de pools/lanes e geração de waypoints.
"""

from __future__ import annotations
from collections import defaultdict, deque
from typing import Dict, List, Tuple

from .models import Pool, Lane, Activity, Point, Transition


class AutoLayout:
    H_STEP     = 180
    V_STEP     = 110
    MARGIN_X   = 80
    MARGIN_Y   = 55
    LANE_MIN_H = 180
    POOL_HDR   = 30
    LANE_HDR   = 30
    CANVAS_X   = 100
    CANVAS_Y   = 50
    POOL_GAP   = 80

    def apply(self, pools: List[Pool], horizontal_steps: dict[str, int] | None = None) -> None:
        horizontal_steps = horizontal_steps or {}
        pool_y = self.CANVAS_Y
        for pool in pools:
            if self._needs_layout(pool):
                self._layout_pool(pool, pool_y, horizontal_steps.get(pool.id, self.H_STEP))
                self._gen_waypoints(pool)
            pool_y += pool.height + self.POOL_GAP

    @staticmethod
    def _needs_layout(pool: Pool) -> bool:
        for lane in pool.lanes:
            for act in lane.activities:
                if act.x != 0 or act.y != 0:
                    return False
        return True

    def _layout_pool(self, pool: Pool, pool_y: float, horizontal_step: int) -> None:
        pool.x = self.CANVAS_X
        pool.y = pool_y

        all_acts: Dict[str, Activity] = {
            a.id: a for lane in pool.lanes for a in lane.activities
        }
        outgoing: Dict[str, List[str]] = {aid: [] for aid in all_acts}
        in_deg:   Dict[str, int]       = {aid: 0  for aid in all_acts}
        for t in pool.transitions:
            if t.from_id in all_acts and t.to_id in all_acts:
                outgoing[t.from_id].append(t.to_id)
                in_deg[t.to_id] += 1

        columns = self._topo_columns(all_acts, outgoing, in_deg)

        lane_y_offset = 0
        max_pool_w    = 0
        for lane in pool.lanes:
            lw, lh = self._layout_lane(lane, pool, columns, lane_y_offset, horizontal_step)
            lane_y_offset += lh
            max_pool_w = max(max_pool_w, lw)

        pool.width  = max(600, max_pool_w)
        pool.height = max(200, lane_y_offset)

    def _layout_lane(
        self,
        lane: Lane,
        pool: Pool,
        columns: Dict[str, int],
        y_offset: float,
        horizontal_step: int,
    ) -> Tuple[int, int]:
        lane.x = pool.x + self.POOL_HDR + self.LANE_HDR
        lane.y = pool.y + y_offset

        act_map: Dict[str, Activity] = {a.id: a for a in lane.activities}
        lane_cols = {aid: col for aid, col in columns.items() if aid in act_map}

        col_groups: Dict[int, List[str]] = defaultdict(list)
        for aid, col in lane_cols.items():
            col_groups[col].append(aid)

        for col in col_groups:
            col_groups[col].sort(
                key=lambda aid: (0 if "event" in act_map[aid].activity_type.lower() else 1)
            )

        max_col  = max(lane_cols.values(), default=0) if lane_cols else 0
        max_rows = max((len(v) for v in col_groups.values()), default=1)

        lane_w = max(600,
            self.POOL_HDR + self.LANE_HDR + self.MARGIN_X
            + (max_col + 1) * horizontal_step + self.MARGIN_X)
        lane_h = max(self.LANE_MIN_H,
            self.MARGIN_Y + max_rows * self.V_STEP + self.MARGIN_Y)
        lane.width  = lane_w
        lane.height = lane_h

        for col, act_ids in col_groups.items():
            n = len(act_ids)
            for row, aid in enumerate(act_ids):
                act = act_map[aid]
                ew, eh = self._elem_size(act.activity_type)
                if act.width  == 0: act.width  = ew
                if act.height == 0: act.height = eh

                cx = pool.x + self.POOL_HDR + self.LANE_HDR + self.MARGIN_X + col * horizontal_step
                total_h = n * self.V_STEP
                inner_h = lane_h - 2 * self.MARGIN_Y
                start_y = lane.y + self.MARGIN_Y + max(0, (inner_h - total_h) // 2)
                cy = start_y + row * self.V_STEP

                act.x = cx
                act.y = cy

        return lane_w, lane_h

    @staticmethod
    def _topo_columns(
        all_acts: Dict[str, Activity],
        outgoing: Dict[str, List[str]],
        in_deg: Dict[str, int],
    ) -> Dict[str, int]:
        columns   = {}
        remaining = dict(in_deg)
        queue     = deque()

        for aid in all_acts:
            if remaining[aid] == 0:
                queue.append(aid)
                columns[aid] = 0

        if not queue and all_acts:
            first = next(iter(all_acts))
            queue.append(first)
            columns[first] = 0

        while queue:
            aid = queue.popleft()
            col = columns[aid]
            for tgt in outgoing.get(aid, []):
                new_col = col + 1
                if remaining[tgt] > 0:
                    columns[tgt] = max(columns.get(tgt, 0), new_col)
                    remaining[tgt] -= 1
                    if remaining[tgt] == 0:
                        queue.append(tgt)

        next_col = max(columns.values(), default=0) + 1
        for aid in all_acts:
            if aid not in columns:
                columns[aid] = next_col
                next_col += 1

        return columns

    def _gen_waypoints(self, pool: Pool) -> None:
        act_map = {a.id: a for lane in pool.lanes for a in lane.activities}
        for t in pool.transitions:
            if t.points:
                continue
            src = act_map.get(t.from_id)
            tgt = act_map.get(t.to_id)
            if not (src and tgt):
                continue

            sx = src.x + src.width
            sy = src.y + src.height // 2
            tx = tgt.x
            ty = tgt.y + tgt.height // 2

            if abs(sy - ty) < 5:
                t.points = [Point(sx, sy), Point(tx, ty)]
            else:
                mid_x = (sx + tx) / 2
                t.points = [Point(sx, sy), Point(mid_x, sy), Point(mid_x, ty), Point(tx, ty)]

    @staticmethod
    def _elem_size(activity_type: str) -> Tuple[int, int]:
        tag = activity_type.lower()
        if "event"   in tag: return (30, 30)
        if "gateway" in tag: return (40, 40)
        return (100, 70)
