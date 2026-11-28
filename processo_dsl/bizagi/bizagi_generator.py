"""
bizagi_generator.py — BizagiGenerator e BizagiProject.

Responsáveis por serializar pools/lanes/activities no formato XML/ZIP do Bizagi
(.diag internamente, .bpm como arquivo final).
"""

from __future__ import annotations
import io
import uuid
import zipfile
from datetime import datetime
from typing import List, Tuple
from xml.etree import ElementTree as ET

from .models import (
    Pool, Lane, Activity, DataObject, Association, Transition, Point,
    ACTIVITY_MAP, WHITE, BLACK,
)


# ---------------------------------------------------------------------------
# Helpers XML
# ---------------------------------------------------------------------------

def _ensure_package_namespaces(xml_bytes: bytes) -> bytes:
    """Garante que a tag <Package> contenha as declarações xsd e xsi."""
    XSD_DECL = b'xmlns:xsd="http://www.w3.org/2001/XMLSchema"'
    XSI_DECL = b'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'

    pkg_start = xml_bytes.index(b"<Package")
    pkg_end   = xml_bytes.index(b">", pkg_start)
    pkg_tag   = xml_bytes[pkg_start:pkg_end]

    insert = b""
    if XSD_DECL not in pkg_tag:
        insert += b" " + XSD_DECL
    if XSI_DECL not in pkg_tag:
        insert += b" " + XSI_DECL

    if not insert:
        return xml_bytes

    return (
        xml_bytes[:pkg_start + len(b"<Package")]
        + insert
        + xml_bytes[pkg_start + len(b"<Package"):]
    )


# =============================================================================
#  BizagiGenerator
# =============================================================================

