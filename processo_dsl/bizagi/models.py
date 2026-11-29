"""
models.py — Dataclasses, constantes de cores, mapa de tipos e utilitários básicos.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List

# ---------------------------------------------------------------------------
# Constantes de Cores
# ---------------------------------------------------------------------------
WHITE        = -1
BLACK        = -16_777_216
TASK_BORDER  = -16_553_830
TASK_FILL    = -1_249_281
GW_BORDER    = -5_855_715
GW_FILL      = -52
START_BORDER = -10_311_914
START_FILL   = -1_638_505
END_BORDER   = -6_750_208
END_FILL     = -1_135_958
LINK_BORDER  = -6_909_623
LINK_FILL    = -66_833


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class Point:
    x: float
    y: float


@dataclass
class Activity:
    id: str
    name: str = ""
    activity_type: str = "userTask"
    x: float = 0
    y: float = 0
    width: int = 100
    height: int = 70
    event_sub_type: str = ""
    is_throw: bool = False
    input_artifact_ids: List[str] = field(default_factory=list)
    output_artifact_ids: List[str] = field(default_factory=list)
    subflow_id: str = ""


@dataclass
class DataObject:
    id: str
    name: str = ""
    x: float = 0
    y: float = 0
    width: int = 40
    height: int = 50


@dataclass
class Association:
    id: str
    source_id: str
    target_id: str
    points: List[Point] = field(default_factory=list)


@dataclass
class MessageFlow:
    id: str
    source_id: str
    target_id: str
    name: str
    points: List[Point] = field(default_factory=list)


@dataclass
class Transition:
    id: str = field(default_factory=lambda: __import__('uuid').uuid4().__str__())
    from_id: str = ""
    to_id: str = ""
    label: str = ""
    points: List[Point] = field(default_factory=list)
    condition: str | None = None


@dataclass
class Lane:
    id: str
    name: str
    activities: List[Activity] = field(default_factory=list)
    x: float = 0
    y: float = 0
    width: int = 0
    height: int = 0


@dataclass
class Pool:
    id: str
    process_id: str
    name: str
    lanes: List[Lane] = field(default_factory=list)
    transitions: List[Transition] = field(default_factory=list)
    data_objects: List[DataObject] = field(default_factory=list)
    associations: List[Association] = field(default_factory=list)
    x: float = 0
    y: float = 0
    width: int = 0
    height: int = 0


# ---------------------------------------------------------------------------
# Mapa de tipos de atividade BPMN → atributos Bizagi
# (tag_lower → (tag_type, sub_tag, border_color, fill_color, def_w, def_h))
# ---------------------------------------------------------------------------
ACTIVITY_MAP = {
    "startevent":        ("Event",          "StartEvent",        START_BORDER, START_FILL, 30, 30),
    "endevent":          ("Event",          "EndEvent",          END_BORDER,   END_FILL,   30, 30),
    "usertask":          ("Implementation", "TaskUser",          TASK_BORDER,  TASK_FILL,  100, 70),
    "manualtask":        ("Implementation", "TaskManual",        TASK_BORDER,  TASK_FILL,  100, 70),
    "sendtask":          ("Implementation", "TaskSend",          TASK_BORDER,  TASK_FILL,  100, 70),
    "receivetask":       ("Implementation", "TaskReceive",       TASK_BORDER,  TASK_FILL,  100, 70),
    "exclusivegateway":  ("Route",          "Exclusive",         GW_BORDER,    GW_FILL,    40, 40),
    "parallelgateway":   ("Route",          "Parallel",          GW_BORDER,    GW_FILL,    40, 40),
    "callactivity":      ("Implementation", "TaskUser",          TASK_BORDER,  TASK_FILL,  100, 70),
    "intermediatethrowevent": ("Event", "IntermediateEvent", LINK_BORDER, LINK_FILL, 30, 30),
    "intermediatecatchevent": ("Event", "IntermediateEvent", LINK_BORDER, LINK_FILL, 30, 30),
    "task":              ("Implementation", "",                  TASK_BORDER,  TASK_FILL,  100, 70),
}