class BizagiGenerator:
    NS  = "http://www.wfmc.org/2009/XPDL2.2"
    XSI = "http://www.w3.org/2001/XMLSchema-instance"
    XSD = "http://www.w3.org/2001/XMLSchema"

    def __init__(self, name: str):
        self.name = name
        self.diagram_id = str(uuid.uuid4())
        self.pools: List[Pool] = []

    def add_pool(self, name: str) -> Pool:
        p = Pool(id=str(uuid.uuid4()), process_id=str(uuid.uuid4()), name=name)
        self.pools.append(p)
        return p

    # ------------------------------------------------------------------
    # Validação
    # ------------------------------------------------------------------

    def _validate(self) -> Tuple[List[str], List[str]]:
        errors   = []
        warnings = []

        active_pools = []
        for p in self.pools:
            total_acts = sum(len(l.activities) for l in p.lanes)
            if total_acts == 0 and not p.data_objects:
                warnings.append(f"Pool '{p.name}' descartado: sem atividades nem objetos de dados.")
            else:
                active_pools.append(p)
        self.pools = active_pools

        if not self.pools:
            errors.append("Nenhum pool com atividades encontrado. Conversão abortada.")
            return errors, warnings

        all_activity_ids = {a.id for p in self.pools for l in p.lanes for a in l.activities}
        all_do_ids       = {do.id for p in self.pools for do in p.data_objects}
        all_known_ids    = all_activity_ids | all_do_ids
        seen_ids: set    = set()

        all_pool_ids    = {p.id for p in self.pools}
        all_process_ids = {p.process_id for p in self.pools}
        collisions = all_pool_ids & all_process_ids
        if collisions:
            errors.append(f"IDs duplicados entre Pool e WorkflowProcess: {collisions}.")
        if len(all_pool_ids) < len(self.pools):
            errors.append("Existem Pools com IDs duplicados entre si.")
        if len(all_process_ids) < len(self.pools):
            errors.append("Existem WorkflowProcesses com IDs duplicados entre si.")

        for p in self.pools:
            if not p.lanes:
                warnings.append(f"Pool '{p.name}' não tem lanes.")
            if p.width == 0 or p.height == 0:
                warnings.append(f"Pool '{p.name}' tem dimensão zero ({p.width}x{p.height}).")
            for l in p.lanes:
                if not l.activities:
                    warnings.append(f"Lane '{l.name}' em '{p.name}' está vazia.")
                for a in l.activities:
                    if a.id in seen_ids:
                        errors.append(f"ID duplicado: '{a.id}' (nome: '{a.name}').")
                    seen_ids.add(a.id)
                    if a.x == 0 and a.y == 0:
                        warnings.append(f"Activity '{a.name}' ({a.id}) está em (0,0).")
                    if a.width == 0 or a.height == 0:
                        warnings.append(f"Activity '{a.name}' ({a.id}) tem dimensão zero.")
                    for aid in a.input_artifact_ids:
                        if aid not in all_do_ids:
                            errors.append(f"Activity '{a.name}': InputSet ref inexistente '{aid}'.")
                    for aid in a.output_artifact_ids:
                        if aid not in all_do_ids:
                            errors.append(f"Activity '{a.name}': OutputSet ref inexistente '{aid}'.")
            for do in p.data_objects:
                if do.x == 0 and do.y == 0:
                    warnings.append(f"DataObject '{do.name}' está em (0,0).")
                if do.id in seen_ids:
                    errors.append(f"ID duplicado DataObject: '{do.id}'.")
                seen_ids.add(do.id)
            for t in p.transitions:
                if t.from_id not in all_activity_ids:
                    errors.append(f"Transition '{t.id}': from_id '{t.from_id}' não existe.")
                if t.to_id not in all_activity_ids:
                    errors.append(f"Transition '{t.id}': to_id '{t.to_id}' não existe.")
                if t.from_id == t.to_id:
                    warnings.append(f"Transition '{t.id}' é um self-loop.")
            for assoc in p.associations:
                if assoc.source_id not in all_known_ids:
                    errors.append(f"Association '{assoc.id}': source '{assoc.source_id}' não existe.")
                if assoc.target_id not in all_known_ids:
                    errors.append(f"Association '{assoc.id}': target '{assoc.target_id}' não existe.")

        return errors, warnings

    # ------------------------------------------------------------------
    # Recalculo de bounds
    # ------------------------------------------------------------------

    def _recalculate_bounds(self):
        MARGIN   = 60
        POOL_GAP = 40
        for p in self.pools:
            min_w, min_h = 500, 200
            for l in p.lanes:
                lane_max_x = 0
                lane_max_y = 0
                for a in l.activities:
                    rel_x = (a.x - p.x) + a.width + MARGIN
                    rel_y = (a.y - l.y) + a.height + MARGIN
                    lane_max_x = max(lane_max_x, rel_x)
                    lane_max_y = max(lane_max_y, rel_y)
                l.width  = max(l.width  or min_w, int(lane_max_x))
                l.height = max(l.height or min_h, int(lane_max_y))
            if p.lanes:
                p.width  = max(min_w, max(l.width for l in p.lanes))
                p.height = sum(l.height for l in p.lanes)
            else:
                p.width  = max(p.width,  min_w)
                p.height = max(p.height, min_h)

        if len(self.pools) > 1:
            self.pools.sort(key=lambda p: p.y)
            cursor_y = self.pools[0].y
            for pool in self.pools:
                old_y  = pool.y
                pool.y = cursor_y
                delta  = pool.y - old_y
                if delta == 0:
                    cursor_y = pool.y + pool.height + POOL_GAP
                    continue
                for lane in pool.lanes:
                    lane.y += delta
                    for act in lane.activities:
                        act.y += delta
                for t in pool.transitions:
                    if t.points:
                        t.points = [Point(pt.x, pt.y + delta) for pt in t.points]
                cursor_y = pool.y + pool.height + POOL_GAP

    # ------------------------------------------------------------------
    # Serialização
    # ------------------------------------------------------------------

    def make_diag_bytes(self) -> bytes:
        errors, warnings = self._validate()
        for w in warnings:
            print(f"  [AVISO] {w}")
        if errors:
            for e in errors:
                print(f"  [ERRO]  {e}")
            raise ValueError(f"Conversão abortada: {len(errors)} erro(s) crítico(s).")
        self._recalculate_bounds()

        diag_buf = io.BytesIO()
        with zipfile.ZipFile(diag_buf, "w", zipfile.ZIP_DEFLATED) as zd:
            xml_content = self._xml_diagram()
            if b"<Package" not in xml_content or b"<Pools" not in xml_content:
                raise ValueError("XML gerado está inválido: faltam tags obrigatórias.")
            zd.writestr("Diagram.xml", xml_content)
            zd.writestr("ExtendedAttributeValues.xml", self._xml_ext_attr())
            zd.writestr("BPSimData.xml",
                b'<?xml version="1.0" encoding="utf-8"?>'
                b'<ns1:BPSimData xmlns:ns1="http://www.bpsim.org/schemas/1.0" />')
            zd.writestr("BPSimDataResult.xml",
                b'<?xml version="1.0" encoding="utf-8"?><BPSimDataResult />')
            zd.writestr("Actions.xml",
                b'<?xml version="1.0" encoding="utf-8"?><DiagramActions />')
        return diag_buf.getvalue()

    def save(self, path: str):
        diag_bytes = self.make_diag_bytes()
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zb:
            zb.writestr(f"{self.diagram_id}.diag", diag_bytes)
            zb.writestr("ModelInfo.xml", self._xml_model_info())
            zb.writestr("Participants.xml",
                b'<?xml version="1.0" encoding="utf-8"?>'
                b'<Participants xmlns="http://www.wfmc.org/2009/XPDL2.2" />')
            zb.writestr("Preferences.bpp",
                b'<?xml version="1.0" encoding="utf-8"?>'
                b'<ProjectPreferences><VersionFile version="3" /></ProjectPreferences>')

    def _xml_model_info(self) -> bytes:
        return (
            f'<?xml version="1.0" encoding="utf-8"?>'
            f'<BizAgiModelInfo xmlns:xsd="http://www.w3.org/2001/XMLSchema" '
            f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            f'CreationVersion="4.0.0.112" FilePersistenceVersion="5" '
            f'ModifiedVersion="4.0.0.112" '
            f'ModifiedDate="{datetime.now().isoformat()}" '
            f'IsInCollaboration="false" />'
        ).encode("utf-8")

    def _xml_ext_attr(self) -> bytes:
        ids = [self.diagram_id]
        for p in self.pools:
            ids += [p.id, p.process_id]
            for l in p.lanes:
                ids.append(l.id)
                for a in l.activities:
                    ids.append(a.id)
            for t in p.transitions:
                ids.append(t.id)
            for do in p.data_objects:
                ids.append(do.id)
            for assoc in p.associations:
                ids.append(assoc.id)
        root = ET.Element("DiagramAttributeValues")
        for eid in set(ids):
            el = ET.SubElement(root, "ElementAttributeValues", {"ElementId": eid})
            el.append(ET.Element("Values"))
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    def _fmt_block(self, parent: ET.Element):
        NS  = self.NS
        XSI = self.XSI
        fmt = ET.SubElement(parent, f"{{{NS}}}Formatting")
        ET.SubElement(fmt, f"{{{NS}}}Alignment").text        = "Center"
        ET.SubElement(fmt, f"{{{NS}}}FontName").text         = "Segoe UI"
        ET.SubElement(fmt, f"{{{NS}}}SizeFont").text         = "8"
        ET.SubElement(fmt, f"{{{NS}}}Bold").text             = "false"
        ET.SubElement(fmt, f"{{{NS}}}Italic").text           = "false"
        ET.SubElement(fmt, f"{{{NS}}}Strikeout").text        = "false"
        ET.SubElement(fmt, f"{{{NS}}}Underline").text        = "false"
        ET.SubElement(fmt, f"{{{NS}}}ColorFont").text        = "-16777216"
        td = ET.SubElement(parent, f"{{{NS}}}TextDirection")
        td.set(f"{{{XSI}}}nil", "true")
        ET.SubElement(parent, f"{{{NS}}}TextBackgroundColor").text = "16777215"

    def _write_activity(self, parent: ET.Element, a: Activity):
        NS = self.NS
        a_el = ET.SubElement(parent, f"{{{NS}}}Activity", {"Id": a.id, "Name": a.name})
        tag_lower = a.activity_type.lower()
        if "link" in str(a.event_sub_type).lower() or "intermediate" in tag_lower:
            print(f"[DEBUG] activity='{a.name}' type='{a.activity_type}' is_throw={a.is_throw} sub_type='{a.event_sub_type}'")
        info = next((v for k, v in ACTIVITY_MAP.items() if k in tag_lower), ACTIVITY_MAP["usertask"])
        tag_type, sub_tag, border, fill, def_w, def_h = info

        if tag_type == "Route":
            ET.SubElement(a_el, f"{{{NS}}}Route", {"MarkerVisible": "true"})
        elif tag_type == "Event":
            ev = ET.SubElement(a_el, f"{{{NS}}}Event")

            if a.event_sub_type == "LinkEvent":
                # Throw e Catch AMBOS usam Trigger='Link'
                sub_el = ET.SubElement(ev, f"{{{NS}}}{sub_tag}", {"Trigger": "Link"})
                if a.is_throw:
                    ET.SubElement(sub_el, f"{{{NS}}}TriggerResultLink", {"CatchThrow": "THROW"})
                else:
                    ET.SubElement(sub_el, f"{{{NS}}}TriggerResultLink")   # sem atributos

            elif a.event_sub_type == "MessageEvent":
                sub_el = ET.SubElement(ev, f"{{{NS}}}{sub_tag}", {"Trigger": "Message"})
                ET.SubElement(sub_el, f"{{{NS}}}TriggerResultMessage")

            else:
                sub_el = ET.SubElement(ev, f"{{{NS}}}{sub_tag}")
                if a.event_sub_type:
                    ET.SubElement(sub_el, f"{{{NS}}}{a.event_sub_type}")
        else:
            impl = ET.SubElement(a_el, f"{{{NS}}}Implementation")
            tk   = ET.SubElement(impl, f"{{{NS}}}Task")
            ET.SubElement(tk, f"{{{NS}}}{sub_tag}")

        if a.input_artifact_ids:
            isets = ET.SubElement(a_el, f"{{{NS}}}InputSets")
            iset  = ET.SubElement(isets, f"{{{NS}}}InputSet")
            for aid in a.input_artifact_ids:
                ET.SubElement(iset, f"{{{NS}}}Input", {"ArtifactId": aid})
        else:
            ET.SubElement(a_el, f"{{{NS}}}InputSets")

        if a.output_artifact_ids:
            osets = ET.SubElement(a_el, f"{{{NS}}}OutputSets")
            oset  = ET.SubElement(osets, f"{{{NS}}}OutputSet")
            for aid in a.output_artifact_ids:
                ET.SubElement(oset, f"{{{NS}}}Output", {"ArtifactId": aid})
        else:
            ET.SubElement(a_el, f"{{{NS}}}OutputSets")

        ngis = ET.SubElement(a_el, f"{{{NS}}}NodeGraphicsInfos")
        ngi  = ET.SubElement(ngis, f"{{{NS}}}NodeGraphicsInfo", {
            "ToolId":      "BizAgi_Process_Modeler",
            "Height":      str(int(a.height or def_h)),
            "Width":       str(int(a.width  or def_w)),
            "BorderColor": str(border),
            "FillColor":   str(fill),
        })
        ET.SubElement(ngi, f"{{{NS}}}Coordinates", {
            "XCoordinate": str(int(a.x)),
            "YCoordinate": str(int(a.y)),
        })

    def _write_dataobject(self, parent: ET.Element, do: DataObject):
        NS = self.NS
        DO_BORDER = -10066330
        DO_FILL   = -986896
        TEXT_W    = 86
        TEXT_H    = 79

        do_el  = ET.SubElement(parent, f"{{{NS}}}DataObject", {"Id": do.id, "Name": do.name})
        obj_el = ET.SubElement(do_el, f"{{{NS}}}Object")
        ET.SubElement(obj_el, f"{{{NS}}}Documentation")
        ngis = ET.SubElement(do_el, f"{{{NS}}}NodeGraphicsInfos")
        ngi  = ET.SubElement(ngis, f"{{{NS}}}NodeGraphicsInfo", {
            "ToolId":        "BizAgi_Process_Modeler",
            "Height":        str(int(do.height)),
            "Width":         str(int(do.width)),
            "BorderColor":   str(DO_BORDER),
            "FillColor":     str(DO_FILL),
            "BorderVisible": "false",
            "TextX":         str(int(do.x - (TEXT_W - do.width) / 2)),
            "TextY":         str(int(do.y + do.height + 8)),
            "TextWidth":     str(TEXT_W),
            "TextHeight":    str(TEXT_H),
        })
        ET.SubElement(ngi, f"{{{NS}}}Coordinates", {
            "XCoordinate": str(int(do.x)),
            "YCoordinate": str(int(do.y)),
        })
        self._fmt_block(ngi)
        ET.SubElement(do_el, f"{{{NS}}}DataField")
        ET.SubElement(do_el, f"{{{NS}}}ExtendedAttributes")

    def _xml_diagram(self) -> bytes:
        NS  = self.NS
        XSI = self.XSI
        XSD = self.XSD

        ET.register_namespace("",    NS)
        ET.register_namespace("xsi", XSI)
        ET.register_namespace("xsd", XSD)

        root = ET.Element(f"{{{NS}}}Package", {
            "Id":             self.diagram_id,
            "Name":           self.name,
            "OnlyOneProcess": "false",
        })

        hdr = ET.SubElement(root, f"{{{NS}}}PackageHeader")
        ET.SubElement(hdr, f"{{{NS}}}XPDLVersion").text = "2.2"
        ET.SubElement(hdr, f"{{{NS}}}Vendor").text      = "Bizagi Process Modeler."
        ET.SubElement(hdr, f"{{{NS}}}Created").text     = datetime.now().isoformat()

        pools_el = ET.SubElement(root, f"{{{NS}}}Pools")
        wfps_el  = ET.SubElement(root, f"{{{NS}}}WorkflowProcesses")

        LANE_BORDER = -11513776

        for p in self.pools:
            has_lanes = bool(p.lanes)
            has_acts  = any(l.activities for l in p.lanes)
            boundary_visible = "true" if (has_lanes and has_acts) else "false"

            p_el = ET.SubElement(pools_el, f"{{{NS}}}Pool", {
                "Id":              p.id,
                "Name":            p.name,
                "Process":         p.process_id,
                "BoundaryVisible": boundary_visible,
            })

            if has_lanes and has_acts:
                lanes_el = ET.SubElement(p_el, f"{{{NS}}}Lanes")
                for l in p.lanes:
                    lane_y_rel = int(l.y - p.y)
                    l_el = ET.SubElement(lanes_el, f"{{{NS}}}Lane", {
                        "Id":         l.id,
                        "Name":       l.name,
                        "ParentPool": p.id,
                    })
                    ngis_l = ET.SubElement(l_el, f"{{{NS}}}NodeGraphicsInfos")
                    ngi_l  = ET.SubElement(ngis_l, f"{{{NS}}}NodeGraphicsInfo", {
                        "ToolId":        "BizAgi_Process_Modeler",
                        "Height":        str(int(l.height)),
                        "Width":         str(int(l.width or p.width)),
                        "BorderColor":   str(LANE_BORDER),
                        "FillColor":     str(WHITE),
                        "BorderVisible": "false",
                        "TextX":         str(int((l.x - p.x) if l.x else 80)),
                        "TextY":         str(lane_y_rel),
                        "TextWidth":     str(int(l.width or p.width)),
                        "TextHeight":    str(int(l.height)),
                    })
                    ET.SubElement(ngi_l, f"{{{NS}}}Coordinates", {
                        "XCoordinate": str(int((l.x - p.x) if l.x else 50)),
                        "YCoordinate": str(lane_y_rel),
                    })
                    self._fmt_block(ngi_l)
                    ET.SubElement(l_el, f"{{{NS}}}Documentation")
                    ET.SubElement(l_el, f"{{{NS}}}ExtendedAttributes")
            else:
                ET.SubElement(p_el, f"{{{NS}}}Lanes")

            ngis_p = ET.SubElement(p_el, f"{{{NS}}}NodeGraphicsInfos")
            ngi_p  = ET.SubElement(ngis_p, f"{{{NS}}}NodeGraphicsInfo", {
                "ToolId":      "BizAgi_Process_Modeler",
                "Height":      str(int(p.height)),
                "Width":       str(int(p.width)),
                "BorderColor": str(BLACK),
                "FillColor":   str(WHITE),
            })
            ET.SubElement(ngi_p, f"{{{NS}}}Coordinates", {
                "XCoordinate": str(int(p.x)),
                "YCoordinate": str(int(p.y)),
            })
            fmt_p = ET.SubElement(ngi_p, f"{{{NS}}}Formatting")
            ET.SubElement(fmt_p, f"{{{NS}}}Alignment").text  = "Center"
            ET.SubElement(fmt_p, f"{{{NS}}}FontName").text   = "Segoe UI"
            ET.SubElement(fmt_p, f"{{{NS}}}SizeFont").text   = "10"
            ET.SubElement(fmt_p, f"{{{NS}}}Bold").text       = "true"
            ET.SubElement(fmt_p, f"{{{NS}}}Italic").text     = "false"
            ET.SubElement(fmt_p, f"{{{NS}}}Strikeout").text  = "false"
            ET.SubElement(fmt_p, f"{{{NS}}}Underline").text  = "false"
            ET.SubElement(fmt_p, f"{{{NS}}}ColorFont").text  = "-16777216"
            td_p = ET.SubElement(ngi_p, f"{{{NS}}}TextDirection")
            td_p.set(f"{{{XSI}}}nil", "true")
            ET.SubElement(ngi_p, f"{{{NS}}}TextBackgroundColor").text = "16777215"

        all_assocs = [a for p in self.pools for a in p.associations]
        if all_assocs:
            assocs_el = ET.SubElement(root, f"{{{NS}}}Associations")
            root.remove(assocs_el)
            root.insert(list(root).index(wfps_el), assocs_el)
            for assoc in all_assocs:
                assoc_el = ET.SubElement(assocs_el, f"{{{NS}}}Association", {
                    "Id":     assoc.id,
                    "Source": assoc.source_id,
                    "Target": assoc.target_id,
                })
                cgis = ET.SubElement(assoc_el, f"{{{NS}}}ConnectorGraphicsInfos")
                cgi  = ET.SubElement(cgis, f"{{{NS}}}ConnectorGraphicsInfo", {
                    "ToolId":      "BizAgi_Process_Modeler",
                    "BorderColor": str(BLACK),
                })
                self._fmt_block(cgi)
                for pt in assoc.points:
                    ET.SubElement(cgi, f"{{{NS}}}Coordinates", {
                        "XCoordinate": str(int(pt.x)),
                        "YCoordinate": str(int(pt.y)),
                    })
                ET.SubElement(assoc_el, f"{{{NS}}}ExtendedAttributes")

        for p in self.pools:
            wfp = ET.SubElement(wfps_el, f"{{{NS}}}WorkflowProcess", {
                "Id":   p.process_id,
                "Name": p.name,
            })
            ET.SubElement(wfp, f"{{{NS}}}ProcessHeader")
            ET.SubElement(wfp, f"{{{NS}}}RedefinableHeader")

            acts_el = ET.SubElement(wfp, f"{{{NS}}}Activities")
            for l in p.lanes:
                for a in l.activities:
                    self._write_activity(acts_el, a)

            if p.data_objects:
                dos_el = ET.SubElement(wfp, f"{{{NS}}}DataObjects")
                for do in p.data_objects:
                    self._write_dataobject(dos_el, do)

            trans_el = ET.SubElement(wfp, f"{{{NS}}}Transitions")
            for t in p.transitions:
                tr = ET.SubElement(trans_el, f"{{{NS}}}Transition", {
                    "Id":   t.id,
                    "From": t.from_id,
                    "To":   t.to_id,
                    "Name": t.label,
                })
                cgis = ET.SubElement(tr, f"{{{NS}}}ConnectorGraphicsInfos")
                cgi = ET.SubElement(cgis, f"{{{NS}}}ConnectorGraphicsInfo", {
                    "ToolId": "BizAgi_Process_Modeler",
                })
                if t.points:
                    for pt in t.points:
                        ET.SubElement(cgi, f"{{{NS}}}Coordinates", {
                            "XCoordinate": str(int(pt.x)),
                            "YCoordinate": str(int(pt.y)),
                        })

            if p.associations:
                da_el = ET.SubElement(wfp, f"{{{NS}}}DataAssociations")
                for assoc in p.associations:
                    dassoc_el = ET.SubElement(da_el, f"{{{NS}}}DataAssociation", {
                        "Id":   assoc.id,
                        "From": assoc.source_id,
                        "To":   assoc.target_id,
                    })
                    ET.SubElement(dassoc_el, f"{{{NS}}}Description")
                    cgis2 = ET.SubElement(dassoc_el, f"{{{NS}}}ConnectorGraphicsInfos")
                    cgi2  = ET.SubElement(cgis2, f"{{{NS}}}ConnectorGraphicsInfo", {
                        "ToolId":      "BizAgi_Process_Modeler",
                        "BorderColor": str(BLACK),
                    })
                    self._fmt_block(cgi2)
                    ET.SubElement(dassoc_el, f"{{{NS}}}ExtendedAttributes")

        xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        return _ensure_package_namespaces(xml_bytes)


# =============================================================================
#  BizagiProject
# =============================================================================

class BizagiProject:
    def __init__(self):
        self.generators: List[BizagiGenerator] = []

    def add(self, gen: BizagiGenerator) -> BizagiGenerator:
        self.generators.append(gen)
        return gen

    def save(self, path: str):
        if not self.generators:
            raise ValueError("BizagiProject vazio: nenhum processo para salvar.")

        ref_gen     = self.generators[0]
        saved_count = 0

        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zbpm:
            for gen in self.generators:
                try:
                    diag_bytes = gen.make_diag_bytes()
                    zbpm.writestr(f"{gen.diagram_id}.diag", diag_bytes)
                    acts  = sum(len(l.activities) for p in gen.pools for l in p.lanes)
                    trans = sum(len(p.transitions) for p in gen.pools)
                    print(f"  [DIAG] ✓ '{gen.name}': {acts} atividades, {trans} transições → {gen.diagram_id}.diag")
                    saved_count += 1
                except ValueError as exc:
                    print(f"  [IGNORADO] ✗ '{gen.name}': {exc}")

            if saved_count == 0:
                raise ValueError(
                    "Nenhum processo foi convertido com sucesso. "
                    "Verifique os erros [IGNORADO] acima."
                )

            zbpm.writestr("ModelInfo.xml", ref_gen._xml_model_info())
            zbpm.writestr(
                "Participants.xml",
                b'<?xml version="1.0" encoding="utf-8"?>'
                b'<Participants xmlns="http://www.wfmc.org/2009/XPDL2.2" />',
            )
            zbpm.writestr(
                "Preferences.bpp",
                b'<?xml version="1.0" encoding="utf-8"?>'
                b'<ProjectPreferences><VersionFile version="3" /></ProjectPreferences>',
            )

        total_acts  = sum(len(l.activities) for g in self.generators for p in g.pools for l in p.lanes)
        total_trans = sum(len(p.transitions) for g in self.generators for p in g.pools)
        print(f"\n  ✅ Sucesso: {path}")
        print(f"     {saved_count}/{len(self.generators)} processo(s) gerados | "
              f"{total_acts} atividades | {total_trans} transições")